# supabase_auth

[![CI](https://github.com/supabase/supabase-py/actions/workflows/ci.yml/badge.svg)](https://github.com/supabase/supabase-py/actions/workflows/ci.yml)
[![Python](https://img.shields.io/pypi/pyversions/supabase_auth)](https://pypi.org/project/supabase_auth)
[![Version](https://img.shields.io/pypi/v/supabase_auth?color=%2334D058)](https://pypi.org/project/supabase_auth)

Python client for [Supabase Auth](https://github.com/supabase/auth). Most users
use it through the
[`supabase`](https://github.com/supabase/supabase-py/blob/main/src/supabase/README.md)
package, as `client.auth`.

## Installation

The package needs an HTTP client adapter, for example httpx:

```bash
pip install supabase_auth "supabase_utils[httpx]"
uv add supabase_auth "supabase_utils[httpx]"
```

Use `supabase_utils[aiohttp]` instead to run the async client on aiohttp.

## Differences to the JavaScript client

The API follows
[`@supabase/auth-js`](https://github.com/supabase/supabase-js/tree/master/packages/core/auth-js),
without the browser specific code. Names are snake_case, dates are `datetime`
objects, and errors are raised as subclasses of `AuthError` instead of being
returned next to the data.

## Supabase Service Compatibility

Only the
[latest Supabase Auth release](https://github.com/supabase/auth/releases) is
guaranteed to work. Older releases are supported on a best-effort basis. If you
self-host, upgrade Supabase Auth when you upgrade this SDK.

## Usage

The client takes the URL of the auth service and an HTTP session. Leaving its
context manager, or calling `close()` (`aclose()` on the async client), closes
the session and stops the automatic token refresh.

```python
from httpx import Client
from supabase_auth import SyncSupabaseAuthClient, UserAttributes
from supabase_utils.http.adapters.httpx import HttpxSession

with SyncSupabaseAuthClient(
    "https://<project_ref>.supabase.co/auth/v1",
    HttpxSession(Client()),
    headers={"apikey": "your-publishable-key"},
) as client:
    client.sign_up(email="someone@example.com", password="a-strong-password")
    client.sign_in_with_password(
        email="someone@example.com", password="a-strong-password"
    )

    # Magic link and phone one-time password
    client.sign_in_with_otp(email="someone@example.com")
    client.sign_in_with_otp(phone="+1234567890")

    # OAuth: send the user to the returned URL
    print(client.sign_in_with_oauth(provider="google").url)

    user = client.get_user()
    client.update_user(UserAttributes(data={"name": "John Doe"}))
    client.sign_out()
```

`AsyncSupabaseAuthClient` has the same methods. Create it with an
`AsyncHttpxSession`, use `async with`, and `await` each call:

```python
from httpx import AsyncClient
from supabase_auth import AsyncSupabaseAuthClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

async with AsyncSupabaseAuthClient(
    "https://<project_ref>.supabase.co/auth/v1",
    AsyncHttpxSession(AsyncClient()),
    headers={"apikey": "your-publishable-key"},
) as async_client:
    user = await async_client.get_user()
```

## Multi-factor authentication

```python
from supabase_auth import MFAEnroll

factors = client.mfa.list_factors()
factor = client.mfa.enroll(MFAEnroll.totp(friendly_name="My phone"))

challenge = client.mfa.challenge(factor.id)
client.mfa.verify(factor.id, "123456", challenge.id)
# Or both in one call
client.mfa.challenge_and_verify(factor.id, "123456")

client.mfa.unenroll(factor.id)
```

### Recovery codes

Recovery codes are single-use backup codes that let a user reach `aal2` without
their other factors. They are experimental and must be enabled on the Supabase
Auth server. Generate and regenerate them from an `aal2` session, once the user
has another verified factor.

```python
generated = client.mfa.recovery_codes.generate()
print(generated.codes)  # Shown only this once

status = client.mfa.recovery_codes.get_status()
if status.remaining == 0:
    generated = client.mfa.recovery_codes.regenerate()
```

A user who lost their other factors signs in and verifies one of the codes to
reach `aal2`. Each code works once.

```python
client.mfa.recovery_codes.verify("K4M9-X7QP-2AB8-HT3Z")
```

## Passkeys

The client talks to the server side of the WebAuthn ceremony in Supabase Auth.
The browser runs the rest: pass it the options, and send back the credential
that `PublicKeyCredential.toJSON()` returns.

```python
from supabase_utils.types import JSON

credential: dict[str, JSON] = {}  # From the browser

authentication = client.passkey.start_authentication()
# The browser calls navigator.credentials.get(authentication.options)
response = client.passkey.verify_authentication(
    challenge_id=authentication.challenge_id, credential=credential
)
```

Registering works the same way with `start_registration` and
`verify_registration`. On a server, `admin.passkey` lists and deletes the
passkeys of a user.

## OAuth 2.1 server consent

When your project acts as an OAuth 2.1 server, your consent page receives an
`authorization_id` query parameter. Show the request and send the user to the
returned URL once they decide.

```python
from supabase_auth import OAuthRedirect

details = client.oauth.get_authorization_details("<authorization_id>")
if isinstance(details, OAuthRedirect):
    redirect_url = details.redirect_url  # The user already consented
else:
    print(f"{details.client.name} requests {details.scope}")
    redirect_url = client.oauth.approve_authorization(
        details.authorization_id
    ).redirect_url

for grant in client.oauth.list_grants():
    client.oauth.revoke_grant(grant.client.id)
```
