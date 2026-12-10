from uuid import UUID

import pyotp
import pytest

from supabase_auth import AsyncSupabaseAuthAdmin, AsyncSupabaseAuthClient
from supabase_auth.errors import AuthAPIError, ErrorCode
from supabase_auth.types import AuthChangeEvent, AuthStateChange, MFAEnroll

from ..conftest import fake
from .conftest import last_sms_otp


async def signed_in_user_id(client: AsyncSupabaseAuthClient) -> UUID:
    session = await client.get_session()
    assert session is not None
    return session.user.id


async def test_totp_factor_verification_raises_the_assurance_level(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    client = auth_client_with_session
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    factor = await client.mfa.enroll(MFAEnroll.totp(friendly_name="authenticator"))
    assert factor.totp is not None
    aal = await client.mfa.get_authenticator_assurance_level()
    assert aal.current_level == "aal1"
    assert aal.next_level == "aal1"

    challenge = await client.mfa.challenge(factor_id=factor.id)
    assert challenge.factor_type == "totp"
    await client.mfa.verify(
        factor_id=factor.id,
        challenge_id=challenge.id,
        code=pyotp.TOTP(factor.totp.secret).now(),
    )

    assert changes[-1].event is AuthChangeEvent.MFA_CHALLENGE_VERIFIED
    aal = await client.mfa.get_authenticator_assurance_level()
    assert aal.current_level == "aal2"
    assert aal.next_level == "aal2"
    assert "totp" in [entry.method for entry in aal.current_authentication_methods]
    factors = await client.mfa.list_factors()
    assert [verified.id for verified in factors.totp] == [factor.id]


async def test_totp_factor_rejects_a_wrong_code(
    auth_client_with_session: AsyncSupabaseAuthClient,
) -> None:
    client = auth_client_with_session
    factor = await client.mfa.enroll(MFAEnroll.totp(friendly_name="authenticator"))

    with pytest.raises(AuthAPIError) as error:
        await client.mfa.challenge_and_verify(factor_id=factor.id, code="000000")

    assert error.value.code == ErrorCode.MFA_VERIFICATION_FAILED
    aal = await client.mfa.get_authenticator_assurance_level()
    assert aal.current_level == "aal1"


async def test_phone_factor_enroll_challenge_and_verify(
    auth_client_with_session: AsyncSupabaseAuthClient,
    secret_key_api_client: AsyncSupabaseAuthAdmin,
) -> None:
    client = auth_client_with_session
    phone = fake.numerify("1##########")

    factor = await client.mfa.enroll(MFAEnroll.phone(phone, friendly_name="phone"))
    assert factor.type == "phone"
    assert factor.friendly_name == "phone"
    assert factor.phone == phone

    challenge = await client.mfa.challenge(factor_id=factor.id, channel="sms")
    assert challenge.factor_type == "phone"
    user_id = await signed_in_user_id(client)
    await client.mfa.verify(
        factor_id=factor.id,
        challenge_id=challenge.id,
        code=await last_sms_otp(secret_key_api_client, user_id),
    )

    aal = await client.mfa.get_authenticator_assurance_level()
    assert aal.current_level == "aal2"
    factors = await client.mfa.list_factors()
    assert [verified.id for verified in factors.phone] == [factor.id]
    assert factors.phone[0].phone == phone

    unenrolled = await client.mfa.unenroll(factor.id)
    assert unenrolled.id == factor.id
    factors = await client.mfa.list_factors()
    assert factors.all == []
