from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import Client

from supabase_auth import SyncSupabaseAuthAdmin, SyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import (
    AdminUserAttributes,
    AuthChangeEvent,
    AuthStateChange,
    GenerateLinkParams,
    User,
)

from ..conftest import fake
from .conftest import (
    Credentials,
    last_email_link,
    last_sms_otp,
    mock_user_credentials,
)


def test_verify_email_otp_signs_in(
    auth_client: SyncSupabaseAuthClient,
    secret_key_api_client: SyncSupabaseAuthAdmin,
) -> None:
    email = mock_user_credentials().email
    link = secret_key_api_client.generate_link(
        GenerateLinkParams.magiclink(email=email)
    )
    changes: list[AuthStateChange] = []
    auth_client.on_auth_state_change(changes.append)

    response = auth_client.verify_otp(
        email=email, token=link.properties.email_otp, type="email"
    )

    assert response.session is not None
    assert response.session.user.email == email
    assert auth_client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN


def test_verify_token_hash_signs_in(
    auth_client: SyncSupabaseAuthClient,
    admin_client_with_user_and_credentials: tuple[
        SyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    admin, user, credentials = admin_client_with_user_and_credentials
    link = admin.generate_link(GenerateLinkParams.magiclink(email=credentials.email))

    response = auth_client.verify_otp(
        token_hash=link.properties.hashed_token, type="magiclink"
    )

    assert response.session is not None
    assert response.session.user.id == user.id


def test_verify_otp_rejects_a_used_token(
    auth_client: SyncSupabaseAuthClient,
    secret_key_api_client: SyncSupabaseAuthAdmin,
) -> None:
    email = mock_user_credentials().email
    link = secret_key_api_client.generate_link(
        GenerateLinkParams.magiclink(email=email)
    )
    auth_client.verify_otp(email=email, token=link.properties.email_otp, type="email")

    with pytest.raises(AuthAPIError) as error:
        auth_client.verify_otp(
            email=email, token=link.properties.email_otp, type="email"
        )

    assert error.value.code == ErrorCode.OTP_EXPIRED


def test_verify_sms_otp_signs_in(
    auth_client: SyncSupabaseAuthClient,
    secret_key_api_client: SyncSupabaseAuthAdmin,
) -> None:
    phone = fake.numerify("1##########")
    created = secret_key_api_client.create_user(
        AdminUserAttributes(phone=phone, phone_confirm=True)
    )
    auth_client.sign_in_with_otp(phone=phone, should_create_user=False)

    response = auth_client.verify_otp(
        phone=phone,
        token=last_sms_otp(secret_key_api_client, created.user.id),
        type="sms",
    )

    assert response.session is not None
    assert response.session.user.id == created.user.id
    assert response.session.user.phone == phone


def test_pkce_magic_link_exchanges_the_code_for_a_session(
    pkce_auth_client: SyncSupabaseAuthClient,
) -> None:
    client = pkce_auth_client
    email = mock_user_credentials().email
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    client.sign_in_with_otp(email=email)
    with Client() as http:
        verified = http.get(last_email_link(email))
    assert verified.status_code == 303
    code = parse_qs(urlsplit(verified.headers["location"]).query)["code"][0]

    response = client.exchange_code_for_session(code)

    assert response.session is not None
    assert response.session.user.email == email
    assert client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN


def test_pkce_password_recovery_exchanges_the_code_for_a_session(
    pkce_auth_client: SyncSupabaseAuthClient,
    admin_client_with_user_and_credentials: tuple[
        SyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    client = pkce_auth_client
    _, user, credentials = admin_client_with_user_and_credentials
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    client.reset_password_for_email(email=credentials.email)
    with Client() as http:
        verified = http.get(last_email_link(credentials.email))
    assert verified.status_code == 303
    code = parse_qs(urlsplit(verified.headers["location"]).query)["code"][0]

    response = client.exchange_code_for_session(code)

    assert response.session is not None
    assert response.session.user.id == user.id
    assert changes[-1].event is AuthChangeEvent.PASSWORD_RECOVERY
