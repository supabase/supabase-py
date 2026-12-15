import json

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

from supabase_auth import AsyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import AuthChangeEvent, AuthStateChange

from ..web3_wallet import signed_solana_message


async def test_sign_in_with_web3_signs_in_with_a_solana_wallet(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    message, signature = signed_solana_message("Sign in to the tests")
    changes: list[AuthStateChange] = []
    auth_client.on_auth_state_change(changes.append)

    response = await auth_client.sign_in_with_web3(
        chain="solana", message=message, signature=signature
    )

    assert response.session is not None
    assert response.user is not None
    assert response.user.app_metadata["provider"] == "web3"
    assert await auth_client.get_session() == response.session
    assert changes[-1].event == AuthChangeEvent.SIGNED_IN


async def test_sign_in_with_web3_rejects_a_disabled_chain(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    with pytest.raises(AuthAPIError) as error:
        await auth_client.sign_in_with_web3(
            chain="ethereum", message="message", signature="0x00"
        )

    assert error.value.code == ErrorCode.WEB3_PROVIDER_DISABLED
    assert await auth_client.get_session() is None


async def test_sign_in_with_web3_sends_the_captcha_token() -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(400, json={"error_code": "captcha_failed"})

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        auto_refresh_token=False,
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
    )

    with pytest.raises(AuthAPIError):
        await client.sign_in_with_web3(
            chain="ethereum",
            message="message",
            signature="0x00",
            captcha_token="captcha",
        )

    assert requests[0].url.params["grant_type"] == "web3"
    assert json.loads(requests[0].content) == {
        "chain": "ethereum",
        "message": "message",
        "signature": "0x00",
        "gotrue_meta_security": {"captcha_token": "captcha"},
    }
