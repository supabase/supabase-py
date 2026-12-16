# postgrest

[PostgREST](https://postgrest.org) client for Python.

## Installation

Needs Python 3.12 or newer and an HTTP client adapter, such as httpx:

```sh
uv add postgrest "supabase_utils[httpx]"
# or
pip install postgrest "supabase_utils[httpx]"
```

## Supabase Service Compatibility

Only the
[latest PostgREST release](https://github.com/PostgREST/postgrest/releases) is
guaranteed to work. Older releases are supported on a best-effort basis. If you
self-host, upgrade PostgREST when you upgrade this package.

## Usage

The client takes the URL of PostgREST and the HTTP session to send requests
with. Leaving the context manager, or calling `aclose()` (`close()` on the sync
client), closes the session:

```python
import asyncio

from httpx import AsyncClient
from postgrest import AsyncPostgrestClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession


async def main() -> None:
    async with AsyncPostgrestClient(
        "http://127.0.0.1:54321/rest/v1", AsyncHttpxSession(AsyncClient())
    ) as client:
        response = await client.from_("countries").select("*").execute()
        print(response.data)


asyncio.run(main())
```

`SyncPostgrestClient` with an `HttpxSession` works the same way without `await`.
The examples below use the async `client`.

### Insert, select, update and delete

```python
countries = client.from_("countries")
await countries.insert({"name": "Việt Nam", "capital": "Hà Nội"}).execute()
response = await countries.select("id", "name").execute()
await countries.update({"capital": "Hà Nội"}).eq("name", "Việt Nam").execute()
await countries.delete().eq("name", "Việt Nam").execute()
```

A write returns no rows unless `select()` asks for them, and `count()` adds the
number of rows a query matches:

```python
countries = client.from_("countries")
inserted = await countries.insert({"name": "Lào"}).select("id").execute()
page = await countries.select("name").range(0, 9).count().execute()
total: int = page.count
```

An update or delete without a filter raises `ValueError` before anything is
sent. Call `all()` to affect every row on purpose:

```python
await client.from_("countries").update({"visited": False}).all().execute()
```

### Reuse a query

Builder methods return a new query and leave the original unchanged, so one base
query can branch into several requests:

```python
asian = client.from_("countries").select("id", "name").eq("continent", "Asia")
large = await asian.gte("population", 100_000_000).execute()
small = await asian.lt("population", 1_000_000).execute()
```

### Call a database function

```python
await client.rpc("foobar", {"arg1": "value1", "arg2": "value2"}).execute()
```

### Handle errors

A failed request raises `PostgrestAPIError`. Compare its `code` with a
`PostgrestErrorCode`, or with the string of a code it does not name:

```python
from postgrest import PostgrestAPIError, PostgrestErrorCode

try:
    await client.from_("countries").insert({"name": "Lào"}).execute()
except PostgrestAPIError as error:
    if error.code != PostgrestErrorCode.UNIQUE_VIOLATION:
        raise
```

## OpenTelemetry

With `postgrest[opentelemetry]` installed, each call records a client span and
an `http.client.request.duration` measurement under the `supabase.postgrest`
scope, once your app configures an OpenTelemetry tracer or meter provider. They
carry the operation and the table or function of the call. The `url.full` of the
span keeps only the values of `select`, `order`, `limit` and `offset`, and
redacts every query value of a function call. The span covers the retries of the
call, and the trace context that the `supabase` client propagates names it as
the parent.

## Local development

The tests run against the local Supabase stack of the repository, which
`make start-infra` starts. Its PostgREST listens on
<http://127.0.0.1:23321/rest/v1>, and the tables of the tests are in the
`postgrest_tests` schema.
