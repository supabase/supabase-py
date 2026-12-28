import json
from uuid import UUID

from httpx import AsyncClient, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.types import JSON

from supabase_auth import AsyncSupabaseAuthClient
from supabase_auth.types import AuthChangeEvent, AuthStateChange, Session

PHONE_FACTOR_ID = UUID("17a27e7e-8d2d-4a40-8614-e68e39c50891")
TOTP_FACTOR_ID = UUID("149a70cd-f90a-4c4a-9705-5d379bd8dacb")
CHALLENGE_ID = UUID("0d2c4f1e-8b7a-4c3d-9e6f-1a2b3c4d5e6f")
USER_ID = UUID("ed6372d2-7107-425a-aecf-e5122c28cd9a")

PHONE_FACTOR: dict[str, JSON] = {
    "id": str(PHONE_FACTOR_ID),
    "factor_type": "phone",
    "status": "verified",
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
    "phone": "14155552671",
}

TOTP_FACTOR: dict[str, JSON] = {
    "id": str(TOTP_FACTOR_ID),
    "factor_type": "totp",
    "status": "verified",
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
}

USER: dict[str, JSON] = {
    "id": str(USER_ID),
    "aud": "authenticated",
    "app_metadata": {},
    "user_metadata": {},
    "created_at": "2026-01-01T00:00:00Z",
    "factors": [PHONE_FACTOR, TOTP_FACTOR],
}

SESSION: dict[str, JSON] = {
    "access_token": "access-token",
    "refresh_token": "refresh-token",
    "expires_in": 3600,
    "token_type": "bearer",
    "user": USER,
}


async def test_list_factors_preserves_the_phone_number() -> None:
    def handler(request: Request) -> Response:
        assert request.method == "GET"
        assert request.url.path == "/auth/v1/user"
        assert request.headers["authorization"] == "Bearer access-token"
        return Response(200, json=USER)

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
    )
    await client._session_manager.save_session(Session.model_validate(SESSION))

    factors = await client.mfa.list_factors()

    assert len(factors.phone) == 1
    assert factors.phone[0].phone == "14155552671"
    assert len(factors.totp) == 1
    assert factors.totp[0].phone is None
    assert [factor.id for factor in factors.all] == [PHONE_FACTOR_ID, TOTP_FACTOR_ID]


async def test_challenge_and_verify_sends_the_ids_and_notifies() -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        if request.url.path.endswith("/challenge"):
            return Response(
                200,
                json={"id": str(CHALLENGE_ID), "type": "totp", "expires_at": 1},
            )
        return Response(200, json=SESSION)

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
    )
    await client._session_manager.save_session(Session.model_validate(SESSION))
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    response = await client.mfa.challenge_and_verify(TOTP_FACTOR_ID, "123456")

    challenge, verify = requests
    assert challenge.url.path == f"/auth/v1/factors/{TOTP_FACTOR_ID}/challenge"
    assert verify.url.path == f"/auth/v1/factors/{TOTP_FACTOR_ID}/verify"
    assert json.loads(verify.content) == {
        "factor_id": str(TOTP_FACTOR_ID),
        "code": "123456",
        "challenge_id": str(CHALLENGE_ID),
    }
    assert response.user.id == USER_ID
    assert changes[-1].event is AuthChangeEvent.MFA_CHALLENGE_VERIFIED
