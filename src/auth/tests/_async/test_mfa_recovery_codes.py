import json
from collections.abc import Callable
from uuid import UUID

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.types import JSON

from supabase_auth import AsyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, AuthSessionMissingError, ErrorCode
from supabase_auth.types import AuthChangeEvent, AuthStateChange, Session

FACTOR_ID = UUID("5b1f2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d")
TOTP_FACTOR_ID = UUID("149a70cd-f90a-4c4a-9705-5d379bd8dacb")
USER_ID = UUID("ed6372d2-7107-425a-aecf-e5122c28cd9a")
RECOVERY_CODES_PATH = "/auth/v1/factors/recovery-codes"

USER: dict[str, JSON] = {
    "id": str(USER_ID),
    "aud": "authenticated",
    "app_metadata": {},
    "user_metadata": {},
    "created_at": "2026-01-01T00:00:00Z",
    "factors": [
        {
            "id": str(TOTP_FACTOR_ID),
            "factor_type": "totp",
            "status": "verified",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": str(FACTOR_ID),
            "friendly_name": "Recovery codes",
            "factor_type": "recovery_code",
            "status": "verified",
            "created_at": "2026-01-02T00:00:00Z",
            "updated_at": "2026-01-02T00:00:00Z",
        },
    ],
}

SESSION: dict[str, JSON] = {
    "access_token": "access-token",
    "refresh_token": "refresh-token",
    "expires_in": 3600,
    "token_type": "bearer",
    "user": USER,
}

GENERATED: dict[str, JSON] = {
    "id": str(FACTOR_ID),
    "type": "recovery_code",
    "friendly_name": "Backup codes",
    "total": 2,
    "codes": ["k4m9x7qp2ab8ht3z", "a1b2c3d4e5f6g7h8"],
}


async def client_with_session(
    handler: Callable[[Request], Response], *, signed_in: bool = True
) -> tuple[AsyncSupabaseAuthClient, list[Request], list[AuthStateChange]]:
    requests: list[Request] = []

    def record(request: Request) -> Response:
        requests.append(request)
        return handler(request)

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(record))
        ),
        auto_refresh_token=False,
    )
    if signed_in:
        await client._session_manager.save_session(Session.model_validate(SESSION))
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    return client, requests, changes


async def test_get_status_returns_the_remaining_codes() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(
            200,
            json={
                "id": str(FACTOR_ID),
                "type": "recovery_code",
                "total": 10,
                "remaining": 7,
            },
        )
    )

    status = await client.mfa.recovery_codes.get_status()

    [request] = requests
    assert request.method == "GET"
    assert request.url.path == RECOVERY_CODES_PATH
    assert request.headers["authorization"] == "Bearer access-token"
    assert status.id == FACTOR_ID
    assert status.total == 10
    assert status.remaining == 7


async def test_generate_sends_the_friendly_name() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(200, json=GENERATED)
    )

    generated = await client.mfa.recovery_codes.generate(friendly_name="Backup codes")

    [request] = requests
    assert request.method == "POST"
    assert request.url.path == RECOVERY_CODES_PATH
    assert request.headers["authorization"] == "Bearer access-token"
    assert json.loads(request.content) == {"friendly_name": "Backup codes"}
    assert generated.id == FACTOR_ID
    assert generated.friendly_name == "Backup codes"
    assert generated.total == 2
    assert generated.codes == ["k4m9x7qp2ab8ht3z", "a1b2c3d4e5f6g7h8"]


async def test_generate_leaves_the_friendly_name_to_the_server() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(200, json=GENERATED)
    )

    await client.mfa.recovery_codes.generate()

    [request] = requests
    assert json.loads(request.content) == {}


async def test_regenerate_returns_the_new_codes() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(200, json=GENERATED)
    )

    generated = await client.mfa.recovery_codes.regenerate()

    [request] = requests
    assert request.method == "POST"
    assert request.url.path == f"{RECOVERY_CODES_PATH}/regenerate"
    assert request.headers["authorization"] == "Bearer access-token"
    assert generated.codes == ["k4m9x7qp2ab8ht3z", "a1b2c3d4e5f6g7h8"]


async def test_unenroll_removes_the_factor() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(200, json={"id": str(FACTOR_ID)})
    )

    response = await client.mfa.recovery_codes.unenroll()

    [request] = requests
    assert request.method == "DELETE"
    assert request.url.path == RECOVERY_CODES_PATH
    assert request.headers["authorization"] == "Bearer access-token"
    assert response.id == FACTOR_ID


async def test_verify_saves_the_upgraded_session() -> None:
    upgraded = {**SESSION, "access_token": "aal2-access-token"}
    client, requests, changes = await client_with_session(
        lambda _: Response(200, json=upgraded)
    )

    response = await client.mfa.recovery_codes.verify("K4M9-X7QP-2AB8-HT3Z")

    [request] = requests
    assert request.method == "POST"
    assert request.url.path == f"{RECOVERY_CODES_PATH}/verify"
    assert request.headers["authorization"] == "Bearer access-token"
    assert json.loads(request.content) == {"code": "K4M9-X7QP-2AB8-HT3Z"}
    assert response.access_token == "aal2-access-token"
    session = await client.get_session()
    assert session is not None
    assert session.access_token == "aal2-access-token"
    assert changes[-1].event is AuthChangeEvent.MFA_CHALLENGE_VERIFIED
    assert changes[-1].session == session


async def test_verify_keeps_the_session_when_the_code_is_wrong() -> None:
    client, _, changes = await client_with_session(
        lambda _: Response(
            422,
            json={
                "code": 422,
                "error_code": "mfa_verification_failed",
                "msg": "Invalid recovery code entered",
            },
        )
    )

    with pytest.raises(AuthAPIError) as error:
        await client.mfa.recovery_codes.verify("wrong")

    assert error.value.code == ErrorCode.MFA_VERIFICATION_FAILED
    session = await client.get_session()
    assert session is not None
    assert session.access_token == "access-token"
    assert all(
        change.event is not AuthChangeEvent.MFA_CHALLENGE_VERIFIED for change in changes
    )


async def test_a_locked_verification_has_its_own_error_code() -> None:
    client, _, _ = await client_with_session(
        lambda _: Response(
            429,
            json={
                "code": 429,
                "error_code": "mfa_recovery_codes_locked",
                "msg": "Too many failed verification attempts, try again later",
            },
        )
    )

    with pytest.raises(AuthAPIError) as error:
        await client.mfa.recovery_codes.verify("wrong")

    assert error.value.code == ErrorCode.MFA_RECOVERY_CODES_LOCKED


async def test_every_operation_needs_a_session() -> None:
    client, requests, _ = await client_with_session(
        lambda _: Response(500), signed_in=False
    )

    with pytest.raises(AuthSessionMissingError):
        await client.mfa.recovery_codes.get_status()
    with pytest.raises(AuthSessionMissingError):
        await client.mfa.recovery_codes.generate()
    with pytest.raises(AuthSessionMissingError):
        await client.mfa.recovery_codes.verify("code")
    with pytest.raises(AuthSessionMissingError):
        await client.mfa.recovery_codes.regenerate()
    with pytest.raises(AuthSessionMissingError):
        await client.mfa.recovery_codes.unenroll()
    assert requests == []


async def test_list_factors_has_a_recovery_code_bucket() -> None:
    client, _, _ = await client_with_session(lambda _: Response(200, json=USER))

    factors = await client.mfa.list_factors()

    assert [factor.id for factor in factors.recovery_code] == [FACTOR_ID]
    assert [factor.id for factor in factors.totp] == [TOTP_FACTOR_ID]
