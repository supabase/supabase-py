from datetime import UTC, datetime

from supabase_auth.types import (
    AuthMFAChallengeResponse,
    AuthMFAEnrollResponse,
    Factor,
    JWTPayload,
    OAuthClient,
    User,
)

FACTOR_ID = "6f9619ff-8b86-d011-b42d-00cf4fc964ff"


def test_user_parses_deleted_at_and_banned_until_as_datetimes() -> None:
    user = User.model_validate(
        {
            "id": FACTOR_ID,
            "user_metadata": {},
            "app_metadata": {},
            "aud": "authenticated",
            "created_at": "2025-01-01T00:00:00Z",
            "deleted_at": "2025-02-01T00:00:00Z",
            "banned_until": "2025-03-01T12:30:00Z",
        }
    )

    assert user.deleted_at == datetime(2025, 2, 1, tzinfo=UTC)
    assert user.banned_until == datetime(2025, 3, 1, 12, 30, tzinfo=UTC)


def test_oauth_client_parses_timestamps_as_datetimes() -> None:
    client = OAuthClient.model_validate(
        {
            "client_id": FACTOR_ID,
            "client_type": "public",
            "token_endpoint_auth_method": "none",
            "registration_type": "manual",
            "redirect_uris": ["https://example.com/callback"],
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2025-01-02T00:00:00Z",
        }
    )

    assert client.created_at == datetime(2025, 1, 1, tzinfo=UTC)
    assert client.updated_at == datetime(2025, 1, 2, tzinfo=UTC)


def test_factor_keeps_an_unknown_status() -> None:
    factor = Factor.model_validate(
        {
            "id": FACTOR_ID,
            "factor_type": "webauthn",
            "status": "pending",
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2025-01-01T00:00:00Z",
        }
    )

    assert factor.factor_type == "webauthn"
    assert factor.status == "pending"


def test_mfa_enroll_response_keeps_an_unknown_type() -> None:
    response = AuthMFAEnrollResponse.model_validate(
        {"id": FACTOR_ID, "type": "webauthn", "friendly_name": "key"}
    )

    assert response.type == "webauthn"


def test_mfa_challenge_response_keeps_an_unknown_factor_type() -> None:
    response = AuthMFAChallengeResponse.model_validate(
        {"id": FACTOR_ID, "expires_at": 1735689600, "type": "webauthn"}
    )

    assert response.factor_type == "webauthn"


def test_jwt_payload_keeps_an_unknown_aal() -> None:
    assert JWTPayload.model_validate({"aal": "aal3"}).aal == "aal3"
