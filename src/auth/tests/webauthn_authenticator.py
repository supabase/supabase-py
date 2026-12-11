"""A software WebAuthn authenticator that creates a passkey and signs assertions
like a browser would, so the tests can drive the passkey ceremonies against the
local stack."""

import base64
import hashlib
import json
import os
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from supabase_utils.types import JSON

RP_ID = "localhost"
ORIGIN = "http://localhost:3000"

_USER_PRESENT = 0x01
_USER_VERIFIED = 0x04
_ATTESTED_CREDENTIAL_DATA = 0x40

type _CBOR = int | bytes | str | list[_CBOR] | dict[int | str, _CBOR]


def _cbor_head(major: int, value: int) -> bytes:
    if value < 24:
        return bytes([major << 5 | value])
    for info, size in ((24, "B"), (25, ">H"), (26, ">I"), (27, ">Q")):
        if value < 1 << (8 * struct.calcsize(size)):
            return bytes([major << 5 | info]) + struct.pack(size, value)
    raise ValueError(value)


def _cbor(value: _CBOR) -> bytes:
    match value:
        case int() if value >= 0:
            return _cbor_head(0, value)
        case int():
            return _cbor_head(1, -1 - value)
        case bytes():
            return _cbor_head(2, len(value)) + value
        case str():
            encoded = value.encode()
            return _cbor_head(3, len(encoded)) + encoded
        case list():
            return _cbor_head(4, len(value)) + b"".join(map(_cbor, value))
        case dict():
            return _cbor_head(5, len(value)) + b"".join(
                _cbor(key) + _cbor(item) for key, item in value.items()
            )


def _base64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _challenge(options: dict[str, JSON]) -> str:
    challenge = options["challenge"]
    assert isinstance(challenge, str)
    return challenge


class SoftwareAuthenticator:
    def __init__(self) -> None:
        self._key = ec.generate_private_key(ec.SECP256R1())
        self._credential_id = os.urandom(16)
        self._user_handle: str | None = None
        self._sign_count = 0

    def _authenticator_data(self, flags: int) -> bytes:
        self._sign_count += 1
        return (
            hashlib.sha256(RP_ID.encode()).digest()
            + bytes([flags])
            + struct.pack(">I", self._sign_count)
        )

    @staticmethod
    def _client_data(kind: str, options: dict[str, JSON]) -> bytes:
        return json.dumps(
            {"type": kind, "challenge": _challenge(options), "origin": ORIGIN}
        ).encode()

    def create(self, options: dict[str, JSON]) -> dict[str, JSON]:
        """The `RegistrationResponseJSON` of a new passkey for `options`."""
        user = options["user"]
        assert isinstance(user, dict)
        user_id = user["id"]
        assert isinstance(user_id, str)
        self._user_handle = user_id
        numbers = self._key.public_key().public_numbers()
        public_key = _cbor(
            {
                1: 2,
                3: -7,
                -1: 1,
                -2: numbers.x.to_bytes(32, "big"),
                -3: numbers.y.to_bytes(32, "big"),
            }
        )
        authenticator_data = (
            self._authenticator_data(
                _USER_PRESENT | _USER_VERIFIED | _ATTESTED_CREDENTIAL_DATA
            )
            + bytes(16)
            + struct.pack(">H", len(self._credential_id))
            + self._credential_id
            + public_key
        )
        attestation = _cbor(
            {"fmt": "none", "attStmt": {}, "authData": authenticator_data}
        )
        return {
            "id": _base64url(self._credential_id),
            "rawId": _base64url(self._credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": _base64url(
                    self._client_data("webauthn.create", options)
                ),
                "attestationObject": _base64url(attestation),
            },
            "clientExtensionResults": {},
        }

    def get(self, options: dict[str, JSON]) -> dict[str, JSON]:
        """The `AuthenticationResponseJSON` of an assertion for `options`."""
        assert self._user_handle is not None, "create a passkey first"
        client_data = self._client_data("webauthn.get", options)
        authenticator_data = self._authenticator_data(_USER_PRESENT | _USER_VERIFIED)
        signature = self._key.sign(
            authenticator_data + hashlib.sha256(client_data).digest(),
            ec.ECDSA(hashes.SHA256()),
        )
        return {
            "id": _base64url(self._credential_id),
            "rawId": _base64url(self._credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": _base64url(client_data),
                "authenticatorData": _base64url(authenticator_data),
                "signature": _base64url(signature),
                "userHandle": self._user_handle,
            },
            "clientExtensionResults": {},
        }
