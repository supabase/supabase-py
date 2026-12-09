from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from datetime import datetime
from enum import StrEnum
from time import time
from typing import TYPE_CHECKING, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)
from pydantic.dataclasses import dataclass
from supabase_utils.http.headers import Headers
from supabase_utils.types import JSON

if TYPE_CHECKING:
    from types import TracebackType

Provider = Literal[
    "apple",
    "azure",
    "bitbucket",
    "discord",
    "facebook",
    "figma",
    "fly",
    "github",
    "gitlab",
    "google",
    "kakao",
    "keycloak",
    "linkedin",
    "linkedin_oidc",
    "notion",
    "slack",
    "slack_oidc",
    "spotify",
    "twitch",
    "twitter",  # Uses OAuth 1.0a
    "x",  # Uses OAuth 2.0
    "workos",
    "zoom",
]
"""
The built-in third-party providers. Methods that take a provider also accept
the identifier of a custom OIDC or OAuth provider, like `custom:mycompany`.
"""

EmailOtpType = Literal[
    "signup", "invite", "magiclink", "recovery", "email_change", "email"
]

AuthFlowType = Literal["pkce", "implicit"]


class AuthChangeEvent(StrEnum):
    """The kind of change an `AuthStateChange` reports."""

    INITIAL_SESSION = "INITIAL_SESSION"
    """The first change every new listener receives, with the session the
    client knows of at that moment, or none."""
    SIGNED_IN = "SIGNED_IN"
    SIGNED_OUT = "SIGNED_OUT"
    TOKEN_REFRESHED = "TOKEN_REFRESHED"
    USER_UPDATED = "USER_UPDATED"
    PASSWORD_RECOVERY = "PASSWORD_RECOVERY"
    MFA_CHALLENGE_VERIFIED = "MFA_CHALLENGE_VERIFIED"


class SignOutReason(StrEnum):
    """Why a `SIGNED_OUT` change happened."""

    USER_INITIATED = "user_initiated"
    """`sign_out()` was called."""
    SESSION_EXPIRED = "session_expired"
    """The auth service rejected the refresh token, so the session could not
    be refreshed and was removed."""
    SESSION_MISSING = "session_missing"
    """The stored session could not be read or lacked a refresh token, so it
    was removed."""


class AMREntry(BaseModel):
    """
    An authentication methord reference (AMR) entry.

    An entry designates what method was used by the user to verify their
    identity and at what time.
    """

    method: Literal["password", "otp", "oauth", "mfa/totp", "mfa/recovery_code"] | str  # noqa: PYI051
    """
    Authentication method name.
    """
    timestamp: int
    """
    Timestamp when the method was successfully used. Represents number of
    seconds since 1st January 1970 (UNIX epoch) in UTC.
    """


class AuthResponse(BaseModel):
    user: User | None = None
    session: Session | None = None


class AuthOtpResponse(BaseModel):
    user: None = None
    session: None = None
    message_id: str | None = None


class OAuthResponse(BaseModel):
    provider: Provider | str
    url: str
    flow_id: str | None = None
    """Identifies the PKCE flow this sign-in started, `None` with the implicit
    flow. Pass it to `exchange_code_for_session` when several flows can be
    pending at once."""


class SSOResponse(BaseModel):
    url: str
    flow_id: str | None = None
    """Identifies the PKCE flow this sign-in started, `None` with the implicit
    flow. Pass it to `exchange_code_for_session` when several flows can be
    pending at once."""


class LinkIdentityResponse(BaseModel):
    url: str


class IdentitiesResponse(BaseModel):
    identities: list[UserIdentity]


class Pagination(BaseModel):
    """
    Pagination information for list responses.
    """

    next_page: int | None = None
    last_page: int = 0
    total: int = 0


class UserList(Pagination):
    """
    A page of users with the pagination information of the full list.
    """

    users: list[User]
    aud: str | None = None


class UserResponse(BaseModel):
    user: User


def _expires_at_from_now(expires_in: int) -> int:
    """Unix time, by the local clock, `expires_in` seconds from now."""
    return round(time()) + expires_in


class Session(BaseModel):
    provider_token: str | None = None
    """
    The oauth provider token. If present, this can be used to make external API
    requests to the oauth provider used.
    """
    provider_refresh_token: str | None = None
    """
    The oauth provider refresh token. If present, this can be used to refresh
    the provider_token via the oauth provider's API.

    Not all oauth providers return a provider refresh token. If the
    provider_refresh_token is missing, please refer to the oauth provider's
    documentation for information on how to obtain the provider refresh token.
    """
    access_token: str
    refresh_token: str
    expires_in: int
    """
    The number of seconds the access token is valid for, as the auth service
    reports it.
    """
    expires_at: int | None = None
    """
    Unix time, by the local clock, at which the access token expires. For a
    session the client receives from the auth service, it is the time of
    receipt plus `expires_in`, and the `expires_at` the service sends, which
    follows the server clock, is ignored.
    """
    token_type: str
    user: User

    @model_validator(mode="after")
    def validator(self) -> Session:
        if self.expires_at is None:
            # A session without a lifetime expires now and is refreshed on
            # its first use, instead of being dropped as unusable.
            self.expires_at = _expires_at_from_now(self.expires_in)
        return self

    def encode_access_token(self) -> Headers:
        return Headers.from_mapping({"Authorization": f"Bearer {self.access_token}"})


class UserIdentity(BaseModel):
    id: str
    identity_id: UUID
    user_id: UUID
    identity_data: dict[str, JSON]
    provider: str
    created_at: datetime
    last_sign_in_at: datetime | None = None
    updated_at: datetime | None = None


class Factor(BaseModel):
    """
    A MFA factor.
    """

    id: UUID
    """
    ID of the factor.
    """
    friendly_name: str | None = None
    """
    Friendly name of the factor, useful to disambiguate between multiple factors.
    """
    phone: str | None = None
    """
    Phone number of a phone factor.
    """
    factor_type: Literal["totp", "phone", "recovery_code"] | str  # noqa: PYI051
    """
    Type of factor. `totp`, `phone` and `recovery_code` are supported with
    this version but more may come in future versions.
    """
    status: Literal["verified", "unverified"] | str  # noqa: PYI051
    """
    Factor's status.
    """
    created_at: datetime
    updated_at: datetime


class User(BaseModel):
    id: UUID
    user_metadata: Mapping[str, JSON]
    app_metadata: Mapping[str, JSON]
    aud: str
    confirmation_sent_at: datetime | None = None
    recovery_sent_at: datetime | None = None
    email_change_sent_at: datetime | None = None
    new_email: str | None = None
    new_phone: str | None = None
    invited_at: datetime | None = None
    action_link: str | None = None
    email: str | None = None
    phone: str | None = None
    created_at: datetime
    confirmed_at: datetime | None = None
    email_confirmed_at: datetime | None = None
    phone_confirmed_at: datetime | None = None
    last_sign_in_at: datetime | None = None
    role: str | None = None
    updated_at: datetime | None = None
    identities: list[UserIdentity] | None = None
    is_anonymous: bool = False
    is_sso_user: bool = False
    factors: list[Factor] | None = None
    deleted_at: datetime | None = None
    banned_until: datetime | None = None


class UserAttributes(BaseModel):
    email: str | None = None
    phone: str | None = None
    password: str | None = None
    data: JSON = None
    nonce: str | None = None
    current_password: str | None = None


class AdminUserAttributes(UserAttributes):
    user_metadata: Mapping[str, JSON] | None = None
    app_metadata: Mapping[str, JSON] | None = None
    email_confirm: bool | None = None
    phone_confirm: bool | None = None
    ban_duration: str | None = None
    role: str | None = None
    """
    The `role` claim set in the user's access token JWT.

    When a user signs up, this role is set to `authenticated` by default. You should only modify the `role` if you need to provision several levels of admin access that have different permissions on individual columns in your database.

    Setting this role to `service_role` is not recommended as it grants the user admin privileges.
    """
    password_hash: str | None = None
    """
    The `password_hash` for the user's password.

    Allows you to specify a password hash for the user. This is useful for migrating a user's password hash from another service.

    Supports bcrypt and argon2 password hashes.
    """
    id: UUID | str | None = None
    """
    The `id` for the user.

    Allows you to overwrite the default `id` set for the user.
    """


@dataclasses.dataclass(frozen=True)
class AuthStateChange:
    """A change of the auth state, delivered to `on_auth_state_change`
    listeners.

    ```python
    def on_change(change: AuthStateChange) -> None:
        match change.event:
            case AuthChangeEvent.SIGNED_OUT:
                if change.sign_out_reason is SignOutReason.SESSION_EXPIRED:
                    show_session_expired()
                else:
                    show_login()
            case _:
                if change.session is not None:
                    show_user(change.session.user)
    ```
    """

    event: AuthChangeEvent
    """The kind of change."""
    session: Session | None = None
    """The session after the change. None when there is no session, as after
    a sign out."""
    sign_out_reason: SignOutReason | None = None
    """Why the user was signed out. Set only when `event` is `SIGNED_OUT`."""


class Subscription(BaseModel):
    """A registered `on_auth_state_change` listener.

    Use it as a context manager to listen for the duration of a block:

    ```python
    with client.on_auth_state_change(on_change):
        ...
    ```
    """

    id: str
    """
    The subscriber UUID. This will be set by the client.
    """
    callback: Callable[[AuthStateChange], None]
    """
    The function to call every time the auth state changes.
    """
    unsubscribe: Callable[[], None]
    """
    Call this to remove the listener.
    """

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.unsubscribe()


class CaptchaToken(BaseModel):
    captcha_token: str | None


class WithCaptchaToken(BaseModel):
    gotrue_meta_security: CaptchaToken


class SignUpWithEmailAndPasswordBody(WithCaptchaToken):
    email: str
    password: str
    data: JSON | None = None


@dataclass(frozen=True)
class SignUpWithEmailAndPasswordCredentials:
    body: SignUpWithEmailAndPasswordBody
    redirect_to: str | None = None


class SignUpWithPhoneAndPasswordBody(WithCaptchaToken):
    phone: str
    password: str
    data: JSON | None = None
    channel: Literal["sms", "whatsapp"] = "sms"


@dataclass(frozen=True)
class SignUpWithPhoneAndPasswordCredentials:
    body: SignUpWithPhoneAndPasswordBody


class SignUpWithPassword:
    @staticmethod
    def phone(
        phone: str,
        password: str,
        data: JSON | None = None,
        channel: Literal["sms", "whatsapp"] = "sms",
        captcha_token: str | None = None,
    ) -> SignUpWithPhoneAndPasswordCredentials:
        body = SignUpWithPhoneAndPasswordBody(
            phone=phone,
            password=password,
            data=data,
            channel=channel,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )
        return SignUpWithPhoneAndPasswordCredentials(body=body)

    @staticmethod
    def email(
        email: str,
        password: str,
        data: JSON | None = None,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SignUpWithEmailAndPasswordCredentials:
        body = SignUpWithEmailAndPasswordBody(
            email=email,
            password=password,
            data=data,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )
        return SignUpWithEmailAndPasswordCredentials(body=body, redirect_to=redirect_to)


SignUpWithPasswordCredentials = (
    SignUpWithEmailAndPasswordCredentials | SignUpWithPhoneAndPasswordCredentials
)


class SignInWithEmailAndPasswordCredentials(WithCaptchaToken):
    email: str
    password: str


class SignInWithPhoneAndPasswordCredentials(WithCaptchaToken):
    phone: str
    password: str


SignInWithPasswordCredentials = (
    SignInWithEmailAndPasswordCredentials | SignInWithPhoneAndPasswordCredentials
)


class SignInWithPassword:
    @staticmethod
    def phone(
        phone: str, password: str, captcha_token: str | None = None
    ) -> SignInWithPhoneAndPasswordCredentials:
        return SignInWithPhoneAndPasswordCredentials(
            phone=phone,
            password=password,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )

    @staticmethod
    def email(
        email: str, password: str, captcha_token: str | None = None
    ) -> SignInWithEmailAndPasswordCredentials:
        return SignInWithEmailAndPasswordCredentials(
            email=email,
            password=password,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )


class SignInWithEmailAndPasswordlessBody(WithCaptchaToken):
    email: str
    data: JSON = None
    create_user: bool = True


class SignInWithPhoneAndPasswordlessBody(WithCaptchaToken):
    phone: str
    data: JSON = None
    create_user: bool = True
    channel: Literal["sms", "whatsapp"] = "sms"


@dataclass(frozen=True)
class SignInWithEmailAndPasswordlessCredentials:
    body: SignInWithEmailAndPasswordlessBody
    email_redirect_to: str | None = None


@dataclass(frozen=True)
class SignInWithPhoneAndPasswordlessCredentials:
    body: SignInWithPhoneAndPasswordlessBody


SignInWithPasswordlessCredentials = (
    SignInWithEmailAndPasswordlessCredentials
    | SignInWithPhoneAndPasswordlessCredentials
)


class SignInWithPasswordless:
    @staticmethod
    def email(
        email: str,
        data: JSON = None,
        should_create_user: bool = True,
        email_redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> SignInWithPasswordlessCredentials:
        body = SignInWithEmailAndPasswordlessBody(
            email=email,
            data=data,
            create_user=should_create_user,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )
        return SignInWithEmailAndPasswordlessCredentials(
            body=body, email_redirect_to=email_redirect_to
        )

    @staticmethod
    def phone(
        phone: str,
        data: JSON = None,
        should_create_user: bool = True,
        channel: Literal["sms", "whatsapp"] = "sms",
        captcha_token: str | None = None,
    ) -> SignInWithPasswordlessCredentials:
        body = SignInWithPhoneAndPasswordlessBody(
            phone=phone,
            data=data,
            create_user=should_create_user,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
            channel=channel,
        )
        return SignInWithPhoneAndPasswordlessCredentials(body=body)


class ResendEmailBody(WithCaptchaToken):
    type: Literal["signup", "email_change"]
    email: str


@dataclass(frozen=True)
class ResendEmailCredentials:
    body: ResendEmailBody
    email_redirect_to: str | None = None


class ResendPhoneBody(WithCaptchaToken):
    type: Literal["sms", "phone_change"]
    phone: str


@dataclass(frozen=True)
class ResendPhoneCredentials:
    body: ResendPhoneBody


ResendCredentials = ResendEmailCredentials | ResendPhoneCredentials


class Resend:
    @staticmethod
    def email(
        email: str,
        type: Literal["signup", "email_change"],
        email_redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> ResendCredentials:
        return ResendEmailCredentials(
            body=ResendEmailBody(
                email=email,
                type=type,
                gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
            ),
            email_redirect_to=email_redirect_to,
        )

    @staticmethod
    def phone(
        phone: str,
        type: Literal["sms", "phone_change"],
        captcha_token: str | None = None,
    ) -> ResendCredentials:
        return ResendPhoneCredentials(
            body=ResendPhoneBody(
                phone=phone,
                type=type,
                gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
            ),
        )


class SignInWithSSOProvider(WithCaptchaToken):
    provider_id: UUID | str
    redirect_to: str | None = None
    skip_http_redirect: bool = True


class SignInWithSSODomain(WithCaptchaToken):
    domain: str
    redirect_to: str | None = None
    skip_http_redirect: bool = True


SignInWithSSOCredentials = SignInWithSSODomain | SignInWithSSOProvider


class SignInWithSSO:
    @staticmethod
    def domain(
        domain: str,
        redirect_to: str | None = None,
        skip_http_redirect: bool = True,
        captcha_token: str | None = None,
    ) -> SignInWithSSOCredentials:
        return SignInWithSSODomain(
            domain=domain,
            redirect_to=redirect_to,
            skip_http_redirect=skip_http_redirect,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )

    @staticmethod
    def provider_id(
        provider_id: UUID | str,
        redirect_to: str | None = None,
        skip_http_redirect: bool = True,
        captcha_token: str | None = None,
    ) -> SignInWithSSOCredentials:
        return SignInWithSSOProvider(
            provider_id=provider_id,
            redirect_to=redirect_to,
            skip_http_redirect=skip_http_redirect,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )


class VerifyEmailOtpBody(WithCaptchaToken):
    email: str
    token: str
    type: EmailOtpType


@dataclass(frozen=True)
class VerifyEmailOtpParams:
    body: VerifyEmailOtpBody
    redirect_to: str | None = None


class VerifyMobileOtpBody(WithCaptchaToken):
    phone: str
    token: str
    type: Literal[
        "sms",
        "phone_change",
    ]


@dataclass(frozen=True)
class VerifyMobileOtpParams:
    body: VerifyMobileOtpBody
    redirect_to: str | None = None


class VerifyTokenHashBody(BaseModel):
    token_hash: str
    type: EmailOtpType


@dataclass(frozen=True)
class VerifyTokenHashParams:
    body: VerifyTokenHashBody


VerifyOtpParams = VerifyEmailOtpParams | VerifyMobileOtpParams | VerifyTokenHashParams


class VerifyOtp:
    @staticmethod
    def email(
        email: str,
        token: str,
        type: EmailOtpType,
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> VerifyOtpParams:
        body = VerifyEmailOtpBody(
            email=email,
            token=token,
            type=type,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )
        return VerifyEmailOtpParams(body=body, redirect_to=redirect_to)

    @staticmethod
    def mobile(
        phone: str,
        token: str,
        type: Literal["sms", "phone_change"],
        redirect_to: str | None = None,
        captcha_token: str | None = None,
    ) -> VerifyOtpParams:
        body = VerifyMobileOtpBody(
            phone=phone,
            token=token,
            type=type,
            gotrue_meta_security=CaptchaToken(captcha_token=captcha_token),
        )
        return VerifyMobileOtpParams(body=body, redirect_to=redirect_to)

    @staticmethod
    def token_hash(token_hash: str, type: EmailOtpType) -> VerifyOtpParams:
        body = VerifyTokenHashBody(
            token_hash=token_hash,
            type=type,
        )
        return VerifyTokenHashParams(body=body)


GenerateLinkType = Literal[
    "signup",
    "invite",
    "magiclink",
    "recovery",
    "email_change_current",
    "email_change_new",
]


class GenerateLinkBody(BaseModel):
    type: GenerateLinkType
    email: str
    password: str | None = None
    new_email: str | None = None
    data: JSON = None


class GenerateLinkParams(BaseModel):
    body: GenerateLinkBody
    redirect_to: str | None = None

    @staticmethod
    def sign_up(
        email: str, password: str, data: JSON = None, redirect_to: str | None = None
    ) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="signup",
                email=email,
                password=password,
                data=data,
            ),
            redirect_to=redirect_to,
        )

    @staticmethod
    def invite(
        email: str, data: JSON = None, redirect_to: str | None = None
    ) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="invite",
                email=email,
                data=data,
            ),
            redirect_to=redirect_to,
        )

    @staticmethod
    def magiclink(
        email: str, data: JSON = None, redirect_to: str | None = None
    ) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="magiclink",
                email=email,
                data=data,
            ),
            redirect_to=redirect_to,
        )

    @staticmethod
    def recovery(email: str, redirect_to: str | None = None) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="recovery",
                email=email,
            ),
            redirect_to=redirect_to,
        )

    @staticmethod
    def email_change_current(
        email: str, new_email: str, redirect_to: str | None = None
    ) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="email_change_current",
                email=email,
                new_email=new_email,
            ),
            redirect_to=redirect_to,
        )

    @staticmethod
    def email_change_new(
        email: str, new_email: str, redirect_to: str | None = None
    ) -> GenerateLinkParams:
        return GenerateLinkParams(
            body=GenerateLinkBody(
                type="email_change_new",
                email=email,
                new_email=new_email,
            ),
            redirect_to=redirect_to,
        )


class MFAEnrollTOTPParams(BaseModel):
    factor_type: Literal["totp"]
    issuer: str | None = None
    friendly_name: str | None = None


class MFAEnrollPhoneParams(BaseModel):
    factor_type: Literal["phone"]
    phone: str
    friendly_name: str | None = None


class MFAEnroll:
    @staticmethod
    def totp(
        issuer: str | None = None, friendly_name: str | None = None
    ) -> MFAEnrollParams:
        return MFAEnrollTOTPParams(
            factor_type="totp",
            issuer=issuer,
            friendly_name=friendly_name,
        )

    @staticmethod
    def phone(phone: str, friendly_name: str | None = None) -> MFAEnrollParams:
        return MFAEnrollPhoneParams(
            factor_type="phone",
            phone=phone,
            friendly_name=friendly_name,
        )


MFAEnrollParams = MFAEnrollPhoneParams | MFAEnrollTOTPParams


class AuthMFAVerifyResponse(BaseModel):
    access_token: str
    """
    New access token (JWT) after successful verification.
    """
    token_type: str
    """
    Type of token, typically `Bearer`.
    """
    expires_in: int
    """
    Number of seconds in which the access token will expire.
    """
    refresh_token: str
    """
    Refresh token you can use to obtain new access tokens when expired.
    """
    user: User
    """
    Updated user profile.
    """


class AuthMFAEnrollResponseTotp(BaseModel):
    qr_code: str
    """
    Contains a QR code encoding the authenticator URI. You can
    convert it to a URL by prepending `data:image/svg+xml;utf-8,` to
    the value. Avoid logging this value to the console.
    """
    secret: str
    """
    The TOTP secret (also encoded in the QR code). Show this secret
    in a password-style field to the user, in case they are unable to
    scan the QR code. Avoid logging this value to the console.
    """
    uri: str
    """
    The authenticator URI encoded within the QR code, should you need
    to use it. Avoid loggin this value to the console.
    """


class AuthMFAEnrollResponse(BaseModel):
    id: UUID
    """
    ID of the factor that was just enrolled (in an unverified state).
    """
    type: Literal["totp", "phone"] | str  # noqa: PYI051
    """
    Type of MFA factor.
    """
    totp: AuthMFAEnrollResponseTotp | None = None
    """
    TOTP enrollment information.
    """
    model_config = ConfigDict(arbitrary_types_allowed=True)
    friendly_name: str
    """
    Friendly name of the factor, useful for distinguishing between factors
    """
    phone: str | None = None
    """
    Phone number of the MFA factor in E.164 format. Used to send messages
    """

    @model_validator(mode="after")
    def validate_phone_required_for_phone_type(self) -> AuthMFAEnrollResponse:
        if self.type == "phone" and not self.phone:
            raise ValueError("phone is required when type is 'phone'")
        return self


class AuthMFAUnenrollResponse(BaseModel):
    id: UUID
    """
    ID of the factor that was successfully unenrolled.
    """


class AuthMFAChallengeResponse(BaseModel):
    id: UUID
    """
    ID of the newly created challenge.
    """
    expires_at: int
    """
    Timestamp in UNIX seconds when this challenge will no longer be usable.
    """
    factor_type: Literal["totp", "phone"] | str | None = Field(  # noqa: PYI051
        validation_alias="type", default=None
    )
    """
    Factor Type which generated the challenge
    """


class AuthMFAListFactorsResponse(BaseModel):
    all: list[Factor]
    """
    All available factors (verified and unverified).
    """
    totp: list[Factor]
    """
    Only verified TOTP factors. (A subset of `all`.)
    """
    phone: list[Factor]
    """
    Only verified Phone factors. (A subset of `all`.)
    """
    recovery_code: list[Factor]
    """
    Only verified recovery codes factors. (A subset of `all`.) A user has at
    most one.
    """


AuthenticatorAssuranceLevels = Literal["aal1", "aal2"]


class AuthMFAGetAuthenticatorAssuranceLevelResponse(BaseModel):
    current_level: AuthenticatorAssuranceLevels | str | None = None
    """
    Current AAL level of the session.
    """
    next_level: AuthenticatorAssuranceLevels | str | None = None
    """
    Next possible AAL level for the session. If the next level is higher
    than the current one, the user should go through MFA.
    """
    current_authentication_methods: list[AMREntry]
    """
    A list of all authentication methods attached to this session. Use
    the information here to detect the last time a user verified a
    factor, for example if implementing a step-up scenario.
    """


class AuthMFARecoveryCodesStatusResponse(BaseModel):
    """The status of the user's recovery codes. Never contains the codes."""

    id: UUID
    """
    ID of the recovery codes factor, as it appears in `User.factors`.
    """
    total: int
    """
    Number of codes in the current set.
    """
    remaining: int
    """
    Number of codes in the current set that have not been used yet.
    """


class AuthMFARecoveryCodesGenerateResponse(BaseModel):
    """A new set of recovery codes. The codes are returned only this once."""

    id: UUID
    """
    ID of the recovery codes factor.
    """
    friendly_name: str | None = None
    """
    Friendly name of the recovery codes factor.
    """
    total: int
    """
    Number of codes in the set.
    """
    codes: list[str]
    """
    The plaintext recovery codes. They cannot be retrieved again, so show them
    to the user and ask them to store the codes safely. Avoid logging them.
    """


class AuthMFAAdminDeleteFactorResponse(BaseModel):
    id: UUID
    """
    ID of the factor that was successfully deleted.
    """


AuthMFAAdminListFactorsResponse = list[Factor]

AuthMFAAdminListFactorsResponseParser: TypeAdapter[AuthMFAAdminListFactorsResponse] = (
    TypeAdapter(AuthMFAAdminListFactorsResponse)
)


class GenerateLinkProperties(BaseModel):
    """
    The properties related to the email link generated.
    """

    action_link: str
    """
    The email link to send to the user. The action_link follows the following format:

    auth/v1/verify?type={verification_type}&token={hashed_token}&redirect_to={redirect_to}
    """
    email_otp: str
    """
    The raw email OTP.
    You should send this in the email if you want your users to verify using an
    OTP instead of the action link.
    """
    hashed_token: str
    """
    The hashed token appended to the action link.
    """
    redirect_to: str
    """
    The URL appended to the action link.
    """
    verification_type: GenerateLinkType
    """
    The verification type that the email link is associated to.
    """


class GenerateLinkResponse(BaseModel):
    properties: GenerateLinkProperties
    user: User


SignOutScope = Literal["global", "local", "others"]


class JWTHeader(BaseModel, extra="allow"):
    alg: str | None = None
    typ: str | None = None
    kid: str | None = None


class JWTPayload(BaseModel, extra="allow"):
    iss: str | None = None
    sub: str | None = None
    auth: str | list[str] | None = None
    exp: int | None = None
    nbf: float | None = None
    iat: int | None = None
    role: str | None = None
    aal: AuthenticatorAssuranceLevels | str | None = None
    session_id: str | None = None
    amr: list[AMREntry] | None = None


@dataclass
class ClaimsResponse:
    claims: JWTPayload
    headers: JWTHeader
    signature: bytes


class JWK(BaseModel, extra="allow"):
    kty: str
    key_ops: list[str] | None = None
    alg: str | None = None
    kid: str | None = None
    crv: str | None = None


class JWKSet(BaseModel):
    keys: list[JWK]


OAuthClientGrantType = Literal["authorization_code", "refresh_token"]
"""
OAuth client grant types supported by the OAuth 2.1 server.
Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
"""

OAuthClientResponseType = Literal["code"]
"""
OAuth client response types supported by the OAuth 2.1 server.
Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
"""

OAuthClientType = Literal["public", "confidential"]
"""
OAuth client type indicating whether the client can keep credentials confidential.
Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
"""

OAuthClientRegistrationType = Literal["dynamic", "manual"]
"""
OAuth client registration type.
Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
"""

OAuthClientTokenEndpointAuthMethod = Literal[
    "none", "client_secret_basic", "client_secret_post"
]
"""
OAuth client token endpoint authentication method.
Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
"""


class OAuthClient(BaseModel):
    """
    OAuth client object returned from the OAuth 2.1 server.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    client_id: UUID
    """Unique client identifier"""
    client_name: str | None = None
    """Human-readable name of the client application"""
    client_secret: str | None = None
    """Client secret for confidential clients (only returned on registration/regeneration)"""
    client_type: OAuthClientType
    """Type of the client"""
    token_endpoint_auth_method: OAuthClientTokenEndpointAuthMethod
    """Authentication method for the token endpoint"""
    registration_type: OAuthClientRegistrationType
    """Registration type of the client"""
    client_uri: str | None = None
    """URL of the client application's homepage"""
    logo_uri: str | None = None
    """URL of the client application's logo"""
    redirect_uris: list[str]
    """Array of redirect URIs used by the client"""
    grant_types: list[OAuthClientGrantType]
    """OAuth grant types the client is authorized to use"""
    response_types: list[OAuthClientResponseType]
    """OAuth response types the client can use"""
    scope: str | None = None
    """Space-separated list of scope values"""
    created_at: datetime
    """Timestamp when the client was created"""
    updated_at: datetime
    """Timestamp when the client was last updated"""


class CreateOAuthClientParams(BaseModel):
    """
    Parameters for creating a new OAuth client.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    client_name: str
    """Human-readable name of the OAuth client"""
    client_uri: str | None = None
    """URL of the client application's homepage"""
    logo_uri: str | None = None
    """URL of the client application's logo"""
    redirect_uris: list[str]
    """Array of redirect URIs used by the client"""
    grant_types: list[OAuthClientGrantType] | None = None
    """OAuth grant types the client is authorized to use (optional, defaults to authorization_code and refresh_token)"""
    response_types: list[OAuthClientResponseType] | None = None
    """OAuth response types the client can use (optional, defaults to code)"""
    scope: str | None = None
    """Space-separated list of scope values"""


class UpdateOAuthClientParams(BaseModel):
    """
    Parameters for updating an existing OAuth client.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    client_name: str | None = None
    """Human-readable name of the OAuth client"""
    client_uri: str | None = None
    """URI of the OAuth client"""
    logo_uri: str | None = None
    """URI of the OAuth client's logo"""
    redirect_uris: list[str] | None = None
    """Array of allowed redirect URIs"""
    grant_types: list[OAuthClientGrantType] | None = None
    """Array of allowed grant types"""


class OAuthClientResponse(BaseModel):
    """
    Response type for OAuth client operations.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    client: OAuthClient | None = None


class OAuthClientListResponse(Pagination):
    """
    Response type for listing OAuth clients.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    clients: list[OAuthClient] = Field(default_factory=list)
    aud: str | None = None


class OAuthAuthorizationClient(BaseModel):
    """
    The OAuth client of an authorization request or a grant, as shown to the
    user on a consent screen.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    id: UUID
    """Unique client identifier"""
    name: str | None = None
    """Human-readable name of the client application"""
    uri: str | None = None
    """URL of the client application's homepage"""
    logo_uri: str | None = None
    """URL of the client application's logo"""


class OAuthAuthorizationUser(BaseModel):
    """
    The signed-in user an OAuth authorization request belongs to.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    id: UUID
    """Unique user identifier"""
    email: str | None = None
    """Email address of the user, if they have one"""


class OAuthAuthorizationDetails(BaseModel):
    """
    A pending OAuth authorization request that still needs the consent of the
    user.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    authorization_id: str
    """Unique identifier of the authorization request"""
    redirect_uri: str | None = None
    """Redirect URI of the client the decision is sent to"""
    client: OAuthAuthorizationClient
    """The client that requests authorization"""
    user: OAuthAuthorizationUser
    """The user the request belongs to"""
    scope: str | None = None
    """Space-separated list of the requested scopes"""


class OAuthRedirect(BaseModel):
    """
    The URL to send the user to, to complete an OAuth authorization request.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    redirect_url: str
    """URL of the client, with the authorization code or the error"""


class OAuthGrant(BaseModel):
    """
    The consent of the user to an OAuth client.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    client: OAuthAuthorizationClient
    """The client the grant was given to"""
    scopes: list[str] = Field(default_factory=list)
    """The granted scopes"""
    granted_at: datetime
    """When the grant was given"""


CustomProviderType = Literal["oauth2", "oidc"]
"""
Type of a custom OIDC or OAuth provider: a generic OAuth 2.0 provider, or an
OpenID Connect provider described by its discovery document.
"""


class OIDCDiscoveryDocument(BaseModel):
    """
    The OpenID Connect discovery document the server fetched and validated
    for an OIDC provider.
    """

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    userinfo_endpoint: str | None = None
    revocation_endpoint: str | None = None
    scopes_supported: list[str] | None = None
    response_types_supported: list[str] | None = None
    subject_types_supported: list[str] | None = None
    id_token_signing_alg_values_supported: list[str] | None = None


class _CustomProviderSettings(BaseModel):
    acceptable_client_ids: list[str] | None = None
    """Additional client IDs accepted during token validation"""
    scopes: list[str] | None = None
    """OAuth scopes requested during authorization"""
    custom_claims_allowlist: list[str] | None = None
    """Raw identity provider claim keys copied verbatim into the
    `custom_claims` of the user, like `["groups", "org_id"]`"""
    pkce_enabled: bool | None = None
    attribute_mapping: Mapping[str, JSON] | None = None
    """Mapping of provider attributes to Supabase user attributes"""
    authorization_params: Mapping[str, str] | None = None
    """Additional parameters sent with the authorization request"""
    enabled: bool | None = None
    email_optional: bool | None = None
    issuer: str | None = None
    """OIDC issuer URL"""
    discovery_url: str | None = None
    """OIDC discovery URL"""
    skip_nonce_check: bool | None = None
    """Whether the OIDC nonce check is skipped"""
    authorization_url: str | None = None
    """OAuth2 authorization URL"""
    token_url: str | None = None
    """OAuth2 token URL"""
    userinfo_url: str | None = None
    """OAuth2 userinfo URL"""
    jwks_uri: str | None = None
    """JWKS URI for token verification"""


class CustomOAuthProvider(_CustomProviderSettings):
    """
    A custom OIDC or OAuth provider. Pass its `identifier` as the provider
    of `sign_in_with_oauth` to sign in with it.
    """

    id: UUID
    provider_type: CustomProviderType | str
    identifier: str
    """Provider identifier with the `custom:` prefix, like `custom:mycompany`"""
    name: str
    """Human-readable name"""
    client_id: str
    discovery_document: OIDCDiscoveryDocument | None = None
    """The discovery document of an OIDC provider"""
    created_at: datetime
    updated_at: datetime


class _CustomOAuthProviderList(BaseModel):
    providers: list[CustomOAuthProvider] = Field(default_factory=list)


class CreateCustomProviderParams(_CustomProviderSettings):
    """
    Parameters for creating a custom OIDC or OAuth provider.
    """

    provider_type: CustomProviderType
    identifier: str
    """Provider identifier with the `custom:` prefix, like `custom:mycompany`"""
    name: str
    """Human-readable name"""
    client_id: str
    client_secret: str
    """OAuth client secret, never returned by the server"""


class UpdateCustomProviderParams(_CustomProviderSettings):
    """
    Parameters for updating a custom OIDC or OAuth provider. Fields left as
    `None` keep their current value. The type and identifier of a provider
    cannot change.
    """

    name: str | None = None
    """Human-readable name"""
    client_id: str | None = None
    client_secret: str | None = None
    """OAuth client secret, never returned by the server"""


class SAMLNameIDFormat(StrEnum):
    """
    Format of the SAML `NameID` a single sign-on identity provider asserts to
    identify the user.
    """

    PERSISTENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
    """A stable, opaque identifier that stays the same across sign-ins."""
    EMAIL_ADDRESS = "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"
    """The user's email address."""
    TRANSIENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
    """A one-time identifier that changes on every sign-in."""
    UNSPECIFIED = "urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified"
    """Leaves the format up to the identity provider."""


class SAMLAttribute(BaseModel):
    """
    How one user attribute is read from the SAML assertion.
    """

    name: str | None = None
    """The name of the assertion attribute to read."""
    names: list[str] | None = None
    """Assertion attribute names to try in order, the first one present wins."""
    default: JSON | None = None
    """The value used when the assertion carries none of the attributes."""
    array: bool = False
    """Whether to keep every value of a multi-valued attribute instead of only the first one."""


class SAMLAttributeMapping(BaseModel):
    """
    Maps SAML assertion attributes to user metadata keys.
    """

    keys: dict[str, SAMLAttribute] = Field(default_factory=dict)
    """The attribute to read for each user metadata key."""


class SAMLProvider(BaseModel):
    """
    The SAML 2.0 configuration of a single sign-on identity provider.
    """

    entity_id: str
    """The entity ID from the identity provider's metadata."""
    metadata_xml: str | None = None
    """The identity provider's metadata XML. `None` on listed providers, which leave it out."""
    metadata_url: str | None = None
    """The URL the metadata was fetched from, when it was registered by URL."""
    attribute_mapping: SAMLAttributeMapping | None = None
    """How assertion attributes map to user metadata."""
    name_id_format: SAMLNameIDFormat | str | None = Field(
        default=None, union_mode="left_to_right"
    )
    """The `NameID` format requested from the identity provider."""


class _SSODomain(BaseModel):
    domain: str


_SSODomainsParser: TypeAdapter[list[_SSODomain | str] | None] = TypeAdapter(
    list[_SSODomain | str] | None
)


class SSOProvider(BaseModel):
    """
    A single sign-on identity provider registered with Supabase Auth.
    """

    id: UUID
    """The provider's UUID."""
    resource_id: str | None = None
    """An identifier of your choosing that also addresses the provider, as `resource_<resource_id>` in place of its id."""
    disabled: bool = False
    """Whether sign-in through this provider is turned off."""
    saml: SAMLProvider | None = None
    """The provider's SAML 2.0 configuration."""
    domains: list[str] = Field(default_factory=list)
    """The email domains whose users sign in through this provider."""
    created_at: datetime
    updated_at: datetime

    @field_validator("disabled", mode="before")
    @classmethod
    def _disabled_when_set(cls, value: object) -> object:
        return False if value is None else value

    @field_validator("domains", mode="before")
    @classmethod
    def _domain_names(cls, value: object) -> list[str]:
        return [
            domain if isinstance(domain, str) else domain.domain
            for domain in _SSODomainsParser.validate_python(value) or []
        ]


class _SSOProviderList(BaseModel):
    items: list[SSOProvider] = Field(default_factory=list)


class CreateSSOProviderParams(BaseModel):
    """
    The options to register a SAML 2.0 single sign-on identity provider with.

    Give exactly one of `metadata_url` and `metadata_xml`.
    """

    type: Literal["saml"] = "saml"
    """The provider type. Supabase Auth only supports SAML 2.0."""
    metadata_url: str | None = None
    """An HTTPS URL the server fetches the metadata from before it answers."""
    metadata_xml: str | None = None
    """The metadata XML document."""
    domains: list[str] | None = None
    """The email domains whose users sign in through this provider."""
    attribute_mapping: SAMLAttributeMapping | None = None
    """How assertion attributes map to user metadata."""
    name_id_format: SAMLNameIDFormat | str | None = Field(
        default=None, union_mode="left_to_right"
    )
    """The `NameID` format to request from the identity provider."""
    resource_id: str | None = None
    """An identifier of your choosing to address the provider by."""
    disabled: bool | None = None
    """Whether to register the provider with sign-in turned off."""


class UpdateSSOProviderParams(BaseModel):
    """
    The changes to apply to a registered single sign-on identity provider.

    A `None` field keeps the stored value, except for `name_id_format`, which
    the server clears when it is not sent.
    """

    name_id_format: SAMLNameIDFormat | str | None = Field(union_mode="left_to_right")
    """
    The `NameID` format to request from the identity provider. Required
    because `None` clears the stored format. Pass the provider's current
    `saml.name_id_format` to keep it.
    """
    metadata_url: str | None = None
    """New metadata to fetch from this HTTPS URL. It must carry the provider's current entity ID."""
    metadata_xml: str | None = None
    """New metadata XML. It must carry the provider's current entity ID."""
    domains: list[str] | None = None
    """Replaces the provider's email domains. An empty list removes them all."""
    attribute_mapping: SAMLAttributeMapping | None = None
    """Replaces the attribute mapping. A mapping with no keys clears it."""
    resource_id: str | None = None
    """A new resource ID. An empty string removes the stored one."""
    disabled: bool | None = None
    """Turns sign-in through the provider off or back on."""
