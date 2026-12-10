import pytest

from supabase_auth import AsyncSupabaseAuthAdmin, AsyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import Session

from .conftest import Credentials, mock_user_credentials


async def sign_up(client: AsyncSupabaseAuthClient) -> Credentials:
    credentials = mock_user_credentials()
    await client.sign_up(email=credentials.email, password=credentials.password)
    return credentials


async def sign_in(client: AsyncSupabaseAuthClient, credentials: Credentials) -> Session:
    response = await client.sign_in_with_password(
        email=credentials.email, password=credentials.password
    )
    assert response.session is not None
    return response.session


async def assert_refresh_fails(
    client: AsyncSupabaseAuthClient, refresh_token: str
) -> None:
    with pytest.raises(AuthAPIError) as error:
        await client.refresh_session(refresh_token)
    assert error.value.code == ErrorCode.REFRESH_TOKEN_NOT_FOUND


async def test_sign_out_others_keeps_the_current_session(
    auth_client: AsyncSupabaseAuthClient,
    second_auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = await sign_up(auth_client)
    await sign_in(auth_client, credentials)
    other = await sign_in(second_auth_client, credentials)

    await auth_client.sign_out(scope="others")

    await assert_refresh_fails(second_auth_client, other.refresh_token)
    assert await auth_client.get_session() is not None
    await auth_client.refresh_session()


async def test_sign_out_local_keeps_the_other_sessions(
    auth_client: AsyncSupabaseAuthClient,
    second_auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = await sign_up(auth_client)
    current = await sign_in(auth_client, credentials)
    await sign_in(second_auth_client, credentials)

    await auth_client.sign_out(scope="local")

    assert await auth_client.get_session() is None
    await second_auth_client.refresh_session()
    await assert_refresh_fails(auth_client, current.refresh_token)


async def test_admin_sign_out_others_keeps_the_given_session(
    auth_client: AsyncSupabaseAuthClient,
    second_auth_client: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    credentials = await sign_up(auth_client)
    current = await sign_in(auth_client, credentials)
    other = await sign_in(second_auth_client, credentials)

    await secret_key_api_client.sign_out(current.access_token, scope="others")

    await assert_refresh_fails(second_auth_client, other.refresh_token)
    await auth_client.refresh_session()
