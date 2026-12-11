import json
from uuid import UUID

import pytest
from httpx import Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import HttpxSession

from supabase_auth import SyncSupabaseAuthAdmin, SyncSupabaseAuthClient
from supabase_auth.errors import AuthSessionMissingError

CHALLENGE_ID = UUID("0d2f3c7e-55a4-4a51-9e43-0f8a2f0c6c11")
USER_ID = UUID("ed6372d2-7107-425a-aecf-e5122c28cd9a")


def mock_session(handler: MockTransport) -> HttpxSession:
    return HttpxSession(client=Client(transport=handler))


def test_start_authentication_sends_the_captcha_token_without_a_session() -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(
            200,
            json={
                "challenge_id": str(CHALLENGE_ID),
                "options": {"challenge": "abc", "rpId": "example.com"},
                "expires_at": 1796993405,
            },
        )

    client = SyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=mock_session(MockTransport(handler)),
        auto_refresh_token=False,
    )

    options = client.passkey.start_authentication(captcha_token="captcha")

    assert options.challenge_id == CHALLENGE_ID
    assert options.options == {"challenge": "abc", "rpId": "example.com"}
    [request] = requests
    assert request.url.path == "/auth/v1/passkeys/authentication/options"
    assert "authorization" not in request.headers
    assert json.loads(request.content) == {
        "gotrue_meta_security": {"captcha_token": "captcha"}
    }


def test_passkey_management_needs_a_session() -> None:
    client = SyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=mock_session(MockTransport(lambda _: Response(500))),
        auto_refresh_token=False,
    )

    with pytest.raises(AuthSessionMissingError):
        client.passkey.start_registration()
    with pytest.raises(AuthSessionMissingError):
        client.passkey.list_passkeys()


def test_admin_delete_passkey_rejects_an_id_that_is_not_a_path_segment() -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(204)

    admin = SyncSupabaseAuthAdmin(
        url="https://example.supabase.co/auth/v1",
        http_session=mock_session(MockTransport(handler)),
    )

    with pytest.raises(ValueError, match="passkey_id"):
        admin.passkey.delete_passkey(user_id=USER_ID, passkey_id="../factors")

    assert requests == []
