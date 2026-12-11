from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.request import EmptyRequest, JSONRequest
from yarl import URL

from .helpers import (
    _handle_error_response,
    _request_body,
    _validate_adapter,
    _validate_model,
    _validate_path_segment,
    parse_auth_response,
)
from .session import _AsyncSessionManager, _SyncSessionManager
from .types import (
    AuthChangeEvent,
    AuthResponse,
    AuthStateChange,
    Passkey,
    PasskeyCeremonyOptions,
    Session,
    _PasskeyList,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from supabase_utils.types import JSON


@dataclass
class SupabaseAuthPasskeyHttpClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the HTTP calls of the passkey API.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def _start_registration(
        self, session: Session
    ) -> HttpMethod[PasskeyCeremonyOptions]:
        response = yield JSONRequest(
            method="POST",
            path=["passkeys", "registration", "options"],
            body={},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, PasskeyCeremonyOptions)

    @handle_http_io
    def _verify_registration(
        self,
        session: Session,
        challenge_id: UUID | str,
        credential: Mapping[str, JSON],
    ) -> HttpMethod[Passkey]:
        response = yield JSONRequest(
            method="POST",
            path=["passkeys", "registration", "verify"],
            body={"challenge_id": str(challenge_id), "credential": credential},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, Passkey)

    @handle_http_io
    def _start_authentication(
        self, captcha_token: str | None
    ) -> HttpMethod[PasskeyCeremonyOptions]:
        response = yield JSONRequest(
            method="POST",
            path=["passkeys", "authentication", "options"],
            body=_request_body(captcha_token),
        )
        return _validate_model(response, PasskeyCeremonyOptions)

    @handle_http_io
    def _verify_authentication(
        self, challenge_id: UUID | str, credential: Mapping[str, JSON]
    ) -> HttpMethod[AuthResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["passkeys", "authentication", "verify"],
            body={"challenge_id": str(challenge_id), "credential": credential},
        )
        return parse_auth_response(response)

    @handle_http_io
    def _list_passkeys(self, session: Session) -> HttpMethod[list[Passkey]]:
        response = yield EmptyRequest(
            method="GET",
            path=["passkeys"],
            headers=session.encode_access_token(),
        )
        return _validate_adapter(response, _PasskeyList)

    @handle_http_io
    def _update_passkey(
        self, session: Session, passkey_id: UUID | str, friendly_name: str
    ) -> HttpMethod[Passkey]:
        _validate_path_segment(passkey_id, "passkey_id")
        response = yield JSONRequest(
            method="PATCH",
            path=["passkeys", str(passkey_id)],
            body={"friendly_name": friendly_name},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, Passkey)

    @handle_http_io
    def _delete_passkey(
        self, session: Session, passkey_id: UUID | str
    ) -> HttpMethod[None]:
        _validate_path_segment(passkey_id, "passkey_id")
        response = yield EmptyRequest(
            method="DELETE",
            path=["passkeys", str(passkey_id)],
            headers=session.encode_access_token(),
        )
        if not response.is_success:
            raise _handle_error_response(response)


@dataclass
class AsyncSupabaseAuthPasskeyClient(SupabaseAuthPasskeyHttpClient[AsyncHttpIO]):
    """
    Registers passkeys, signs in with them, and manages the passkeys of the
    signed-in user.

    The client only talks to the server side of the WebAuthn ceremony. The
    ceremony itself runs where the authenticator is, like a browser that calls
    `navigator.credentials.create()` or `navigator.credentials.get()` with the
    returned options. Its credential is sent back as the JSON that
    `PublicKeyCredential.toJSON()` returns.

    Passkeys must be enabled in Supabase Auth.
    """

    _session_manager: _AsyncSessionManager

    async def start_registration(self) -> PasskeyCeremonyOptions:
        """
        Starts registering a new passkey for the signed-in user.

        Pass the returned options to the WebAuthn API of the platform to
        create a credential, then call `verify_registration` with it.

        Returns:
            The credential creation options and their challenge.

        Raises:
            AuthAPIError: The user is anonymous, or has verified MFA factors
                and the session is not at `aal2`.
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._start_registration(session)

    async def verify_registration(
        self, *, challenge_id: UUID | str, credential: Mapping[str, JSON]
    ) -> Passkey:
        """
        Finishes registering a new passkey for the signed-in user.

        Args:
            challenge_id: The `challenge_id` that `start_registration`
                returned.
            credential: The created credential, as the JSON that
                `PublicKeyCredential.toJSON()` returns.

        Returns:
            The new passkey.

        Raises:
            AuthAPIError: With the code `webauthn_verification_failed`,
                `webauthn_challenge_expired` or `webauthn_credential_exists`
                if the credential is not accepted.
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._verify_registration(session, challenge_id, credential)

    async def start_authentication(
        self, *, captcha_token: str | None = None
    ) -> PasskeyCeremonyOptions:
        """
        Starts signing in with a passkey. Needs no session.

        Pass the returned options to the WebAuthn API of the platform to get
        an assertion, then call `verify_authentication` with it.

        Args:
            captcha_token: The token of a solved captcha.

        Returns:
            The credential request options and their challenge.
        """
        return await self._start_authentication(captcha_token)

    async def verify_authentication(
        self, *, challenge_id: UUID | str, credential: Mapping[str, JSON]
    ) -> AuthResponse:
        """
        Finishes signing in with a passkey.

        The new session is saved and listeners receive
        `AuthChangeEvent.SIGNED_IN`.

        Args:
            challenge_id: The `challenge_id` that `start_authentication`
                returned.
            credential: The assertion, as the JSON that
                `PublicKeyCredential.toJSON()` returns.

        Returns:
            The user and their session.

        Raises:
            AuthAPIError: With the code `webauthn_verification_failed`,
                `webauthn_challenge_expired` or
                `webauthn_credential_not_found` if the assertion is not
                accepted.
        """
        auth_response = await self._verify_authentication(challenge_id, credential)
        if auth_response.session:
            await self._session_manager.save_session(auth_response.session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(AuthChangeEvent.SIGNED_IN, auth_response.session)
            )
        return auth_response

    async def list_passkeys(self) -> list[Passkey]:
        """
        Lists the passkeys of the signed-in user.

        Returns:
            The passkeys of the user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._list_passkeys(session)

    async def update_passkey(
        self, passkey_id: UUID | str, *, friendly_name: str
    ) -> Passkey:
        """
        Renames a passkey of the signed-in user.

        Args:
            passkey_id: The identifier of the passkey.
            friendly_name: The new name of the passkey.

        Returns:
            The updated passkey.

        Raises:
            AuthAPIError: The passkey does not exist or the name is not
                accepted.
            AuthSessionMissingError: There is no session.
            ValueError: `passkey_id` is not a single path segment.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._update_passkey(session, passkey_id, friendly_name)

    async def delete_passkey(self, passkey_id: UUID | str) -> None:
        """
        Deletes a passkey of the signed-in user.

        Args:
            passkey_id: The identifier of the passkey.

        Raises:
            AuthAPIError: The passkey does not exist, or the user has verified
                MFA factors and the session is not at `aal2`.
            AuthSessionMissingError: There is no session.
            ValueError: `passkey_id` is not a single path segment.
        """
        session = await self._session_manager.get_session_or_raise()
        await self._delete_passkey(session, passkey_id)


@dataclass
class SyncSupabaseAuthPasskeyClient(SupabaseAuthPasskeyHttpClient[SyncHttpIO]):
    """
    Registers passkeys, signs in with them, and manages the passkeys of the
    signed-in user.

    The client only talks to the server side of the WebAuthn ceremony. The
    ceremony itself runs where the authenticator is, like a browser that calls
    `navigator.credentials.create()` or `navigator.credentials.get()` with the
    returned options. Its credential is sent back as the JSON that
    `PublicKeyCredential.toJSON()` returns.

    Passkeys must be enabled in Supabase Auth.
    """

    _session_manager: _SyncSessionManager

    def start_registration(self) -> PasskeyCeremonyOptions:
        """
        Starts registering a new passkey for the signed-in user.

        Pass the returned options to the WebAuthn API of the platform to
        create a credential, then call `verify_registration` with it.

        Returns:
            The credential creation options and their challenge.

        Raises:
            AuthAPIError: The user is anonymous, or has verified MFA factors
                and the session is not at `aal2`.
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._start_registration(session)

    def verify_registration(
        self, *, challenge_id: UUID | str, credential: Mapping[str, JSON]
    ) -> Passkey:
        """
        Finishes registering a new passkey for the signed-in user.

        Args:
            challenge_id: The `challenge_id` that `start_registration`
                returned.
            credential: The created credential, as the JSON that
                `PublicKeyCredential.toJSON()` returns.

        Returns:
            The new passkey.

        Raises:
            AuthAPIError: With the code `webauthn_verification_failed`,
                `webauthn_challenge_expired` or `webauthn_credential_exists`
                if the credential is not accepted.
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._verify_registration(session, challenge_id, credential)

    def start_authentication(
        self, *, captcha_token: str | None = None
    ) -> PasskeyCeremonyOptions:
        """
        Starts signing in with a passkey. Needs no session.

        Pass the returned options to the WebAuthn API of the platform to get
        an assertion, then call `verify_authentication` with it.

        Args:
            captcha_token: The token of a solved captcha.

        Returns:
            The credential request options and their challenge.
        """
        return self._start_authentication(captcha_token)

    def verify_authentication(
        self, *, challenge_id: UUID | str, credential: Mapping[str, JSON]
    ) -> AuthResponse:
        """
        Finishes signing in with a passkey.

        The new session is saved and listeners receive
        `AuthChangeEvent.SIGNED_IN`.

        Args:
            challenge_id: The `challenge_id` that `start_authentication`
                returned.
            credential: The assertion, as the JSON that
                `PublicKeyCredential.toJSON()` returns.

        Returns:
            The user and their session.

        Raises:
            AuthAPIError: With the code `webauthn_verification_failed`,
                `webauthn_challenge_expired` or
                `webauthn_credential_not_found` if the assertion is not
                accepted.
        """
        auth_response = self._verify_authentication(challenge_id, credential)
        if auth_response.session:
            self._session_manager.save_session(auth_response.session)
            self._session_manager.notify_all_subscribers(
                AuthStateChange(AuthChangeEvent.SIGNED_IN, auth_response.session)
            )
        return auth_response

    def list_passkeys(self) -> list[Passkey]:
        """
        Lists the passkeys of the signed-in user.

        Returns:
            The passkeys of the user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._list_passkeys(session)

    def update_passkey(self, passkey_id: UUID | str, *, friendly_name: str) -> Passkey:
        """
        Renames a passkey of the signed-in user.

        Args:
            passkey_id: The identifier of the passkey.
            friendly_name: The new name of the passkey.

        Returns:
            The updated passkey.

        Raises:
            AuthAPIError: The passkey does not exist or the name is not
                accepted.
            AuthSessionMissingError: There is no session.
            ValueError: `passkey_id` is not a single path segment.
        """
        session = self._session_manager.get_session_or_raise()
        return self._update_passkey(session, passkey_id, friendly_name)

    def delete_passkey(self, passkey_id: UUID | str) -> None:
        """
        Deletes a passkey of the signed-in user.

        Args:
            passkey_id: The identifier of the passkey.

        Raises:
            AuthAPIError: The passkey does not exist, or the user has verified
                MFA factors and the session is not at `aal2`.
            AuthSessionMissingError: There is no session.
            ValueError: `passkey_id` is not a single path segment.
        """
        session = self._session_manager.get_session_or_raise()
        self._delete_passkey(session, passkey_id)
