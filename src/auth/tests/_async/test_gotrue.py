import time
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from jwt import encode
from pytest_mock import MockerFixture
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

from supabase_auth import AsyncMemoryStorage, AsyncSupabaseAuthClient
from supabase_auth.constants import EXPIRY_MARGIN, STORAGE_KEY
from supabase_auth.errors import (
    AuthAPIError,
    AuthInvalidJWTError,
    AuthSessionMissingError,
)
from supabase_auth.helpers import decode_jwt
from supabase_auth.types import (
    AuthChangeEvent,
    AuthStateChange,
    MFAEnroll,
    Session,
    SignOutReason,
    User,
)

from .conftest import (
    GOTRUE_JWT_SECRET,
    mock_access_token,
    mock_user_credentials,
)

if TYPE_CHECKING:
    from supabase_utils.types import JSON


async def test_get_claims_returns_none_when_session_is_none(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    claims = await auth_client.get_claims()
    assert claims is None


async def test_get_claims_calls_get_user_if_symmetric_jwt(
    mocker: MockerFixture, auth_client: AsyncSupabaseAuthClient
) -> None:
    credentials = mock_user_credentials()
    response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert response.user is not None
    assert response.session is not None
    payload = decode_jwt(response.session.access_token).payload
    symmetric_jwt = encode(
        payload.model_dump(exclude_none=True), GOTRUE_JWT_SECRET, algorithm="HS256"
    )
    spy = mocker.spy(auth_client._session_manager, "_get_user")

    claims_response = await auth_client.get_claims(symmetric_jwt)
    assert claims_response
    claims = claims_response.claims

    assert claims.email == response.user.email
    spy.assert_called_once()


async def test_get_claims_fetches_jwks_to_verify_asymmetric_jwt(
    mocker: MockerFixture, auth_client: AsyncSupabaseAuthClient
) -> None:
    credentials = mock_user_credentials()
    user = (
        await auth_client.sign_up(
            email=credentials.email, password=credentials.password
        )
    ).user
    assert user is not None

    response = await auth_client.get_claims()
    assert response
    claims = response.claims

    assert claims.email == user.email

    assert response.headers.alg == "ES256"
    assert len(auth_client._jwks.keys) == 1
    assert auth_client._jwks.keys[0].kid == response.headers.kid


async def test_jwks_ttl_cache_behavior(
    mocker: MockerFixture, auth_client: AsyncSupabaseAuthClient
) -> None:
    spy = mocker.spy(auth_client.executor.session, "send")

    credentials = mock_user_credentials()
    user = (
        await auth_client.sign_up(
            email=credentials.email, password=credentials.password
        )
    ).user
    assert user is not None

    await auth_client.get_claims()

    first_call_count = spy.call_count

    await auth_client.get_claims()
    assert spy.call_count == first_call_count

    original_time = time.time
    try:
        mock_time = mocker.patch("time.time")
        mock_time.return_value = original_time() + 601

        await auth_client.get_claims()
        assert spy.call_count == first_call_count + 1
    finally:
        mocker.patch("time.time", original_time)


async def test_set_session_with_valid_tokens(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    access_token = signup_response.session.access_token
    refresh_token = signup_response.session.refresh_token

    await auth_client._session_manager.remove_session()

    response = await auth_client.set_session(access_token, refresh_token)

    assert response.session is not None
    assert response.session.access_token == access_token
    assert response.session.refresh_token == refresh_token
    assert response.user is not None
    assert response.user.email == credentials.email


async def test_set_session_with_expired_token(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    access_token = signup_response.session.access_token
    refresh_token = signup_response.session.refresh_token

    await auth_client._session_manager.remove_session()

    expired_token = access_token.split(".")
    payload = decode_jwt(access_token).payload
    payload.exp = int(time.time()) - 3600
    expired_token[1] = encode(
        payload.model_dump(exclude_none=True), GOTRUE_JWT_SECRET, algorithm="HS256"
    ).split(".")[1]
    expired_access_token = ".".join(expired_token)

    response = await auth_client.set_session(expired_access_token, refresh_token)

    assert response.session is not None
    assert response.session.access_token != expired_access_token
    assert response.session.refresh_token != refresh_token
    assert response.user is not None
    assert response.user.email == credentials.email


async def test_set_session_without_refresh_token(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    access_token = signup_response.session.access_token

    await auth_client._session_manager.remove_session()

    expired_token = access_token.split(".")
    payload = decode_jwt(access_token).payload
    payload.exp = int(time.time()) - 3600
    expired_token[1] = encode(
        payload.model_dump(exclude_none=True), GOTRUE_JWT_SECRET, algorithm="HS256"
    ).split(".")[1]
    expired_access_token = ".".join(expired_token)

    with pytest.raises(AuthSessionMissingError):
        await auth_client.set_session(expired_access_token, "")


async def test_set_session_with_invalid_token(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    with pytest.raises(AuthInvalidJWTError):
        await auth_client.set_session("invalid.token.here", "invalid_refresh_token")


async def test_mfa_enroll(auth_client_with_session: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    _signup_response = await auth_client_with_session.sign_up(
        email=credentials.email, password=credentials.password
    )
    enroll_response = await auth_client_with_session.mfa.enroll(
        MFAEnroll.totp(issuer="test-issuer", friendly_name="test-factor")
    )

    assert enroll_response.id is not None
    assert enroll_response.type == "totp"
    assert enroll_response.friendly_name == "test-factor"
    assert enroll_response.totp
    assert enroll_response.totp.qr_code is not None


async def test_mfa_challenge(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    enroll_response = await auth_client.mfa.enroll(
        MFAEnroll.totp(issuer="test-issuer", friendly_name="test-factor")
    )

    challenge_response = await auth_client.mfa.challenge(factor_id=enroll_response.id)
    assert challenge_response.id is not None
    assert challenge_response.expires_at is not None


async def test_mfa_unenroll(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    enroll_response = await auth_client.mfa.enroll(
        MFAEnroll.totp(issuer="test-issuer", friendly_name="test-factor")
    )

    unenroll_response = await auth_client.mfa.unenroll(factor_id=enroll_response.id)
    assert unenroll_response.id == enroll_response.id


async def test_mfa_list_factors(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    await auth_client.mfa.enroll(
        MFAEnroll.totp(issuer="test-issuer", friendly_name="test-factor")
    )

    list_response = await auth_client.mfa.list_factors()
    assert len(list_response.all) == 1


async def test_get_authenticator_assurance_level(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()

    aal_response = await auth_client.mfa.get_authenticator_assurance_level()
    assert aal_response.current_level is None
    assert aal_response.next_level is None
    assert aal_response.current_authentication_methods == []

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    aal_response = await auth_client.mfa.get_authenticator_assurance_level()
    assert aal_response.current_authentication_methods is not None


async def test_get_user_identities(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    identities_response = await auth_client.get_user_identities()
    assert identities_response is not None
    assert hasattr(identities_response, "identities")


async def test_sign_in_with_password(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    signin_response = await auth_client.sign_in_with_password(
        email=credentials.email, password=credentials.password
    )

    assert signin_response.session is not None
    assert signin_response.user is not None
    assert signin_response.user.email == credentials.email

    try:
        await auth_client.sign_in_with_password(
            email=credentials.email, password="wrong_password"
        )
        raise AssertionError("Expected AuthAPIError for wrong password")
    except AuthAPIError:
        pass


async def test_sign_out(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()

    signup_response = await auth_client.sign_up(
        email=credentials.email, password=credentials.password
    )
    assert signup_response.session is not None

    signin_response = await auth_client.sign_in_with_password(
        email=credentials.email, password=credentials.password
    )

    assert signin_response.session is not None
    assert signin_response.user is not None
    assert signin_response.user.email == credentials.email

    changes: list[AuthStateChange] = []
    auth_client.on_auth_state_change(changes.append)

    await auth_client.sign_out()

    no_more_session = await auth_client.get_session()
    assert no_more_session is None
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_OUT,
    ]
    assert changes[0].session is not None
    assert changes[1].sign_out_reason is SignOutReason.USER_INITIATED


async def test_get_claims_raises_when_exp_claim_is_missing(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    with pytest.raises(AuthInvalidJWTError, match="JWT has no expiration time"):
        await auth_client.get_claims(mock_access_token())


async def test_sign_in_with_oauth_does_not_mutate_query_params(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    query_params = {"prompt": "consent"}

    response = await auth_client.sign_in_with_oauth(
        provider="github",
        redirect_to="https://example.com/callback",
        query_params=query_params,
    )

    assert "redirect_to=https://example.com/callback" in response.url
    assert "prompt=consent" in response.url
    assert query_params == {"prompt": "consent"}


async def test_initialize_from_storage_keeps_refreshed_session() -> None:
    user: dict[str, JSON] = {
        "id": str(uuid4()),
        "aud": "authenticated",
        "app_metadata": {},
        "user_metadata": {},
        "created_at": "2024-01-01T00:00:00Z",
    }

    def handler(request: Request) -> Response:
        assert request.url.path == "/token"
        assert request.url.params["grant_type"] == "refresh_token"
        return Response(
            200,
            json={
                "access_token": "new-access-token",
                "refresh_token": "new-refresh-token",
                "token_type": "bearer",
                "expires_in": 3600,
                "expires_at": round(time.time()) + 3600,
                "user": user,
            },
        )

    client = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
    )
    manager = client._session_manager
    expired_session = Session(
        access_token="expired-access-token",
        refresh_token="old-refresh-token",
        token_type="bearer",
        expires_in=3600,
        expires_at=round(time.time()) - 60,
        user=User.model_validate(user),
    )
    await manager.storage.set_item(
        manager.storage_key, expired_session.model_dump_json()
    )
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize_from_storage()

    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.TOKEN_REFRESHED,
    ]
    stored = await manager.storage.get_item(manager.storage_key)
    assert stored is not None
    assert Session.model_validate_json(stored).access_token == "new-access-token"
    assert manager.refresh_token_timer is not None
    manager.refresh_token_timer.cancel()


def mock_session(access_token: str) -> Session:
    return Session(
        access_token=access_token,
        refresh_token="refresh-token",
        token_type="bearer",
        expires_in=3600,
        expires_at=round(time.time()) + 3600,
        user=User.model_validate(
            {
                "id": str(uuid4()),
                "aud": "authenticated",
                "app_metadata": {},
                "user_metadata": {},
                "created_at": "2024-01-01T00:00:00Z",
            }
        ),
    )


async def test_save_session_schedules_refresh_in_seconds() -> None:
    client = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
    )
    manager = client._session_manager

    await manager.save_session(mock_session("access-token"))

    timer = manager.refresh_token_timer
    assert timer is not None
    timer.cancel()
    assert 3600 - EXPIRY_MARGIN - 5 <= timer._seconds <= 3600 - EXPIRY_MARGIN + 0.5


async def test_save_session_writes_session_to_default_storage_key() -> None:
    storage = AsyncMemoryStorage()
    client = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
        storage=storage,
    )
    session = mock_session("access-token")

    await client._session_manager.save_session(session)

    assert list(storage.storage) == [STORAGE_KEY]
    assert await client.get_session() == session


async def test_storage_key_separates_clients_sharing_a_storage() -> None:
    storage = AsyncMemoryStorage()
    first = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
        storage=storage,
        storage_key="first",
    )
    second = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
        storage=storage,
        storage_key="second",
    )
    first_session = mock_session("first-access-token")
    second_session = mock_session("second-access-token")

    await first._session_manager.save_session(first_session)
    await second._session_manager.save_session(second_session)

    assert sorted(storage.storage) == ["first", "second"]
    assert await first.get_session() == first_session
    assert await second.get_session() == second_session


async def test_clients_without_storage_do_not_share_sessions() -> None:
    first = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
    )
    second = AsyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
    )
    session = mock_session("access-token")

    await first._session_manager.save_session(session)

    assert await first.get_session() == session
    assert await second.get_session() is None
