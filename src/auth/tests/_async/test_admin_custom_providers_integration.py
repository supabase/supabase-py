from uuid import uuid4

import pytest

from supabase_auth import (
    AsyncSupabaseAuthAdmin,
    CreateCustomProviderParams,
    UpdateCustomProviderParams,
)
from supabase_auth.errors import AuthAPIError


async def test_custom_oauth2_provider_lifecycle(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    providers = secret_key_api_client.custom_providers
    identifier = f"custom:py-{uuid4().hex[:12]}"

    created = await providers.create_provider(
        CreateCustomProviderParams(
            provider_type="oauth2",
            identifier=identifier,
            name="Example OAuth",
            client_id="client-id",
            client_secret="client-secret",
            authorization_url="https://github.com/login/oauth/authorize",
            token_url="https://github.com/login/oauth/access_token",
            userinfo_url="https://api.github.com/user",
            scopes=["profile", "email"],
            attribute_mapping={"email": "mail"},
            authorization_params={"prompt": "consent"},
        )
    )
    assert created.provider_type == "oauth2"
    assert created.identifier == identifier
    assert created.name == "Example OAuth"
    assert created.client_id == "client-id"
    assert created.authorization_url == "https://github.com/login/oauth/authorize"
    assert created.scopes == ["profile", "email"]
    assert created.attribute_mapping == {"email": "mail"}
    assert created.authorization_params == {"prompt": "consent"}
    assert created.enabled is True

    fetched = await providers.get_provider(identifier)
    assert fetched.id == created.id

    oauth2 = await providers.list_providers(provider_type="oauth2")
    assert identifier in [provider.identifier for provider in oauth2]
    oidc = await providers.list_providers(provider_type="oidc")
    assert identifier not in [provider.identifier for provider in oidc]

    updated = await providers.update_provider(
        identifier,
        UpdateCustomProviderParams(name="Renamed OAuth", enabled=False),
    )
    assert updated.id == created.id
    assert updated.name == "Renamed OAuth"
    assert updated.enabled is False
    assert updated.token_url == "https://github.com/login/oauth/access_token"

    await providers.delete_provider(identifier)
    with pytest.raises(AuthAPIError) as error:
        await providers.get_provider(identifier)
    assert error.value.status_code == 404
