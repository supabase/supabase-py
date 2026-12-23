from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.request import EmptyRequest, JSONRequest
from yarl import URL

from .errors import AuthSessionMissingError
from .helpers import (
    _parse_session,
    _validate_model,
    decode_jwt,
)
from .session import _AsyncSessionManager, _SyncSessionManager
from .types import (
    AuthChangeEvent,
    AuthMFAChallengeResponse,
    AuthMFAEnrollResponse,
    AuthMFAGetAuthenticatorAssuranceLevelResponse,
    AuthMFAListFactorsResponse,
    AuthMFARecoveryCodesGenerateResponse,
    AuthMFARecoveryCodesStatusResponse,
    AuthMFAUnenrollResponse,
    AuthMFAVerifyResponse,
    AuthStateChange,
    MFAEnrollParams,
    Session,
    UserResponse,
)

if TYPE_CHECKING:
    from uuid import UUID


@dataclass
class SupabaseAuthMFAHttpClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the full multi-factor authentication API http calls
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def _enroll(
        self, session: Session, params: MFAEnrollParams
    ) -> HttpMethod[AuthMFAEnrollResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["factors"],
            body=params,
            headers=session.encode_access_token(),
        )
        auth_response = _validate_model(response, AuthMFAEnrollResponse)
        if params.factor_type == "totp" and auth_response.totp:
            auth_response.totp.qr_code = (
                f"data:image/svg+xml;utf-8,{auth_response.totp.qr_code}"
            )
        return auth_response

    def _challenge_http(
        self,
        session: Session,
        factor_id: UUID | str,
        channel: Literal["sms", "whatsapp"] | None = None,
    ) -> HttpMethod[AuthMFAChallengeResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["factors", str(factor_id), "challenge"],
            body={"channel": channel},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFAChallengeResponse)

    @handle_http_io
    def _challenge(
        self,
        session: Session,
        factor_id: UUID | str,
        channel: Literal["sms", "whatsapp"] | None = None,
    ) -> HttpMethod[AuthMFAChallengeResponse]:
        return self._challenge_http(session, factor_id, channel)

    def _verify_http(
        self,
        session: Session,
        factor_id: UUID | str,
        code: str,
        challenge_id: UUID | str,
    ) -> HttpMethod[tuple[AuthMFAVerifyResponse, Session]]:
        response = yield JSONRequest(
            method="POST",
            path=["factors", str(factor_id), "verify"],
            body={
                "factor_id": str(factor_id),
                "code": code,
                "challenge_id": str(challenge_id),
            },
            headers=session.encode_access_token(),
        )
        auth_response = _validate_model(response, AuthMFAVerifyResponse)
        session = _parse_session(response)
        return auth_response, session

    @handle_http_io
    def _verify(
        self,
        session: Session,
        factor_id: UUID | str,
        code: str,
        challenge_id: UUID | str,
    ) -> HttpMethod[tuple[AuthMFAVerifyResponse, Session]]:
        return self._verify_http(session, factor_id, code, challenge_id)

    @handle_http_io
    def _challenge_and_verify(
        self,
        session: Session,
        factor_id: UUID | str,
        code: str,
    ) -> HttpMethod[tuple[AuthMFAVerifyResponse, Session]]:
        response = yield from self._challenge_http(session, factor_id)
        result = yield from self._verify_http(
            session, factor_id, code, challenge_id=response.id
        )
        return result

    @handle_http_io
    def _unenroll(
        self, session: Session, factor_id: UUID | str
    ) -> HttpMethod[AuthMFAUnenrollResponse]:
        response = yield EmptyRequest(
            method="DELETE",
            path=["factors", str(factor_id)],
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFAUnenrollResponse)

    def _list_factors(
        self, user_response: UserResponse | None
    ) -> AuthMFAListFactorsResponse:
        factors = user_response.user.factors or [] if user_response else []
        totp = [
            f for f in factors if f.factor_type == "totp" and f.status == "verified"
        ]
        phone = [
            f for f in factors if f.factor_type == "phone" and f.status == "verified"
        ]
        recovery_code = [
            f
            for f in factors
            if f.factor_type == "recovery_code" and f.status == "verified"
        ]
        return AuthMFAListFactorsResponse(
            all=factors, totp=totp, phone=phone, recovery_code=recovery_code
        )

    def _get_authenticator_assurance_level(
        self,
        session: Session | None = None,
    ) -> AuthMFAGetAuthenticatorAssuranceLevelResponse:
        if not session:
            return AuthMFAGetAuthenticatorAssuranceLevelResponse(
                current_level=None,
                next_level=None,
                current_authentication_methods=[],
            )
        payload = decode_jwt(session.access_token).payload
        current_level = payload.aal
        verified_factors = [
            f for f in session.user.factors or [] if f.status == "verified"
        ]
        next_level = "aal2" if verified_factors else current_level
        return AuthMFAGetAuthenticatorAssuranceLevelResponse(
            current_level=current_level,
            next_level=next_level,
            current_authentication_methods=payload.amr or [],
        )


@dataclass
class SupabaseAuthMFARecoveryCodesHttpClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """The HTTP calls of the MFA recovery codes API."""

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def _get_status(
        self, session: Session
    ) -> HttpMethod[AuthMFARecoveryCodesStatusResponse]:
        response = yield EmptyRequest(
            method="GET",
            path=["factors", "recovery-codes"],
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFARecoveryCodesStatusResponse)

    @handle_http_io
    def _generate(
        self, session: Session, friendly_name: str | None
    ) -> HttpMethod[AuthMFARecoveryCodesGenerateResponse]:
        response = yield JSONRequest(
            method="POST",
            path=["factors", "recovery-codes"],
            body={} if friendly_name is None else {"friendly_name": friendly_name},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFARecoveryCodesGenerateResponse)

    @handle_http_io
    def _verify(
        self, session: Session, code: str
    ) -> HttpMethod[tuple[AuthMFAVerifyResponse, Session]]:
        response = yield JSONRequest(
            method="POST",
            path=["factors", "recovery-codes", "verify"],
            body={"code": code},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFAVerifyResponse), _parse_session(
            response
        )

    @handle_http_io
    def _regenerate(
        self, session: Session
    ) -> HttpMethod[AuthMFARecoveryCodesGenerateResponse]:
        response = yield EmptyRequest(
            method="POST",
            path=["factors", "recovery-codes", "regenerate"],
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFARecoveryCodesGenerateResponse)

    @handle_http_io
    def _unenroll(self, session: Session) -> HttpMethod[AuthMFAUnenrollResponse]:
        response = yield EmptyRequest(
            method="DELETE",
            path=["factors", "recovery-codes"],
            headers=session.encode_access_token(),
        )
        return _validate_model(response, AuthMFAUnenrollResponse)


@dataclass
class AsyncSupabaseAuthMFARecoveryCodesClient(
    SupabaseAuthMFARecoveryCodesHttpClient[AsyncHttpIO]
):
    """The MFA recovery codes API, at `auth.mfa.recovery_codes`."""

    _session_manager: _AsyncSessionManager

    async def get_status(self) -> AuthMFARecoveryCodesStatusResponse:
        """Return how many of the user's recovery codes are left.

        Works at any authenticator assurance level. Never returns the codes
        themselves. When `remaining` reaches 0, ask the user to call
        `regenerate`.

        Returns:
            The status of the user's recovery codes.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                not generated recovery codes yet.
            AuthSessionMissingError: If there is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._get_status(session)

    async def generate(
        self, *, friendly_name: str | None = None
    ) -> AuthMFARecoveryCodesGenerateResponse:
        """Generate the user's set of recovery codes.

        Recovery codes are single-use backup codes that let a user reach
        `aal2` when they cannot use their other factors. They are an
        experimental feature and must be enabled on the Supabase Auth server.

        The session must be at `aal2` and the user must already have another
        verified factor. A user has at most one set: use `regenerate` to
        replace it.

        Args:
            friendly_name: The name of the recovery codes factor in
                `User.factors`. It must be unique among the user's factors.
                The server names it `Recovery codes` when it is not given.

        Returns:
            The new codes. They are returned only this once, so show them to
            the user and ask them to store the codes safely.

        Raises:
            AuthAPIError: With the code `insufficient_aal`,
                `mfa_recovery_codes_sole_factor`, `mfa_verified_factor_exists`,
                `mfa_factor_name_conflict` or
                `mfa_recovery_codes_enroll_not_enabled` if the codes cannot be
                generated.
            AuthSessionMissingError: If there is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._generate(session, friendly_name)

    async def verify(self, code: str) -> AuthMFAVerifyResponse:
        """Verify one of the user's recovery codes to reach `aal2`.

        Each code works once. The upgraded session replaces the current one
        and listeners receive `AuthChangeEvent.MFA_CHALLENGE_VERIFIED`.

        Args:
            code: The code as the user typed it. The server ignores letter
                case, whitespace and `-` separators.

        Returns:
            The tokens of the upgraded session. `get_session` returns the
            saved session.

        Raises:
            AuthAPIError: With the code `mfa_verification_failed` for a wrong
                or used code, `mfa_recovery_codes_locked` after too many failed
                attempts, or `mfa_recovery_codes_verify_not_enabled` if the
                server does not allow it.
            AuthSessionMissingError: If there is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        response, session = await self._verify(session, code)
        await self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    async def regenerate(self) -> AuthMFARecoveryCodesGenerateResponse:
        """Replace the user's recovery codes with a new set.

        The previous codes stop working at once and any lockout from failed
        attempts is cleared. The factor keeps its ID and friendly name. The
        session must be at `aal2`.

        Returns:
            The new codes. They are returned only this once.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                no recovery codes, use `generate` instead. With
                `insufficient_aal` below `aal2`, or
                `mfa_recovery_codes_enroll_not_enabled` if the server does not
                allow it.
            AuthSessionMissingError: If there is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._regenerate(session)

    async def unenroll(self) -> AuthMFAUnenrollResponse:
        """Remove the user's recovery codes factor and all of its codes.

        The session must be at `aal2`.

        Returns:
            The ID of the removed factor.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                no recovery codes, `insufficient_aal` below `aal2`, or
                `mfa_recovery_codes_in_use` if the session reached `aal2` with
                a recovery code. Verify another factor first.
            AuthSessionMissingError: If there is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._unenroll(session)


@dataclass
class SyncSupabaseAuthMFARecoveryCodesClient(
    SupabaseAuthMFARecoveryCodesHttpClient[SyncHttpIO]
):
    """The MFA recovery codes API, at `auth.mfa.recovery_codes`."""

    _session_manager: _SyncSessionManager

    def get_status(self) -> AuthMFARecoveryCodesStatusResponse:
        """Return how many of the user's recovery codes are left.

        Works at any authenticator assurance level. Never returns the codes
        themselves. When `remaining` reaches 0, ask the user to call
        `regenerate`.

        Returns:
            The status of the user's recovery codes.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                not generated recovery codes yet.
            AuthSessionMissingError: If there is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._get_status(session)

    def generate(
        self, *, friendly_name: str | None = None
    ) -> AuthMFARecoveryCodesGenerateResponse:
        """Generate the user's set of recovery codes.

        Recovery codes are single-use backup codes that let a user reach
        `aal2` when they cannot use their other factors. They are an
        experimental feature and must be enabled on the Supabase Auth server.

        The session must be at `aal2` and the user must already have another
        verified factor. A user has at most one set: use `regenerate` to
        replace it.

        Args:
            friendly_name: The name of the recovery codes factor in
                `User.factors`. It must be unique among the user's factors.
                The server names it `Recovery codes` when it is not given.

        Returns:
            The new codes. They are returned only this once, so show them to
            the user and ask them to store the codes safely.

        Raises:
            AuthAPIError: With the code `insufficient_aal`,
                `mfa_recovery_codes_sole_factor`, `mfa_verified_factor_exists`,
                `mfa_factor_name_conflict` or
                `mfa_recovery_codes_enroll_not_enabled` if the codes cannot be
                generated.
            AuthSessionMissingError: If there is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._generate(session, friendly_name)

    def verify(self, code: str) -> AuthMFAVerifyResponse:
        """Verify one of the user's recovery codes to reach `aal2`.

        Each code works once. The upgraded session replaces the current one
        and listeners receive `AuthChangeEvent.MFA_CHALLENGE_VERIFIED`.

        Args:
            code: The code as the user typed it. The server ignores letter
                case, whitespace and `-` separators.

        Returns:
            The tokens of the upgraded session. `get_session` returns the
            saved session.

        Raises:
            AuthAPIError: With the code `mfa_verification_failed` for a wrong
                or used code, `mfa_recovery_codes_locked` after too many failed
                attempts, or `mfa_recovery_codes_verify_not_enabled` if the
                server does not allow it.
            AuthSessionMissingError: If there is no session.
        """
        session = self._session_manager.get_session_or_raise()
        response, session = self._verify(session, code)
        self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    def regenerate(self) -> AuthMFARecoveryCodesGenerateResponse:
        """Replace the user's recovery codes with a new set.

        The previous codes stop working at once and any lockout from failed
        attempts is cleared. The factor keeps its ID and friendly name. The
        session must be at `aal2`.

        Returns:
            The new codes. They are returned only this once.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                no recovery codes, use `generate` instead. With
                `insufficient_aal` below `aal2`, or
                `mfa_recovery_codes_enroll_not_enabled` if the server does not
                allow it.
            AuthSessionMissingError: If there is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._regenerate(session)

    def unenroll(self) -> AuthMFAUnenrollResponse:
        """Remove the user's recovery codes factor and all of its codes.

        The session must be at `aal2`.

        Returns:
            The ID of the removed factor.

        Raises:
            AuthAPIError: With the code `mfa_factor_not_found` if the user has
                no recovery codes, `insufficient_aal` below `aal2`, or
                `mfa_recovery_codes_in_use` if the session reached `aal2` with
                a recovery code. Verify another factor first.
            AuthSessionMissingError: If there is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._unenroll(session)


@dataclass
class AsyncSupabaseAuthMFAClient(SupabaseAuthMFAHttpClient[AsyncHttpIO]):
    _session_manager: _AsyncSessionManager
    recovery_codes: AsyncSupabaseAuthMFARecoveryCodesClient = field(init=False)
    """The MFA recovery codes API."""

    def __post_init__(self) -> None:
        self.recovery_codes = AsyncSupabaseAuthMFARecoveryCodesClient(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            _session_manager=self._session_manager,
        )

    async def enroll(self, params: MFAEnrollParams) -> AuthMFAEnrollResponse:
        """
        Starts the enrollment process for a new Multi-Factor Authentication
        factor. This method creates a new factor in the 'unverified' state.
        Present the QR code or secret to the user and ask them to add it to their
        authenticator app. Ask the user to provide you with an authenticator code
        from their app and verify it by calling challenge and then verify.

        The first successful verification of an unverified factor activates the
        factor. All other sessions are logged out and the current one gets an
        `aal2` authenticator level.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._enroll(session, params)

    async def challenge(
        self, factor_id: UUID | str, channel: Literal["sms", "whatsapp"] | None = None
    ) -> AuthMFAChallengeResponse:
        """
        Prepares a challenge used to verify that a user has access to a MFA
        factor. Provide the challenge ID and verification code by calling `verify`.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._challenge(session, factor_id, channel)

    async def challenge_and_verify(
        self,
        factor_id: UUID | str,
        code: str,
    ) -> AuthMFAVerifyResponse:
        """
        Helper method which creates a challenge and immediately uses the given code
        to verify against it thereafter. The verification code is provided by the
        user by entering a code seen in their authenticator app.
        """
        session = await self._session_manager.get_session_or_raise()
        response, session = await self._challenge_and_verify(session, factor_id, code)
        await self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    async def verify(
        self, factor_id: UUID | str, code: str, challenge_id: UUID | str
    ) -> AuthMFAVerifyResponse:
        """
        Verifies a verification code against a challenge. The verification code is
        provided by the user by entering a code seen in their authenticator app.
        """
        session = await self._session_manager.get_session_or_raise()
        response, session = await self._verify(session, factor_id, code, challenge_id)
        await self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    async def unenroll(self, factor_id: UUID | str) -> AuthMFAUnenrollResponse:
        """
        Unenroll removes a MFA factor. Unverified factors can safely be ignored
        and it's not necessary to unenroll them. Unenrolling a verified MFA factor
        cannot be done from a session with an `aal1` authenticator level.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._unenroll(session, factor_id)

    async def list_factors(self) -> AuthMFAListFactorsResponse:
        """
        Returns the list of MFA factors enabled for this user. For most use cases
        you should consider using `get_authenticator_assurance_level`.

        This uses a cached version of the factors and avoids incurring a network call.
        If you need to update this list, call `get_user` first.
        """
        session = await self._session_manager.get_session_or_raise()
        user = await self._session_manager.get_user(session.access_token)
        return self._list_factors(user)

    async def get_authenticator_assurance_level(
        self,
    ) -> AuthMFAGetAuthenticatorAssuranceLevelResponse:
        """
        Returns the Authenticator Assurance Level (AAL) for the active session.

        - `aal1` (or `null`) means that the user's identity has been verified only
        with a conventional login (email+password, OTP, magic link, social login,
        etc.).
        - `aal2` means that the user's identity has been verified both with a
        conventional login and at least one MFA factor.

        Although this method returns a promise, it's fairly quick (microseconds)
        and rarely uses the network. You can use this to check whether the current
        user needs to be shown a screen to verify their MFA factors.
        """
        session = await self._session_manager.get_session()
        return self._get_authenticator_assurance_level(session)


@dataclass
class SyncSupabaseAuthMFAClient(SupabaseAuthMFAHttpClient[SyncHttpIO]):
    _session_manager: _SyncSessionManager
    recovery_codes: SyncSupabaseAuthMFARecoveryCodesClient = field(init=False)
    """The MFA recovery codes API."""

    def __post_init__(self) -> None:
        self.recovery_codes = SyncSupabaseAuthMFARecoveryCodesClient(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            _session_manager=self._session_manager,
        )

    def enroll(self, params: MFAEnrollParams) -> AuthMFAEnrollResponse:
        """
        Starts the enrollment process for a new Multi-Factor Authentication
        factor. This method creates a new factor in the 'unverified' state.
        Present the QR code or secret to the user and ask them to add it to their
        authenticator app. Ask the user to provide you with an authenticator code
        from their app and verify it by calling challenge and then verify.

        The first successful verification of an unverified factor activates the
        factor. All other sessions are logged out and the current one gets an
        `aal2` authenticator level.
        """
        session = self._session_manager.get_session_or_raise()
        return self._enroll(session, params)

    def challenge(
        self, factor_id: UUID | str, channel: Literal["sms", "whatsapp"] | None = None
    ) -> AuthMFAChallengeResponse:
        """
        Prepares a challenge used to verify that a user has access to a MFA
        factor. Provide the challenge ID and verification code by calling `verify`.
        """
        session = self._session_manager.get_session_or_raise()
        return self._challenge(session, factor_id, channel)

    def challenge_and_verify(
        self,
        factor_id: UUID | str,
        code: str,
    ) -> AuthMFAVerifyResponse:
        """
        Helper method which creates a challenge and immediately uses the given code
        to verify against it thereafter. The verification code is provided by the
        user by entering a code seen in their authenticator app.
        """
        session = self._session_manager.get_session_or_raise()
        response, session = self._challenge_and_verify(session, factor_id, code)
        self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    def verify(
        self, factor_id: UUID | str, code: str, challenge_id: UUID | str
    ) -> AuthMFAVerifyResponse:
        """
        Verifies a verification code against a challenge. The verification code is
        provided by the user by entering a code seen in their authenticator app.
        """
        session = self._session_manager.get_session_or_raise()
        response, session = self._verify(session, factor_id, code, challenge_id)
        self._session_manager.save_session(session)
        self._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.MFA_CHALLENGE_VERIFIED, session)
        )
        return response

    def unenroll(self, factor_id: UUID | str) -> AuthMFAUnenrollResponse:
        """
        Unenroll removes a MFA factor. Unverified factors can safely be ignored
        and it's not necessary to unenroll them. Unenrolling a verified MFA factor
        cannot be done from a session with an `aal1` authenticator level.
        """
        session = self._session_manager.get_session()
        if not session:
            raise AuthSessionMissingError
        return self._unenroll(session, factor_id)

    def list_factors(self) -> AuthMFAListFactorsResponse:
        """
        Returns the list of MFA factors enabled for this user. For most use cases
        you should consider using `get_authenticator_assurance_level`.

        This uses a cached version of the factors and avoids incurring a network call.
        If you need to update this list, call `get_user` first.
        """
        session = self._session_manager.get_session_or_raise()
        user = self._session_manager.get_user(session.access_token)
        return self._list_factors(user)

    def get_authenticator_assurance_level(
        self,
    ) -> AuthMFAGetAuthenticatorAssuranceLevelResponse:
        """
        Returns the Authenticator Assurance Level (AAL) for the active session.

        - `aal1` (or `null`) means that the user's identity has been verified only
        with a conventional login (email+password, OTP, magic link, social login,
        etc.).
        - `aal2` means that the user's identity has been verified both with a
        conventional login and at least one MFA factor.

        Although this method returns a promise, it's fairly quick (microseconds)
        and rarely uses the network. You can use this to check whether the current
        user needs to be shown a screen to verify their MFA factors.
        """
        session = self._session_manager.get_session()
        return self._get_authenticator_assurance_level(session)
