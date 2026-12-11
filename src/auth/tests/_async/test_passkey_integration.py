import pytest

from supabase_auth import AsyncSupabaseAuthAdmin, AsyncSupabaseAuthClient, Passkey
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import AuthChangeEvent, AuthStateChange

from ..webauthn_authenticator import RP_ID, SoftwareAuthenticator


async def register_passkey(
    client: AsyncSupabaseAuthClient, authenticator: SoftwareAuthenticator
) -> Passkey:
    registration = await client.passkey.start_registration()
    return await client.passkey.verify_registration(
        challenge_id=registration.challenge_id,
        credential=authenticator.create(registration.options),
    )


async def test_passkey_registration_list_update_and_delete(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    client = auth_client_with_session

    registration = await client.passkey.start_registration()
    rp = registration.options["rp"]
    assert isinstance(rp, dict)
    assert rp["id"] == RP_ID
    passkey = await client.passkey.verify_registration(
        challenge_id=registration.challenge_id,
        credential=SoftwareAuthenticator().create(registration.options),
    )
    assert passkey.last_used_at is None
    assert [listed.id for listed in await client.passkey.list_passkeys()] == [
        passkey.id
    ]

    renamed = await client.passkey.update_passkey(passkey.id, friendly_name="laptop")
    assert renamed.id == passkey.id
    assert renamed.friendly_name == "laptop"

    await client.passkey.delete_passkey(passkey.id)
    assert await client.passkey.list_passkeys() == []


async def test_sign_in_with_passkey_saves_the_session(
    auth_client_with_session: AsyncSupabaseAuthClient,
    second_auth_client: AsyncSupabaseAuthClient,
) -> None:
    authenticator = SoftwareAuthenticator()
    passkey = await register_passkey(auth_client_with_session, authenticator)
    changes: list[AuthStateChange] = []
    second_auth_client.on_auth_state_change(changes.append)

    authentication = await second_auth_client.passkey.start_authentication()
    response = await second_auth_client.passkey.verify_authentication(
        challenge_id=authentication.challenge_id,
        credential=authenticator.get(authentication.options),
    )

    registered_session = await auth_client_with_session.get_session()
    assert registered_session is not None
    assert response.session is not None
    assert response.session.user.id == registered_session.user.id
    assert await second_auth_client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN
    [used] = await second_auth_client.passkey.list_passkeys()
    assert used.id == passkey.id
    assert used.last_used_at is not None


async def test_sign_in_with_passkey_rejects_an_assertion_for_another_challenge(
    auth_client_with_session: AsyncSupabaseAuthClient,
    second_auth_client: AsyncSupabaseAuthClient,
) -> None:
    authenticator = SoftwareAuthenticator()
    await register_passkey(auth_client_with_session, authenticator)
    first = await second_auth_client.passkey.start_authentication()
    second = await second_auth_client.passkey.start_authentication()

    with pytest.raises(AuthAPIError) as error:
        await second_auth_client.passkey.verify_authentication(
            challenge_id=second.challenge_id,
            credential=authenticator.get(first.options),
        )

    assert error.value.code == ErrorCode.WEBAUTHN_VERIFICATION_FAILED
    assert await second_auth_client.get_session() is None


async def test_admin_lists_and_deletes_the_passkeys_of_a_user(
    auth_client_with_session: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    passkey = await register_passkey(auth_client_with_session, SoftwareAuthenticator())
    session = await auth_client_with_session.get_session()
    assert session is not None
    user_id = session.user.id

    listed = await secret_key_api_client.passkey.list_passkeys(user_id)
    assert [item.id for item in listed] == [passkey.id]

    await secret_key_api_client.passkey.delete_passkey(
        user_id=user_id, passkey_id=passkey.id
    )
    assert await secret_key_api_client.passkey.list_passkeys(user_id) == []
