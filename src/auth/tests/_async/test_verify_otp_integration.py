from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import AsyncClient

from supabase_auth import AsyncSupabaseAuthAdmin, AsyncSupabaseAuthClient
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


async def test_verify_email_otp_signs_in(
    auth_client: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    email = mock_user_credentials().email
    link = await secret_key_api_client.generate_link(
        GenerateLinkParams.magiclink(email=email)
    )
    changes: list[AuthStateChange] = []
    auth_client.on_auth_state_change(changes.append)

    response = await auth_client.verify_otp(
        email=email, token=link.properties.email_otp, type="email"
    )

    assert response.session is not None
    assert response.session.user.email == email
    assert await auth_client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN


async def test_verify_token_hash_signs_in(
    auth_client: AsyncSupabaseAuthClient,
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    admin, user, credentials = admin_client_with_user_and_credentials
    link = await admin.generate_link(
        GenerateLinkParams.magiclink(email=credentials.email)
    )

    response = await auth_client.verify_otp(
        token_hash=link.properties.hashed_token, type="magiclink"
    )

    assert response.session is not None
    assert response.session.user.id == user.id


async def test_verify_otp_rejects_a_used_token(
    auth_client: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    email = mock_user_credentials().email
    link = await secret_key_api_client.generate_link(
        GenerateLinkParams.magiclink(email=email)
    )
    await auth_client.verify_otp(
        email=email, token=link.properties.email_otp, type="email"
    )

    with pytest.raises(AuthAPIError) as error:
        await auth_client.verify_otp(
            email=email, token=link.properties.email_otp, type="email"
        )

    assert error.value.code == ErrorCode.OTP_EXPIRED


async def test_verify_sms_otp_signs_in(
    auth_client: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    phone = fake.numerify("1##########")
    created = await secret_key_api_client.create_user(
        AdminUserAttributes(phone=phone, phone_confirm=True)
    )
    await auth_client.sign_in_with_otp(phone=phone, should_create_user=False)

    response = await auth_client.verify_otp(
        phone=phone,
        token=await last_sms_otp(secret_key_api_client, created.user.id),
        type="sms",
    )

    assert response.session is not None
    assert response.session.user.id == created.user.id
    assert response.session.user.phone == phone


async def test_pkce_magic_link_exchanges_the_code_for_a_session(
    pkce_auth_client: AsyncSupabaseAuthClient,
) -> None:
    client = pkce_auth_client
    email = mock_user_credentials().email
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client.sign_in_with_otp(email=email)
    async with AsyncClient() as http:
        verified = await http.get(await last_email_link(email))
    assert verified.status_code == 303
    code = parse_qs(urlsplit(verified.headers["location"]).query)["code"][0]

    response = await client.exchange_code_for_session(code)

    assert response.session is not None
    assert response.session.user.email == email
    assert await client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN


async def test_pkce_password_recovery_exchanges_the_code_for_a_session(
    pkce_auth_client: AsyncSupabaseAuthClient,
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    client = pkce_auth_client
    _, user, credentials = admin_client_with_user_and_credentials
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client.reset_password_for_email(email=credentials.email)
    async with AsyncClient() as http:
        verified = await http.get(await last_email_link(credentials.email))
    assert verified.status_code == 303
    code = parse_qs(urlsplit(verified.headers["location"]).query)["code"][0]

    response = await client.exchange_code_for_session(code)

    assert response.session is not None
    assert response.session.user.id == user.id
    assert changes[-1].event is AuthChangeEvent.PASSWORD_RECOVERY
