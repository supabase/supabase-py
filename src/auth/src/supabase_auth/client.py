from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    Self,
    overload,
    override,
)

from supabase_utils.http.errors import SupabaseAPIError
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    AsyncHttpSession,
    HttpMethod,
    HttpSession,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import EmptyRequest, JSONRequest, Response
from yarl import URL

from ._pkce import (
    _FLOW_ID_PARAMETER,
    _append_flow_id,
    _flow_record,
    _is_bad_code_verifier,
    _is_valid_flow_id,
    _parse_code_verifier,
    _parse_flow_index,
    _pkce_challenge_params,
    _PKCEFlow,
    _push_flow,
    _unexpired_code_verifier,
    _with_pkce_challenge,
)
from ._sign_out import (
    _check_sign_out_scope,
    _is_session_gone,
    _logout,
)
from .constants import STORAGE_KEY
from .errors import (
    AuthAPIError,
    AuthImplicitGrantRedirectError,
    AuthImplicitGrantRejectedError,
    AuthInvalidJWTError,
    AuthPKCECodeVerifierMissingError,
    AuthRetryableError,
    AuthSessionMissingError,
    AuthUserDoesNotExistError,
)
from .helpers import (
    _JWKS_REFETCH_MAX_WAIT,
    _JWKS_REFETCH_MIN_WAIT,
    _bind_algorithm,
    _handle_error_response,
    _header_names_algorithm,
    _is_implicit_grant_callback,
    _is_locally_verifiable,
    _jwk_by_kid,
    _parse_url_params,
    _parse_verify_otp_response,
    _raise_for_redirect_error,
    _redirect_to_as_query,
    _request_body,
    _validate_not_before,
    _verify_otp_event,
    _verify_signature,
    decode_jwt,
    generate_pkce_verifier,
    parse_auth_otp_response,
    parse_auth_response,
    parse_jwks,
    parse_link_identity_response,
    parse_sso_response,
    parse_user_response,
    validate_expiration,
)
from .mfa import AsyncSupabaseAuthMFAClient, SyncSupabaseAuthMFAClient
from .oauth_server import (
    AsyncSupabaseAuthOAuthServerClient,
    SyncSupabaseAuthOAuthServerClient,
)
from .passkey import (
    AsyncSupabaseAuthPasskeyClient,
    SyncSupabaseAuthPasskeyClient,
)
from .session import (
    AsyncMemoryStorage,
    AsyncSupportedStorage,
    SyncMemoryStorage,
    SyncSupportedStorage,
    _AsyncSessionManager,
    _is_terminal_refresh_error,
    _SessionManagerCommon,
    _SyncSessionManager,
)
from .types import (
    JWK,
    AuthChangeEvent,
    AuthFlowType,
    AuthOtpResponse,
    AuthResponse,
    AuthStateChange,
    ClaimsResponse,
    EmailOtpType,
    IdentitiesResponse,
    JWKSet,
    OAuthResponse,
    OtpChannel,
    OtpType,
    Provider,
    Session,
    SignOutReason,
    SignOutScope,
    SSOResponse,
    Subscription,
    UserAttributes,
    UserIdentity,
    UserResponse,
    Web3Chain,
)
from .version import __version__

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Generator, Mapping
    from types import TracebackType
    from uuid import UUID

    from supabase_utils.http.retry import RetryPolicy
    from supabase_utils.types import JSON


@dataclass
class SupabaseAuthHttpClient[
    HttpIO: (SyncHttpIO, AsyncHttpIO),
    SessionManager: _SessionManagerCommon[Any],
]:
    executor: HttpIO
    base_url: URL
    default_headers: Headers
    _session_manager: SessionManager
    _jwks: JWKSet
    flow_type: AuthFlowType = "implicit"
    append_flow_id_to_redirects: bool = False
    _jwks_ttl: float = 600  # 10 minutes
    _jwks_cached_at: float | None = None
    _jwks_refetch_wait: float = 0
    _jwks_refetch_blocked_until: float = 0

    def _new_pkce_flow(self) -> _PKCEFlow | None:
        if self.flow_type != "pkce":
            return None
        return _PKCEFlow(
            flow_id=secrets.token_hex(16), code_verifier=generate_pkce_verifier()
        )

    @property
    def _code_verifier_storage_key(self) -> str:
        """Where versions without flow ids stored the verifier."""
        return f"{self._session_manager.storage_key}-code-verifier"

    def _redirect_with_flow_id(
        self, redirect_to: str | None, pkce_flow: _PKCEFlow | None
    ) -> str | None:
        if redirect_to and pkce_flow and self.append_flow_id_to_redirects:
            return _append_flow_id(redirect_to, pkce_flow.flow_id)
        return redirect_to

    @property
    def _flow_index_storage_key(self) -> str:
        return f"{self._session_manager.storage_key}-flows-code-verifier"

    def _flow_storage_key(self, flow_id: str) -> str:
        return f"{self._session_manager.storage_key}-flow-{flow_id}-code-verifier"

    @handle_http_io
    def _sign_in_anonymously(
        self, data: JSON, captcha_token: str | None
    ) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["signup"],
            body=_request_body(captcha_token, data=data),
        )
        return parse_auth_response(response)

    @handle_http_io
    def _sign_up(
        self,
        body: dict[str, JSON],
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["signup"],
            body=_with_pkce_challenge(body, pkce_flow),
            query=_redirect_to_as_query(
                self._redirect_with_flow_id(redirect_to, pkce_flow)
            ),
        )
        return parse_auth_response(response)

    @handle_http_io
    def _sign_in_with_password(self, body: dict[str, JSON]) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["token"],
            body=body,
            query=URLQuery.from_mapping({"grant_type": "password"}),
        )
        return parse_auth_response(response)

    @handle_http_io
    def _sign_in_with_id_token(self, body: dict[str, JSON]) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["token"],
            body=body,
            query=URLQuery.from_mapping({"grant_type": "id_token"}),
        )
        return parse_auth_response(response)

    @handle_http_io
    def _sign_in_with_web3(self, body: dict[str, JSON]) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["token"],
            body=body,
            query=URLQuery.from_mapping({"grant_type": "web3"}),
        )
        return parse_auth_response(response)

    @handle_http_io
    def _sign_in_with_sso(
        self,
        body: dict[str, JSON],
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[SSOResponse]:
        redirect_to = self._redirect_with_flow_id(redirect_to, pkce_flow)
        if redirect_to is not None:
            body = {**body, "redirect_to": redirect_to}
        response = yield JSONRequest(
            method="POST",
            path=["sso"],
            body=_with_pkce_challenge(body, pkce_flow),
        )
        sso_response = parse_sso_response(response)
        if pkce_flow is None:
            return sso_response
        return sso_response.model_copy(update={"flow_id": pkce_flow.flow_id})

    @handle_http_io
    def _sign_out(self, session: Session, scope: SignOutScope) -> HttpMethod[None]:
        yield from _logout(session.access_token, scope)

    def _sign_in_with_oauth(
        self,
        provider: Provider | str,
        redirect_to: str | None,
        scopes: str | None,
        query_params: Mapping[str, str] | None,
    ) -> tuple[OAuthResponse, _PKCEFlow | None]:
        pkce_flow = self._new_pkce_flow()
        query = (
            URLQuery.from_mapping(query_params) if query_params else URLQuery.empty()
        )
        redirect_to = self._redirect_with_flow_id(redirect_to, pkce_flow)
        if redirect_to:
            query = query.set("redirect_to", redirect_to)
        if scopes:
            query = query.set("scopes", scopes)
        query = self._get_url_for_provider(provider, query, pkce_flow)
        new_url = self.base_url.joinpath("authorize").with_query(query.as_query())
        oauth_response = OAuthResponse(
            provider=provider,
            url=str(new_url),
            flow_id=pkce_flow.flow_id if pkce_flow else None,
        )
        return oauth_response, pkce_flow

    @handle_http_io
    def _link_identity(
        self,
        session: Session,
        provider: Provider | str,
        redirect_to: str | None,
        scopes: str | None,
        query_params: Mapping[str, str] | None,
    ) -> HttpMethod[tuple[OAuthResponse, _PKCEFlow | None]]:
        pkce_flow = self._new_pkce_flow()
        query = (
            URLQuery.from_mapping(query_params) if query_params else URLQuery.empty()
        )
        redirect_to = self._redirect_with_flow_id(redirect_to, pkce_flow)
        if redirect_to:
            query = query.set("redirect_to", redirect_to)
        if scopes:
            query = query.set("scopes", scopes)
        query = query.set("skip_http_redirect", "true")
        query = self._get_url_for_provider(provider, query, pkce_flow)

        response = yield EmptyRequest(
            method="GET",
            path=["user", "identities", "authorize"],
            query=query,
            headers=session.encode_access_token(),
        )
        link_identity = parse_link_identity_response(response)
        oauth_response = OAuthResponse(
            provider=provider,
            url=link_identity.url,
            flow_id=pkce_flow.flow_id if pkce_flow else None,
        )
        return oauth_response, pkce_flow

    @handle_http_io
    def _unlink_identity(
        self, session: Session, identity: UserIdentity
    ) -> HttpMethod[Response]:
        response = yield EmptyRequest(
            method="DELETE",
            path=["user", "identities", str(identity.identity_id)],
            headers=session.encode_access_token(),
        )
        if not response.is_success:
            raise _handle_error_response(response)
        return response

    @handle_http_io
    def _sign_in_with_otp(
        self,
        body: dict[str, JSON],
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[AuthOtpResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["otp"],
            body=_with_pkce_challenge(body, pkce_flow),
            query=_redirect_to_as_query(
                self._redirect_with_flow_id(redirect_to, pkce_flow)
            ),
        )
        return parse_auth_otp_response(response)

    @handle_http_io
    def _resend(
        self,
        body: dict[str, JSON],
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[AuthOtpResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["resend"],
            body=_with_pkce_challenge(body, pkce_flow),
            query=_redirect_to_as_query(
                self._redirect_with_flow_id(redirect_to, pkce_flow)
            ),
        )
        return parse_auth_otp_response(response)

    @handle_http_io
    def _verify_otp(
        self, body: dict[str, JSON], otp_type: OtpType, redirect_to: str | None
    ) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["verify"],
            body=body,
            query=_redirect_to_as_query(redirect_to),
        )
        return _parse_verify_otp_response(response, otp_type)

    @handle_http_io
    def _reauthenticate(self, session: Session) -> HttpMethod[AuthResponse]:
        response = yield EmptyRequest(
            method="GET",
            path=["reauthenticate"],
            headers=session.encode_access_token(),
        )
        if not response.is_success:
            raise _handle_error_response(response)
        return AuthResponse(user=None, session=None)

    @handle_http_io
    def _update_user(
        self,
        session: Session,
        attributes: UserAttributes,
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[UserResponse]:
        """
        Updates user data, if there is a logged in user.
        """
        response = yield JSONRequest(
            method="PUT",
            path=["user"],
            body=_with_pkce_challenge(attributes, pkce_flow),
            query=_redirect_to_as_query(
                self._redirect_with_flow_id(redirect_to, pkce_flow)
            ),
            headers=session.encode_access_token(),
        )
        return parse_user_response(response)

    @handle_http_io
    def _set_session(
        self, access_token: str, refresh_token: str
    ) -> HttpMethod[AuthResponse]:
        time_now = round(time.time())
        expires_at = time_now
        has_expired = True
        session: Session | None = None
        if access_token:
            payload = decode_jwt(access_token).payload
            exp = payload.exp
            if exp:
                has_expired = exp <= time_now
                expires_at = exp
        if has_expired:
            if not refresh_token:
                raise AuthSessionMissingError
            session = yield from self._session_manager._refresh_access_token(
                refresh_token
            )
        else:
            user_response = yield from self._session_manager._get_user(access_token)
            if user_response is None:
                raise AuthUserDoesNotExistError
            session = Session(
                access_token=access_token,
                refresh_token=refresh_token,
                user=user_response.user,
                token_type="bearer",
                expires_in=expires_at - time_now,
                expires_at=expires_at,
            )
        return AuthResponse(session=session, user=session.user)

    def on_auth_state_change(
        self,
        callback: Callable[[AuthStateChange], None],
    ) -> Subscription:
        """
        Receive a notification every time the auth state changes.

        `callback` is first called with `INITIAL_SESSION` and the session the
        client knows of, before this method returns. Call `initialize()` first
        to have a persisted session recovered by then.
        """
        return self._session_manager.subscribe(callback)

    @handle_http_io
    def _reset_password_for_email(
        self,
        email: str,
        captcha_token: str | None,
        redirect_to: str | None,
        pkce_flow: _PKCEFlow | None,
    ) -> HttpMethod[None]:
        """
        Sends a password reset request to an email address.
        """
        response = yield JSONRequest(
            method="POST",
            path=["recover"],
            body=_with_pkce_challenge(
                _request_body(captcha_token, email=email),
                pkce_flow,
            ),
            query=_redirect_to_as_query(
                self._redirect_with_flow_id(redirect_to, pkce_flow)
            ),
        )
        if not response.is_success:
            raise _handle_error_response(response)

    @handle_http_io
    def _get_session_from_url(
        self,
        params: dict[str, str],
    ) -> HttpMethod[tuple[Session, str | None]]:
        provider_token = params.get("provider_token")
        provider_refresh_token = params.get("provider_refresh_token")
        access_token = params.get("access_token")
        if not access_token:
            raise AuthImplicitGrantRedirectError("No access_token detected.")
        expires_in = params.get("expires_in")
        if not expires_in:
            raise AuthImplicitGrantRedirectError("No expires_in detected.")
        refresh_token = params.get("refresh_token")
        if not refresh_token:
            raise AuthImplicitGrantRedirectError("No refresh_token detected.")
        token_type = params.get("token_type")
        if not token_type:
            raise AuthImplicitGrantRedirectError("No token_type detected.")
        user = yield from self._session_manager._get_user(access_token)
        if user is None:
            raise AuthUserDoesNotExistError
        session = Session(
            provider_token=provider_token,
            provider_refresh_token=provider_refresh_token,
            access_token=access_token,
            expires_in=int(expires_in),
            refresh_token=refresh_token,
            token_type=token_type,
            user=user.user,
        )
        redirect_type = params.get("type")
        return session, redirect_type

    def _get_url_for_provider(
        self,
        provider: Provider | str,
        query: URLQuery,
        pkce_flow: _PKCEFlow | None,
    ) -> URLQuery:
        if pkce_flow:
            for key, value in _pkce_challenge_params(pkce_flow.code_verifier).items():
                query = query.set(key, value)
        return query.set("provider", provider)

    @handle_http_io
    def _exchange_code_for_session(
        self, code_verifier: str, auth_code: str, redirect_to: str | None
    ) -> HttpMethod[AuthResponse]:
        query = _redirect_to_as_query(redirect_to).set("grant_type", "pkce")
        response = yield JSONRequest(
            method="POST",
            path=["token"],
            body={"auth_code": auth_code, "code_verifier": code_verifier},
            query=query,
        )
        auth_response = parse_auth_response(response)
        return auth_response

    def _download_jwks(self) -> HttpMethod[JWKSet]:
        response = yield EmptyRequest(method="GET", path=[".well-known", "jwks.json"])
        jwks = parse_jwks(response)
        self._jwks = jwks
        self._jwks_cached_at = time.time()
        return jwks

    def _extend_jwks_refetch_wait(self) -> None:
        self._jwks_refetch_wait = min(
            self._jwks_refetch_wait * 2 or _JWKS_REFETCH_MIN_WAIT,
            _JWKS_REFETCH_MAX_WAIT,
        )
        self._jwks_refetch_blocked_until = time.time() + self._jwks_refetch_wait

    def _find_jwk(self, kid: str, jwks: JWKSet | None) -> HttpMethod[JWK | None]:
        """The JWK for `kid`, or `None` when the token has to be verified by
        the server instead."""
        if jwks and (jwk := _jwk_by_kid(jwks, kid)):
            return jwk

        now = time.time()
        if self._jwks_cached_at is None or now - self._jwks_cached_at >= self._jwks_ttl:
            fetched = yield from self._download_jwks()
            return _jwk_by_kid(fetched, kid)

        if jwk := _jwk_by_kid(self._jwks, kid):
            return jwk
        if now < self._jwks_refetch_blocked_until:
            return None

        # Started before the download, as a transport error is raised outside
        # this generator.
        self._extend_jwks_refetch_wait()
        try:
            refetched = yield from self._download_jwks()
        finally:
            self._jwks_refetch_blocked_until = time.time() + self._jwks_refetch_wait
        jwk = _jwk_by_kid(refetched, kid)
        if jwk:
            self._jwks_refetch_wait = 0
            self._jwks_refetch_blocked_until = 0
        return jwk

    @handle_http_io
    def _get_claims(
        self, jwt: str, jwks: JWKSet | None = None, *, allow_expired: bool = False
    ) -> HttpMethod[ClaimsResponse]:
        decoded_jwt = decode_jwt(jwt)
        header = decoded_jwt.header
        payload = decoded_jwt.payload
        claims = ClaimsResponse(
            claims=payload, headers=header, signature=decoded_jwt.signature
        )

        if not allow_expired:
            validate_expiration(payload.exp)
        _validate_not_before(payload.nbf)

        if header.kid and _is_locally_verifiable(header.alg):
            jwk = yield from self._find_jwk(header.kid, jwks)
            if jwk and (bound := _bind_algorithm(jwk)):
                if not _header_names_algorithm(header.alg, bound):
                    raise AuthInvalidJWTError("Invalid JWT signature")
                verified = _verify_signature(decoded_jwt, jwk, bound)
                if verified is not None:
                    if not verified:
                        raise AuthInvalidJWTError("Invalid JWT signature")
                    return claims

        yield from self._session_manager._get_user(jwt)
        return claims


class AsyncSupabaseAuthClient(
    SupabaseAuthHttpClient[AsyncHttpIO, _AsyncSessionManager]
):
    def __init__(
        self,
        url: str,
        http_session: AsyncHttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        storage_key: str = STORAGE_KEY,
        auto_refresh_token: bool = True,
        storage: AsyncSupportedStorage | None = None,
        flow_type: AuthFlowType = "implicit",
        append_flow_id_to_redirects: bool = False,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        originate_traces: bool = True,
    ) -> None:
        self.base_url = URL(url)
        supabase_headers = Headers.supabase_client_headers("supabase_auth", __version__)
        user_headers = Headers.from_mapping(headers) if headers else Headers.empty()
        default_headers = supabase_headers.update(user_headers)
        executor = AsyncHttpIO(
            session=http_session,
            request_timeout=request_timeout,
            retry=retry,
            originate_traces=originate_traces,
        )
        self._session_manager = _AsyncSessionManager(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            storage=storage if storage is not None else AsyncMemoryStorage(),
            state_change_emitters={},
            storage_key=storage_key,
            auto_refresh_token=auto_refresh_token,
        )
        super().__init__(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
            _jwks=JWKSet(keys=[]),
            flow_type=flow_type,
            append_flow_id_to_redirects=append_flow_id_to_redirects,
        )
        self._pkce_lock = asyncio.Lock()
        self.mfa = AsyncSupabaseAuthMFAClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )
        self.oauth = AsyncSupabaseAuthOAuthServerClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )
        self.passkey = AsyncSupabaseAuthPasskeyClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )

    async def aclose(self) -> None:
        """Stop the auto refresh and close the HTTP session.

        A refresh in flight is cancelled. The session is the one the client
        was created with.
        """
        self._session_manager.close()
        await self.executor.session.__aexit__(None, None, None)

    async def __aenter__(self) -> Self:
        await self.executor.session.__aenter__()
        await self._session_manager.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    def stop_auto_refresh(self) -> None:
        """Stops refreshing the session in the background.

        Cancels the scheduled refresh. A refresh in flight finishes. From then
        on the client behaves as if it was created with
        `auto_refresh_token=False`: `get_session()` still refreshes an
        expiring session, but nothing refreshes it in the background.
        """
        self._session_manager.stop_auto_refresh()

    # Initializations

    async def initialize(self, *, url: str | None = None) -> None:
        """
        Signs in from `url`, as `initialize_from_url` does, when it carries
        implicit grant tokens, an `error_description`, or a PKCE `code` whose
        flow is pending. Recovers the stored session otherwise, and also when
        the sign-in fails, before raising its error.
        """
        parameters = _parse_url_params(url) if url else {}
        if _is_implicit_grant_callback(parameters) or await self._is_pkce_callback(
            parameters
        ):
            try:
                await self._initialize_from_parameters(parameters)
            except Exception:
                await self.initialize_from_storage()
                raise
        else:
            await self.initialize_from_storage()

    async def initialize_from_storage(self) -> None:
        return await self._session_manager.recover_and_refresh()

    async def initialize_from_url(self, url: str) -> None:
        """
        Completes the sign-in that redirected to `url`, such as an OAuth,
        magic link or password recovery callback. Parameters are read from
        both the query string and the fragment.

        - `error`, `error_code` or `error_description` raise
          `AuthImplicitGrantRedirectError`.
        - With the `pkce` flow type, `code` is exchanged for a session as
          `exchange_code_for_session` does, for the flow named by the
          `sb_flow_id` parameter when it is present. Without a `code`, the
          tokens of an implicit flow raise `AuthImplicitGrantRejectedError`,
          so a link sent by someone else cannot sign the user in to their
          account.
        - With the `implicit` flow type, `access_token` and the other implicit
          grant tokens are saved as the session.

        A failed sign-in keeps the stored session. A URL with none of these
        parameters is ignored.
        """
        await self._initialize_from_parameters(_parse_url_params(url))

    async def _is_pkce_callback(self, parameters: dict[str, str]) -> bool:
        if self.flow_type != "pkce" or "code" not in parameters:
            return False
        flow_id = parameters.get(_FLOW_ID_PARAMETER)
        if flow_id is not None:
            return await self._pending_flow(flow_id) is not None
        return bool(await self._pending_flows())

    async def _initialize_from_parameters(self, parameters: dict[str, str]) -> None:
        _raise_for_redirect_error(parameters)
        if self.flow_type == "pkce":
            code = parameters.get("code")
            if code:
                await self.exchange_code_for_session(
                    code, flow_id=parameters.get(_FLOW_ID_PARAMETER)
                )
            elif "access_token" in parameters:
                raise AuthImplicitGrantRejectedError(
                    "The URL carries the tokens of an implicit flow, which a "
                    "client using the pkce flow does not accept."
                )
            return
        if "access_token" in parameters:
            session, redirect_type = await self._get_session_from_url(parameters)
            await self._session_manager.save_session(session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(AuthChangeEvent.SIGNED_IN, session)
            )
            if redirect_type == "recovery":
                self._session_manager.notify_all_subscribers(
                    AuthStateChange(AuthChangeEvent.PASSWORD_RECOVERY, session)
                )

    async def _save_session_and_notify(
        self,
        auth_response: AuthResponse,
        event: AuthChangeEvent = AuthChangeEvent.SIGNED_IN,
    ) -> None:
        if auth_response.session:
            await self._session_manager.save_session(auth_response.session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(event, auth_response.session)
            )

    async def _store_pkce_flow(
        self, pkce_flow: _PKCEFlow, *, password_recovery: bool = False
    ) -> None:
        storage = self._session_manager.storage
        async with self._pkce_lock:
            await storage.set_item(
                self._flow_storage_key(pkce_flow.flow_id),
                _flow_record(pkce_flow.code_verifier, password_recovery),
            )
            index, evicted = _push_flow(
                _parse_flow_index(await storage.get_item(self._flow_index_storage_key)),
                pkce_flow.flow_id,
            )
            for flow_id in evicted:
                await storage.remove_item(self._flow_storage_key(flow_id))
            await storage.set_item(self._flow_index_storage_key, json.dumps(index))

    @asynccontextmanager
    async def _removing_rejected_flow(
        self, pkce_flow: _PKCEFlow | None
    ) -> AsyncGenerator[None]:
        try:
            yield
        except AuthRetryableError:
            raise
        except SupabaseAPIError:
            if pkce_flow:
                await self._remove_pkce_flow(pkce_flow.flow_id)
            raise

    async def _start_pkce_flow(
        self, *, password_recovery: bool = False
    ) -> _PKCEFlow | None:
        pkce_flow = self._new_pkce_flow()
        if pkce_flow:
            await self._store_pkce_flow(pkce_flow, password_recovery=password_recovery)
        return pkce_flow

    async def _pending_flow(self, flow_id: str) -> str | None:
        """The stored code verifier of the flow, None when the flow is not
        pending. Removes the record of an expired flow."""
        if not _is_valid_flow_id(flow_id):
            return None
        raw = await self._session_manager.storage.get_item(
            self._flow_storage_key(flow_id)
        )
        if raw is None:
            return None
        verifier = _unexpired_code_verifier(raw)
        if verifier is None:
            await self._remove_pkce_flow(flow_id)
        return verifier

    async def _pending_flows(self) -> list[tuple[str | None, str]]:
        """The flow ids and stored code verifiers of the pending flows, newest
        first. The verifier of a version without flow ids comes last."""
        storage = self._session_manager.storage
        index = _parse_flow_index(await storage.get_item(self._flow_index_storage_key))
        flows: list[tuple[str | None, str]] = []
        for flow_id in [*reversed(index), None]:
            verifier = await self._stored_verifier(flow_id)
            if verifier is not None:
                flows.append((flow_id, verifier))
        return flows

    async def _stored_verifier(self, flow_id: str | None) -> str | None:
        if flow_id is None:
            return await self._session_manager.storage.get_item(
                self._code_verifier_storage_key
            )
        return await self._pending_flow(flow_id)

    async def _exchange_with_flow(
        self, auth_code: str, flow_id: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        stored = await self._pending_flow(flow_id)
        if stored is None:
            raise AuthPKCECodeVerifierMissingError(flow_id)
        async with self._removing_rejected_flow(_PKCEFlow(flow_id, stored)):
            return await self._exchange_with_stored_verifier(
                auth_code, flow_id, stored, redirect_to
            )

    async def _exchange_with_pending_flows(
        self, auth_code: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        """Tries the pending flows newest first, moving on while the server
        answers that the verifier does not match the code. The server keeps
        the code until an exchange succeeds, so a wrong verifier does not
        spend it. Each verifier is read again before its attempt, so a flow
        removed meanwhile, as by signing out, is not tried."""
        rejection: AuthAPIError | None = None
        for flow_id, _ in await self._pending_flows():
            stored = await self._stored_verifier(flow_id)
            if stored is None:
                continue
            try:
                return await self._exchange_with_stored_verifier(
                    auth_code, flow_id, stored, redirect_to
                )
            except AuthAPIError as error:
                if not _is_bad_code_verifier(error):
                    raise
                rejection = error
        if rejection is None:
            raise AuthPKCECodeVerifierMissingError(None)
        raise rejection

    async def _exchange_with_stored_verifier(
        self, auth_code: str, flow_id: str | None, stored: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        verifier, event = _parse_code_verifier(stored)
        auth_response = await self._exchange_code_for_session(
            verifier, auth_code, redirect_to
        )
        await self._remove_pkce_flow(flow_id)
        return auth_response, event

    async def _remove_pkce_flow(self, flow_id: str | None) -> None:
        storage = self._session_manager.storage
        if flow_id is None:
            await storage.remove_item(self._code_verifier_storage_key)
            return
        async with self._pkce_lock:
            await storage.remove_item(self._flow_storage_key(flow_id))
            index = _parse_flow_index(
                await storage.get_item(self._flow_index_storage_key)
            )
            remaining = [pending for pending in index if pending != flow_id]
            if len(remaining) == len(index):
                return
            if remaining:
                await storage.set_item(
                    self._flow_index_storage_key, json.dumps(remaining)
                )
            else:
                await storage.remove_item(self._flow_index_storage_key)

    async def _remove_all_pkce_flows(self) -> None:
        storage = self._session_manager.storage
        async with self._pkce_lock:
            index = _parse_flow_index(
                await storage.get_item(self._flow_index_storage_key)
            )
            for flow_id in index:
                await storage.remove_item(self._flow_storage_key(flow_id))
            await storage.remove_item(self._flow_index_storage_key)
            await storage.remove_item(self._code_verifier_storage_key)

    async def exchange_code_for_session(
        self,
        auth_code: str,
        *,
        flow_id: str | None = None,
        code_verifier: str | None = None,
        redirect_to: str | None = None,
    ) -> AuthResponse:
        """
        Exchanges a PKCE auth code for a session and signs the user in.

        `flow_id` names the flow that produced the code. It is returned in the
        `OAuthResponse` or `SSOResponse` that started the flow, and with
        `append_flow_id_to_redirects` it is also the `sb_flow_id` query
        parameter of the redirect URL. Only the verifier of that flow is
        used. When the server rejects the exchange, the flow is removed. A
        failure worth retrying, such as a lost connection, a rate limit or a
        server error, keeps it so the exchange can be retried.

        Without `flow_id`, the verifiers of the pending flows are tried newest
        first, moving on while the server answers that the verifier does not
        match the code. A failure keeps every flow.

        A flow expires an hour after it started, and up to 5 flows are kept
        pending, so starting a sixth forgets the oldest.

        Pass `code_verifier` instead of `flow_id` to use a verifier you stored
        yourself.

        Notifies listeners with `PASSWORD_RECOVERY` when the verifier carries
        the `/PASSWORD_RECOVERY` suffix that `reset_password_for_email` stores,
        and with `SIGNED_IN` otherwise.

        Raises `AuthPKCECodeVerifierMissingError`, without sending the code,
        when no verifier is stored for the flow, such as after it expired or
        an earlier exchange with its `flow_id` was rejected.
        """
        if flow_id is not None and code_verifier is not None:
            raise ValueError("Pass either flow_id or code_verifier, not both")
        if code_verifier is not None:
            verifier, event = _parse_code_verifier(code_verifier)
            auth_response = await self._exchange_code_for_session(
                verifier, auth_code, redirect_to
            )
        elif flow_id is not None:
            auth_response, event = await self._exchange_with_flow(
                auth_code, flow_id, redirect_to
            )
        else:
            auth_response, event = await self._exchange_with_pending_flows(
                auth_code, redirect_to
            )
        await self._save_session_and_notify(auth_response, event)
        return auth_response

    # Public methods

    async def sign_in_anonymously(
        self, *, data: JSON = None, captcha_token: str | None = None
    ) -> AuthResponse:
        """
        Creates a new anonymous user.

        Args:
            data: The user metadata to store on the new user.
            captcha_token: The token of a solved captcha.

        Returns:
            The new user and their session.
        """
        auth_response = await self._sign_in_anonymously(data, captcha_token)
        await self._save_session_and_notify(auth_response)
        return auth_response

    @overload
    async def sign_up(
        self,
        *,
        email: str,
        password: str,
        data: JSON = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    async def sign_up(
        self,
        *,
        phone: str,
        password: str,
        data: JSON = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    async def sign_up(
        self,
        *,
        password: str,
        email: str | None = None,
        phone: str | None = None,
        data: JSON = None,
        redirect_to: str | None = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Creates a new user with an email address or a phone number.

        Args:
            password: The password of the new user.
            email: The email address of the new user.
            phone: The phone number of the new user.
            data: The user metadata to store on the new user.
            redirect_to: The URL to redirect to after the user confirms their
                email address.
            channel: The channel that sends the OTP to the phone number.
            captcha_token: The token of a solved captcha.

        Returns:
            The new user, and their session if no confirmation is needed.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            password=password,
            data=data,
            channel=channel,
        )
        pkce_flow = await self._start_pkce_flow() if email is not None else None
        async with self._removing_rejected_flow(pkce_flow):
            auth_response = await self._sign_up(body, redirect_to, pkce_flow)
        if pkce_flow and auth_response.session:
            await self._remove_pkce_flow(pkce_flow.flow_id)
        await self._save_session_and_notify(auth_response)
        return auth_response

    @overload
    async def sign_in_with_password(
        self, *, email: str, password: str, captcha_token: str | None = None
    ) -> AuthResponse: ...

    @overload
    async def sign_in_with_password(
        self, *, phone: str, password: str, captcha_token: str | None = None
    ) -> AuthResponse: ...

    async def sign_in_with_password(
        self,
        *,
        password: str,
        email: str | None = None,
        phone: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in an existing user with an email address or a phone number and a
        password.

        Args:
            password: The password of the user.
            email: The email address of the user.
            phone: The phone number of the user.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(captcha_token, email=email, phone=phone, password=password)
        auth_response = await self._sign_in_with_password(body)
        await self._save_session_and_notify(auth_response)
        return auth_response

    async def sign_in_with_id_token(
        self,
        *,
        provider: Provider | str,
        token: str,
        access_token: str | None = None,
        nonce: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Allows signing in with an OIDC ID token. The authentication provider
        used should be enabled and configured.

        Args:
            provider: The provider that issued the ID token. A custom OIDC
                provider is named by its identifier, like `custom:mycompany`.
            token: The ID token.
            access_token: The access token issued with the ID token, if the ID
                token has an `at_hash` claim.
            nonce: The nonce the ID token was issued with, if it has one.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token,
            provider=provider,
            id_token=token,
            access_token=access_token,
            nonce=nonce,
        )
        auth_response = await self._sign_in_with_id_token(body)
        await self._save_session_and_notify(auth_response)
        return auth_response

    async def sign_in_with_web3(
        self,
        *,
        chain: Web3Chain,
        message: str,
        signature: str,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in with a message that a Web3 wallet signed, in the Sign-In with
        Ethereum (EIP-4361) or Sign-In with Solana format. The wallet address
        and the nonce are part of the message.

        Args:
            chain: The blockchain of the wallet.
            message: The signed message.
            signature: The signature of the message, hex encoded with a
                `0x` prefix for Ethereum and base64 encoded for Solana.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token, chain=chain, message=message, signature=signature
        )
        auth_response = await self._sign_in_with_web3(body)
        await self._save_session_and_notify(auth_response)
        return auth_response

    async def sign_in_with_oauth(
        self,
        *,
        provider: Provider | str,
        redirect_to: str | None = None,
        scopes: str | None = None,
        query_params: Mapping[str, str] | None = None,
    ) -> OAuthResponse:
        """
        Log in an existing user via a third-party provider.

        Args:
            provider: The provider to log in with. A custom OIDC or OAuth
                provider is named by its identifier, like `custom:mycompany`.
            redirect_to: The URL to redirect to after the user logs in.
            scopes: The space separated scopes to request from the provider.
            query_params: More query parameters for the authorization URL.

        Returns:
            The URL to send the user to.
        """
        oauth_response, pkce_flow = self._sign_in_with_oauth(
            provider, redirect_to, scopes, query_params
        )
        if pkce_flow:
            await self._store_pkce_flow(pkce_flow)
        return oauth_response

    async def link_identity(
        self,
        *,
        provider: Provider | str,
        redirect_to: str | None = None,
        scopes: str | None = None,
        query_params: Mapping[str, str] | None = None,
    ) -> OAuthResponse:
        """
        Links an identity of a third-party provider to the signed in user.

        Args:
            provider: The provider of the identity. A custom OIDC or OAuth
                provider is named by its identifier, like `custom:mycompany`.
            redirect_to: The URL to redirect to after the user logs in.
            scopes: The space separated scopes to request from the provider.
            query_params: More query parameters for the authorization URL.

        Returns:
            The URL to send the user to.
        """
        session = await self._session_manager.get_session_or_raise()
        oauth_response, pkce_flow = await self._link_identity(
            session, provider, redirect_to, scopes, query_params
        )
        if pkce_flow:
            await self._store_pkce_flow(pkce_flow)
        return oauth_response

    async def get_user_identities(self) -> IdentitiesResponse:
        response = await self.get_user()
        if not response:
            raise AuthSessionMissingError
        return IdentitiesResponse(identities=response.user.identities or [])

    async def unlink_identity(self, identity: UserIdentity) -> Response:
        session = await self._session_manager.get_session_or_raise()
        return await self._unlink_identity(session, identity)

    @overload
    async def sign_in_with_otp(
        self,
        *,
        email: str,
        data: JSON = None,
        should_create_user: bool = True,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    @overload
    async def sign_in_with_otp(
        self,
        *,
        phone: str,
        data: JSON = None,
        should_create_user: bool = True,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    async def sign_in_with_otp(
        self,
        *,
        email: str | None = None,
        phone: str | None = None,
        data: JSON = None,
        should_create_user: bool = True,
        redirect_to: str | None = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse:
        """
        Log in a user using magiclink or a one-time password (OTP).

        If the `{{ .ConfirmationURL }}` variable is specified in
        the email template, a magiclink will be sent.

        If the `{{ .Token }}` variable is specified in the email
        template, an OTP will be sent.

        If you're using phone sign-ins, only an OTP will be sent.
        You won't be able to send a magiclink for phone sign-ins.

        Args:
            email: The email address to send the magiclink or OTP to.
            phone: The phone number to send the OTP to.
            data: The user metadata to store on a new user.
            should_create_user: Whether to create the user if they do not
                exist yet.
            redirect_to: The URL to redirect to after the user clicks the
                magiclink.
            channel: The channel that sends the OTP to the phone number.
            captcha_token: The token of a solved captcha.

        Returns:
            The response of the auth service.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            data=data,
            create_user=should_create_user,
            channel=channel,
        )
        pkce_flow = await self._start_pkce_flow() if email is not None else None
        async with self._removing_rejected_flow(pkce_flow):
            return await self._sign_in_with_otp(body, redirect_to, pkce_flow)

    @overload
    async def resend(
        self,
        *,
        email: str,
        type: Literal["signup", "email_change"],
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    @overload
    async def resend(
        self,
        *,
        phone: str,
        type: Literal["sms", "phone_change"],
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    async def resend(
        self,
        *,
        type: Literal["signup", "email_change", "sms", "phone_change"],
        email: str | None = None,
        phone: str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse:
        """
        Resends a sign-up or email change confirmation, or an SMS or phone
        change OTP.

        Args:
            type: What to resend.
            email: The email address to resend the confirmation to.
            phone: The phone number to resend the OTP to.
            redirect_to: The URL to redirect to after the user confirms their
                email address.
            captcha_token: The token of a solved captcha.

        Returns:
            The response of the auth service.
        """
        body = _request_body(captcha_token, type=type, email=email, phone=phone)
        pkce_flow = await self._start_pkce_flow() if email is not None else None
        async with self._removing_rejected_flow(pkce_flow):
            return await self._resend(body, redirect_to, pkce_flow)

    @overload
    async def sign_in_with_sso(
        self,
        *,
        domain: str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse: ...

    @overload
    async def sign_in_with_sso(
        self,
        *,
        provider_id: UUID | str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse: ...

    async def sign_in_with_sso(
        self,
        *,
        domain: str | None = None,
        provider_id: UUID | str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse:
        """
        Attempts a single-sign on using an enterprise Identity Provider.

        Args:
            domain: The domain of the identity provider to use.
            provider_id: The ID of the identity provider to use.
            redirect_to: The URL to redirect to after the user logs in.
            captcha_token: The token of a solved captcha.

        Returns:
            The URL to send the user to.
        """
        body = _request_body(
            captcha_token,
            domain=domain,
            provider_id=None if provider_id is None else str(provider_id),
            skip_http_redirect=True,
        )
        pkce_flow = await self._start_pkce_flow()
        async with self._removing_rejected_flow(pkce_flow):
            return await self._sign_in_with_sso(body, redirect_to, pkce_flow)

    async def reset_password_for_email(
        self,
        *,
        email: str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> None:
        """
        Sends a password reset request to an email address.

        Args:
            email: The email address to send the password reset link to.
            redirect_to: The URL to redirect to after the user clicks the
                link.
            captcha_token: The token of a solved captcha.
        """
        pkce_flow = await self._start_pkce_flow(password_recovery=True)
        async with self._removing_rejected_flow(pkce_flow):
            await self._reset_password_for_email(
                email, captcha_token, redirect_to, pkce_flow
            )

    @overload
    async def verify_otp(
        self,
        *,
        email: str,
        token: str,
        type: EmailOtpType,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    async def verify_otp(
        self,
        *,
        phone: str,
        token: str,
        type: Literal["sms", "phone_change"],
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    async def verify_otp(
        self, *, token_hash: str, type: EmailOtpType
    ) -> AuthResponse: ...

    async def verify_otp(
        self,
        *,
        type: OtpType,
        email: str | None = None,
        phone: str | None = None,
        token: str | None = None,
        token_hash: str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in a user with an OTP they received by email or on their phone, or
        with the token hash of an email link.

        Notifies listeners with `PASSWORD_RECOVERY` for a `recovery` OTP and
        with `SIGNED_IN` otherwise.

        Args:
            type: The type of the OTP.
            email: The email address the OTP was sent to.
            phone: The phone number the OTP was sent to.
            token: The OTP.
            token_hash: The token hash of an email link.
            redirect_to: The URL to redirect to after the user is verified.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            token=token,
            token_hash=token_hash,
            type=type,
        )
        auth_response = await self._verify_otp(body, type, redirect_to)
        await self._save_session_and_notify(auth_response, _verify_otp_event(type))
        return auth_response

    async def reauthenticate(self) -> AuthResponse:
        session = await self._session_manager.get_session_or_raise()
        return await self._reauthenticate(session)

    async def get_session(self) -> Session | None:
        """
        Returns the session, refreshing it if necessary.

        The session returned can be null if the session is not detected which
        can happen in the event a user is not signed-in or has logged out.
        """
        return await self._session_manager.get_session()

    async def get_user(self, jwt: str | None = None) -> UserResponse | None:
        """
        Gets the current user details if there is an existing session.

        Takes in an optional access token `jwt`. If no `jwt` is provided,
        `get_user()` will attempt to get the `jwt` from the current session.
        """
        if not jwt:
            session = await self.get_session()
            if not session:
                return None
            jwt = session.access_token
        return await self._session_manager.get_user(jwt)

    async def update_user(
        self, attributes: UserAttributes, *, redirect_to: str | None = None
    ) -> UserResponse:
        """
        Updates user data, if there is a logged in user.

        The new user is stored in the session as it is once the request
        completes, so a refresh that finished in the meantime is kept. When
        the session was removed or now belongs to another user, nothing is
        stored and no `USER_UPDATED` is notified.

        Args:
            attributes: The user attributes to update.
            redirect_to: The URL to redirect to after the user confirms
                a new email address.

        Returns:
            The updated user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        pkce_flow = (
            await self._start_pkce_flow() if attributes.email is not None else None
        )
        async with self._removing_rejected_flow(pkce_flow):
            user_response = await self._update_user(
                session, attributes, redirect_to, pkce_flow
            )
        manager = self._session_manager
        async with manager.exclusive():
            current = await manager.load_session()
            if current is None or current.user.id != user_response.user.id:
                return user_response
            current.user = user_response.user
            await manager.save_session(current)
        manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.USER_UPDATED, current)
        )
        return user_response

    async def set_session(self, access_token: str, refresh_token: str) -> AuthResponse:
        """
        Sets the session data from the current session. If the current session
        is expired, `set_session` will take care of refreshing it to obtain a
        new session.

        If the refresh token in the current session is invalid and the current
        session has expired, an error will be thrown.

        If the current session does not contain at `expires_at` field,
        `set_session` will use the exp claim defined in the access token.
        An access token that is not a well-formed JWT raises
        `AuthInvalidJWTError`.

        The current session that minimally contains an access token,
        refresh token and a user.
        """
        auth_response = await self._set_session(access_token, refresh_token)
        if auth_response.session:
            await self._session_manager.save_session(auth_response.session)
            event = (
                AuthChangeEvent.SIGNED_IN
                if auth_response.session.access_token == access_token
                else AuthChangeEvent.TOKEN_REFRESHED
            )
            self._session_manager.notify_all_subscribers(
                AuthStateChange(event, auth_response.session)
            )
        return auth_response

    async def refresh_session(self, refresh_token: str | None = None) -> AuthResponse:
        """
        Returns a new session, regardless of expiry status.

        Takes in an optional current session. If not passed in, then refreshSession()
        will attempt to retrieve it from getSession(). If the current session's
        refresh token is invalid, an error will be thrown.
        """
        session = (
            await self._session_manager.call_refresh_token(refresh_token)
            if refresh_token
            else await self._session_manager.refresh_session()
        )
        return AuthResponse(session=session, user=session.user)

    async def sign_out(self, scope: SignOutScope = "global") -> None:
        """
        Signs the user out. `scope` picks which sessions end:

        - `"global"` ends every session of the user on the auth service, then
          removes the local session. When the service fails to end them, the
          local session is kept, so the sign-out can be retried.
        - `"local"` removes the local session first, then ends this session on
          the auth service. The device is signed out even when that fails.
        - `"others"` ends every session of the user except this one, and keeps
          the local session. Raises `AuthSessionMissingError` without one.

        Removing the local session also removes the stored PKCE code verifiers
        and notifies `SIGNED_OUT`, also when there was no session. An answer
        that the user or the session is already gone counts as success. A
        failure raises the error of the logout request, or of the refresh of
        an expired access token that comes before it.

        An access token stays valid until it expires, since only refresh
        tokens can be revoked.
        """
        _check_sign_out_scope(scope)
        manager = self._session_manager
        async with manager.exclusive():
            session = await manager.load_session()
            if scope == "others":
                if session is None:
                    raise AuthSessionMissingError
                if manager._is_expiring(session):
                    session = await manager._refresh_stored_session()
                await self._sign_out(session, scope)
            elif session is None:
                await self._remove_local_session()
            elif scope == "local":
                await self._remove_local_session()
                await self._revoke_removed_session(session)
            else:
                await self._sign_out_globally(session)

    async def _sign_out_globally(self, session: Session) -> None:
        manager = self._session_manager
        if manager._is_expiring(session):
            if not session.refresh_token:
                await self._remove_local_session()
                raise AuthSessionMissingError
            try:
                session = await manager._refresh_and_save(session.refresh_token)
            except Exception as error:
                if _is_terminal_refresh_error(error):
                    await self._remove_local_session()
                raise
        await self._sign_out(session, "global")
        await self._remove_local_session()

    async def _revoke_removed_session(self, session: Session) -> None:
        """Revoke a session that is no longer stored, refreshing an expired
        access token in memory only."""
        if self._session_manager._is_expiring(session) and session.refresh_token:
            try:
                session = await self._session_manager.refresh_access_token(
                    session.refresh_token
                )
            except Exception as error:
                if _is_session_gone(error):
                    return
                raise
        await self._sign_out(session, "local")

    async def _remove_local_session(self) -> None:
        await self._remove_all_pkce_flows()
        await self._session_manager._sign_out_locally(SignOutReason.USER_INITIATED)

    @override
    def on_auth_state_change(
        self,
        callback: Callable[[AuthStateChange], None],
    ) -> Subscription:
        """
        Receive a notification every time the auth state changes.

        `callback` is first called with `INITIAL_SESSION` and the session the
        client knows of, before this method returns. Call `initialize()` first
        to have a persisted session recovered by then.
        """
        return self._session_manager.subscribe(callback)

    async def get_claims(
        self,
        jwt: str | None = None,
        jwks: JWKSet | None = None,
        *,
        allow_expired: bool = False,
    ) -> ClaimsResponse | None:
        """
        Verifies a JWT and returns its claims, header and signature.

        `jwt` defaults to the current session's access token. Tokens signed
        with an asymmetric key are verified locally against the project's JWK
        Set, which is cached for ten minutes. Any other token is verified by
        calling `get_user`. `jwks` adds keys to look up before the cached set.
        `allow_expired` skips the expiry check, so a token that already
        expired can still be inspected. The signature is still verified, and
        a token verified by `get_user` is still rejected by the server.
        """
        if not jwt:
            session = await self.get_session()
            if not session:
                return None
            jwt = session.access_token
        return await self._get_claims(jwt, jwks, allow_expired=allow_expired)


class SyncSupabaseAuthClient(SupabaseAuthHttpClient[SyncHttpIO, _SyncSessionManager]):
    def __init__(
        self,
        url: str,
        http_session: HttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        storage_key: str = STORAGE_KEY,
        auto_refresh_token: bool = True,
        storage: SyncSupportedStorage | None = None,
        flow_type: AuthFlowType = "implicit",
        append_flow_id_to_redirects: bool = False,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        originate_traces: bool = True,
    ) -> None:
        self.base_url = URL(url)
        supabase_headers = Headers.supabase_client_headers("supabase_auth", __version__)
        user_headers = Headers.from_mapping(headers) if headers else Headers.empty()
        default_headers = supabase_headers.update(user_headers)
        executor = SyncHttpIO(
            session=http_session,
            request_timeout=request_timeout,
            retry=retry,
            originate_traces=originate_traces,
        )
        self._session_manager = _SyncSessionManager(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            storage=storage if storage is not None else SyncMemoryStorage(),
            state_change_emitters={},
            storage_key=storage_key,
            auto_refresh_token=auto_refresh_token,
        )
        super().__init__(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
            _jwks=JWKSet(keys=[]),
            flow_type=flow_type,
            append_flow_id_to_redirects=append_flow_id_to_redirects,
        )
        self._pkce_lock = threading.Lock()
        self.mfa = SyncSupabaseAuthMFAClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )
        self.oauth = SyncSupabaseAuthOAuthServerClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )
        self.passkey = SyncSupabaseAuthPasskeyClient(
            base_url=self.base_url,
            executor=executor,
            default_headers=default_headers,
            _session_manager=self._session_manager,
        )

    def close(self) -> None:
        """Stop the auto refresh and close the HTTP session.

        The session is the one the client was created with.
        """
        self._session_manager.stop_auto_refresh()
        self.executor.session.__exit__(None, None, None)

    def __enter__(self) -> Self:
        self.executor.session.__enter__()
        self._session_manager.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def stop_auto_refresh(self) -> None:
        """Stops refreshing the session in the background.

        Cancels the scheduled refresh. A refresh in flight finishes. From then
        on the client behaves as if it was created with
        `auto_refresh_token=False`: `get_session()` still refreshes an
        expiring session, but nothing refreshes it in the background.
        """
        self._session_manager.stop_auto_refresh()

    # Initializations

    def initialize(self, *, url: str | None = None) -> None:
        """
        Signs in from `url`, as `initialize_from_url` does, when it carries
        implicit grant tokens, an `error_description`, or a PKCE `code` whose
        flow is pending. Recovers the stored session otherwise, and also when
        the sign-in fails, before raising its error.
        """
        parameters = _parse_url_params(url) if url else {}
        if _is_implicit_grant_callback(parameters) or self._is_pkce_callback(
            parameters
        ):
            try:
                self._initialize_from_parameters(parameters)
            except Exception:
                self.initialize_from_storage()
                raise
        else:
            self.initialize_from_storage()

    def initialize_from_storage(self) -> None:
        return self._session_manager.recover_and_refresh()

    def initialize_from_url(self, url: str) -> None:
        """
        Completes the sign-in that redirected to `url`, such as an OAuth,
        magic link or password recovery callback. Parameters are read from
        both the query string and the fragment.

        - `error`, `error_code` or `error_description` raise
          `AuthImplicitGrantRedirectError`.
        - With the `pkce` flow type, `code` is exchanged for a session as
          `exchange_code_for_session` does, for the flow named by the
          `sb_flow_id` parameter when it is present. Without a `code`, the
          tokens of an implicit flow raise `AuthImplicitGrantRejectedError`,
          so a link sent by someone else cannot sign the user in to their
          account.
        - With the `implicit` flow type, `access_token` and the other implicit
          grant tokens are saved as the session.

        A failed sign-in keeps the stored session. A URL with none of these
        parameters is ignored.
        """
        self._initialize_from_parameters(_parse_url_params(url))

    def _is_pkce_callback(self, parameters: dict[str, str]) -> bool:
        if self.flow_type != "pkce" or "code" not in parameters:
            return False
        flow_id = parameters.get(_FLOW_ID_PARAMETER)
        if flow_id is not None:
            return self._pending_flow(flow_id) is not None
        return bool(self._pending_flows())

    def _initialize_from_parameters(self, parameters: dict[str, str]) -> None:
        _raise_for_redirect_error(parameters)
        if self.flow_type == "pkce":
            code = parameters.get("code")
            if code:
                self.exchange_code_for_session(
                    code, flow_id=parameters.get(_FLOW_ID_PARAMETER)
                )
            elif "access_token" in parameters:
                raise AuthImplicitGrantRejectedError(
                    "The URL carries the tokens of an implicit flow, which a "
                    "client using the pkce flow does not accept."
                )
            return
        if "access_token" in parameters:
            session, redirect_type = self._get_session_from_url(parameters)
            self._session_manager.save_session(session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(AuthChangeEvent.SIGNED_IN, session)
            )
            if redirect_type == "recovery":
                self._session_manager.notify_all_subscribers(
                    AuthStateChange(AuthChangeEvent.PASSWORD_RECOVERY, session)
                )

    def _save_session_and_notify(
        self,
        auth_response: AuthResponse,
        event: AuthChangeEvent = AuthChangeEvent.SIGNED_IN,
    ) -> None:
        if auth_response.session:
            self._session_manager.save_session(auth_response.session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(event, auth_response.session)
            )

    def _store_pkce_flow(
        self, pkce_flow: _PKCEFlow, *, password_recovery: bool = False
    ) -> None:
        storage = self._session_manager.storage
        with self._pkce_lock:
            storage.set_item(
                self._flow_storage_key(pkce_flow.flow_id),
                _flow_record(pkce_flow.code_verifier, password_recovery),
            )
            index, evicted = _push_flow(
                _parse_flow_index(storage.get_item(self._flow_index_storage_key)),
                pkce_flow.flow_id,
            )
            for flow_id in evicted:
                storage.remove_item(self._flow_storage_key(flow_id))
            storage.set_item(self._flow_index_storage_key, json.dumps(index))

    @contextmanager
    def _removing_rejected_flow(self, pkce_flow: _PKCEFlow | None) -> Generator[None]:
        try:
            yield
        except AuthRetryableError:
            raise
        except SupabaseAPIError:
            if pkce_flow:
                self._remove_pkce_flow(pkce_flow.flow_id)
            raise

    def _start_pkce_flow(self, *, password_recovery: bool = False) -> _PKCEFlow | None:
        pkce_flow = self._new_pkce_flow()
        if pkce_flow:
            self._store_pkce_flow(pkce_flow, password_recovery=password_recovery)
        return pkce_flow

    def _pending_flow(self, flow_id: str) -> str | None:
        """The stored code verifier of the flow, None when the flow is not
        pending. Removes the record of an expired flow."""
        if not _is_valid_flow_id(flow_id):
            return None
        raw = self._session_manager.storage.get_item(self._flow_storage_key(flow_id))
        if raw is None:
            return None
        verifier = _unexpired_code_verifier(raw)
        if verifier is None:
            self._remove_pkce_flow(flow_id)
        return verifier

    def _pending_flows(self) -> list[tuple[str | None, str]]:
        """The flow ids and stored code verifiers of the pending flows, newest
        first. The verifier of a version without flow ids comes last."""
        storage = self._session_manager.storage
        index = _parse_flow_index(storage.get_item(self._flow_index_storage_key))
        flows: list[tuple[str | None, str]] = []
        for flow_id in [*reversed(index), None]:
            verifier = self._stored_verifier(flow_id)
            if verifier is not None:
                flows.append((flow_id, verifier))
        return flows

    def _stored_verifier(self, flow_id: str | None) -> str | None:
        if flow_id is None:
            return self._session_manager.storage.get_item(
                self._code_verifier_storage_key
            )
        return self._pending_flow(flow_id)

    def _exchange_with_flow(
        self, auth_code: str, flow_id: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        stored = self._pending_flow(flow_id)
        if stored is None:
            raise AuthPKCECodeVerifierMissingError(flow_id)
        with self._removing_rejected_flow(_PKCEFlow(flow_id, stored)):
            return self._exchange_with_stored_verifier(
                auth_code, flow_id, stored, redirect_to
            )

    def _exchange_with_pending_flows(
        self, auth_code: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        """Tries the pending flows newest first, moving on while the server
        answers that the verifier does not match the code. The server keeps
        the code until an exchange succeeds, so a wrong verifier does not
        spend it. Each verifier is read again before its attempt, so a flow
        removed meanwhile, as by signing out, is not tried."""
        rejection: AuthAPIError | None = None
        for flow_id, _ in self._pending_flows():
            stored = self._stored_verifier(flow_id)
            if stored is None:
                continue
            try:
                return self._exchange_with_stored_verifier(
                    auth_code, flow_id, stored, redirect_to
                )
            except AuthAPIError as error:
                if not _is_bad_code_verifier(error):
                    raise
                rejection = error
        if rejection is None:
            raise AuthPKCECodeVerifierMissingError(None)
        raise rejection

    def _exchange_with_stored_verifier(
        self, auth_code: str, flow_id: str | None, stored: str, redirect_to: str | None
    ) -> tuple[AuthResponse, AuthChangeEvent]:
        verifier, event = _parse_code_verifier(stored)
        auth_response = self._exchange_code_for_session(
            verifier, auth_code, redirect_to
        )
        self._remove_pkce_flow(flow_id)
        return auth_response, event

    def _remove_pkce_flow(self, flow_id: str | None) -> None:
        storage = self._session_manager.storage
        if flow_id is None:
            storage.remove_item(self._code_verifier_storage_key)
            return
        with self._pkce_lock:
            storage.remove_item(self._flow_storage_key(flow_id))
            index = _parse_flow_index(storage.get_item(self._flow_index_storage_key))
            remaining = [pending for pending in index if pending != flow_id]
            if len(remaining) == len(index):
                return
            if remaining:
                storage.set_item(self._flow_index_storage_key, json.dumps(remaining))
            else:
                storage.remove_item(self._flow_index_storage_key)

    def _remove_all_pkce_flows(self) -> None:
        storage = self._session_manager.storage
        with self._pkce_lock:
            index = _parse_flow_index(storage.get_item(self._flow_index_storage_key))
            for flow_id in index:
                storage.remove_item(self._flow_storage_key(flow_id))
            storage.remove_item(self._flow_index_storage_key)
            storage.remove_item(self._code_verifier_storage_key)

    def exchange_code_for_session(
        self,
        auth_code: str,
        *,
        flow_id: str | None = None,
        code_verifier: str | None = None,
        redirect_to: str | None = None,
    ) -> AuthResponse:
        """
        Exchanges a PKCE auth code for a session and signs the user in.

        `flow_id` names the flow that produced the code. It is returned in the
        `OAuthResponse` or `SSOResponse` that started the flow, and with
        `append_flow_id_to_redirects` it is also the `sb_flow_id` query
        parameter of the redirect URL. Only the verifier of that flow is
        used. When the server rejects the exchange, the flow is removed. A
        failure worth retrying, such as a lost connection, a rate limit or a
        server error, keeps it so the exchange can be retried.

        Without `flow_id`, the verifiers of the pending flows are tried newest
        first, moving on while the server answers that the verifier does not
        match the code. A failure keeps every flow.

        A flow expires an hour after it started, and up to 5 flows are kept
        pending, so starting a sixth forgets the oldest.

        Pass `code_verifier` instead of `flow_id` to use a verifier you stored
        yourself.

        Notifies listeners with `PASSWORD_RECOVERY` when the verifier carries
        the `/PASSWORD_RECOVERY` suffix that `reset_password_for_email` stores,
        and with `SIGNED_IN` otherwise.

        Raises `AuthPKCECodeVerifierMissingError`, without sending the code,
        when no verifier is stored for the flow, such as after it expired or
        an earlier exchange with its `flow_id` was rejected.
        """
        if flow_id is not None and code_verifier is not None:
            raise ValueError("Pass either flow_id or code_verifier, not both")
        if code_verifier is not None:
            verifier, event = _parse_code_verifier(code_verifier)
            auth_response = self._exchange_code_for_session(
                verifier, auth_code, redirect_to
            )
        elif flow_id is not None:
            auth_response, event = self._exchange_with_flow(
                auth_code, flow_id, redirect_to
            )
        else:
            auth_response, event = self._exchange_with_pending_flows(
                auth_code, redirect_to
            )
        self._save_session_and_notify(auth_response, event)
        return auth_response

    # Public methods

    def sign_in_anonymously(
        self, *, data: JSON = None, captcha_token: str | None = None
    ) -> AuthResponse:
        """
        Creates a new anonymous user.

        Args:
            data: The user metadata to store on the new user.
            captcha_token: The token of a solved captcha.

        Returns:
            The new user and their session.
        """
        auth_response = self._sign_in_anonymously(data, captcha_token)
        self._save_session_and_notify(auth_response)
        return auth_response

    @overload
    def sign_up(
        self,
        *,
        email: str,
        password: str,
        data: JSON = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    def sign_up(
        self,
        *,
        phone: str,
        password: str,
        data: JSON = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    def sign_up(
        self,
        *,
        password: str,
        email: str | None = None,
        phone: str | None = None,
        data: JSON = None,
        redirect_to: str | None = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Creates a new user with an email address or a phone number.

        Args:
            password: The password of the new user.
            email: The email address of the new user.
            phone: The phone number of the new user.
            data: The user metadata to store on the new user.
            redirect_to: The URL to redirect to after the user confirms their
                email address.
            channel: The channel that sends the OTP to the phone number.
            captcha_token: The token of a solved captcha.

        Returns:
            The new user, and their session if no confirmation is needed.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            password=password,
            data=data,
            channel=channel,
        )
        pkce_flow = self._start_pkce_flow() if email is not None else None
        with self._removing_rejected_flow(pkce_flow):
            auth_response = self._sign_up(body, redirect_to, pkce_flow)
        if pkce_flow and auth_response.session:
            self._remove_pkce_flow(pkce_flow.flow_id)
        self._save_session_and_notify(auth_response)
        return auth_response

    @overload
    def sign_in_with_password(
        self, *, email: str, password: str, captcha_token: str | None = None
    ) -> AuthResponse: ...

    @overload
    def sign_in_with_password(
        self, *, phone: str, password: str, captcha_token: str | None = None
    ) -> AuthResponse: ...

    def sign_in_with_password(
        self,
        *,
        password: str,
        email: str | None = None,
        phone: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in an existing user with an email address or a phone number and a
        password.

        Args:
            password: The password of the user.
            email: The email address of the user.
            phone: The phone number of the user.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(captcha_token, email=email, phone=phone, password=password)
        auth_response = self._sign_in_with_password(body)
        self._save_session_and_notify(auth_response)
        return auth_response

    def sign_in_with_id_token(
        self,
        *,
        provider: Provider | str,
        token: str,
        access_token: str | None = None,
        nonce: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Allows signing in with an OIDC ID token. The authentication provider
        used should be enabled and configured.

        Args:
            provider: The provider that issued the ID token. A custom OIDC
                provider is named by its identifier, like `custom:mycompany`.
            token: The ID token.
            access_token: The access token issued with the ID token, if the ID
                token has an `at_hash` claim.
            nonce: The nonce the ID token was issued with, if it has one.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token,
            provider=provider,
            id_token=token,
            access_token=access_token,
            nonce=nonce,
        )
        auth_response = self._sign_in_with_id_token(body)
        self._save_session_and_notify(auth_response)
        return auth_response

    def sign_in_with_web3(
        self,
        *,
        chain: Web3Chain,
        message: str,
        signature: str,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in with a message that a Web3 wallet signed, in the Sign-In with
        Ethereum (EIP-4361) or Sign-In with Solana format. The wallet address
        and the nonce are part of the message.

        Args:
            chain: The blockchain of the wallet.
            message: The signed message.
            signature: The signature of the message, hex encoded with a
                `0x` prefix for Ethereum and base64 encoded for Solana.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token, chain=chain, message=message, signature=signature
        )
        auth_response = self._sign_in_with_web3(body)
        self._save_session_and_notify(auth_response)
        return auth_response

    def sign_in_with_oauth(
        self,
        *,
        provider: Provider | str,
        redirect_to: str | None = None,
        scopes: str | None = None,
        query_params: Mapping[str, str] | None = None,
    ) -> OAuthResponse:
        """
        Log in an existing user via a third-party provider.

        Args:
            provider: The provider to log in with. A custom OIDC or OAuth
                provider is named by its identifier, like `custom:mycompany`.
            redirect_to: The URL to redirect to after the user logs in.
            scopes: The space separated scopes to request from the provider.
            query_params: More query parameters for the authorization URL.

        Returns:
            The URL to send the user to.
        """
        oauth_response, pkce_flow = self._sign_in_with_oauth(
            provider, redirect_to, scopes, query_params
        )
        if pkce_flow:
            self._store_pkce_flow(pkce_flow)
        return oauth_response

    def link_identity(
        self,
        *,
        provider: Provider | str,
        redirect_to: str | None = None,
        scopes: str | None = None,
        query_params: Mapping[str, str] | None = None,
    ) -> OAuthResponse:
        """
        Links an identity of a third-party provider to the signed in user.

        Args:
            provider: The provider of the identity. A custom OIDC or OAuth
                provider is named by its identifier, like `custom:mycompany`.
            redirect_to: The URL to redirect to after the user logs in.
            scopes: The space separated scopes to request from the provider.
            query_params: More query parameters for the authorization URL.

        Returns:
            The URL to send the user to.
        """
        session = self._session_manager.get_session_or_raise()
        oauth_response, pkce_flow = self._link_identity(
            session, provider, redirect_to, scopes, query_params
        )
        if pkce_flow:
            self._store_pkce_flow(pkce_flow)
        return oauth_response

    def get_user_identities(self) -> IdentitiesResponse:
        response = self.get_user()
        if not response:
            raise AuthSessionMissingError
        return IdentitiesResponse(identities=response.user.identities or [])

    def unlink_identity(self, identity: UserIdentity) -> Response:
        session = self._session_manager.get_session_or_raise()
        return self._unlink_identity(session, identity)

    @overload
    def sign_in_with_otp(
        self,
        *,
        email: str,
        data: JSON = None,
        should_create_user: bool = True,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    @overload
    def sign_in_with_otp(
        self,
        *,
        phone: str,
        data: JSON = None,
        should_create_user: bool = True,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    def sign_in_with_otp(
        self,
        *,
        email: str | None = None,
        phone: str | None = None,
        data: JSON = None,
        should_create_user: bool = True,
        redirect_to: str | None = None,
        channel: OtpChannel | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse:
        """
        Log in a user using magiclink or a one-time password (OTP).

        If the `{{ .ConfirmationURL }}` variable is specified in
        the email template, a magiclink will be sent.

        If the `{{ .Token }}` variable is specified in the email
        template, an OTP will be sent.

        If you're using phone sign-ins, only an OTP will be sent.
        You won't be able to send a magiclink for phone sign-ins.

        Args:
            email: The email address to send the magiclink or OTP to.
            phone: The phone number to send the OTP to.
            data: The user metadata to store on a new user.
            should_create_user: Whether to create the user if they do not
                exist yet.
            redirect_to: The URL to redirect to after the user clicks the
                magiclink.
            channel: The channel that sends the OTP to the phone number.
            captcha_token: The token of a solved captcha.

        Returns:
            The response of the auth service.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            data=data,
            create_user=should_create_user,
            channel=channel,
        )
        pkce_flow = self._start_pkce_flow() if email is not None else None
        with self._removing_rejected_flow(pkce_flow):
            return self._sign_in_with_otp(body, redirect_to, pkce_flow)

    @overload
    def resend(
        self,
        *,
        email: str,
        type: Literal["signup", "email_change"],
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    @overload
    def resend(
        self,
        *,
        phone: str,
        type: Literal["sms", "phone_change"],
        captcha_token: str | None = None,
    ) -> AuthOtpResponse: ...

    def resend(
        self,
        *,
        type: Literal["signup", "email_change", "sms", "phone_change"],
        email: str | None = None,
        phone: str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthOtpResponse:
        """
        Resends a sign-up or email change confirmation, or an SMS or phone
        change OTP.

        Args:
            type: What to resend.
            email: The email address to resend the confirmation to.
            phone: The phone number to resend the OTP to.
            redirect_to: The URL to redirect to after the user confirms their
                email address.
            captcha_token: The token of a solved captcha.

        Returns:
            The response of the auth service.
        """
        body = _request_body(captcha_token, type=type, email=email, phone=phone)
        pkce_flow = self._start_pkce_flow() if email is not None else None
        with self._removing_rejected_flow(pkce_flow):
            return self._resend(body, redirect_to, pkce_flow)

    @overload
    def sign_in_with_sso(
        self,
        *,
        domain: str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse: ...

    @overload
    def sign_in_with_sso(
        self,
        *,
        provider_id: UUID | str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse: ...

    def sign_in_with_sso(
        self,
        *,
        domain: str | None = None,
        provider_id: UUID | str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SSOResponse:
        """
        Attempts a single-sign on using an enterprise Identity Provider.

        Args:
            domain: The domain of the identity provider to use.
            provider_id: The ID of the identity provider to use.
            redirect_to: The URL to redirect to after the user logs in.
            captcha_token: The token of a solved captcha.

        Returns:
            The URL to send the user to.
        """
        body = _request_body(
            captcha_token,
            domain=domain,
            provider_id=None if provider_id is None else str(provider_id),
            skip_http_redirect=True,
        )
        pkce_flow = self._start_pkce_flow()
        with self._removing_rejected_flow(pkce_flow):
            return self._sign_in_with_sso(body, redirect_to, pkce_flow)

    def reset_password_for_email(
        self,
        *,
        email: str,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> None:
        """
        Sends a password reset request to an email address.

        Args:
            email: The email address to send the password reset link to.
            redirect_to: The URL to redirect to after the user clicks the
                link.
            captcha_token: The token of a solved captcha.
        """
        pkce_flow = self._start_pkce_flow(password_recovery=True)
        with self._removing_rejected_flow(pkce_flow):
            self._reset_password_for_email(email, captcha_token, redirect_to, pkce_flow)

    @overload
    def verify_otp(
        self,
        *,
        email: str,
        token: str,
        type: EmailOtpType,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    def verify_otp(
        self,
        *,
        phone: str,
        token: str,
        type: Literal["sms", "phone_change"],
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse: ...

    @overload
    def verify_otp(self, *, token_hash: str, type: EmailOtpType) -> AuthResponse: ...

    def verify_otp(
        self,
        *,
        type: OtpType,
        email: str | None = None,
        phone: str | None = None,
        token: str | None = None,
        token_hash: str | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> AuthResponse:
        """
        Log in a user with an OTP they received by email or on their phone, or
        with the token hash of an email link.

        Notifies listeners with `PASSWORD_RECOVERY` for a `recovery` OTP and
        with `SIGNED_IN` otherwise.

        Args:
            type: The type of the OTP.
            email: The email address the OTP was sent to.
            phone: The phone number the OTP was sent to.
            token: The OTP.
            token_hash: The token hash of an email link.
            redirect_to: The URL to redirect to after the user is verified.
            captcha_token: The token of a solved captcha.

        Returns:
            The user and their session.
        """
        body = _request_body(
            captcha_token,
            email=email,
            phone=phone,
            token=token,
            token_hash=token_hash,
            type=type,
        )
        auth_response = self._verify_otp(body, type, redirect_to)
        self._save_session_and_notify(auth_response, _verify_otp_event(type))
        return auth_response

    def reauthenticate(self) -> AuthResponse:
        session = self._session_manager.get_session_or_raise()
        return self._reauthenticate(session)

    def get_session(self) -> Session | None:
        """
        Returns the session, refreshing it if necessary.

        The session returned can be null if the session is not detected which
        can happen in the event a user is not signed-in or has logged out.
        """
        return self._session_manager.get_session()

    def get_user(self, jwt: str | None = None) -> UserResponse | None:
        """
        Gets the current user details if there is an existing session.

        Takes in an optional access token `jwt`. If no `jwt` is provided,
        `get_user()` will attempt to get the `jwt` from the current session.
        """
        if not jwt:
            session = self.get_session()
            if not session:
                return None
            jwt = session.access_token
        return self._session_manager.get_user(jwt)

    def update_user(
        self, attributes: UserAttributes, *, redirect_to: str | None = None
    ) -> UserResponse:
        """
        Updates user data, if there is a logged in user.

        The new user is stored in the session as it is once the request
        completes, so a refresh that finished in the meantime is kept. When
        the session was removed or now belongs to another user, nothing is
        stored and no `USER_UPDATED` is notified.

        Args:
            attributes: The user attributes to update.
            redirect_to: The URL to redirect to after the user confirms
                a new email address.

        Returns:
            The updated user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        pkce_flow = self._start_pkce_flow() if attributes.email is not None else None
        with self._removing_rejected_flow(pkce_flow):
            user_response = self._update_user(
                session, attributes, redirect_to, pkce_flow
            )
        manager = self._session_manager
        with manager.exclusive():
            current = manager.load_session()
            if current is None or current.user.id != user_response.user.id:
                return user_response
            current.user = user_response.user
            manager.save_session(current)
        manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.USER_UPDATED, current)
        )
        return user_response

    def set_session(self, access_token: str, refresh_token: str) -> AuthResponse:
        """
        Sets the session data from the current session. If the current session
        is expired, `set_session` will take care of refreshing it to obtain a
        new session.

        If the refresh token in the current session is invalid and the current
        session has expired, an error will be thrown.

        If the current session does not contain at `expires_at` field,
        `set_session` will use the exp claim defined in the access token.
        An access token that is not a well-formed JWT raises
        `AuthInvalidJWTError`.

        The current session that minimally contains an access token,
        refresh token and a user.
        """
        auth_response = self._set_session(access_token, refresh_token)
        if auth_response.session:
            self._session_manager.save_session(auth_response.session)
            event = (
                AuthChangeEvent.SIGNED_IN
                if auth_response.session.access_token == access_token
                else AuthChangeEvent.TOKEN_REFRESHED
            )
            self._session_manager.notify_all_subscribers(
                AuthStateChange(event, auth_response.session)
            )
        return auth_response

    def refresh_session(self, refresh_token: str | None = None) -> AuthResponse:
        """
        Returns a new session, regardless of expiry status.

        Takes in an optional current session. If not passed in, then refreshSession()
        will attempt to retrieve it from getSession(). If the current session's
        refresh token is invalid, an error will be thrown.
        """
        session = (
            self._session_manager.call_refresh_token(refresh_token)
            if refresh_token
            else self._session_manager.refresh_session()
        )
        return AuthResponse(session=session, user=session.user)

    def sign_out(self, scope: SignOutScope = "global") -> None:
        """
        Signs the user out. `scope` picks which sessions end:

        - `"global"` ends every session of the user on the auth service, then
          removes the local session. When the service fails to end them, the
          local session is kept, so the sign-out can be retried.
        - `"local"` removes the local session first, then ends this session on
          the auth service. The device is signed out even when that fails.
        - `"others"` ends every session of the user except this one, and keeps
          the local session. Raises `AuthSessionMissingError` without one.

        Removing the local session also removes the stored PKCE code verifiers
        and notifies `SIGNED_OUT`, also when there was no session. An answer
        that the user or the session is already gone counts as success. A
        failure raises the error of the logout request, or of the refresh of
        an expired access token that comes before it.

        An access token stays valid until it expires, since only refresh
        tokens can be revoked.
        """
        _check_sign_out_scope(scope)
        manager = self._session_manager
        with manager.exclusive():
            session = manager.load_session()
            if scope == "others":
                if session is None:
                    raise AuthSessionMissingError
                if manager._is_expiring(session):
                    session = manager._refresh_stored_session()
                self._sign_out(session, scope)
            elif session is None:
                self._remove_local_session()
            elif scope == "local":
                self._remove_local_session()
                self._revoke_removed_session(session)
            else:
                self._sign_out_globally(session)

    def _sign_out_globally(self, session: Session) -> None:
        manager = self._session_manager
        if manager._is_expiring(session):
            if not session.refresh_token:
                self._remove_local_session()
                raise AuthSessionMissingError
            try:
                session = manager._refresh_and_save(session.refresh_token)
            except Exception as error:
                if _is_terminal_refresh_error(error):
                    self._remove_local_session()
                raise
        self._sign_out(session, "global")
        self._remove_local_session()

    def _revoke_removed_session(self, session: Session) -> None:
        """Revoke a session that is no longer stored, refreshing an expired
        access token in memory only."""
        if self._session_manager._is_expiring(session) and session.refresh_token:
            try:
                session = self._session_manager.refresh_access_token(
                    session.refresh_token
                )
            except Exception as error:
                if _is_session_gone(error):
                    return
                raise
        self._sign_out(session, "local")

    def _remove_local_session(self) -> None:
        self._remove_all_pkce_flows()
        self._session_manager._sign_out_locally(SignOutReason.USER_INITIATED)

    @override
    def on_auth_state_change(
        self,
        callback: Callable[[AuthStateChange], None],
    ) -> Subscription:
        """
        Receive a notification every time the auth state changes.

        `callback` is first called with `INITIAL_SESSION` and the session the
        client knows of, before this method returns. Call `initialize()` first
        to have a persisted session recovered by then.
        """
        return self._session_manager.subscribe(callback)

    def get_claims(
        self,
        jwt: str | None = None,
        jwks: JWKSet | None = None,
        *,
        allow_expired: bool = False,
    ) -> ClaimsResponse | None:
        """
        Verifies a JWT and returns its claims, header and signature.

        `jwt` defaults to the current session's access token. Tokens signed
        with an asymmetric key are verified locally against the project's JWK
        Set, which is cached for ten minutes. Any other token is verified by
        calling `get_user`. `jwks` adds keys to look up before the cached set.
        `allow_expired` skips the expiry check, so a token that already
        expired can still be inspected. The signature is still verified, and
        a token verified by `get_user` is still rejected by the server.
        """
        if not jwt:
            session = self.get_session()
            if not session:
                return None
            jwt = session.access_token
        return self._get_claims(jwt, jwks, allow_expired=allow_expired)
