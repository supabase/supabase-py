# supabase_functions

Python client for
[Supabase Edge Functions](https://supabase.com/docs/guides/functions). Most
users use it through the
[`supabase`](https://github.com/supabase/supabase-py/blob/main/src/supabase/README.md)
package, as `client.functions`.

## Installation

The package needs an HTTP client adapter, for example httpx:

```bash
pip install supabase_functions "supabase_utils[httpx]"
uv add supabase_functions "supabase_utils[httpx]"
```

## Supabase Service Compatibility

Only the
[latest Supabase Edge Runtime release](https://github.com/supabase/edge-runtime/releases)
is guaranteed to work. Older releases are supported on a best-effort basis. If
you self-host, upgrade the Edge Runtime when you upgrade this SDK.

## Usage

The client takes the URL of your functions, the headers to send and an HTTP
session. Send the publishable key in the `apikey` header. For a function that
verifies the caller's JWT, also send `Authorization: Bearer <access token>`.

A `str` body is sent as text and `bytes` as binary data. A dict or a list of
JSON values is sent as JSON, and a pydantic model as `model_dump_json()`
serializes it. `response.json()` decodes a JSON answer.

An error status raises `FunctionsHTTPError`, and a function the relay could not
reach raises `FunctionsRelayError`. Leaving the context manager, or calling
`aclose()` (`close()` on the sync client), closes the session.

```python
from httpx import AsyncClient
from supabase_functions import (
    AsyncFunctionsClient,
    FunctionsHTTPError,
    FunctionsRelayError,
)
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

async with AsyncFunctionsClient(
    "https://<project_ref>.supabase.co/functions/v1",
    AsyncHttpxSession(AsyncClient()),
    headers={"apikey": "your-publishable-key"},
) as functions:
    try:
        response = await functions.invoke(
            "payment-sheet", body={"amount": 1000, "currency": "usd"}
        )
        print(response.json())
    except (FunctionsHTTPError, FunctionsRelayError) as error:
        print(error.status_code, error.message)
```

`SyncFunctionsClient` works the same way with an `HttpxSession` and without
`await`.

## Streaming responses

`invoke_stream()` takes the arguments of `invoke()` and returns the response as
soon as its head arrives, for example for server-sent events. Read the body once
with `iter_text()`, `iter_events()`, `read()` or by iterating over it.

`request_timeout` limits the time between two chunks, not the whole stream. A
total timeout of the HTTP client still applies, such as the 300 seconds of a
default aiohttp `ClientSession`.

```python
from httpx import AsyncClient
from supabase_functions import AsyncFunctionsClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

async with AsyncHttpxSession(AsyncClient()) as session:
    functions = AsyncFunctionsClient(
        "https://<project_ref>.supabase.co/functions/v1",
        session,
        headers={"apikey": "your-publishable-key"},
    )
    async with functions.invoke_stream(
        "chat", body={"prompt": "Hello"}
    ) as response:
        async for event in response.iter_events():
            print(event.event, event.data)
```
