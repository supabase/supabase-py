from collections.abc import Callable
from dataclasses import dataclass, field
from time import time
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from httpx import AsyncClient, ConnectTimeout, MockTransport, Request, Response
from jwt import encode
from jwt.algorithms import ECAlgorithm, OKPAlgorithm, RSAAlgorithm
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.http.errors import SupabaseTransportError
from supabase_utils.http.retry import RetryPolicy

from supabase_auth import AsyncSupabaseAuthClient
from supabase_auth.errors import AuthApiError, AuthInvalidJwtError

from .conftest import base64url_segment

PAYLOAD = base64url_segment({"sub": "user", "exp": 9999999999})
USER: dict[str, object] = {
    "id": "11111111-1111-1111-1111-111111111111",
    "aud": "authenticated",
    "user_metadata": {},
    "app_metadata": {},
    "created_at": "2024-01-01T00:00:00Z",
}

EC_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_EC_KEY = ec.generate_private_key(ec.SECP256R1())
P384_KEY = ec.generate_private_key(ec.SECP384R1())
OTHER_P384_KEY = ec.generate_private_key(ec.SECP384R1())
P521_KEY = ec.generate_private_key(ec.SECP521R1())
OTHER_P521_KEY = ec.generate_private_key(ec.SECP521R1())
RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ED25519_KEY = ed25519.Ed25519PrivateKey.generate()


def ec_jwk(
    kid: str, key: ec.EllipticCurvePrivateKey = EC_KEY, **extra: object
) -> dict[str, Any]:
    jwk = ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**jwk, "kid": kid, **extra}


def rsa_jwk(kid: str) -> dict[str, Any]:
    return {**RSAAlgorithm.to_jwk(RSA_KEY.public_key(), as_dict=True), "kid": kid}


def ed25519_jwk(kid: str) -> dict[str, Any]:
    jwk = OKPAlgorithm.to_jwk(ED25519_KEY.public_key(), as_dict=True)
    return {**jwk, "kid": kid, "alg": "Ed25519"}


def claims(**extra: object) -> dict[str, object]:
    return {"sub": "user", "exp": int(time()) + 3600, **extra}


def token(
    key: ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey | str = EC_KEY,
    algorithm: str = "ES256",
    kid: str | None = "key",
    payload: dict[str, object] | None = None,
) -> str:
    headers = {"kid": kid} if kid else None
    return encode(payload or claims(), key, algorithm=algorithm, headers=headers)


def ed25519_token(alg: str = "Ed25519") -> str:
    signing_input = (
        f"{base64url_segment({'alg': alg, 'kid': 'key'})}.{base64url_segment(claims())}"
    )
    signature = ED25519_KEY.sign(signing_input.encode())
    return f"{signing_input}.{base64url_segment(signature)}"


@dataclass
class Server:
    jwks: Callable[[], Response] = field(
        default_factory=lambda: lambda: Response(200, json={"keys": [ec_jwk("key")]})
    )
    user: Callable[[], Response] = field(
        default_factory=lambda: lambda: Response(200, json=USER)
    )
    requests: list[str] = field(default_factory=list)

    def handle(self, request: Request) -> Response:
        self.requests.append(request.url.path)
        if request.url.path == "/.well-known/jwks.json":
            return self.jwks()
        if request.url.path == "/user":
            return self.user()
        return Response(500)

    def client(self, retry: RetryPolicy | None = None) -> AsyncSupabaseAuthClient:
        return AsyncSupabaseAuthClient(
            url="http://localhost",
            http_session=AsyncHttpxSession(
                client=AsyncClient(transport=MockTransport(self.handle))
            ),
            auto_refresh_token=False,
            retry=retry,
        )


def jwks(*keys: dict[str, Any]) -> Callable[[], Response]:
    return lambda: Response(200, json={"keys": list(keys)})


@pytest.mark.parametrize(
    "token",
    [
        "opaque-token",
        f"{base64url_segment({'typ': 'JWT'})}.not-json.sig",
        "é.é.é",
    ],
    ids=["opaque", "payload-not-json", "non-ascii"],
)
async def test_get_claims_raises_auth_error_for_malformed_jwt(token: str) -> None:
    server = Server()

    with pytest.raises(AuthInvalidJwtError, match=r"Invalid JWT structure"):
        await server.client().get_claims(token)

    assert server.requests == []


@pytest.mark.parametrize(
    ("jwt", "jwk"),
    [
        (token(EC_KEY, "ES256"), ec_jwk("key")),
        (token(P384_KEY, "ES384"), ec_jwk("key", P384_KEY)),
        (token(P521_KEY, "ES512"), ec_jwk("key", P521_KEY)),
        (token(RSA_KEY, "RS256"), rsa_jwk("key")),
        (ed25519_token("EdDSA"), ed25519_jwk("key")),
        (ed25519_token("Ed25519"), ed25519_jwk("key")),
    ],
    ids=["ES256", "ES384", "ES512", "RS256", "EdDSA", "Ed25519"],
)
async def test_get_claims_verifies_asymmetric_tokens_locally(
    jwt: str, jwk: dict[str, Any]
) -> None:
    server = Server(jwks=jwks(jwk))

    response = await server.client().get_claims(jwt)

    assert response is not None
    assert response.claims.sub == "user"
    assert server.requests == ["/.well-known/jwks.json"]


@pytest.mark.parametrize(
    ("jwt", "jwk"),
    [
        (token(EC_KEY, "ES256"), rsa_jwk("key")),
        (token(P521_KEY, "ES512"), ec_jwk("key", P384_KEY)),
        (token(P384_KEY, "ES384"), ec_jwk("key", P521_KEY)),
    ],
    ids=["ES256-RSA", "ES512-P-384", "ES384-P-521"],
)
async def test_get_claims_rejects_a_header_alg_that_does_not_name_the_jwk_algorithm(
    jwt: str, jwk: dict[str, Any]
) -> None:
    server = Server(jwks=jwks(jwk))

    with pytest.raises(AuthInvalidJwtError, match="Invalid JWT signature"):
        await server.client().get_claims(jwt)

    assert "/user" not in server.requests


@pytest.mark.parametrize(
    ("jwt", "jwk"),
    [
        (token(OTHER_EC_KEY, "ES256"), ec_jwk("key")),
        (token(OTHER_P384_KEY, "ES384"), ec_jwk("key", P384_KEY)),
        (token(OTHER_P521_KEY, "ES512"), ec_jwk("key", P521_KEY)),
    ],
    ids=["ES256", "ES384", "ES512"],
)
async def test_get_claims_rejects_an_invalid_signature(
    jwt: str, jwk: dict[str, Any]
) -> None:
    server = Server(jwks=jwks(jwk))

    with pytest.raises(AuthInvalidJwtError, match="Invalid JWT signature"):
        await server.client().get_claims(jwt)

    assert "/user" not in server.requests


@pytest.mark.parametrize(
    "jwt",
    [
        token("a-shared-secret-of-at-least-32-bytes", "HS256"),
        token(kid=None),
        token(RSA_KEY, "PS256"),
        f"{base64url_segment({'kid': 'key'})}.{PAYLOAD}.sig",
    ],
    ids=["HS256", "no-kid", "unsupported-alg", "no-alg"],
)
async def test_get_claims_falls_back_to_get_user_without_fetching_jwks(
    jwt: str,
) -> None:
    server = Server()

    response = await server.client().get_claims(jwt)

    assert response is not None
    assert server.requests == ["/user"]


@pytest.mark.parametrize(
    "keys",
    [
        [],
        [ec_jwk("other")],
        [{"kty": "EC", "crv": "secp256k1", "kid": "key", "x": "AA", "y": "AA"}],
        [{"kty": "unknown", "kid": "key"}],
        [{"kty": "EC", "crv": "P-256", "kid": "key"}],
        [{"kty": "EC", "crv": "P-256", "kid": "key", "x": "AA", "y": "AA"}],
    ],
    ids=[
        "empty",
        "unknown-kid",
        "unsupported-crv",
        "kty",
        "missing-coordinates",
        "point-not-on-curve",
    ],
)
async def test_get_claims_falls_back_to_get_user_when_no_key_binds(
    keys: list[dict[str, Any]],
) -> None:
    server = Server(jwks=jwks(*keys))

    response = await server.client().get_claims(token())

    assert response is not None
    assert response.claims.sub == "user"
    assert server.requests == ["/.well-known/jwks.json", "/user"]


@pytest.mark.parametrize(
    ("jwt", "jwk"),
    [
        (token(EC_KEY, "ES256"), ec_jwk("key", alg="ES384")),
        (token(P384_KEY, "ES384"), ec_jwk("key", P384_KEY, alg="ES512")),
        (token(P521_KEY, "ES512"), ec_jwk("key", P521_KEY, alg="ES256")),
    ],
    ids=["P-256-ES384", "P-384-ES512", "P-521-ES256"],
)
async def test_get_claims_falls_back_to_get_user_when_jwk_alg_and_crv_disagree(
    jwt: str, jwk: dict[str, Any]
) -> None:
    server = Server(jwks=jwks(jwk))

    response = await server.client().get_claims(jwt)

    assert response is not None
    assert server.requests == ["/.well-known/jwks.json", "/user"]


async def test_get_claims_surfaces_the_get_user_error_on_fallback() -> None:
    server = Server(
        user=lambda: Response(
            403, json={"code": 403, "error_code": "bad_jwt", "msg": "invalid JWT"}
        )
    )

    with pytest.raises(AuthApiError):
        await server.client().get_claims(
            token("a-shared-secret-of-at-least-32-bytes", "HS256")
        )


async def test_get_claims_surfaces_a_failed_jwks_download() -> None:
    server = Server(jwks=lambda: Response(500, json={"msg": "down"}))

    with pytest.raises(AuthApiError):
        await server.client().get_claims(token())

    assert server.requests == ["/.well-known/jwks.json"]


async def test_get_claims_rejects_expired_tokens() -> None:
    server = Server()

    with pytest.raises(AuthInvalidJwtError, match="JWT has expired"):
        await server.client().get_claims(token(payload=claims(exp=int(time()) - 10)))

    assert server.requests == []


async def test_get_claims_allow_expired_still_verifies_the_signature() -> None:
    server = Server()
    expired = claims(exp=int(time()) - 10)
    client = server.client()

    response = await client.get_claims(token(payload=expired), allow_expired=True)

    assert response is not None
    assert response.claims.exp == expired["exp"]
    with pytest.raises(AuthInvalidJwtError, match="Invalid JWT signature"):
        await client.get_claims(
            token(OTHER_EC_KEY, payload=expired), allow_expired=True
        )


async def test_get_claims_rejects_tokens_that_are_not_yet_valid() -> None:
    server = Server()

    with pytest.raises(AuthInvalidJwtError, match="JWT is not yet valid"):
        await server.client().get_claims(
            token(payload=claims(nbf=int(time()) + 60)), allow_expired=True
        )


async def test_get_claims_refetches_jwks_for_a_rotated_key() -> None:
    keys = [ec_jwk("old")]
    server = Server(jwks=lambda: Response(200, json={"keys": keys}))
    client = server.client()
    await client.get_claims(token(kid="old"))

    keys.append(ec_jwk("key"))
    response = await client.get_claims(token())

    assert response is not None
    assert server.requests == ["/.well-known/jwks.json", "/.well-known/jwks.json"]
    assert client._jwks_refetch_wait == 0


async def test_get_claims_backs_off_forced_jwks_refetches() -> None:
    server = Server()
    client = server.client()
    await client.get_claims(token())
    server.requests.clear()

    await client.get_claims(token(kid="unknown"))
    await client.get_claims(token(kid="unknown"))

    assert server.requests == ["/.well-known/jwks.json", "/user", "/user"]
    assert client._jwks_refetch_wait == 1

    client._jwks_refetch_blocked_until = 0
    await client.get_claims(token(kid="unknown"))
    assert client._jwks_refetch_wait == 2

    for _ in range(5):
        client._jwks_refetch_blocked_until = 0
        await client.get_claims(token(kid="unknown"))
    assert client._jwks_refetch_wait == 16


async def test_get_claims_backs_off_after_a_failed_forced_refetch() -> None:
    responses = [Response(200, json={"keys": [ec_jwk("key")]})]
    server = Server(
        jwks=lambda: responses.pop(0) if responses else Response(503, json={})
    )
    client = server.client()
    await client.get_claims(token())

    with pytest.raises(AuthApiError):
        await client.get_claims(token(kid="unknown"))

    assert client._jwks_refetch_wait == 1
    assert client._jwks.keys[0].kid == "key"
    response = await client.get_claims(token(kid="unknown"))
    assert response is not None
    assert server.requests[-1] == "/user"


async def test_get_claims_backs_off_after_a_forced_refetch_times_out() -> None:
    responses = [Response(200, json={"keys": [ec_jwk("key")]})]

    def jwks_or_timeout() -> Response:
        if responses:
            return responses.pop(0)
        raise ConnectTimeout("timed out")

    server = Server(jwks=jwks_or_timeout)
    client = server.client(RetryPolicy(max_retries=0))
    await client.get_claims(token())

    with pytest.raises(SupabaseTransportError):
        await client.get_claims(token(kid="unknown"))

    assert client._jwks_refetch_wait == 1
    response = await client.get_claims(token(kid="unknown"))
    assert response is not None
    assert server.requests[-2:] == ["/.well-known/jwks.json", "/user"]
