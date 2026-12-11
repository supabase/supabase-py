import pytest

from supabase_auth import Passkey, SyncSupabaseAuthAdmin, SyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import AuthChangeEvent, AuthStateChange

from ..webauthn_authenticator import RP_ID, SoftwareAuthenticator


def register_passkey(
    client: SyncSupabaseAuthClient, authenticator: SoftwareAuthenticator
) -> Passkey:
    registration = client.passkey.start_registration()
    return client.passkey.verify_registration(
        challenge_id=registration.challenge_id,
        credential=authenticator.create(registration.options),
    )


def test_passkey_registration_list_update_and_delete(
    auth_client_with_session: SyncSupabaseAuthClient,
) -> None:
    client = auth_client_with_session

    registration = client.passkey.start_registration()
    rp = registration.options["rp"]
    assert isinstance(rp, dict)
    assert rp["id"] == RP_ID
    passkey = client.passkey.verify_registration(
        challenge_id=registration.challenge_id,
        credential=SoftwareAuthenticator().create(registration.options),
    )
    assert passkey.last_used_at is None
    assert [listed.id for listed in client.passkey.list_passkeys()] == [passkey.id]

    renamed = client.passkey.update_passkey(passkey.id, friendly_name="laptop")
    assert renamed.id == passkey.id
    assert renamed.friendly_name == "laptop"

    client.passkey.delete_passkey(passkey.id)
    assert client.passkey.list_passkeys() == []


def test_sign_in_with_passkey_saves_the_session(
    auth_client_with_session: SyncSupabaseAuthClient,
    second_auth_client: SyncSupabaseAuthClient,
) -> None:
    authenticator = SoftwareAuthenticator()
    passkey = register_passkey(auth_client_with_session, authenticator)
    changes: list[AuthStateChange] = []
    second_auth_client.on_auth_state_change(changes.append)

    authentication = second_auth_client.passkey.start_authentication()
    response = second_auth_client.passkey.verify_authentication(
        challenge_id=authentication.challenge_id,
        credential=authenticator.get(authentication.options),
    )

    registered_session = auth_client_with_session.get_session()
    assert registered_session is not None
    assert response.session is not None
    assert response.session.user.id == registered_session.user.id
    assert second_auth_client.get_session() == response.session
    assert changes[-1].event is AuthChangeEvent.SIGNED_IN
    [used] = second_auth_client.passkey.list_passkeys()
    assert used.id == passkey.id
    assert used.last_used_at is not None


def test_sign_in_with_passkey_rejects_an_assertion_for_another_challenge(
    auth_client_with_session: SyncSupabaseAuthClient,
    second_auth_client: SyncSupabaseAuthClient,
) -> None:
    authenticator = SoftwareAuthenticator()
    register_passkey(auth_client_with_session, authenticator)
    first = second_auth_client.passkey.start_authentication()
    second = second_auth_client.passkey.start_authentication()

    with pytest.raises(AuthAPIError) as error:
        second_auth_client.passkey.verify_authentication(
            challenge_id=second.challenge_id,
            credential=authenticator.get(first.options),
        )

    assert error.value.code == ErrorCode.WEBAUTHN_VERIFICATION_FAILED
    assert second_auth_client.get_session() is None


def test_admin_lists_and_deletes_the_passkeys_of_a_user(
    auth_client_with_session: SyncSupabaseAuthClient,
    secret_key_api_client: SyncSupabaseAuthAdmin,
) -> None:
    passkey = register_passkey(auth_client_with_session, SoftwareAuthenticator())
    session = auth_client_with_session.get_session()
    assert session is not None
    user_id = session.user.id

    listed = secret_key_api_client.passkey.list_passkeys(user_id)
    assert [item.id for item in listed] == [passkey.id]

    secret_key_api_client.passkey.delete_passkey(user_id=user_id, passkey_id=passkey.id)
    assert secret_key_api_client.passkey.list_passkeys(user_id) == []
