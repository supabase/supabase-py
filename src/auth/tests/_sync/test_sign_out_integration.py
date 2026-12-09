import pytest

from supabase_auth import SyncSupabaseAuthAdmin, SyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import Session

from .conftest import Credentials, mock_user_credentials


def sign_up(client: SyncSupabaseAuthClient) -> Credentials:
    credentials = mock_user_credentials()
    client.sign_up(email=credentials.email, password=credentials.password)
    return credentials


def sign_in(client: SyncSupabaseAuthClient, credentials: Credentials) -> Session:
    response = client.sign_in_with_password(
        email=credentials.email, password=credentials.password
    )
    assert response.session is not None
    return response.session


def assert_refresh_fails(client: SyncSupabaseAuthClient, refresh_token: str) -> None:
    with pytest.raises(AuthAPIError) as error:
        client.refresh_session(refresh_token)
    assert error.value.code == ErrorCode.REFRESH_TOKEN_NOT_FOUND


def test_sign_out_others_keeps_the_current_session(
    auth_client: SyncSupabaseAuthClient,
    second_auth_client: SyncSupabaseAuthClient,
) -> None:
    credentials = sign_up(auth_client)
    sign_in(auth_client, credentials)
    other = sign_in(second_auth_client, credentials)

    auth_client.sign_out(scope="others")

    assert_refresh_fails(second_auth_client, other.refresh_token)
    assert auth_client.get_session() is not None
    auth_client.refresh_session()


def test_sign_out_local_keeps_the_other_sessions(
    auth_client: SyncSupabaseAuthClient,
    second_auth_client: SyncSupabaseAuthClient,
) -> None:
    credentials = sign_up(auth_client)
    current = sign_in(auth_client, credentials)
    sign_in(second_auth_client, credentials)

    auth_client.sign_out(scope="local")

    assert auth_client.get_session() is None
    second_auth_client.refresh_session()
    assert_refresh_fails(auth_client, current.refresh_token)


def test_admin_sign_out_others_keeps_the_given_session(
    auth_client: SyncSupabaseAuthClient,
    second_auth_client: SyncSupabaseAuthClient,
    secret_key_api_client: SyncSupabaseAuthAdmin,
) -> None:
    credentials = sign_up(auth_client)
    current = sign_in(auth_client, credentials)
    other = sign_in(second_auth_client, credentials)

    secret_key_api_client.sign_out(current.access_token, scope="others")

    assert_refresh_fails(second_auth_client, other.refresh_token)
    auth_client.refresh_session()
