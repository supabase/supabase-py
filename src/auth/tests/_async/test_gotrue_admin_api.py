from uuid import uuid4

import pytest

from supabase_auth import AsyncSupabaseAuthAdmin, AsyncSupabaseAuthClient
from supabase_auth.errors import AuthApiError, ErrorCode
from supabase_auth.types import (
    AdminUserAttributes,
    CreateOAuthClientParams,
    CreateSSOProviderParams,
    GenerateLinkParams,
    MFAEnroll,
    Resend,
    SAMLAttribute,
    SAMLAttributeMapping,
    SAMLNameIDFormat,
    SignInWithPassword,
    SignUpWithPassword,
    UpdateOAuthClientParams,
    UpdateSSOProviderParams,
    User,
    UserAttributes,
)

from .conftest import (
    Credentials,
    mock_app_metadata,
    mock_user_credentials,
    mock_user_metadata,
)


async def test_create_user_with_user_metadata(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    user_metadata = mock_user_metadata()
    credentials = mock_user_credentials()
    response = await secret_key_api_client.create_user(
        AdminUserAttributes(
            email=credentials.email,
            password=credentials.password,
            user_metadata=user_metadata,
        )
    )
    assert response.user.email == credentials.email
    assert response.user.user_metadata == user_metadata
    assert "profile_image" in response.user.user_metadata
    await secret_key_api_client.delete_user(response.user.id)


async def test_create_user_with_user_and_app_metadata(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    user_metadata = mock_user_metadata()
    app_metadata = mock_app_metadata()
    credentials = mock_user_credentials()
    response = await secret_key_api_client.create_user(
        AdminUserAttributes(
            email=credentials.email,
            password=credentials.password,
            user_metadata=user_metadata,
            app_metadata=app_metadata,
        )
    )
    assert response.user.email == credentials.email
    assert "profile_image" in response.user.user_metadata
    assert "provider" in response.user.app_metadata
    assert "providers" in response.user.app_metadata
    await secret_key_api_client.delete_user(response.user.id)


async def test_list_users_should_return_registered_users(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, _user, credentials) = admin_client_with_user_and_credentials
    response = await admin_client.list_users()
    assert response.users
    assert response.total >= len(response.users)
    emails = [user.email for user in response.users]
    assert emails
    assert credentials.email in emails


async def test_get_user_by_id_should_a_registered_user_given_its_user_identifier(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, user, credentials) = admin_client_with_user_and_credentials
    assert user.id
    response = await admin_client.get_user_by_id(user.id)
    assert response.user.email == credentials.email


async def test_modify_email_using_update_user_by_id(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, user, _credentials) = admin_client_with_user_and_credentials
    response = await admin_client.update_user_by_id(
        user.id,
        AdminUserAttributes(
            email=f"new_{user.email}",
        ),
    )
    assert response.user.email == f"new_{user.email}"


async def test_modify_user_metadata_using_update_user_by_id(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, user, _credentials) = admin_client_with_user_and_credentials
    user_metadata = {"favorite_color": "yellow"}
    response = await admin_client.update_user_by_id(
        user.id,
        AdminUserAttributes(
            user_metadata=user_metadata,
        ),
    )
    assert response.user.email == user.email
    assert response.user.user_metadata == user_metadata


async def test_modify_app_metadata_using_update_user_by_id(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, user, _credentials) = admin_client_with_user_and_credentials
    app_metadata = {"roles": ["admin", "publisher"]}
    response = await admin_client.update_user_by_id(
        user.id,
        AdminUserAttributes(
            app_metadata=app_metadata,
        ),
    )
    assert response.user.email == user.email
    assert "roles" in response.user.app_metadata


async def test_modify_confirm_email_using_update_user_by_id(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    credentials = mock_user_credentials()
    response = await secret_key_api_client.create_user(
        AdminUserAttributes(
            email=credentials.email,
            password=credentials.password,
        )
    )
    assert not response.user.email_confirmed_at
    auth_response = await secret_key_api_client.update_user_by_id(
        response.user.id,
        AdminUserAttributes(
            email_confirm=True,
        ),
    )
    assert auth_response.user.email_confirmed_at
    await secret_key_api_client.delete_user(response.user.id)


async def test_resend(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    await auth_client.resend(Resend.phone(phone="+112345678", type="sms"))


async def test_reauthenticate(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    await auth_client_with_session.reauthenticate()


async def test_refresh_session(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    await auth_client_with_session.refresh_session()


async def test_reset_password_for_email(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()
    await auth_client_with_session.reset_password_for_email(email=credentials.email)


async def test_resend_missing_credentials(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()
    await auth_client.resend(Resend.email(type="email_change", email=credentials.email))


async def test_sign_in_anonymously(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    await auth_client_with_session.sign_in_anonymously()


async def test_sign_out_revokes_the_sessions_of_the_token_owner(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    session = await auth_client_with_session.get_session()
    assert session is not None

    await secret_key_api_client.sign_out(session.access_token)

    with pytest.raises(AuthApiError) as error:
        await auth_client_with_session.refresh_session(session.refresh_token)
    assert error.value.code == ErrorCode.REFRESH_TOKEN_NOT_FOUND


async def test_delete_user_should_be_able_delete_an_existing_user(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    credentials = mock_user_credentials()
    response = await secret_key_api_client.create_user(
        AdminUserAttributes(
            email=credentials.email,
            password=credentials.password,
        )
    )
    assert response.user.email == credentials.email
    users = await secret_key_api_client.list_users()
    assert response.user.email in [user.email for user in users.users]
    await secret_key_api_client.delete_user(response.user.id)
    users = await secret_key_api_client.list_users()
    assert response.user.email not in [user.email for user in users.users]


async def test_generate_link_supports_sign_up_with_generate_confirmation_signup_link(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    credentials = mock_user_credentials()
    redirect_to = "http://localhost:9999/welcome"
    user_metadata = {"status": "alpha"}
    response = await secret_key_api_client.generate_link(
        GenerateLinkParams.sign_up(
            email=credentials.email,
            password=credentials.password,
            data=user_metadata,
            redirect_to=redirect_to,
        )
    )
    assert response.user.user_metadata == user_metadata


async def test_generate_link_supports_updating_emails_with_generate_email_change_links(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, user, credentials) = admin_client_with_user_and_credentials
    assert user.email
    assert user.email == credentials.email
    credentials = mock_user_credentials()
    redirect_to = "http://localhost:9999/welcome"
    response = await admin_client.generate_link(
        GenerateLinkParams.email_change_current(
            email=user.email,
            new_email=credentials.email,
            redirect_to=redirect_to,
        )
    )
    assert response.user.new_email == credentials.email


async def test_invite_user_by_email_creates_a_new_user_with_an_invited_at_timestamp(
    admin_client_with_user_and_credentials: tuple[
        AsyncSupabaseAuthAdmin, User, Credentials
    ],
) -> None:
    (admin_client, _user, credentials) = admin_client_with_user_and_credentials
    credentials = mock_user_credentials()
    redirect_to = "http://localhost:9999/welcome"
    user_metadata = {"status": "alpha"}
    response = await admin_client.invite_user_by_email(
        credentials.email,
        data=user_metadata,
        redirect_to=redirect_to,
    )
    assert response.user.invited_at


async def test_sign_in_with_oauth(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    assert await auth_client.sign_in_with_oauth(provider="google")


async def test_get_item_from_memory_storage(
    auth_client: AsyncSupabaseAuthClient,
) -> None:
    credentials = mock_user_credentials()
    await auth_client.sign_up(
        SignUpWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )

    await auth_client.sign_in_with_password(
        SignInWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )
    assert (
        await auth_client._session_manager.storage.get_item(
            auth_client._session_manager.storage_key
        )
        is not None
    )


async def test_recover_and_refresh(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()
    auth_client._session_manager.auto_refresh_token = True
    await auth_client.sign_up(
        SignUpWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )

    await auth_client.sign_in_with_password(
        SignInWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )
    await auth_client._session_manager.recover_and_refresh()
    assert (await auth_client.get_user_identities()).identities[0].identity_data[
        "email"
    ] == credentials.email


async def test_update_user(auth_client: AsyncSupabaseAuthClient) -> None:
    credentials = mock_user_credentials()
    auth_client._session_manager.auto_refresh_token = True
    await auth_client.sign_up(
        SignUpWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )
    await auth_client.update_user(UserAttributes(password="123e5a"))
    await auth_client.sign_in_with_password(
        SignInWithPassword.email(
            email=credentials.email,
            password="123e5a",
        )
    )


async def test_create_user_with_app_metadata(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    app_metadata = mock_app_metadata()
    credentials = mock_user_credentials()
    response = await secret_key_api_client.create_user(
        AdminUserAttributes(
            email=credentials.email,
            password=credentials.password,
            app_metadata=app_metadata,
        )
    )
    assert response.user.email == credentials.email
    assert "provider" in response.user.app_metadata
    assert "providers" in response.user.app_metadata


async def test_admin_list_factors(
    auth_client: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    import pyotp

    credentials = mock_user_credentials()
    await auth_client.sign_up(
        SignUpWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )

    auth_response = await auth_client.sign_in_with_password(
        SignInWithPassword.email(
            email=credentials.email,
            password=credentials.password,
        )
    )
    assert auth_response.user
    enroll_response = await auth_client.mfa.enroll(
        MFAEnroll.totp(friendly_name="test_otp")
    )
    assert enroll_response.totp
    totp = pyotp.TOTP(enroll_response.totp.secret)
    res = await auth_client.mfa.challenge_and_verify(
        factor_id=enroll_response.id,
        code=totp.now(),
    )
    factors = await secret_key_api_client.mfa.list_factors(
        user_id=res.user.id,
    )
    assert factors[0].friendly_name == "test_otp"
    assert factors[0].factor_type == "totp"
    assert factors[0].status == "verified"
    updated = await secret_key_api_client.mfa.update_factor(
        user_id=res.user.id,
        factor_id=factors[0].id,
        friendly_name="renamed_otp",
    )
    assert updated.id == factors[0].id
    assert updated.friendly_name == "renamed_otp"
    factors = await secret_key_api_client.mfa.list_factors(user_id=res.user.id)
    assert factors[0].friendly_name == "renamed_otp"
    await secret_key_api_client.mfa.delete_factor(
        factor_id=factors[0].id,
        user_id=res.user.id,
    )
    factors = await secret_key_api_client.mfa.list_factors(user_id=res.user.id)
    assert len(factors) == 0


async def test_create_oauth_client(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test creating an OAuth client."""
    response = await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client",
            redirect_uris=["https://example.com/callback"],
        )
    )
    assert response.client is not None
    assert response.client.client_name == "Test OAuth Client"
    assert response.client.client_id is not None


async def test_list_oauth_clients(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test listing OAuth clients."""
    await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client",
            redirect_uris=["https://example.com/callback"],
        )
    )
    response = await secret_key_api_client.oauth.list_clients()
    assert len(response.clients) > 0
    assert any(client.client_name == "Test OAuth Client" for client in response.clients)
    assert any(client.client_id is not None for client in response.clients)


async def test_get_oauth_client(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test getting an OAuth client by ID."""
    # First create a client
    create_response = await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client for Get",
            redirect_uris=["https://example.com/callback"],
        )
    )
    if create_response.client:
        client_id = create_response.client.client_id
        response = await secret_key_api_client.oauth.get_client(client_id)
        assert response.client is not None
        assert response.client.client_id == client_id


# Server is not yet released, so this test is not yet relevant.
async def test_update_oauth_client(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test updating an OAuth client."""
    # First create a client
    create_response = await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client for Update",
            redirect_uris=["https://example.com/callback"],
        )
    )
    assert create_response.client is not None
    client_id = create_response.client.client_id
    response = await secret_key_api_client.oauth.update_client(
        client_id,
        UpdateOAuthClientParams(
            client_name="Updated Test OAuth Client",
        ),
    )
    assert response.client is not None
    assert response.client.client_name == "Updated Test OAuth Client"


async def test_delete_oauth_client(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test deleting an OAuth client."""
    # First create a client
    create_response = await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client for Delete",
            redirect_uris=["https://example.com/callback"],
        )
    )
    assert create_response.client is not None
    client_id = create_response.client.client_id
    await secret_key_api_client.oauth.delete_client(client_id)


async def test_regenerate_oauth_client_secret(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    """Test regenerating an OAuth client secret."""
    # First create a client
    create_response = await secret_key_api_client.oauth.create_client(
        CreateOAuthClientParams(
            client_name="Test OAuth Client for Regenerate",
            redirect_uris=["https://example.com/callback"],
        )
    )
    if create_response.client:
        client_id = create_response.client.client_id
        response = await secret_key_api_client.oauth.regenerate_client_secret(client_id)
        assert response.client is not None
        assert response.client.client_secret is not None


def saml_metadata(entity_id: str) -> str:
    return (
        '<EntityDescriptor xmlns="urn:oasis:names:tc:SAML:2.0:metadata"'
        f' entityID="{entity_id}">'
        '<IDPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">'
        '<SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"'
        ' Location="https://idp.example.com/sso"/>'
        "</IDPSSODescriptor>"
        "</EntityDescriptor>"
    )


async def test_sso_provider_lifecycle(
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    sso = secret_key_api_client.sso
    resource_id = f"py-{uuid4()}"
    domain = f"{uuid4()}.example.com"
    entity_id = f"https://idp.example.com/{uuid4()}"

    created = await sso.create_provider(
        CreateSSOProviderParams(
            metadata_xml=saml_metadata(entity_id),
            domains=[domain],
            attribute_mapping=SAMLAttributeMapping(
                keys={"email": SAMLAttribute(name="mail")}
            ),
            name_id_format=SAMLNameIDFormat.PERSISTENT,
            resource_id=resource_id,
        )
    )
    assert created.resource_id == resource_id
    assert created.domains == [domain]
    assert created.disabled is False
    assert created.saml is not None
    assert created.saml.entity_id == entity_id
    assert created.saml.name_id_format is SAMLNameIDFormat.PERSISTENT

    fetched = await sso.get_provider(f"resource_{resource_id}")
    assert fetched.id == created.id
    assert fetched.saml is not None
    assert fetched.saml.metadata_xml == saml_metadata(entity_id)

    listed = await sso.list_providers(resource_id=resource_id)
    assert [provider.id for provider in listed] == [created.id]
    assert listed[0].saml is not None
    assert listed[0].saml.metadata_xml is None

    updated = await sso.update_provider(
        created.id,
        UpdateSSOProviderParams(
            name_id_format=created.saml.name_id_format, disabled=True
        ),
    )
    assert updated.disabled is True
    assert updated.domains == [domain]
    assert updated.saml is not None
    assert updated.saml.name_id_format is SAMLNameIDFormat.PERSISTENT
    assert updated.saml.attribute_mapping == created.saml.attribute_mapping

    cleared = await sso.update_provider(
        created.id,
        UpdateSSOProviderParams(
            name_id_format=None,
            domains=[],
            attribute_mapping=SAMLAttributeMapping(),
        ),
    )
    assert cleared.domains == []
    assert cleared.saml is not None
    assert cleared.saml.name_id_format is None
    assert cleared.saml.attribute_mapping == SAMLAttributeMapping()

    await sso.delete_provider(created.id)
    with pytest.raises(AuthApiError) as error:
        await sso.get_provider(created.id)
    assert error.value.code == ErrorCode.SSO_PROVIDER_NOT_FOUND
