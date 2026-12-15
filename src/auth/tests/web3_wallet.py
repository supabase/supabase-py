import base64
from datetime import UTC, datetime

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58(data: bytes) -> str:
    number = int.from_bytes(data)
    encoded = ""
    while number:
        number, remainder = divmod(number, 58)
        encoded = BASE58_ALPHABET[remainder] + encoded
    leading_zeros = len(data) - len(data.lstrip(b"\0"))
    return "1" * leading_zeros + encoded


def signed_solana_message(statement: str) -> tuple[str, str]:
    key = Ed25519PrivateKey.generate()
    address = base58(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    issued_at = datetime.now(UTC).isoformat(timespec="seconds")
    message = (
        "localhost wants you to sign in with your Solana account:\n"
        f"{address}\n"
        "\n"
        f"{statement}\n"
        "\n"
        "URI: http://localhost:9999/welcome\n"
        "Version: 1\n"
        f"Issued At: {issued_at}"
    )
    signature = base64.b64encode(key.sign(message.encode())).decode()
    return message, signature
