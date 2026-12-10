from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from httpx import AsyncClient

from supabase_auth import (
    AsyncSupabaseAuthAdmin,
    AsyncSupabaseAuthClient,
    OAuthAuthorizationDetails,
    OAuthRedirect,
)
from supabase_auth.helpers import generate_pkce_challenge, generate_pkce_verifier
from supabase_auth.types import CreateOAuthClientParams

from .conftest import AUTH_URL

REDIRECT_URI = "https://example.com/callback"


async def create_client(admin: AsyncSupabaseAuthAdmin) -> UUID:
    response = await admin.oauth.create_client(
        CreateOAuthClientParams(client_name="Example App", redirect_uris=[REDIRECT_URI])
    )
    assert response.client is not None
    return response.client.client_id


async def start_authorization(client_id: UUID) -> str:
    """Starts an authorization like a third-party client, returning its id."""
    async with AsyncClient() as http:
        response = await http.get(
            f"{AUTH_URL}/oauth/authorize",
            params={
                "client_id": str(client_id),
                "redirect_uri": REDIRECT_URI,
                "response_type": "code",
                "scope": "openid email",
                "state": "client-state",
                "code_challenge": generate_pkce_challenge(generate_pkce_verifier()),
                "code_challenge_method": "S256",
            },
        )
    assert response.status_code == 302
    return query_parameter(response.headers["location"], "authorization_id")


def query_parameter(url: str, name: str) -> str:
    return parse_qs(urlsplit(url).query)[name][0]


async def test_approve_authorization_issues_a_code_and_a_grant(
    auth_client_with_session: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    client = auth_client_with_session
    client_id = await create_client(secret_key_api_client)
    authorization_id = await start_authorization(client_id)

    details = await client.oauth.get_authorization_details(authorization_id)
    assert isinstance(details, OAuthAuthorizationDetails)
    assert details.authorization_id == authorization_id
    assert details.redirect_uri == REDIRECT_URI
    assert details.client.id == client_id
    assert details.client.name == "Example App"
    assert details.scope == "openid email"
    session = await client.get_session()
    assert session is not None
    assert details.user.id == session.user.id

    approved = await client.oauth.approve_authorization(authorization_id)
    assert approved.redirect_url.startswith(REDIRECT_URI)
    assert query_parameter(approved.redirect_url, "code")
    assert query_parameter(approved.redirect_url, "state") == "client-state"

    grants = await client.oauth.list_grants()
    assert [grant.client.id for grant in grants] == [client_id]
    assert sorted(grants[0].scopes) == ["email", "openid"]

    again = await client.oauth.get_authorization_details(
        await start_authorization(client_id)
    )
    assert isinstance(again, OAuthRedirect)
    assert query_parameter(again.redirect_url, "code")

    await client.oauth.revoke_grant(client_id)
    assert await client.oauth.list_grants() == []


async def test_deny_authorization_redirects_with_an_error(
    auth_client_with_session: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    client = auth_client_with_session
    client_id = await create_client(secret_key_api_client)
    authorization_id = await start_authorization(client_id)
    details = await client.oauth.get_authorization_details(authorization_id)
    assert isinstance(details, OAuthAuthorizationDetails)

    denied = await client.oauth.deny_authorization(authorization_id)

    assert denied.redirect_url.startswith(REDIRECT_URI)
    assert query_parameter(denied.redirect_url, "error") == "access_denied"
    assert query_parameter(denied.redirect_url, "state") == "client-state"
    assert await client.oauth.list_grants() == []
