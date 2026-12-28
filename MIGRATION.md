# Migrating from v2 to v3

This guide lists the breaking changes from the last v2 release. The changes that
apply to every package come first, then those of each service.

v3 requires Python 3.12 or newer, where v2 supported 3.11. Raise
`requires-python` (or the Poetry `python` constraint) of your project first, or
the upgrade fails to resolve.

- [Upgrading from an early v2 release](#upgrading-from-an-early-v2-release)
- [Clients and options](#clients-and-options)
- [Renamed names](#renamed-names)
- [Errors](#errors)
- [Timeouts and retries](#timeouts-and-retries)
- [Transport security](#transport-security)
- [Logging](#logging)
- [Database](#database)
- [Auth](#auth)
- [Storage](#storage)
- [Realtime](#realtime)

## Upgrading from an early v2 release

These changes from earlier v2 releases also apply when you upgrade from a
release before them.

- Since 2.8, the default auth flow is PKCE instead of implicit. The redirect
  flows store a code verifier in the session storage of the client, and
  `exchange_code_for_session` needs it later. A server that creates a client per
  request loses the verifier with the client. Give those clients a shared
  `session_storage` and pass the `flow_id` of the `OAuthResponse` to
  `exchange_code_for_session`. `auth=AuthClientOptions(flow_type="implicit")`
  keeps the old flow.
- Since 2.18.1, `supabase` depends on `supabase_auth` and `supabase_functions`
  instead of `gotrue` and `supafunc`. Import from the new names, for example
  `from supabase_auth import OAuthResponse`. A type checker that ignores missing
  imports does not report the old names. Remove `gotrue` and `supafunc` from
  your dependencies too: while they are installed, the old imports still
  resolve, and `except gotrue.errors.AuthApiError` never catches the errors
  `supabase_auth` raises.
- Since 2.21, the rows of the string builder are typed as `JSON` instead of
  `Any`; in v3 they are `dict[str, JSON]`. Validate a row into a model, such as
  `Profile.model_validate(response.data[0])` instead of
  `Profile(**response.data[0])`, or describe the table for
  [typed queries](src/supabase/README.md#typed-queries).
- Since 2.33, the members of `in_()`, `contains()`, `contained_by()` and
  `overlaps()` are `str`, `int`, `float` or `bool`. Convert other values
  yourself: a `UUID` with `str()`, and an aware `datetime` with `isoformat()`.

## Clients and options

### One implementation for `AsyncClient` and `Client`

`AsyncClient` and `Client` are defined in `supabase.client` over a shared base.
The private `_async` and `_sync` modules of `supabase` and `supabase_auth` are
removed, and so are the aliases of the same classes. `supabase.client` only
exports the client classes; import everything else from `supabase`.

| Before                                                           | After                                             |
| ---------------------------------------------------------------- | ------------------------------------------------- |
| `from supabase._async.client import AsyncClient`                 | `from supabase import AsyncClient`                |
| `from supabase._sync.client import Client`                       | `from supabase import Client`                     |
| `from supabase_auth._async.storage import AsyncSupportedStorage` | `from supabase_auth import AsyncSupportedStorage` |
| `from supabase_auth._sync.storage import SyncMemoryStorage`      | `from supabase_auth import SyncMemoryStorage`     |
| `from supabase.client import RetryPolicy`                        | `from supabase import RetryPolicy`                |
| `Client(url, key)`                                               | `create_client(url, key)`                         |
| `AsyncClient(url, key)`                                          | `await create_async_client(url, key)`             |
| `acreate_client(url, key)`                                       | `await create_async_client(url, key)`             |
| `AClient`                                                        | `AsyncClient`                                     |
| `supabase.SupabaseStorageClient`                                 | `storage3.SyncStorageClient`                      |
| `supabase.client.AsyncSupabaseStorageClient`                     | `storage3.AsyncStorageClient`                     |
| `ASupabaseStorageClient`                                         | `storage3.AsyncStorageClient`                     |

The constructors and `create` methods of `AsyncClient` and `Client` take a
required `http_session` after the key, an `HttpxSession` or `AsyncHttpxSession`
that wraps an httpx client. The client does not close it, so the caller closes
it. `create_client` and `create_async_client` instead take an optional httpx
client as `http_session` and wrap it themselves. To keep the class, use
`create`, which restores the session in the session storage like `create_client`
does; the constructor does not.

```python
import httpx
from supabase import Client
from supabase_utils.http.adapters.httpx import HttpxSession

with HttpxSession(httpx.Client()) as session:
    client = Client.create(url, key, session)
    client.from_("countries").select().execute()
```

### Client options are keyword arguments

`ClientOptions`, `AsyncClientOptions`, `SyncClientOptions`, `AClientOptions` and
`supabase.lib.client_options` are removed. `create_client`,
`create_async_client`, the client classes and their `create` methods take
keyword-only arguments. Settings for every service are arguments of their own.
The settings of one service are grouped in an options class, passed in the
argument named after the service.

```python
from supabase import (
    AuthClientOptions,
    PostgrestClientOptions,
    StorageClientOptions,
    create_client,
)

client = create_client(
    url,
    key,
    headers={"x-app": "1"},
    request_timeout=30,
    postgrest=PostgrestClientOptions(schema="private"),
    auth=AuthClientOptions(flow_type="implicit", session_storage=my_storage),
    storage=StorageClientOptions(request_timeout=120),
)
```

| Before                                                         | After                                                              |
| -------------------------------------------------------------- | ------------------------------------------------------------------ |
| `ClientOptions(httpx_client=my_client)`                        | `http_session=my_client`                                           |
| `ClientOptions(headers={"x-app": "1"})`                        | `headers={"x-app": "1"}`                                           |
| `ClientOptions(request_timeout=30)`                            | `request_timeout=30`                                               |
| `ClientOptions(postgrest_client_timeout=30)`                   | `postgrest=PostgrestClientOptions(request_timeout=30)`             |
| `ClientOptions(storage_client_timeout=30)`                     | `storage=StorageClientOptions(request_timeout=30)`                 |
| `ClientOptions(function_client_timeout=30)`                    | `functions=FunctionsClientOptions(request_timeout=30)`             |
| `ClientOptions(schema="private")`                              | `postgrest=PostgrestClientOptions(schema="private")`               |
| `ClientOptions(postgrest_client_retry=False)`                  | `postgrest=PostgrestClientOptions(retry=False)`                    |
| `ClientOptions(auto_refresh_token=False)`                      | `auth=AuthClientOptions(auto_refresh_token=False)`                 |
| `ClientOptions(storage=my_storage)`                            | `auth=AuthClientOptions(session_storage=my_storage)`               |
| `ClientOptions(flow_type="implicit")`                          | `auth=AuthClientOptions(flow_type="implicit")`                     |
| `ClientOptions(persist_session=False)`                         | Leave it out                                                       |
| `ClientOptions(postgrest_options=PostgrestClientOptions(...))` | `postgrest=PostgrestClientOptions(...)`                            |
| `ClientOptions(auth_options=AuthClientOptions(...))`           | `auth=AuthClientOptions(...)`                                      |
| `ClientOptions(storage_options=StorageClientOptions(...))`     | `storage=StorageClientOptions(...)`                                |
| `ClientOptions(functions_options=FunctionsClientOptions(...))` | `functions=FunctionsClientOptions(...)`                            |
| `AsyncClientOptions(realtime={"heartbeat_interval": 30})`      | `realtime=RealtimeClientOptions(heartbeat_interval=30)`            |
| `client.options.headers`                                       | `client.headers`                                                   |
| `options.replace(schema="other")`                              | `postgrest=dataclasses.replace(postgrest_options, schema="other")` |

- `AuthClientOptions.session_storage` was called `storage`, which clashed with
  the storage service. It takes an `AsyncSupportedStorage` for `AsyncClient` and
  a `SyncSupportedStorage` for `Client`. Left out, the session is kept in
  memory.
- `headers` are sent on top of the default `X-Client-Info` header. A header with
  the same name, in any case, still replaces it.
- `client.headers` is a read-only view of the headers sent with every request.
  Its `Authorization` header follows the session. The headers you pass are
  copied, so changing the original dictionary later has no effect.
- The `default_headers` of `client.postgrest`, `client.storage` and
  `client.functions` have no `Authorization` header. It is added to each request
  when it is sent, so clients from `client.schema()` and kept queries send the
  token of the current session.

### Options are frozen dataclasses

The option `TypedDict`s are dataclasses, with the same defaults as before.
Option and parameter dataclasses are frozen and take keyword arguments only.
Setting a field raises `dataclasses.FrozenInstanceError`; build a changed copy
with `dataclasses.replace`.

This covers `PostgrestClientOptions`, `AuthClientOptions`,
`StorageClientOptions`, `FunctionsClientOptions`, `RealtimeClientOptions`,
`realtime.RealtimeChannelOptions`, `realtime.PostgresChangesBinding`, and
`SortBy` and `TransformOptions` of `storage3.types`. The builder methods of
`RealtimeChannelOptions` return a new copy, so chained calls keep working.
`postgres_changes_bindings` and `PostgresChangesBinding.select` are tuples.

The client constructors of `supabase_auth`, `postgrest`, `storage3` and
`supabase_functions` take the URL and the HTTP session positionally and every
other argument by keyword. `headers` is optional and accepts any `Mapping`.

| Before                                                | After                                                   |
| ----------------------------------------------------- | ------------------------------------------------------- |
| `AsyncPostgrestClient(base_url=url, headers=headers)` | `AsyncPostgrestClient(url, session, headers=headers)`   |
| `AsyncStorageClient(url, headers)`                    | `AsyncStorageClient(url, session, headers=headers)`     |
| `AsyncFunctionsClient(url, headers)`                  | `AsyncFunctionsClient(url, session, headers=headers)`   |
| `AsyncGoTrueAdminAPI(url=url, headers=headers)`       | `AsyncSupabaseAuthAdmin(url, session, headers=headers)` |

## Renamed names

### Abbreviations are spelled out

Wire formats do not change. Names that mirror a wire format, such as the JWT
claims on `JWTPayload` and the realtime `ref` and `join_ref`, keep their
spelling. So do acronyms such as `JWT` and `URL`, the PostgREST filter
operators, and Python idioms such as `params` and `kwargs`.

| Package              | Before                                                           | After                                                                                |
| -------------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `realtime`           | `connect_once(hb_interval=..., hb_timeout=...)`                  | `connect_once(heartbeat_interval=..., heartbeat_timeout=...)`                        |
| `realtime`           | `RealtimeClient(ws_connection, hb_interval=..., hb_timeout=...)` | `RealtimeClient(url, token_callback, heartbeat_interval=..., heartbeat_timeout=...)` |
| `realtime`           | `RealtimeClient(url, timeout=...)`, `RealtimeClient.timeout`     | `RealtimeClient(url, request_timeout=...)`, `RealtimeClient.request_timeout`         |
| `realtime`           | `RealtimeClient.hb_interval`                                     | `RealtimeClient.heartbeat_interval`                                                  |
| `realtime`           | `connect_once.ws`                                                | Removed, `connect_once.client` holds the connected `RealtimeClient`                  |
| `realtime`           | `RealtimeClient.channel(topic, params=...)`                      | `RealtimeClient.channel(topic, options=...)`                                         |
| `realtime`           | `RealtimeChannel(socket, topic, params=...)`                     | `RealtimeChannel(socket, topic, options=...)`                                        |
| `realtime`           | `RealtimeChannel.params`                                         | `RealtimeChannel.options`                                                            |
| `realtime`           | `VSN`                                                            | `PROTOCOL_VERSION`                                                                   |
| `supabase`           | `RealtimeClientOptions` keys `hb_interval`, `hb_timeout`         | `heartbeat_interval`, `heartbeat_timeout`                                            |
| `supabase`           | `httpx.create_aclient`, `aiohttp.create_aclient`                 | `httpx.create_async_client`, `aiohttp.create_async_client`                           |
| `supabase_auth`      | `helpers.validate_exp(exp)`                                      | `helpers.validate_expiration(expires_at)`                                            |
| `supabase_auth`      | `admin.get_user_by_id(uid)`                                      | `admin.get_user_by_id(user_id)`                                                      |
| `supabase_auth`      | `admin.update_user_by_id(uid, attributes)`                       | `admin.update_user_by_id(user_id, attributes)`                                       |
| `supabase_functions` | `utils.is_valid_str_arg`                                         | `utils.is_valid_string_argument`                                                     |
| `supabase_utils`     | `Headers.set(key, val)`, `Headers.override(key, val)`            | `Headers.set(key, value)`, `Headers.override(key, value)`                            |
| `supabase_utils`     | `URLQuery.set(key, val)`                                         | `URLQuery.set(key, value)`                                                           |

### Enum members are UPPER_CASE

Their values, which are sent on the wire, do not change.

| Package              | Before                                                   | After                                                    |
| -------------------- | -------------------------------------------------------- | -------------------------------------------------------- |
| `postgrest`          | `CountMethod.exact`, `.planned`, `.estimated`            | `CountMethod.EXACT`, `.PLANNED`, `.ESTIMATED`            |
| `supabase_functions` | `FunctionRegion.Any`, `.UsEast1`, `.ApNortheast1`        | `FunctionRegion.ANY`, `.US_EAST_1`, `.AP_NORTHEAST_1`    |
| `realtime`           | `ChannelEvents.join`, `.presence_state`, `.access_token` | `ChannelEvents.JOIN`, `.PRESENCE_STATE`, `.ACCESS_TOKEN` |
| `realtime`           | `RealtimePostgresChangesListenEvent.All`, `.Insert`      | `RealtimePostgresChangesListenEvent.ALL`, `.INSERT`      |
| `realtime`           | `RealtimeAcknowledgementStatus`                          | Removed, it was not used                                 |

## Errors

### One exception hierarchy

Every exception the packages raise inherits from
`supabase_utils.errors.SupabaseError`, re-exported as `supabase.SupabaseError`,
so `except SupabaseError` catches any failure the SDK reports. The
[error handling](src/supabase/README.md#error-handling) section of the README
describes the hierarchy.

- An invalid argument raises the built-in `ValueError`, or `TypeError` for a
  wrong type. The supabase client raises them instead of `SupabaseException` for
  a missing or invalid URL or key.
- Errors a service answered with inherit from `SupabaseAPIError` and expose the
  HTTP status as `status_code`, next to the `response`.
- A request that fails before a response can be read, because the connection
  failed, it timed out or the HTTP client gave up on a redirect loop, raises
  `supabase.SupabaseTransportError` with the httpx or aiohttp exception as
  `__cause__`. Catch it instead of `httpx.ConnectError` or
  `aiohttp.ClientConnectorError`. The request may still have reached the
  service.
- A send on a lost realtime connection raises `RealtimeNotConnectedError`, with
  the `websockets.ConnectionClosed` or `TimeoutError` that dropped it as
  `__cause__`.
- The auth errors are no longer dataclasses. `str(error)` returns the message
  for every error, and `==` compares identity.

### Error classes end in `Error`

Every error class ends in `Error`, starts with the name of its package and
writes acronyms in capitals. The errors `supabase` re-exports keep their names.
`postgrest` has a `PostgrestError` root that `PostgrestAPIError` inherits from.

| Package              | Before                                        | After                                           |
| -------------------- | --------------------------------------------- | ----------------------------------------------- |
| `supabase`           | `SupabaseException`, `AsyncSupabaseException` | `SupabaseClientError`                           |
| `supabase`           | `SyncSupabaseException`, `ASupabaseException` | `SupabaseClientError`                           |
| `postgrest`          | `APIError`                                    | `PostgrestAPIError`                             |
| `supabase_auth`      | `AuthApiError`                                | `AuthAPIError`                                  |
| `supabase_auth`      | `AuthInvalidJwtError`                         | `AuthInvalidJWTError`                           |
| `supabase_auth`      | `UserDoesntExist`                             | `AuthUserDoesNotExistError`                     |
| `storage3`           | `StorageException`                            | `StorageError`                                  |
| `storage3`           | `StorageApiError`                             | `StorageAPIError`                               |
| `storage3`           | `VectorBucketException(msg)`, `.msg`          | `StorageVectorBucketError(message)`, `.message` |
| `supabase_functions` | `FunctionsHttpError`                          | `FunctionsHTTPError`                            |
| `realtime`           | `NotConnectedError`                           | `RealtimeNotConnectedError`                     |
| `realtime`           | `AuthorizationError`                          | `RealtimeAuthorizationError`                    |

### Status codes and constructors

The `status` attributes are renamed to `status_code`, and the constructors take
it as a keyword argument.

| Package              | Before                                                      | After                                                                                                                                                |
| -------------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `supabase_auth`      | `AuthApiError.status`                                       | `AuthAPIError.status_code`                                                                                                                           |
| `supabase_auth`      | `AuthUnknownError.status`, `AuthUnknownError.data`          | `AuthUnknownError.status_code`, `AuthUnknownError.response.content`, a subclass of `AuthAPIError`                                                    |
| `supabase_auth`      | `AuthImplicitGrantRedirectError(message, details)`          | `AuthImplicitGrantRedirectError(message, error=..., code=...)`. `details` is replaced by `.error` and `.code`                                        |
| `supabase_auth`      | `AuthRetryableError(message, status)`                       | `AuthRetryableError(message, status_code=...)`, a subclass of `AuthAPIError`                                                                         |
| `supabase_auth`      | `AuthWeakPasswordError(message, status, reasons)`           | `AuthWeakPasswordError(message, status_code=..., reasons=...)`, a subclass of `AuthAPIError`                                                         |
| `supabase_auth`      | `CustomAuthError`, `.status` on its subclasses              | Removed. `AuthSessionMissingError` and the other errors the client raises on its own inherit `AuthError` directly and have no status                 |
| `postgrest`          | `APIError(error)`                                           | `PostgrestAPIError(error, status_code=..., response=...)`, with `status_code` and `response` attributes                                              |
| `postgrest`          | `str(error)` was the error dictionary                       | `str(error)` is the error message, `error.json()` is the dictionary                                                                                  |
| `storage3`           | `StorageApiError(message=..., code=..., status=...)`        | `StorageAPIError(message, status_code=..., code=..., response=...)`                                                                                  |
| `storage3`           | `StorageApiError.status`                                    | `StorageAPIError.status_code`, the HTTP status. See below                                                                                            |
| `supabase_functions` | `FunctionsError(message, name, status)`, `.name`, `.status` | `FunctionsError(message)`. Use `type(error).__name__` for the name; the status lives on the response errors                                          |
| `supabase_functions` | `FunctionsHttpError(message, code)`, `.status`              | `FunctionsHTTPError(message, status_code=..., response=...)`, `.status_code`                                                                         |
| `supabase_functions` | `FunctionsRelayError(message, code)`, `.status`             | `FunctionsRelayError(message, status_code=..., response=...)`, `.status_code`                                                                        |
| `realtime`           | `realtime.client.MaxRetriesExceeded`, an `Exception`        | Removed. `RealtimeClient` reconnects on its own                                                                                                      |
| `realtime`           | A failed `subscribe()` raised `Exception`                   | It raises a `RealtimeError`: `RealtimeChannelJoinError`, `RealtimeAuthorizationError`, `RealtimeTimeoutError` or `RealtimeNotConnectedError`         |
| `realtime`           | `AuthorizationError(message)`, never raised                 | `RealtimeAuthorizationError(topic, reason)`, a `RealtimeChannelJoinError` raised when the server rejects the token or the RLS policies deny the join |

Search for error codes matched in `str(error)`, like `"23505" in str(e)`: they
are now always false, and type checkers do not report them. Compare the `code`
of the `PostgrestAPIError` with a `PostgrestErrorCode` instead. Where
`"PGRST116"` caught a `single()` that found no row, call `maybe_single()`, which
resolves to `None`.

```python
from postgrest import PostgrestAPIError, PostgrestErrorCode

try:
    client.table("feeds").insert({"url": "https://example.com/rss"}).execute()
except PostgrestAPIError as error:
    if error.code != PostgrestErrorCode.UNIQUE_VIOLATION:
        raise
```

Search for checks on the `status` of a `StorageApiError`, like
`error.status == 409`. The object and bucket endpoints of storage answer errors
with HTTP 400 and put the status in the body. v2 read `status` from the body,
while `status_code` is the HTTP status, so the same check on `status_code` is
always false for them. Compare the `code` instead, such as `KeyAlreadyExists`,
`AccessDenied`, `NoSuchKey` or `NoSuchBucket`. A resumable upload answers with
the HTTP status and reports a duplicate as `Duplicate`.

```python
from storage3 import StorageAPIError

try:
    client.storage.from_("packages").upload("a.tar.gz", b"data")
except StorageAPIError as error:
    if error.code != "KeyAlreadyExists":
        raise
```

Search for httpx and aiohttp exceptions in `except` clauses, retry conditions
and exception tuples, like `retry_if_exception_type(httpx.RequestError)`. The
SDK raises `SupabaseTransportError` instead, so they no longer match and retries
silently stop.

## Timeouts and retries

### Request timeouts

`request_timeout` is in seconds and limits how long a request may go without
progress. Set it on the client for every service, on the options class of one
service, with `request_timeout()` on a database query, or with the
`request_timeout` argument of `functions.invoke()`. `None`, the default, leaves
the timeout to the HTTP client.

A timed-out request raises `supabase.SupabaseRequestTimeoutError`, a subclass of
`SupabaseTransportError` and of the built-in `TimeoutError`, also for timeouts
configured on the HTTP client. A GET or HEAD request is [retried](#retries)
first, and each retry waits the timeout again.

### Retries

By default, each service retries only requests that read. The global `retry` of
the client applies to auth and edge functions only, so it no longer turns the
database and storage retries off.

```python
from supabase import (
    PostgrestClientOptions,
    RetryPolicy,
    StorageClientOptions,
    create_client,
)

supabase = create_client(
    url,
    key,
    retry=RetryPolicy(max_retries=0),
    postgrest=PostgrestClientOptions(retry=False),
    storage=StorageClientOptions(max_retries=0),
)
```

- **Database:** still retries a GET or HEAD request up to three times on a 503
  or 520, and now also after a timeout. It waits the `Retry-After` of the
  response up to 30 seconds, and otherwise a random duration up to one, two and
  four seconds instead of exactly those.
  `AsyncPostgrestClient(retry_enabled=False)` is
  `AsyncPostgrestClient(retry=False)`, and the same for the sync client.
  `PostgrestRequest.retry` is `None` by default and leaves it to the client. A
  write is never retried, not even with `retry(True)`.
- **Storage:** retries downloads, listings and bucket reads, which it did not
  before, up to twice after a `SupabaseTransportError` or a 408, 429, 500, 502,
  503, 504 or Cloudflare 52x response. A 429 is only retried when its
  `Retry-After` says when. An upload, a move, a removal or another write is sent
  once. Set the count with `StorageClientOptions(max_retries=...)`.
- **Auth and edge functions:** retry a GET or HEAD request as the `RetryPolicy`
  they are given says, from `supabase` or `supabase_utils.http.retry`. Pass it
  as `retry` on the client, on `AuthClientOptions` or `FunctionsClientOptions`,
  or to `functions.invoke()`. `retry=True` or a `RetryPolicy` on
  `functions.invoke()` also retries a `POST`, so the function may run more than
  once.

## Transport security

### Plain `http` URLs need a loopback host

The supabase client raises `ValueError` for a `supabase_url` that is not
`https`, and `RealtimeClient` and `connect_once` for a `ws` or `http` URL,
unless the host is `localhost`, an address in `127.0.0.0/8` or `::1`. Before, a
plain `http` URL sent the API key and the session in clear text to any host.

A name that goes through DNS, like `api.localhost`, is not loopback. For an
emulator (`10.0.2.2`), a LAN address, a Docker service name or a self-hosted
server without TLS, pass `allow_insecure_http=True` to the client, to
`RealtimeClient` or to `connect_once`.

### Redirects to another origin are not followed

A redirect to another scheme, host or port, an upgrade to `https` included, is
handled like any other non-`2xx` response, also with an HTTP client you pass in.
Before, the global headers and the body of a `307` or `308` reached the other
origin. Redirects within the origin are followed as before.

## Logging

Every package logs under the `supabase` logger, so
`logging.getLogger("supabase")` configures all of them.

| Before                                | After                                            |
| ------------------------------------- | ------------------------------------------------ |
| `realtime.client`, `realtime.channel` | `supabase.realtime`, `supabase.realtime.channel` |
| `websockets.client`                   | `supabase.realtime.websockets`                   |
| `supabase_auth.session`               | `supabase.auth`                                  |
| `supabase_utils.http.io`              | `supabase.http`                                  |

`supabase.http` also logs every request at `DEBUG`. Heartbeats are logged at
`DEBUG` instead of `INFO`, and realtime messages and websocket frames are logged
without their payload. See the [logging](src/supabase/README.md#logging) section
of the README.

## Database

### Query builders are immutable

Every builder method returns a new builder and leaves the one it was called on
unchanged, including `not_`, `single`, `maybe_single`, `csv`, `explain`,
`retry`, `request_timeout`, `max_affected` and `strip_nulls`. A builder can be
the base of several queries, and executing one twice sends the same request
twice.

```python
accounts = client.table("items").select("*").eq("account_id", account_id)
first = accounts.in_("id", ["1", "2", "3"]).execute()
second = accounts.in_("id", ["4", "5", "6"]).execute()
```

| Before                                            | After                                                     |
| ------------------------------------------------- | --------------------------------------------------------- |
| `query.eq("id", 1)` followed by `query.execute()` | `query = query.eq("id", 1)` followed by `query.execute()` |
| `query.not_` followed by `query.eq("id", 1)`      | `query.not_.eq("id", 1)`                                  |
| `query.single()` followed by `query.execute()`    | `query.single().execute()`                                |

The builders, `postgrest.request_builder.PostgrestRequest`, and
`supabase_utils.http.request.EmptyRequest` with its subclasses are frozen
dataclasses with keyword-only constructors. The finalized `Request` stays
mutable.

### `update()` and `delete()` require a filter or `all()`

An `update()` or `delete()` without a filter raises `ValueError` before any
request is sent, so a forgotten `eq()` no longer rewrites or wipes a table.
Writing every row on purpose is spelled out with `all()`.

```python
client.table("countries").delete().eq("id", 1).execute()
client.table("countries").delete().all().execute()
```

- Every filter on the table counts, including `match()`, `in_()`, `or_()` and a
  negated filter. A filter on an embedded resource, such as
  `eq("cities.name", "Paris")`, does not, and neither do `order()`, `limit()`,
  `range()` and `max_affected()`.
- `all()` adds nothing to the request, and filters before or after it still
  apply.
- The check runs when the request is sent, so it also covers `select()`,
  `single()`, `maybe_single()`, `csv()` and `explain()` chained after the write.
- `update()` and `delete()` return a `MutationRequestBuilder`, and its
  `select()` a `ReturningMutationRequestBuilder`. `PostgrestRequest` carries the
  state as `filter_required_by`, a `Mutation` member or `None`.

### Writes return no rows until `select()`

`insert()`, `upsert()`, `update()` and `delete()` send `Prefer: return=minimal`,
the default of PostgREST, and `execute()` returns `None`. Chain `select()` to
get the affected rows back. `single()`, `maybe_single()`, `csv()` and
`explain()` of a write come after `select()`. The `returning` parameter and
`ReturnMethod` are removed.

```python
countries = client.table("countries")
countries.insert({"name": "Atlantis"}).execute()
inserted = countries.insert({"name": "Lemuria"}).select("id").execute()
row_ids = [row["id"] for row in inserted.data]
```

| Before                                                  | After                                                     |
| ------------------------------------------------------- | --------------------------------------------------------- |
| `insert(row).execute().data`                            | `insert(row).select().execute().data`                     |
| `insert(row, returning=ReturnMethod.minimal).execute()` | `insert(row).execute()`                                   |
| `update(changes).eq("id", 1).single().execute()`        | `update(changes).eq("id", 1).select().single().execute()` |
| `delete().eq("id", 1).execute().data`                   | `delete().eq("id", 1).select().execute().data`            |
| `if update(changes).eq("id", 1).execute():`             | `if update(changes).eq("id", 1).select().execute().data:` |

Search for checks on the result of a write without `select()`: `if result:` is
now always false and `if result is None:` always true, and type checkers do not
report either by default. A failed write raises, so the check can usually go.

### Counts and `HEAD` requests are methods

`count()` and `head()` replace the `count` and `head` parameters of `select()`,
`insert()`, `upsert()`, `update()`, `delete()` and `rpc()`, also on
`client.rpc()`. `count()` comes last and resolves to a `CountedResponse`, whose
`data` is the result without the count and whose `count` is an `int`. `head()`
resolves to `None`, and `count().head()` to the count alone.

```python
from postgrest import CountMethod

books = client.table("books").select("id", "title").eq("author", "Le Guin")
page = books.range(0, 9).count(CountMethod.EXACT).execute()
total: int = page.count
total_without_rows: int = books.count(CountMethod.EXACT).head().execute()
```

| Before                                                        | After                                                     |
| ------------------------------------------------------------- | --------------------------------------------------------- |
| `select("*", count=CountMethod.exact).execute()`              | `select("*").count(CountMethod.EXACT).execute()`          |
| `select("*", count=CountMethod.exact, head=True).execute()`   | `select("*").count(CountMethod.EXACT).head().execute()`   |
| `select("*", head=True).execute()`                            | `select("*").head().execute()`                            |
| `insert(row, count=CountMethod.exact).execute()`              | `insert(row).count(CountMethod.EXACT).execute()`          |
| `rpc("fn", {}, count=CountMethod.exact, head=True).execute()` | `rpc("fn", {}).count(CountMethod.EXACT).head().execute()` |
| `client.rpc("fn", {"a": 1}, CountMethod.exact)`               | `client.rpc("fn", {"a": 1}).count(CountMethod.EXACT)`     |
| `client.rpc("fn", {"a": 1}, None, True)`                      | `client.rpc("fn", {"a": 1}).head()`                       |

- A response without a count, such as the unknown total of a `planned` count,
  raises `PostgrestAPIError`.
- `APIResponse`, `SingleAPIResponse`, `TextAPIResponse` and `RPCResponse` no
  longer have a `count`. `RPCCountRequestBuilder` is `CountRequestBuilder`.
- A function call with `head()` sends its arguments as query parameters and
  raises `ValueError` for a list or dict argument. Use `count()` without
  `head()` instead. A `read_only` call with such an argument is sent as a
  `POST`.

### The string builder uses the names of the typed API

The string builder of `from_()` and `rpc()` names each concept as the typed API
does, with one enum per concept. The old parameter and method names still work
until v4, with a `DeprecationWarning`. The renamed enums are not kept.

| Before                                         | After                                                                              |
| ---------------------------------------------- | ---------------------------------------------------------------------------------- |
| `rpc("fn", params={"a": 1}, get=True)`         | `rpc("fn", arguments={"a": 1}, read_only=True)`                                    |
| `order("name", nullsfirst=True)`               | `order("name", nulls_first=True)`                                                  |
| `order("name", foreign_table="cities")`        | `order("name", referenced_table="cities")`                                         |
| `limit(10, foreign_table="cities")`            | `limit(10, referenced_table="cities")`                                             |
| `limit(size=10)`, `offset(size=10)`            | `limit(count=10)`, `offset(count=10)`                                              |
| `range(0, 9, "cities")`                        | `range(0, 9, referenced_table="cities")`                                           |
| `or_("id.eq.1,id.eq.2", reference_table="c")`  | `or_("id.eq.1,id.eq.2", referenced_table="c")`                                     |
| `cs()`, `cd()`, `ov()`                         | `contains()`, `contained_by()`, `overlaps()`                                       |
| `sl()`, `sr()`, `nxl()`, `nxr()`, `adj()`      | `range_lt()`, `range_gt()`, `range_gte()`, `range_lte()`, `range_adjacent()`       |
| `fts()`, `plfts()`, `phfts()`, `wfts()`        | `text_search()`, with `type=` for the last three                                   |
| `Filters.CS`, `Filters.SL`, `Filters.LIKE_ALL` | `FilterOperator.CONTAINS`, `FilterOperator.RANGE_LT`, `FilterOperator.LIKE_ALL_OF` |
| `ResponseShape`, `ResponseShape.PLAN`          | `ResultShape`, `ResultShape.EXPLAIN`                                               |

- `range()` and `or_()` take `referenced_table` as a keyword argument.
- `text_search()` is available on every builder with filters, including those of
  `update()`, `delete()` and `rpc()`. It takes `type`, a `TextSearchType`
  member, and `config` as keyword arguments instead of an `options` dictionary.
  An unknown type raises `ValueError` instead of falling back to `fts`.
- `filter()` takes the operator as `FilterOperator | str`. A string still works
  for operators `FilterOperator` does not list, such as `plfts`.

| Before                                                                  | After                                                                        |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `text_search("content", "cat", {"type": "plain", "config": "english"})` | `text_search("content", "cat", type=TextSearchType.PLAIN, config="english")` |
| `text_search("content", "cat", {"type": "phrase"})`                     | `text_search("content", "cat", type=TextSearchType.PHRASE)`                  |
| `text_search("content", "cat", {"type": "web_search"})`                 | `text_search("content", "cat", type=TextSearchType.WEB_SEARCH)`              |

### Response types

- `rpc(...).execute()` returns an `RPCResponse`, also exported from `supabase`
  as `PostgrestRPCResponse`. Its `data` is typed as `JSON` and holds whatever
  the function returned: a list of rows, an object, a scalar, or `None` for no
  body. A function returning a scalar or a single row used to raise `APIError`
  with code `"200"`. Indexing `data` as a list needs an
  `isinstance(res.data, list)` check to type check.
- `csv()`, on a table or an RPC, returns a `TextAPIResponse`, whose `data` is
  the body as a `str`. It used to be in `APIResponse.data`, typed as a list of
  rows. `rpc(...).csv()` returns the same builder as on a table, so filters and
  modifiers go before `csv()`.
- `maybe_single()` on more than one row raises `PostgrestAPIError` with code
  `PGRST116`, `PostgrestErrorCode.NOT_EXACTLY_ONE_ROW`, as `single()` does,
  instead of `"406"`. On a write it asks PostgREST for a single object, so the
  server rolls back a write that affects more than one row. A write that affects
  no row resolves to `None`.
- `rpc(...).maybe_single().execute()` returns an `RPCResponse` or `None`. Rows
  are counted by the `Content-Range` header, so a function returning an array,
  such as `int[]`, resolves to the whole array instead of raising.

```python
from postgrest import CountMethod

response = (
    client.table("cities").select("*").csv().count(CountMethod.EXACT).execute()
)
csv_text: str = response.data
row_count: int = response.count
```

### Filter values

A `datetime` filter value is sent as ISO 8601 with its offset, like
`2024-01-01T12:00:00+01:00`, instead of `str(value)`, which PostgREST read in
the database time zone. A naive `datetime` is taken as UTC. `date` and `time`
values are unchanged. This applies to every filter, including the members of
`in_()` and of an array.

The members of an array sent by `contains()`, `contained_by()`, `overlaps()` or
as an RPC query argument are rendered as any other filter value: a boolean as
`true` instead of `True`, and a `dict` or `list` as compact JSON.

### Request internals

- `single()`, `csv()` and `explain()` set the `shape` field of
  `PostgrestRequest`, a `ResultShape` member, instead of the `Accept` header, so
  `request.headers` of a builder no longer contains `Accept`.
- `strip_nulls()` followed by `csv()` or `explain()` raises `ValueError` when
  the second method is called instead of when the request is sent.
- `postgrest.RequestMethod` and `storage3.types.RequestMethod` are removed. Use
  `supabase_utils.http.request.HTTPRequestMethod`.

### `auth()` is `set_auth()` and `set_auth_with_password()`

`auth(token, username=..., password=...)` of the PostgREST client is split in
two. Both change the client in place and return `None`, so call them on their
own line.

```python skip
client.auth(token).from_("countries").select("*").execute()
client.auth(None, username="user", password="secret")
```

```python skip
client.set_auth(token)
client.from_("countries").select("*").execute()
client.set_auth_with_password("user", "secret")
```

On the supabase client, replace `client.postgrest.auth(token)` on a client
created per request with `with_token(token)` on one shared client. It sends the
token to every service and shares the connections of the first client. The
client it returns has no `auth`, so call `auth` on the shared client.

```python
user_client = client.with_token(access_token)
user_client.table("feeds").select("*").execute()
```

## Auth

### Auth clients take an HTTP session

| Before                                        | After                                                                             |
| --------------------------------------------- | --------------------------------------------------------------------------------- |
| `AsyncGoTrueClient(url=url, headers=headers)` | `AsyncSupabaseAuthClient(url, AsyncHttpxSession(AsyncClient()), headers=headers)` |
| `SyncGoTrueClient(url=url, headers=headers)`  | `SyncSupabaseAuthClient(url, HttpxSession(Client()), headers=headers)`            |

The URL and the HTTP session are positional and required. `AsyncHttpxSession`
and `HttpxSession` are in `supabase_utils.http.adapters.httpx` and wrap an httpx
client.

### Standalone auth clients use PKCE

`AsyncSupabaseAuthClient` and `SyncSupabaseAuthClient` default to the PKCE flow,
like the supabase client. The redirect flows store a code verifier in the
`storage` of the client, which is in memory by default, and the callback needs
it. A callback handled by another client instance or after a restart needs a
shared `storage`, as described in
[Upgrading from an early v2 release](#upgrading-from-an-early-v2-release), with
its own `storage_key` per user, as described in
[Session storage](#session-storage). Pass `flow_type="implicit"` to keep the
implicit flow.

### The admin API is `auth_admin`

The auth client has no `admin`. The admin client is `auth_admin` on the supabase
client. It always sends the API key, so a sign-in on the same client does not
change it.

| Before                           | After                            |
| -------------------------------- | -------------------------------- |
| `client.auth.admin.list_users()` | `client.auth_admin.list_users()` |

### Sign-in methods take keyword arguments

The sign-in methods take keyword arguments instead of a dictionary of
credentials. An email address or a phone number picks the variant, and the
options that were nested under `options` are arguments of their own.

```python skip
client.auth.sign_up(
    {
        "email": "someone@example.com",
        "password": "a-strong-password",
        "options": {"data": {"name": "Ada"}},
    }
)
client.auth.sign_in_with_oauth(
    {"provider": "github", "options": {"redirect_to": url}}
)
client.auth.verify_otp(
    {"phone": "+1234567890", "token": "123456", "type": "sms"}
)
```

```python
client.auth.sign_up(
    email="someone@example.com",
    password="a-strong-password",
    data={"name": "Ada"},
)
client.auth.sign_in_with_oauth(provider="github", redirect_to=url)
client.auth.verify_otp(phone="+1234567890", token="123456", type="sms")
```

- This covers `sign_up`, `sign_in_with_password`, `sign_in_with_otp`,
  `sign_in_with_id_token`, `sign_in_with_oauth`, `sign_in_with_sso`,
  `sign_in_anonymously`, `link_identity`, `resend`, `verify_otp`,
  `reset_password_for_email` and `exchange_code_for_session`.
- `exchange_code_for_session({"auth_code": code, "redirect_to": url})` is
  `exchange_code_for_session(code, redirect_to=url)`, and `CodeExchangeParams`
  is removed. Leave out an empty `code_verifier`: v2 read the stored verifier in
  its place, v3 sends it and the auth service rejects it.
- The redirect URL is `redirect_to` everywhere. `email_redirect_to` of
  `sign_up`, `sign_in_with_otp`, `resend` and `update_user` is renamed.
- `sign_in_with_sso` always returns the URL, so `skip_http_redirect` is removed.
- The credential and parameter `TypedDict`s, such as
  `SignInWithPasswordCredentials`, `VerifyOtpParams`, `SignOutOptions` and their
  `...Options` types, are removed. Declare your own model where you used one as
  a type. `supabase_auth.Provider` still types the OAuth provider.
- `admin.mfa.delete_factor` takes `user_id` and `factor_id` as keyword
  arguments. `admin.delete_user` takes `user_id`, and `should_soft_delete` as a
  keyword argument.

### State changes are objects

`on_auth_state_change` callbacks take one `AuthStateChange` instead of an event
string and a session. `AuthChangeEvent` is a `StrEnum`, so its members still
compare equal to the old strings. `AuthChangeEventMFA` and the never emitted
`USER_DELETED` event are removed.

| Before                                                    | After                                             |
| --------------------------------------------------------- | ------------------------------------------------- |
| `client.on_auth_state_change(lambda event, session: ...)` | `client.on_auth_state_change(lambda change: ...)` |
| `event == "SIGNED_IN"`                                    | `change.event is AuthChangeEvent.SIGNED_IN`       |
| `session`                                                 | `change.session`                                  |

- The returned `Subscription` is a context manager.
- Every new listener first receives `INITIAL_SESSION` before
  `on_auth_state_change` returns. Call `initialize()` first to have a persisted
  session recovered by then.
- `SIGNED_OUT` carries `change.sign_out_reason`: `USER_INITIATED` after
  `sign_out()`, `SESSION_EXPIRED` when the refresh token was rejected, and
  `SESSION_MISSING` when the stored session could not be read.
- A refresh rejected with a 4xx other than 429 removes the session and notifies
  `SIGNED_OUT` before raising. A network error, a timeout, a 429 or a 5xx keeps
  the session; auto refresh retries it later.
- `AuthRetryableError` is raised for every 429 and 5xx response and keeps the
  `code` the service sent.
- `ErrorCode` is a `StrEnum`. `AuthError.code` is a member for known codes and
  the plain string otherwise, so `error.code == "weak_password"` still works.
- `sign_in_with_oauth`, `sign_in_with_otp`, `sign_in_with_sso`, and a `sign_up`
  or `verify_otp` that returns no session keep the current session.

### `sign_out` follows the scope

- `sign_out("local")` removes the local session before the request, so the
  device is signed out even when the request fails. The error is still raised.
- An answer that the user is gone, or for `"local"` that the session is gone,
  counts as success.
- `sign_out("others")` raises `AuthSessionMissingError` without a session.
- An invalid scope raises `ValueError`.

### Session storage

`persist_session` is removed from the auth clients and the client options. It
never had an effect. To keep the session only in memory, leave the storage out.
Each client then gets its own memory storage, so clients created per request do
not share a session.

`storage_key` was ignored and now takes effect. It is the key the session is
stored under, a `str`. Set it on `AuthClientOptions` or the auth client to keep
clients that share a storage apart. Leave it out to keep reading sessions saved
under the default `supabase.auth.token`. PKCE code verifiers are stored under
`<storage_key>-flow-<flow id>-code-verifier`, and the list of pending flows
under `<storage_key>-flows-code-verifier`. A v2 verifier under
`<storage_key>-code-verifier` is still used when no flow is pending.

### Admin `list_users()` returns a page

`admin.list_users()` returns a `UserList` with the `users`, `next_page`,
`last_page` and `total`. `iter_users()` on the sync client and `aiter_users()`
on the async client go through every user one page at a time.

| Before                             | After                                      |
| ---------------------------------- | ------------------------------------------ |
| `users = admin.list_users()`       | `users = admin.list_users().users`         |
| `users = await admin.list_users()` | `users = (await admin.list_users()).users` |

```python
from supabase_auth import SyncSupabaseAuthAdmin


def print_emails(admin: SyncSupabaseAuthAdmin) -> None:
    for user in admin.iter_users(per_page=100):
        print(user.email)
```

### Ids are `UUID`s and timestamps are `datetime`s

The ids the auth service sends as UUIDs are `uuid.UUID` instead of `str`. A
`UUID` never equals a `str`, so a comparison with a string id is always `False`.

| Before                               | After                     |
| ------------------------------------ | ------------------------- |
| `row.owner_id == uuid.UUID(user.id)` | `row.owner_id == user.id` |
| `user.id == "<id>"`                  | `str(user.id) == "<id>"`  |

- The `UUID` fields are `User.id`, `UserIdentity.identity_id` and `user_id`,
  `Factor.id`, the `id` of the MFA enroll, unenroll, challenge and admin delete
  factor responses, `OAuthClient.client_id`, the `id` of
  `OAuthAuthorizationClient` and `OAuthAuthorizationUser`, `SSOProvider.id` and
  `CustomOAuthProvider.id`.
- `UserIdentity.id` and the JWT claims, like `sub` and `session_id`, stay `str`.
- The methods that take one of these ids accept a `UUID` or a `str`.
- `User.deleted_at`, `User.banned_until`, `OAuthClient.created_at` and
  `OAuthClient.updated_at` are `datetime` instead of `str`.
- `json.dumps` rejects a `UUID`, so convert an id with `str(user.id)` before it
  leaves your code as JSON, such as in the arguments of a task queue like
  Celery.

## Storage

### `list()` is the cursor-paged listing

`list()` calls `POST /object/list-v2` instead of the legacy `POST /object/list`,
and `list_v2()` is removed. The `path` parameter of `list()` is now `prefix`,
the only positional parameter. `list()` needs Supabase Storage v1.19.0 or newer;
on the platform, a project whose storage schema predates list-v2 gets a
`StorageAPIError` with the code `FeatureNotEnabled`.

| Before                                             | After                                                |
| -------------------------------------------------- | ---------------------------------------------------- |
| `list_v2(prefix="photos/")`                        | `list("photos/")`                                    |
| `list("photos")`                                   | `list("photos/", with_delimiter=True)`               |
| `list(path="photos")`                              | `list("photos/", with_delimiter=True)`               |
| `list("photos", search="cat")`                     | `list("photos/cat", with_delimiter=True)`            |
| `list("photos", limit=50, offset=50)`              | `list("photos/", limit=50, cursor=page.next_cursor)` |
| `list("photos", sortBy=SortByType(column="name"))` | `list("photos/", sort_by=SortBy(column="name"))`     |
| `list_v2(sort_by={"column": "created_at"})`        | `list(sort_by=SortBy(column="created_at"))`          |
| `SortByV2`                                         | `SortBy`                                             |
| `SearchV2Body`                                     | `ListBody`                                           |
| `SearchV2Result`                                   | `ListResult`                                         |
| `SearchV2Object`                                   | `ListObject`                                         |
| `SearchV2Folder`                                   | `ListFolder`                                         |
| `ListFileObject`                                   | `ListObject` and `ListFolder`                        |

A page holds `ListObject`s and, with `with_delimiter=True`, `ListFolder`s. Names
are full keys: `photos/cat.png` instead of `cat.png`, and `photos/2024/` instead
of `2024`. Without `with_delimiter=True`, `list()` returns every object at every
depth below the prefix and no folders.

```python
from storage3 import SortBy

bucket = client.storage.from_("photos")
sort_by = SortBy(column="created_at")
page = bucket.list("2024/", with_delimiter=True, sort_by=sort_by)
for folder in page.folders:
    print(folder.name)
for object in page.objects:
    print(object.name, object.metadata)
while page.has_next:
    page = bucket.list(
        "2024/", with_delimiter=True, sort_by=sort_by, cursor=page.next_cursor
    )
```

What the legacy endpoint offered and `list()` does not:

- **Case-insensitive prefix matching.** `list("avatars/john")` no longer matches
  `avatars/John.png`.
- **`offset` paging.** Pass the `next_cursor` of the previous page with the same
  arguments instead.
- **`search`.** Append it to the prefix.
- **Sorting by `last_accessed_at`.** `SortBy` takes `name`, `created_at` or
  `updated_at`. Sort a page by `ListObject.last_accessed_at` locally. Before
  Supabase Storage v1.27.0, `last_accessed_at` and `created_at` are `None`.

### Upload options are keyword arguments

The options of `upload()`, `update()` and `upload_to_signed_url()` replace
`file_options` and are keyword-only. `upsert` takes a `bool` and is sent as the
`x-upsert` header; a string raises `TypeError`. `update()` no longer takes
`upsert`, which never had an effect there.

| Before                                                             | After                                                         |
| ------------------------------------------------------------------ | ------------------------------------------------------------- |
| `upload(path, file, {"content-type": "image/png"})`                | `upload(path, file, content_type="image/png")`                |
| `upload(path, file, file_options={"upsert": "true"})`              | `upload(path, file, upsert=True)`                             |
| `upload_to_signed_url(path, token, file, {"cache-control": "60"})` | `upload_to_signed_url(path, token, file, cache_control="60")` |
| `create_signed_upload_url(path, options={"upsert": "true"})`       | `create_signed_upload_url(path, upsert=True)`                 |
| `update(path, file, file_options={"upsert": "true"})`              | `update(path, file)`                                          |

`content_type` and `cache_control` no longer default to
`text/plain;charset=UTF-8` and `3600` on the client. Without them, the storage
service decides, which stores a file as `application/octet-stream` with
`no-cache`. Pass them to keep the old behavior.

`upload()`, `update()`, `upload_to_signed_url()` and `copy()` return an
`UploadResponse` with `id`, `path` within the bucket, `full_path` prefixed with
the bucket name, and `version`. `response.Key` is `response.full_path`.

### Vector and analytics buckets

Analytics buckets use the verbs of file and vector buckets. The options of the
vector `list_buckets()`, `list_indexes()` and `list()`, and of `query()` after
`top_k`, are keyword-only. The response models name their fields in snake_case.

| Before                                       | After                                                    |
| -------------------------------------------- | -------------------------------------------------------- |
| `analytics().create(name)`                   | `analytics().create_bucket(name)`                        |
| `analytics().list(limit, offset)`            | `analytics().list_buckets(limit=..., offset=...)`        |
| `analytics().delete(name)`                   | `analytics().delete_bucket(name)`                        |
| `AnalyticsBucketDeleteResponse`              | `MessageResponse`                                        |
| `vectors.list_buckets("photos-", 10)`        | `vectors.list_buckets(prefix="photos-", max_results=10)` |
| `bucket.list_indexes(token)`                 | `bucket.list_indexes(next_token=token)`                  |
| `index.list(10, token)`                      | `index.list(max_results=10, next_token=token)`           |
| `index.get("a", "b")`                        | `index.get(["a", "b"])`                                  |
| `index.query(vector, 5, {"genre": "news"})`  | `index.query(vector, 5, filter={"genre": "news"})`       |
| `index.query(vector, topK=5)`                | `index.query(vector, top_k=5)`                           |
| `page.hasNext`, `page.nextCursor`            | `page.has_next`, `page.next_cursor`                      |
| `response.nextToken`                         | `response.next_token`                                    |
| `item.indexName`                             | `item.index_name`                                        |
| `response.vectorBucket`                      | `response.vector_bucket`                                 |
| `response.vectorBuckets`                     | `response.vector_buckets`                                |
| `bucket.vectorBucketName`                    | `bucket.bucket_name`                                     |
| `bucket.creationTime`                        | `bucket.creation_time`                                   |
| `bucket.encryptionConfiguration`             | `bucket.encryption_configuration`                        |
| `encryption.kmsKeyArn`, `encryption.sseType` | `encryption.kms_key_arn`, `encryption.sse_type`          |
| `message.statusCode`                         | `message.status_code`                                    |

- `get_bucket` and `get_index` return `None` only when the bucket or index does
  not exist. Any other error raises `StorageAPIError`.
- `vectors().bucket_pages()`, `from_(bucket).index_pages()` and
  `index(name).pages()` iterate over every page.

### Removed parameters and types

- `AsyncStorageClient` and `SyncStorageClient` no longer take the ignored
  `timeout`: `SyncStorageClient(url, headers, timeout=20)` is
  `SyncStorageClient(url, session, headers=headers, request_timeout=20)`.
- The unused `storage3.types.SearchV2Options` and `storage3.types.UploadData`
  are removed.

## Realtime

### Channels yield messages instead of calling callbacks

`AsyncClient` has no `channel()` and `remove_channel()`; call them on
`client.realtime`. A channel has no `on_postgres_changes()`, `on_broadcast()` or
other `on_*` methods, and `subscribe()` takes no callback. Declare what the
channel listens to in `RealtimeChannelOptions`, then read its messages in a
task.

| Before                                                        | After                                                                            |
| ------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `client.channel(topic)`                                       | `client.realtime.channel(topic, options)`                                        |
| `channel.on_postgres_changes(event, table=..., callback=...)` | `RealtimeChannelOptions().postgres_changes(event, table=...)`                    |
| `channel.on_broadcast(event, callback)`                       | `channel.broadcasts(event)`                                                      |
| `await channel.subscribe(lambda status, error: ...)`          | `await channel.subscribe()`, which raises a `RealtimeError` when it fails        |
| `await client.remove_channel(channel)`                        | `await channel.unsubscribe()` or `await client.realtime.remove_channel(channel)` |

```python
from realtime import (
    PostgresChangesMessage,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)
from supabase import create_async_client

async_client = await create_async_client(url, key)
options = (
    RealtimeChannelOptions()
    .postgres_changes(RealtimePostgresChangesListenEvent.INSERT, table="feeds")
    .wait_for_postgres_changes()
)
channel = async_client.realtime.channel("feeds", options)
await channel.subscribe()
async for message in channel.messages():
    if isinstance(message, PostgresChangesMessage):
        print(message.payload.record)
```

### Clients connect on the first subscribe

`RealtimeClient` takes the realtime URL and a token callback instead of an open
connection. It connects on the first `subscribe()` or on `connect()`, and its
channels share the connection.

- The connection closes `disconnect_on_empty_channels_after` seconds after the
  last channel is removed, twice `heartbeat_interval` by default. Pass `0` to
  close it at once.
- `close()` is `aclose()`, so `contextlib.aclosing(client)` works. It closes the
  connection and leaves the channels unsubscribed. Subscribing again opens a new
  connection.
- Queued messages, like the close message of `unsubscribe()`, can still be read
  from `channel.messages()` after the connection is closed. Reading past them
  raises `RealtimeNotConnectedError`.
- `unsubscribe()` on a channel that is not joined removes it without sending a
  leave message.
- `AsyncClient.realtime` returns the same `RealtimeClient` every time, closed by
  `AsyncClient.aclose()` and when the `AsyncClient` exits. It used to return a
  new `connect_once` with its own connection.
- `connect_once` keeps its client in `connect_once.client`. The `websocket`,
  `listen_task` and `heartbeat_task` attributes are removed.

### Clients reconnect and join their channels again

`RealtimeClient` reconnects when its connection drops, until `aclose()` or its
last channel is removed. Each wait is random between 0 and a backoff that
doubles from 1 to 30 seconds, without an attempt limit. Joined channels are
joined again with their options and the current access token. The server drops
the presence of a channel with its connection, so call `track()` again on a
`ChannelStateChange` to `JOINED`.

`automatically_reconnect`, `exponential_delay` and `MaxRetriesExceeded` are
removed.

```python skip
await automatically_reconnect(url, get_token, handler, max_retries=3)
```

```python
from realtime import ChannelStateChange, ChannelStates, RealtimeClient

channel = RealtimeClient(url).channel("room")
await channel.subscribe()
async for message in channel.messages():
    if isinstance(message, ChannelStateChange):
        lost = message.state == ChannelStates.ERRORED
        print("connection lost" if lost else "joined again")
```

- `channel.messages()` no longer raises the `websockets.ConnectionClosed` or
  `TimeoutError` that dropped the connection. It yields a `ChannelStateChange`
  to `ERRORED` with that error, then one to `JOINED`, and keeps going.
- When the server rejects the new join for good, for example with a
  `RealtimeAuthorizationError`, the channel closes and `channel.messages()`
  raises that error. A rejected token is first retried once with a fresh one.
- `RealtimeClient.is_connected` is removed. Use `client.connection_state`,
  `client.connection_states()` and `client.heartbeats()`.
- A heartbeat the server replies to with an error drops the connection, like one
  it does not reply to.

### Heartbeats, timeouts and queues

- `heartbeat_interval` is no longer raised to 15 seconds. Pass 15 or more to
  keep the old timing. `heartbeat_interval` and `heartbeat_timeout` are `float`
  seconds and must be positive, or `ValueError` is raised.
- `subscribe()`, `unsubscribe()`, `track()`, `untrack()` and an acknowledged
  `send_broadcast()` raise `RealtimeTimeoutError`, also a `TimeoutError`, when
  the server does not reply within `request_timeout` seconds, 10 by default,
  instead of waiting forever. A join that times out is left.
- Each `messages()` iterator keeps at most `max_queued_messages` unread
  messages, 1000 by default, dropping the oldest with a warning.
- Pass `request_timeout` and `max_queued_messages` to `connect_once`,
  `RealtimeClient` or `RealtimeClientOptions`. Every argument of `connect_once`
  and `RealtimeClient` after `token_callback` is keyword-only.

### Broadcasts need a joined channel

`send_broadcast()` raises `RealtimeChannelNotJoinedError` without sending when
the channel is not joined. With `ack=True`, it raises
`RealtimePushRejectedError` when the server rejects the broadcast. To broadcast
without subscribing, call `http_send()`.

`http_send()` no longer takes `timeout`; the client `request_timeout` or an
`asyncio.timeout()` bounds it. It uses the `http_session` of the client and
raises `RealtimeAPIError` or `RealtimeTimeoutError` instead of
`RealtimeHTTPError`. Its payload is a JSON object or bytes. A `RealtimeClient`
created without the `supabase` client needs `http_session` and an `apikey`
header for it.

### Presence events have their own listener

`channel.messages()` no longer yields `PresenceJoin` and `PresenceLeave`. Call
`channel.presence_events()` before `subscribe()`; it yields `PresenceJoin`,
`PresenceLeave` and the new `PresenceSync`. A listener turns presence on, so
`RealtimeChannelOptions.presence(enabled=True)` is only needed to read
`presence_state()` without one.

```python skip
options = RealtimeChannelOptions().presence(enabled=True)
async with client.channel("room", options) as channel:
    async for message in channel.messages():
        if isinstance(message, PresenceJoin):
            print(message.new_presences)
```

```python
from realtime import PresenceJoin, RealtimeClient

channel = RealtimeClient(url).channel("room")
events = channel.presence_events()
async with channel:
    async for event in events:
        if isinstance(event, PresenceJoin):
            print(event.new_presences)
```

- `track()`, `untrack()` and `send_presence()` return `None`. They raise
  `RealtimeChannelNotJoinedError` when the channel is not joined,
  `RealtimePushRejectedError` when the server replies with an error, and
  `RealtimeChannelClosedError` when the channel closes first.
- `presence_state()` returns a copy, and `unsubscribe()` clears the presence
  state and yields a `PresenceLeave` for every key.
- `PresenceOpts`, `PresenceEvents`, `PresenceDiff`,
  `RealtimePresenceJoinPayload`, `RealtimePresenceLeavePayload` and
  `RealtimePresenceListenEvents` are removed.

### Postgres changes have a flat payload

The payload of a `PostgresChangesMessage` is a `PostgresChangesPayload` with the
change at its top level. `PostgresChangesData` is removed. `record` is `None`
for a delete and `old_record` is `None` for an insert.

| Before                                                 | After                                                                     |
| ------------------------------------------------------ | ------------------------------------------------------------------------- |
| `payload["data"]["record"]`                            | `message.payload.record`                                                  |
| `payload["data"]["old_record"]`                        | `message.payload.old_record`                                              |
| `payload["data"]["type"]`                              | `message.payload.event`                                                   |
| `payload["data"]["schema"]`                            | `message.payload.schema_`                                                 |
| `payload["data"]["table"]`                             | `message.payload.table`                                                   |
| `payload["data"]["columns"]`                           | `message.payload.columns`                                                 |
| `payload["data"]["commit_timestamp"]`, a `str`         | `message.payload.commit_timestamp`, a timezone-aware `datetime`           |
| `payload["data"]["errors"]`, a `str`, a list or `None` | `message.payload.errors`, a `list[str]` that is empty when there are none |
| `payload["ids"]`                                       | `message.payload.ids`                                                     |
