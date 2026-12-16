# Migrating from v2 to v3

## Projects on v2 releases before 2.19

This guide starts from the last v2 release. Two changes from earlier v2 releases
also apply when you upgrade from a release before them.

- Since 2.19, `supabase` depends on `supabase_auth` and `supabase_functions`
  instead of `gotrue` and `supafunc`. Import from the new names, for example
  `from supabase_auth import OAuthResponse` instead of
  `from gotrue import OAuthResponse`. A type checker that ignores missing
  imports does not report the old names.
- Since 2.8, the default auth flow is PKCE instead of implicit.
  `sign_in_with_oauth` and the other redirect flows store a code verifier in the
  session storage of the client, and `exchange_code_for_session` needs it later.
  A server that creates a client per request and returns the sign-in URL loses
  the verifier with the client. Keep the client and its storage until the
  exchange, or pass `auth=AuthClientOptions(flow_type="implicit")` to keep the
  old flow.

## Spelled out abbreviations in public names

Abbreviated and contracted public names are spelled out. Wire formats do not
change.

| Package              | Before                                                           | After                                                                                |
| -------------------- | ---------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `realtime`           | `connect_once(hb_interval=..., hb_timeout=...)`                  | `connect_once(heartbeat_interval=..., heartbeat_timeout=...)`                        |
| `realtime`           | `RealtimeClient(ws_connection, hb_interval=..., hb_timeout=...)` | `RealtimeClient(url, token_callback, heartbeat_interval=..., heartbeat_timeout=...)` |
| `realtime`           | `RealtimeClient.hb_interval`                                     | `RealtimeClient.heartbeat_interval`                                                  |
| `realtime`           | `connect_once.ws`                                                | Removed, `connect_once.client` holds the connected `RealtimeClient`                  |
| `realtime`           | `RealtimeClient.channel(topic, params=...)`                      | `RealtimeClient.channel(topic, options=...)`                                         |
| `realtime`           | `RealtimeChannel(socket, topic, params=...)`                     | `RealtimeChannel(socket, topic, options=...)`                                        |
| `realtime`           | `RealtimeChannel.params`                                         | `RealtimeChannel.options`                                                            |
| `realtime`           | `VSN`                                                            | `PROTOCOL_VERSION`                                                                   |
| `supabase`           | `RealtimeClientOptions` keys `hb_interval`, `hb_timeout`         | `heartbeat_interval`, `heartbeat_timeout`                                            |
| `supabase`           | `AClient`                                                        | `AsyncClient`                                                                        |
| `supabase`           | `ASupabaseException`                                             | `SupabaseClientError`                                                                |
| `supabase`           | `ASupabaseStorageClient`                                         | `storage3.AsyncStorageClient`                                                        |
| `supabase`           | `httpx.create_aclient`, `aiohttp.create_aclient`                 | `httpx.create_async_client`, `aiohttp.create_async_client`                           |
| `supabase_auth`      | `UserDoesntExist`                                                | `AuthUserDoesNotExistError`                                                          |
| `supabase_auth`      | `helpers.validate_exp(exp)`                                      | `helpers.validate_expiration(expires_at)`                                            |
| `supabase_auth`      | `admin.get_user_by_id(uid)`                                      | `admin.get_user_by_id(user_id)`                                                      |
| `supabase_auth`      | `admin.update_user_by_id(uid, attributes)`                       | `admin.update_user_by_id(user_id, attributes)`                                       |
| `storage3`           | `VectorBucketException(msg)`, `.msg`                             | `StorageVectorBucketError(message)`, `.message`                                      |
| `supabase_functions` | `utils.is_valid_str_arg`                                         | `utils.is_valid_string_argument`                                                     |
| `supabase_utils`     | `Headers.set(key, val)`, `Headers.override(key, val)`            | `Headers.set(key, value)`, `Headers.override(key, value)`                            |
| `supabase_utils`     | `URLQuery.set(key, val)`                                         | `URLQuery.set(key, value)`                                                           |

Names that mirror a wire format keep their wire spelling, for example the JWT
claims on `JWTPayload` and the realtime `ref` and `join_ref` message fields.
Acronyms such as `JWT`, `MFA`, `OTP`, `SSO` and `URL`, the PostgREST filter
operators, and Python idioms such as `params` and `kwargs` are unchanged.

## Enum members are UPPER_CASE

Enum members follow the Python convention and are UPPER_CASE. Their values,
which are sent on the wire, do not change.

| Package              | Before                                                   | After                                                    |
| -------------------- | -------------------------------------------------------- | -------------------------------------------------------- |
| `postgrest`          | `CountMethod.exact`, `.planned`, `.estimated`            | `CountMethod.EXACT`, `.PLANNED`, `.ESTIMATED`            |
| `supabase_functions` | `FunctionRegion.Any`, `.UsEast1`, `.ApNortheast1`        | `FunctionRegion.ANY`, `.US_EAST_1`, `.AP_NORTHEAST_1`    |
| `realtime`           | `ChannelEvents.join`, `.presence_state`, `.access_token` | `ChannelEvents.JOIN`, `.PRESENCE_STATE`, `.ACCESS_TOKEN` |
| `realtime`           | `RealtimePostgresChangesListenEvent.All`, `.Insert`      | `RealtimePostgresChangesListenEvent.ALL`, `.INSERT`      |
| `realtime`           | `RealtimeAcknowledgementStatus`                          | Removed, it was not used                                 |

## Error classes end in `Error`

Every error class ends in `Error`, starts with the name of its package and
writes acronyms in capitals. The errors `supabase` re-exports keep their names.

| Package              | Before                  | After                        |
| -------------------- | ----------------------- | ---------------------------- |
| `supabase`           | `SupabaseException`     | `SupabaseClientError`        |
| `postgrest`          | `APIError`              | `PostgrestAPIError`          |
| `supabase_auth`      | `AuthApiError`          | `AuthAPIError`               |
| `supabase_auth`      | `AuthInvalidJwtError`   | `AuthInvalidJWTError`        |
| `supabase_auth`      | `UserDoesntExist`       | `AuthUserDoesNotExistError`  |
| `storage3`           | `StorageException`      | `StorageError`               |
| `storage3`           | `StorageApiError`       | `StorageAPIError`            |
| `storage3`           | `VectorBucketException` | `StorageVectorBucketError`   |
| `supabase_functions` | `FunctionsHttpError`    | `FunctionsHTTPError`         |
| `realtime`           | `NotConnectedError`     | `RealtimeNotConnectedError`  |
| `realtime`           | `AuthorizationError`    | `RealtimeAuthorizationError` |

`postgrest` has a `PostgrestError` root, like the other packages, that
`PostgrestAPIError` inherits from.

## Storage `upsert` is a `bool`

`upsert` is a keyword argument that takes a `bool`. It is sent as the `x-upsert`
header. Passing a string raises `TypeError`.

| Before                                                       | After                                         |
| ------------------------------------------------------------ | --------------------------------------------- |
| `upload(path, file, file_options={"upsert": "true"})`        | `upload(path, file, upsert=True)`             |
| `create_signed_upload_url(path, options={"upsert": "true"})` | `create_signed_upload_url(path, upsert=True)` |
| `update(path, file, file_options={"upsert": "true"})`        | `update(path, file)`                          |

`update()` no longer takes `upsert`. It never sent the header, so the option had
no effect.

## Storage upload and vector options are keyword-only

The options of `upload()`, `update()` and `upload_to_signed_url()` replace
`file_options` and are keyword-only, as in `resumable_upload()`. So are the
options of the vector `list_buckets()`, `list_indexes()` and `list()`, and of
`query()` after `top_k`. `list_buckets()` and `list_indexes()` took them in
different orders.

| Before                                                             | After                                                         |
| ------------------------------------------------------------------ | ------------------------------------------------------------- |
| `upload(path, file, {"content-type": "image/png"})`                | `upload(path, file, content_type="image/png")`                |
| `upload_to_signed_url(path, token, file, {"cache-control": "60"})` | `upload_to_signed_url(path, token, file, cache_control="60")` |
| `vectors.list_buckets("photos-", 10)`                              | `vectors.list_buckets(prefix="photos-", max_results=10)`      |
| `bucket.list_indexes(token)`                                       | `bucket.list_indexes(next_token=token)`                       |
| `index.list(10, token)`                                            | `index.list(max_results=10, next_token=token)`                |
| `index.query(vector, 5, {"genre": "news"})`                        | `index.query(vector, 5, filter={"genre": "news"})`            |

## Storage `UploadResponse` has `id`, `path`, `full_path` and `version`

`upload()`, `update()`, `upload_to_signed_url()` and `copy()` return an
`UploadResponse` with the object `id`, its `path` within the bucket, its
`full_path` prefixed with the bucket name, and its `version`. The `Key` field is
removed.

| Before         | After                |
| -------------- | -------------------- |
| `response.Key` | `response.full_path` |

## Storage response fields are snake_case

The storage response models name their fields in snake_case, and
`VectorIndexScope.query()` takes `top_k`.

| Before                                       | After                                           |
| -------------------------------------------- | ----------------------------------------------- |
| `page.hasNext`, `page.nextCursor`            | `page.has_next`, `page.next_cursor`             |
| `response.nextToken`                         | `response.next_token`                           |
| `item.indexName`                             | `item.index_name`                               |
| `response.vectorBucket`                      | `response.vector_bucket`                        |
| `response.vectorBuckets`                     | `response.vector_buckets`                       |
| `bucket.vectorBucketName`                    | `bucket.bucket_name`                            |
| `bucket.creationTime`                        | `bucket.creation_time`                          |
| `bucket.encryptionConfiguration`             | `bucket.encryption_configuration`               |
| `encryption.kmsKeyArn`, `encryption.sseType` | `encryption.kms_key_arn`, `encryption.sse_type` |
| `message.statusCode`                         | `message.status_code`                           |
| `index.query(vector, topK=5)`                | `index.query(vector, top_k=5)`                  |

## Storage `list()` is the cursor-paged listing

The legacy `POST /object/list` endpoint is gone. `list()` now calls
`POST /object/list-v2`, which `list_v2()` used to call, and `list_v2()` is
removed. The listing types lose their version number. `ListBody` reuses the name
of the removed legacy request body, with the shape of the former `SearchV2Body`.

| Before                                             | After                                                |
| -------------------------------------------------- | ---------------------------------------------------- |
| `list_v2(prefix="photos/")`                        | `list("photos/")`                                    |
| `list("photos")`                                   | `list("photos/", with_delimiter=True)`               |
| `list("photos", search="cat")`                     | `list("photos/cat", with_delimiter=True)`            |
| `list("photos", limit=50, offset=50)`              | `list("photos/", limit=50, cursor=page.next_cursor)` |
| `list("photos", sortBy=SortByType(column="name"))` | `list("photos/", sort_by=SortBy(column="name"))`     |
| `SortByV2`                                         | `SortBy`                                             |
| `SearchV2Body`                                     | `ListBody`                                           |
| `SearchV2Result`                                   | `ListResult`                                         |
| `SearchV2Object`                                   | `ListObject`                                         |
| `SearchV2Folder`                                   | `ListFolder`                                         |
| `ListFileObject`                                   | `ListObject` and `ListFolder`                        |

`prefix` is the first positional parameter; the other parameters are
keyword-only. `list()` needs Supabase Storage v1.19.0 or newer. On the Supabase
platform, a project whose storage schema predates list-v2 gets a
`StorageAPIError` with the code `FeatureNotEnabled`.

A page holds the objects as `ListObject`s and, with `with_delimiter=True`, the
folders as `ListFolder`s. The legacy endpoint returned folders as rows with a
null `id`, `created_at`, `updated_at` and `metadata`, which `list()` rejected as
invalid objects. Names are full keys: `photos/cat.png` instead of `cat.png`, and
a folder is `photos/2024/` instead of `2024`. Without `with_delimiter=True`,
`list()` returns every object at every depth below the prefix and no folders.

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

- **Case-insensitive prefix matching.** The legacy endpoint lowercased both the
  prefix and the key. `list()` compares byte by byte, so `list("avatars/john")`
  no longer matches `avatars/John.png`.
- **`offset` paging.** Page with the `next_cursor` of the previous page, sent
  together with the same arguments as the first page.
- **`search`.** The legacy endpoint appended it to the prefix and matched the
  result as a prefix, so pass the joined prefix instead. The only difference is
  the case sensitivity above.
- **Sorting by `last_accessed_at`.** `SortBy` takes `name`, `created_at` or
  `updated_at`. Each `ListObject` still has `last_accessed_at`, so a page can be
  sorted by it locally. Releases before Supabase Storage v1.27.0 send neither
  `last_accessed_at` nor `created_at` for objects, so both are `None` there.
- **Old storage servers.** `POST /object/list-v2` first shipped in Supabase
  Storage v1.19.0. Older self-hosted servers cannot be listed.

## Storage vector and analytics buckets match file buckets

Analytics buckets use the verbs of file and vector buckets, and `delete_bucket`
returns the `MessageResponse` of file buckets. The vector `get()` takes the keys
as a list, as `delete()` does.

| Before                            | After                                             |
| --------------------------------- | ------------------------------------------------- |
| `analytics().create(name)`        | `analytics().create_bucket(name)`                 |
| `analytics().list(limit, offset)` | `analytics().list_buckets(limit=..., offset=...)` |
| `analytics().delete(name)`        | `analytics().delete_bucket(name)`                 |
| `AnalyticsBucketDeleteResponse`   | `MessageResponse`                                 |
| `index(name).get("a", "b")`       | `index(name).get(["a", "b"])`                     |

Vector `get_bucket` and `get_index` return `None` only when the bucket or the
index does not exist. Any other error, such as an expired token, raises
`StorageAPIError` instead of returning `None`.

`vectors().bucket_pages()`, `from_(bucket).index_pages()` and
`index(name).pages()` iterate over every page, following `next_token`.

## One implementation for `AsyncClient` and `Client`

`AsyncClient` and `Client` are defined in `supabase.client` over a shared base.
The `supabase._async` and `supabase._sync` modules are removed, and so are the
extra names that pointed at the same classes.

| Before                                            | After                                                 |
| ------------------------------------------------- | ----------------------------------------------------- |
| `from supabase._async.client import AsyncClient`  | `from supabase import AsyncClient`                    |
| `from supabase._sync.client import Client`        | `from supabase import Client`                         |
| `acreate_client(url, key)`                        | `await create_async_client(url, key)`                 |
| `AsyncSupabaseException`, `SyncSupabaseException` | `SupabaseClientError`                                 |
| `supabase.SupabaseStorageClient`                  | `storage3.SyncStorageClient`                          |
| `supabase.client.AsyncSupabaseStorageClient`      | `storage3.AsyncStorageClient`                         |
| `client.rpc("fn", {"a": 1}, CountMethod.exact)`   | `client.rpc("fn", {"a": 1}).count(CountMethod.EXACT)` |
| `client.rpc("fn", {"a": 1}, None, True)`          | `client.rpc("fn", {"a": 1}).head()`                   |
| `client.rpc("fn", {"a": 1}, get=True)`            | `client.rpc("fn", {"a": 1}, read_only=True)`          |

The `supabase_auth._async` and `supabase_auth._sync` modules are removed as
well. Import their classes from `supabase_auth`.

| Before                                                           | After                                                                             |
| ---------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `from supabase_auth._async.storage import AsyncSupportedStorage` | `from supabase_auth import AsyncSupportedStorage`                                 |
| `from supabase_auth._sync.storage import SyncMemoryStorage`      | `from supabase_auth import SyncMemoryStorage`                                     |
| `AsyncGoTrueClient(url=url, headers=headers)`                    | `AsyncSupabaseAuthClient(url, AsyncHttpxSession(AsyncClient()), headers=headers)` |
| `SyncGoTrueClient(url=url, headers=headers)`                     | `SyncSupabaseAuthClient(url, HttpxSession(Client()), headers=headers)`            |

The renamed clients take the URL and an HTTP session as positional arguments,
where `http_client` was optional before. `AsyncHttpxSession` and `HttpxSession`
are in `supabase_utils.http.adapters.httpx` and wrap an httpx client.

`rpc` takes the name of the function, its `arguments` and the keyword argument
`read_only`, like `PostgrestClient.rpc`. `params` and `get` still work until v4,
with a `DeprecationWarning`. See
[PostgREST counts and `HEAD` requests are methods](#postgrest-counts-and-head-requests-are-methods).

`SupabaseClientError` is one class, so `except SupabaseClientError` also catches
errors raised by `AsyncClient`.

`supabase.client` only exports the client classes. Import the errors,
`RetryPolicy`, `PostgrestAPIResponse`, `PostgrestRPCResponse` and `__version__`
from `supabase` instead.

| Before                                          | After                                      |
| ----------------------------------------------- | ------------------------------------------ |
| `from supabase.client import AuthApiError`      | `from supabase import AuthAPIError`        |
| `from supabase.client import SupabaseException` | `from supabase import SupabaseClientError` |
| `from supabase.client import RetryPolicy`       | `from supabase import RetryPolicy`         |

## Client options are keyword arguments

`ClientOptions`, `AsyncClientOptions`, their v2 names `SyncClientOptions` and
`AClientOptions`, and the `supabase.lib.client_options` module are removed.
`create_client`, `create_async_client`, `Client`, `AsyncClient` and their
`create` methods take the settings as keyword-only arguments. Settings that
apply to every service are arguments of their own. The settings of one service
are grouped in an options class, passed in the argument named after the service.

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
| `ClientOptions(auto_refresh_token=False)`                      | `auth=AuthClientOptions(auto_refresh_token=False)`                 |
| `ClientOptions(storage=my_storage)`                            | `auth=AuthClientOptions(session_storage=my_storage)`               |
| `ClientOptions(flow_type="implicit")`                          | `auth=AuthClientOptions(flow_type="implicit")`                     |
| `ClientOptions(persist_session=False)`                         | Leave it out                                                       |
| `ClientOptions(postgrest_options=PostgrestClientOptions(...))` | `postgrest=PostgrestClientOptions(...)`                            |
| `ClientOptions(auth_options=AuthClientOptions(...))`           | `auth=AuthClientOptions(...)`                                      |
| `ClientOptions(postgrest_client_retry=False)`                  | `postgrest=PostgrestClientOptions(retry=False)`                    |
| `ClientOptions(storage_options=StorageClientOptions(...))`     | `storage=StorageClientOptions(...)`                                |
| `ClientOptions(functions_options=FunctionsClientOptions(...))` | `functions=FunctionsClientOptions(...)`                            |
| `AsyncClientOptions(realtime=RealtimeClientOptions(...))`      | `realtime=RealtimeClientOptions(...)`                              |
| `client.options.headers`                                       | `client.headers`                                                   |
| `options.replace(schema="other")`                              | `postgrest=dataclasses.replace(postgrest_options, schema="other")` |

`request_timeout` limits how long a request may go without progress, as
described in [Request timeouts](#request-timeouts).

`AuthClientOptions.session_storage` takes an `AsyncSupportedStorage` for
`AsyncClient` and a `SyncSupportedStorage` for `Client`. It used to be called
`storage`, which clashed with the storage service. Left out, the session is kept
in memory.

`persist_session` is removed. It was never passed on to the session manager, so
it had no effect. To keep the session only in memory, leave `session_storage`
out.

`headers` are sent on top of the default `X-Client-Info` header instead of
replacing it. A header you pass with the same name, in any case, still replaces
the default one.

`client.headers` is a read-only view of the headers sent with every request. Its
`Authorization` header follows the session. The headers you pass are copied, so
changing the original dictionary later has no effect.

`PostgrestClientOptions`, `AuthClientOptions`, `StorageClientOptions` and
`FunctionsClientOptions` take keyword arguments only.

## Options are dataclasses instead of dictionaries

The remaining option `TypedDict`s are dataclasses. Fields you leave out use the
same defaults as before.

| Package    | Before                                                       | After                                                                                        |
| ---------- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------- |
| `supabase` | `AsyncClientOptions(realtime={"heartbeat_interval": 30})`    | `await create_async_client(url, key, realtime=RealtimeClientOptions(heartbeat_interval=30))` |
| `storage3` | `list_v2(sort_by={"column": "created_at", "order": "desc"})` | `list(sort_by=SortBy(column="created_at", order="desc"))`                                    |

`RealtimeClientOptions` is exported from `supabase`, and `SortBy` from
`storage3.types`.

The unused `storage3.types.SearchV2Options` and `storage3.types.UploadData` are
removed.

## Options are frozen

Option and parameter dataclasses are frozen. Setting a field raises
`dataclasses.FrozenInstanceError`. Build a changed copy with
`dataclasses.replace` instead.

This covers `PostgrestClientOptions`, `AuthClientOptions`,
`StorageClientOptions`, `FunctionsClientOptions`, `RealtimeClientOptions`,
`realtime.RealtimeChannelOptions`, `realtime.PostgresChangesBinding`, the
`storage3.types` `SortBy` and `TransformOptions`.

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

The `RealtimeChannelOptions` builder methods return a new copy and leave the
original unchanged, so chained calls keep working. `postgres_changes_bindings`
and `PostgresChangesBinding.select` are stored as tuples.

The client constructors of `supabase_auth`, `postgrest`, `storage3` and
`supabase_functions` accept any `Mapping` for `headers`, not only a `dict`.

## PostgREST query builders are immutable

Every method on a query builder returns a new builder and leaves the one it was
called on unchanged. This includes `not_`, the methods that change the shape of
the result such as `single`, `maybe_single`, `csv` and `explain`, and `retry`,
`request_timeout`, `max_affected` and `strip_nulls`. A builder can be the base
of several queries, and executing one builder twice sends the same request
twice.

```python
accounts = client.table("items").select("*").eq("account_id", account_id)
first = accounts.in_("id", ["1", "2", "3"]).execute()
second = accounts.in_("id", ["4", "5", "6"]).execute()
```

Code that called a builder method without using the returned builder no longer
changes the query.

| Before                                            | After                                                     |
| ------------------------------------------------- | --------------------------------------------------------- |
| `query.eq("id", 1)` followed by `query.execute()` | `query = query.eq("id", 1)` followed by `query.execute()` |
| `query.not_` followed by `query.eq("id", 1)`      | `query.not_.eq("id", 1)`                                  |
| `query.single()` followed by `query.execute()`    | `query.single().execute()`                                |

The builders, `postgrest.request_builder.PostgrestRequest`, and
`supabase_utils.http.request.EmptyRequest` with its subclasses `BytesRequest`,
`JSONRequest`, `TextRequest` and `MultipartFormDataRequest` are frozen
dataclasses. Setting a field raises `dataclasses.FrozenInstanceError`. Build a
changed copy with `dataclasses.replace` instead. The finalized `Request` stays
mutable. The builder constructors take keyword arguments only.

## PostgREST `update()` and `delete()` require a filter or `all()`

An `update()` or `delete()` without a filter changes every row the role can
reach. Executing one now raises `ValueError` before any request is sent, so a
forgotten `eq()` with a service role key no longer rewrites or wipes a table.
Writing every row on purpose is spelled out with `all()`.

```python
client.table("countries").delete().eq("id", 1).execute()
client.table("countries").delete().all().execute()
```

| Before                                                       | After                                                              |
| ------------------------------------------------------------ | ------------------------------------------------------------------ |
| `client.table("countries").delete().execute()`               | `client.table("countries").delete().all().execute()`               |
| `client.table("countries").update({"seen": True}).execute()` | `client.table("countries").update({"seen": True}).all().execute()` |

Every filter on the table counts, including `match()`, `in_()`, `or_()` and a
negated filter after `not_`. A filter on an embedded resource, such as
`eq("cities.name", "Paris")` or `or_(..., referenced_table="cities")`, does not
count, since PostgREST applies it to the embedded rows and not to the rows the
write affects. `order()`, `limit()`, `range()` and `max_affected()` shape the
request without naming its rows, so they do not count either. `all()` adds
nothing to the request, and a filter applied before or after it still applies.
The check runs when the request is sent, so it also covers `select()`,
`single()`, `maybe_single()`, `csv()` and `explain()` chained after an
unfiltered `update()` or `delete()`.

`update()` and `delete()` return a `MutationRequestBuilder`, and its `select()`
returns a `ReturningMutationRequestBuilder`. Both have `all()`. Code that spells
the type needs the new names. `PostgrestRequest` carries the state as its
`filter_required_by` field, a `Mutation` member or `None`.

## PostgREST writes return no rows until `select()`

`insert()`, `upsert()`, `update()` and `delete()` send `Prefer: return=minimal`,
the default of PostgREST, and their `execute()` returns `None`, as the writes of
the typed API do. Chain `select()` to get the affected rows back, the way
`returning()` does in the typed API. `single()`, `maybe_single()`, `csv()` and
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

A check on the result of a write without `select()`, such as `if result:`, used
to be true for every response and is now always false. A check such as
`if result is None:` used to be false and is now always true. Type checkers do
not report either, so search for such checks. A write that fails raises, so the
check can usually be removed.

## PostgREST rows are `dict[str, JSON]`

The rows in `data` of the string builder are `dict[str, JSON]` instead of
`dict[str, Any]`, so a type checker sees what a column can hold. Validate a row
into a model instead of unpacking it, which also checks its values, or describe
the table for [typed queries](src/supabase/README.md#typed-queries).

| Before                                  | After                                      |
| --------------------------------------- | ------------------------------------------ |
| `Profile(**response.data[0])`           | `Profile.model_validate(response.data[0])` |
| `limit: int = row["limit"]`             | `limit = cast(int, row["limit"])`          |
| `in_("id", ids)` with `ids: list[UUID]` | `in_("id", [str(item) for item in ids])`   |

`in_()`, `contains()`, `contained_by()` and `overlaps()` take members that are
`str`, `int`, `float` or `bool`, where v2 took any value. Convert other values,
such as a `UUID`, yourself.

## PostgREST counts and `HEAD` requests are methods

`count()` and `head()` replace the `count` and `head` parameters of `select()`,
`insert()`, `upsert()`, `update()`, `delete()` and `rpc()`, as in the typed API.
`count()` comes last, after `select()`, `single()` or `csv()`, and resolves to a
`CountedResponse`, whose `data` is what the query resolves to without the count
and whose `count` is an `int`. `head()` resolves to `None`, and `count().head()`
to the count alone. A response without a count, such as the unknown total of a
`planned` count, raises `PostgrestAPIError`. `APIResponse`, `SingleAPIResponse`,
`TextAPIResponse` and `RPCResponse` no longer have a `count`.
`RPCCountRequestBuilder` is replaced by `CountRequestBuilder`.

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

A function call sent with `head()` carries its arguments as query parameters. It
raises `ValueError` for an argument that is a list or dict, since its text there
depends on the type of the parameter. Use `count()` without `head()` instead. A
`read_only` call with such an argument is sent as a `POST`.

## PostgREST string builder uses the names of the typed API

The string builder of `from_()` and `rpc()` names each concept as the typed API
does, with one enum per concept. The old parameter and method names of the table
below still work until v4, with a `DeprecationWarning` and a deprecation report
from the type checkers. The renamed enums are not kept.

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

`range()` and `or_()` take `referenced_table` as a keyword argument, as
`order()` and `limit()` do. `text_search()` is available on every builder with
filters, including those of `update()`, `delete()` and `rpc()`.

## PostgREST `text_search()` takes keyword arguments

`text_search()` takes `type` and `config` as keyword arguments instead of an
`options` dictionary. `type` is a `TextSearchType` member, so a misspelled type
fails type checking. At runtime an unknown type raises `ValueError`, where it
used to fall back to a plain `fts` search.

| Before                                                                  | After                                                                        |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `text_search("content", "cat", {"type": "plain", "config": "english"})` | `text_search("content", "cat", type=TextSearchType.PLAIN, config="english")` |
| `text_search("content", "cat", {"type": "phrase"})`                     | `text_search("content", "cat", type=TextSearchType.PHRASE)`                  |
| `text_search("content", "cat", {"type": "web_search"})`                 | `text_search("content", "cat", type=TextSearchType.WEB_SEARCH)`              |
| `text_search("content", "cat", {"config": "english"})`                  | `text_search("content", "cat", config="english")`                            |

## PostgREST response shape and HTTP method types

`single()`, `csv()` and `explain()` set the `shape` field of `PostgrestRequest`,
a `ResultShape` member, instead of the `Accept` header. The header is rendered
from it when the request is sent, so `request.headers` of a builder no longer
contains `Accept`. `strip_nulls()` followed by `csv()` or `explain()` raises
`ValueError` when the second method is called instead of when the request is
sent.

`postgrest.RequestMethod` and `storage3.types.RequestMethod` are removed.
Nothing used them. Use `supabase_utils.http.request.HTTPRequestMethod`, the
`Literal` every package types its requests with.

`filter()` takes the operator as `FilterOperator | str`, which shows that the
`FilterOperator` members are the expected values. A string still works for
operators `FilterOperator` does not list, such as `plfts`, so a misspelled
string is not caught before PostgREST rejects it.

## PostgREST `csv()` returns a `TextAPIResponse`

`execute()` after `csv()` returned the CSV body in `APIResponse.data`, a field
typed as a list of rows, so iterating it went over characters. It now returns a
`TextAPIResponse`, whose `data` is the body as a `str`. `rpc(...).csv()` returns
the same builder as `csv()` on a table, so filters and modifiers such as `eq()`
and `limit()` go before `csv()`.

```python
from postgrest import CountMethod

response = (
    client.table("cities").select("*").csv().count(CountMethod.EXACT).execute()
)
csv_text: str = response.data
row_count: int = response.count
```

## PostgREST `datetime` filter values carry their UTC offset

A `datetime` filter value was sent as `str(value)`, like `2024-01-01 12:00:00`,
which PostgREST read in the database time zone when the value had no offset. It
is now sent as ISO 8601 with its offset, like `2024-01-01T12:00:00+01:00`. An
aware `datetime` keeps its offset. A naive `datetime` is taken as UTC, so pass
an aware `datetime` to filter on a time in another zone. `date` and `time`
values are sent as before. This applies to every filter, including the members
of `in_()` and of an array.

The members of an array sent by `contains()`, `contained_by()`, `overlaps()` or
as an RPC query argument are rendered as any other filter value: a boolean as
`true` or `false` instead of `True` or `False`, and a `dict` or `list` as
compact JSON instead of its Python representation.

## PostgREST `rpc().execute()` returns an `RPCResponse`

`rpc(...).execute()` returns an `RPCResponse` instead of an `APIResponse`. Its
`data` is typed as `JSON` and holds whatever the function returned: a list of
rows for a set returning function, an object for a function returning a single
row, a scalar such as `1` or `"text"` for a function returning a base type, and
`None` when the response has no body, as for a function returning `void`. A
function returning a scalar or a single row used to raise `APIError` with code
`"200"`. `csv()` on an RPC returns a `TextAPIResponse`, as on a table.
`RPCResponse` is also exported from `supabase` as `PostgrestRPCResponse`.

Code that indexes `data` as a list, such as `res.data[0]["id"]`, keeps working
at runtime for set returning functions, but needs a check such as
`isinstance(res.data, list)` to type check.

## PostgREST `maybe_single()` raises `PGRST116` and lets the server count writes

`maybe_single()` on a result of more than one row raises `PostgrestAPIError`
with code `PGRST116`, `PostgrestErrorCode.NOT_EXACTLY_ONE_ROW`, the code
PostgREST answers `single()` with, instead of `"406"`. `details` names the
number of rows. One check on the code now handles both modifiers.

On an insert, upsert, update or delete, `maybe_single()` asks PostgREST for a
single object, so the server rolls back a write that affects more than one row
instead of committing it before the error. A write that affects no row resolves
to `None`.

`rpc(...).maybe_single().execute()` returns an `RPCResponse` or `None` instead
of a `SingleAPIResponse` or `None`. Its rows are counted by the `Content-Range`
header, so a function returning an array, such as `int[]`, resolves to the whole
array instead of raising, and a function returning a scalar or a single row
resolves to it.

## PostgREST `auth()` is `set_auth()` and `set_auth_with_password()`

`auth(token, username=..., password=...)` of the PostgREST client is split in
two. `set_auth(token)` sends a bearer token and
`set_auth_with_password(username, password)` sends basic authentication. Both
change the client in place and return `None` instead of the client, as
`set_auth()` of the functions client does, so call them on their own line
instead of chaining from them.

```python skip
client.auth(token).from_("countries").select("*").execute()
client.auth(None, username="user", password="secret")
```

```python skip
client.set_auth(token)
client.from_("countries").select("*").execute()
client.set_auth_with_password("user", "secret")
```

## Plain `http` URLs need a loopback host

The supabase client raises `ValueError` for a `supabase_url` that is not
`https`, and `RealtimeClient` and `connect_once` raise `ValueError` for a `ws`
or `http` URL, unless the host is `localhost`, an address in `127.0.0.0/8` or
`::1`. Before, a plain `http` URL sent the API key and the session of the user
in clear text to any host.

A name that goes through DNS, like `api.localhost`, is not treated as loopback.
For an emulator (`10.0.2.2`), a LAN address, a Docker service name or a
self-hosted server without TLS, pass `allow_insecure_http=True` to
`create_client`, `create_async_client`, the client classes, `RealtimeClient` or
`connect_once`.

## Redirects to another origin are not followed

The SDK does not follow a redirect to another scheme, host or port, an upgrade
from `http` to `https` included, also with an HTTP client you pass in. It
handles the `3xx` response like any other response outside the `2xx` range.
Before, it was followed, and the global headers and the body of a `307` or `308`
reached the other origin. Redirects within the origin are followed as before.

## Realtime heartbeat intervals are used as given

`heartbeat_interval` was raised to 15 seconds when it was lower. It is now used
as given, so an interval below 15 seconds sends heartbeats more often than
before. To keep the old timing, pass 15 or more.

`heartbeat_interval` and `heartbeat_timeout` are typed `float` and are in
seconds. `connect_once`, `RealtimeClient` and `RealtimeClientOptions` raise
`ValueError` when either one is not positive.

## Realtime clients connect on the first subscribe

`RealtimeClient` takes the realtime URL and a token callback instead of an open
connection. It connects when the first channel subscribes, or when `connect()`
is called, and every channel of the client shares that connection. The
connection is closed `disconnect_on_empty_channels_after` seconds after the last
channel is unsubscribed or removed, twice `heartbeat_interval` by default, so a
channel joined in the meantime reuses it. Pass `0` to close it at once.
`aclose()` closes it too and leaves the channels unsubscribed. Subscribing again
opens a new connection.

Messages queued on a channel, like the close message of `unsubscribe()`, can
still be read from `channel.messages()` after the connection is closed. Reading
past them raises `RealtimeNotConnectedError` instead of waiting.

`AsyncClient.realtime` returns the same `RealtimeClient` every time, so channels
made through it are visible to each other. It is closed by
`AsyncClient.aclose()` and when the `AsyncClient` exits. Before, every read of
`AsyncClient.realtime` returned a new `connect_once` that opened its own
connection.

`connect_once` keeps the client it connects in `connect_once.client`. The
`websocket`, `listen_task` and `heartbeat_task` attributes are removed.

`unsubscribe()` on a channel that is not joined, for example after `aclose()`,
removes the channel without sending a leave message.

## Realtime clients reconnect and join their channels again

`RealtimeClient`, and so `AsyncClient.realtime`, reconnects on its own when its
connection drops, until `aclose()` is called or its last channel is removed.
Each wait is drawn at random between 0 and a backoff that starts at 1 second and
doubles up to 30 seconds. There is no attempt limit. Every channel that was
joined is joined again with its options and the current access token. The server
removes the presence of a channel when its connection drops, so call `track()`
again once `channel.messages()` yields a `ChannelStateChange` with the state
`JOINED`.

`automatically_reconnect`, `exponential_delay` and `MaxRetriesExceeded` are
removed. Open the client with `connect_once` or `RealtimeClient` instead.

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

`channel.messages()` no longer raises the `websockets.ConnectionClosed` or
`TimeoutError` that dropped the connection of a joined channel. It yields a
`ChannelStateChange` with the state `ERRORED` and that error, then one with the
state `JOINED` once the channel is joined again, and keeps yielding the
channel's messages. When the server rejects the new join for good, for example
with a `RealtimeAuthorizationError`, the channel is closed and
`channel.messages()` raises that error. A rejected token is retried once with a
fresh one first.

`RealtimeClient.is_connected` is removed. `client.connection_state` is the
`ConnectionState` of the connection, `client.connection_states()` yields it
every time it changes, and `client.heartbeats()` yields the `HeartbeatStatus` of
every heartbeat. A heartbeat the server replies to with an error now drops the
connection, like one it does not reply to.

## Realtime pushes time out and channel queues are bounded

`subscribe()`, `unsubscribe()`, `track()`, `untrack()` and an acknowledged
`send_broadcast()` raise `RealtimeTimeoutError`, also a built-in `TimeoutError`,
when the server does not reply within `timeout` seconds, 10 by default. Before,
they waited forever. Pass `timeout` to `connect_once`, `RealtimeClient` or
`RealtimeClientOptions` to change it. A join that times out is left, so a late
reply does not join the channel.

Each `messages()` iterator of a channel keeps at most `max_queued_messages`
unread messages, 1000 by default. When its queue is full, the oldest message is
dropped and a warning is logged. Pass `max_queued_messages` to `connect_once`,
`RealtimeClient` or `RealtimeClientOptions` to change it.

## Realtime broadcasts need a joined channel

`send_broadcast()` raises `RealtimeChannelNotJoinedError` without sending when
the channel is not joined. Before, the server's error was only logged. With
`ack=True`, it raises `RealtimePushRejectedError` when the server rejects the
broadcast, instead of returning the error reply. To broadcast without
subscribing, call `http_send()`.

`http_send()` no longer takes `timeout`. The `timeout` of the client bounds it,
and `asyncio.timeout()` around the call bounds it shorter. It sends its request
with the `http_session` of the client. It raises `RealtimeAPIError` when the
server rejects the broadcast and `RealtimeTimeoutError` when it times out,
instead of `RealtimeHTTPError`. Its payload is a JSON object or bytes, the only
payloads the server accepts, so a list, a string, a number or `None` is a type
error instead of a server error or a `ValueError`. A `RealtimeClient` created
without the `supabase` client needs `http_session` and an `apikey` header for
it.

## Realtime presence events have their own listener

`channel.messages()` no longer yields `PresenceJoin` and `PresenceLeave`. Call
`channel.presence_events()` before `subscribe()`; it yields `PresenceJoin`,
`PresenceLeave` and the new `PresenceSync`. A channel with a presence listener
at subscribe turns presence on, so
`RealtimeChannelOptions.presence(enabled=True)` is only needed to read
`presence_state()` without a listener.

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

`track()`, `untrack()` and `send_presence()` return `None` instead of the
server's reply. They raise `RealtimeChannelNotJoinedError` without sending when
the channel is not joined, `RealtimePushRejectedError` when the server replies
with an error, and `RealtimeChannelClosedError` when the channel closes before
the server replies. `presence_state()` returns a copy, and `unsubscribe()`
clears the presence state and yields a `PresenceLeave` for every key.

`PresenceOpts`, `PresenceEvents`, `PresenceDiff`, `RealtimePresenceJoinPayload`,
`RealtimePresenceLeavePayload` and `RealtimePresenceListenEvents` are removed.
Nothing used them; `presence_events()` yields the presence events.

## Realtime `close()` is `aclose()`

`RealtimeClient.close()` is renamed to `aclose()`, the name Python uses for an
async close, so `contextlib.aclosing(client)` works. `close()` is removed.

## Realtime postgres changes have a flat payload

The payload of a `PostgresChangesMessage` is a `PostgresChangesPayload` model
with the change at its top level. The `data` level and `PostgresChangesData` are
removed.

| Before                                                 | After                                                                     |
| ------------------------------------------------------ | ------------------------------------------------------------------------- |
| `payload["data"]["record"]`                            | `message.payload.record`                                                  |
| `payload["data"]["old_record"]`                        | `message.payload.old_record`                                              |
| `payload["data"]["type"]`                              | `message.payload.event`                                                   |
| `payload["data"]["schema"]`                            | `message.payload.schema_`                                                 |
| `payload["data"]["commit_timestamp"]`, a `str`         | `message.payload.commit_timestamp`, a timezone-aware `datetime`           |
| `payload["data"]["errors"]`, a `str`, a list or `None` | `message.payload.errors`, a `list[str]` that is empty when there are none |
| `payload["ids"]`                                       | `message.payload.ids`                                                     |

`record` is `None` for a delete and `old_record` is `None` for an insert. They
are the `new` and `old` fields of supabase-js.

## Auth `persist_session` is removed and `storage_key` takes effect

`AsyncSupabaseAuthClient` and `SyncSupabaseAuthClient` no longer take
`persist_session`. It was never passed on to the session manager, so it had no
effect. To keep the session only in memory, leave `storage` out. Each client
then gets its own memory storage, so clients created per request do not share a
session.

`storage_key` was accepted but ignored as well. It is now the key the session is
stored under. PKCE code verifiers are stored under keys that start with it: each
pending flow under `<storage_key>-flow-<flow id>-code-verifier`, and the list of
pending flows under `<storage_key>-flows-code-verifier`. A verifier stored by v2
under `<storage_key>-code-verifier` is still used when no flow is pending. Set
it on `AuthClientOptions` or on the auth client constructors to keep clients
that share a storage apart.

- Sessions saved before the upgrade are under `supabase.auth.token`, the
  default. Leave `storage_key` out to keep reading them.
- `storage_key` is typed `str`. Passing `None` is no longer accepted.

## Auth state changes are objects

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
  `with client.on_auth_state_change(callback):` listens for the duration of the
  block.
- Every new listener first receives `INITIAL_SESSION` with the session the
  client knows of, before `on_auth_state_change` returns. Call `initialize()`
  first to have a persisted session recovered by then.
- `SIGNED_OUT` carries `change.sign_out_reason`, a `SignOutReason`:
  `USER_INITIATED` after `sign_out()`, `SESSION_EXPIRED` when the auth service
  rejected the refresh token, and `SESSION_MISSING` when the stored session
  could not be read.
- A refresh the auth service rejects with a 4xx other than 429 removes the
  session and notifies `SIGNED_OUT` before the error is raised. A network error,
  a timeout, a 429 or a 5xx keeps the session and raises; auto refresh retries
  it later.
- `AuthRetryableError` is raised for every 429 and 5xx response, not only for
  gateway errors and also when the body is not an auth error, and keeps the
  `code` the service sent.
- `ErrorCode` is a `StrEnum`. `AuthError.code` is a member when the SDK knows
  the code the auth service sent, and the plain string otherwise, so a code
  added after this release is passed on instead of failing to parse. Members
  compare equal to their strings, so `error.code == "weak_password"` still
  works.
- Starting a sign in with `sign_in_with_oauth`, `sign_in_with_otp` or
  `sign_in_with_sso`, and a `sign_up` or `verify_otp` that returns no session,
  keep the current session.

## Auth `sign_out` follows the scope

- `sign_out("local")` removes the local session before the request, so the
  device is signed out even when the request fails. The error is still raised.
- An answer that the user is gone, or for `"local"` that the session is gone,
  counts as success instead of raising.
- `sign_out("others")` raises `AuthSessionMissingError` when there is no
  session, instead of returning.
- An invalid scope raises `ValueError`.

## Auth admin `list_users()` returns a page

`admin.list_users()` returns a `UserList` instead of a `list[User]`. The users
are in `users`, next to the `next_page`, `last_page` and `total` the auth
service sends.

| Before                             | After                                      |
| ---------------------------------- | ------------------------------------------ |
| `users = admin.list_users()`       | `users = admin.list_users().users`         |
| `users = await admin.list_users()` | `users = (await admin.list_users()).users` |

To go through every user, `iter_users()` on the sync client and `aiter_users()`
on the async client fetch one page at a time.

```python
from supabase_auth import SyncSupabaseAuthAdmin


def print_emails(admin: SyncSupabaseAuthAdmin) -> None:
    for user in admin.iter_users(per_page=100):
        print(user.email)
```

## Auth ids are `UUID`s

The ids the auth service sends as UUIDs are `uuid.UUID` instead of `str`, the
type of a `uuid` column in the generated models. A `UUID` never equals a `str`,
so a comparison with a string id is always `False`.

| Before                               | After                     |
| ------------------------------------ | ------------------------- |
| `row.owner_id == uuid.UUID(user.id)` | `row.owner_id == user.id` |
| `user.id == "<id>"`                  | `str(user.id) == "<id>"`  |

- The `UUID` fields are `User.id`, `UserIdentity.identity_id` and `user_id`,
  `Factor.id`, the `id` of the MFA enroll, unenroll, challenge and admin delete
  factor responses, `OAuthClient.client_id`, the `id` of
  `OAuthAuthorizationClient` and `OAuthAuthorizationUser`, `SSOProvider.id` and
  `CustomOAuthProvider.id`.
- `UserIdentity.id`, the id of the user at the identity provider, stays a `str`.
  So do the JWT claims, like `sub` and `session_id`.
- The methods that take one of these ids accept a `UUID` or a `str`.

## Auth timestamps are `datetime`s

`User.deleted_at`, `User.banned_until`, `OAuthClient.created_at` and
`OAuthClient.updated_at` are `datetime` instead of `str`, like the other
timestamps of the auth models.

## Auth sign-in methods take keyword arguments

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
- `exchange_code_for_session` takes the code first and `code_verifier` and
  `redirect_to` as keyword arguments, so `CodeExchangeParams` is removed:
  `exchange_code_for_session({"auth_code": code, "redirect_to": url})` is
  `exchange_code_for_session(code, redirect_to=url)`.
- The redirect URL is `redirect_to` everywhere. `email_redirect_to` of
  `sign_up`, `sign_in_with_otp`, `resend` and `update_user` is renamed.
- `sign_in_with_sso` always skips the HTTP redirect and returns the URL, so
  `skip_http_redirect` is removed.
- The credential `TypedDict`s are removed: `SignInWithPasswordCredentials`,
  `SignUpWithPasswordCredentials`, `SignInWithOAuthCredentials`,
  `SignInWithSSOCredentials`, `SignInWithPasswordlessCredentials`, their email
  and phone variants and their `...Options` types. Code that used one as a type
  of its own, such as the body of a web endpoint, declares its own model.
  `supabase_auth.Provider` still types the OAuth provider.
- `admin.mfa.delete_factor` takes `user_id` and `factor_id` as keyword
  arguments. The id of `admin.delete_user` is named `user_id`, and its
  `should_soft_delete` is a keyword argument.

## Request timeouts

`AsyncStorageClient` and `SyncStorageClient` no longer take a `timeout`
parameter. It was ignored. Pass `request_timeout` as a keyword argument instead.

| Before                                         | After                                                          |
| ---------------------------------------------- | -------------------------------------------------------------- |
| `SyncStorageClient(url, headers, session, 20)` | `SyncStorageClient(url, headers, session, request_timeout=20)` |

`request_timeout` is in seconds and limits how long a request may go without
progress. Set it with the `request_timeout` argument of the client for every
service, on `PostgrestClientOptions`, `AuthClientOptions`,
`StorageClientOptions` or `FunctionsClientOptions` for one service, with
`request_timeout()` on a database query, or with the `request_timeout` argument
of `functions.invoke()`. None, the default, leaves the timeout to the HTTP
client.

A timed-out request raises `supabase.SupabaseRequestTimeoutError`, a subclass of
the built-in `TimeoutError`, instead of an httpx or aiohttp exception. This also
applies to timeouts configured on the HTTP client. A timed-out GET or HEAD
request is retried first, like any network error, so the error surfaces after
its [retries](#retries), each of which waits the timeout again.

## Retries

The database still retries a GET or HEAD request up to three more times on a 503
or 520 response. It now also retries after a timeout, which raises
`SupabaseRequestTimeoutError`, waits the `Retry-After` of the response up to 30
seconds, and otherwise waits a random duration up to one, two and four seconds
instead of exactly those. A write is never retried, not even with `retry(True)`.

| Before                                       | After                                                               |
| -------------------------------------------- | ------------------------------------------------------------------- |
| `query.retry(False)`                         | Unchanged.                                                          |
| `query.retry(True)` on a `select()`          | Unchanged, the query is retried.                                    |
| `query.retry(True)` on `insert()` or `rpc()` | Unchanged, the write is sent once.                                  |
| `AsyncPostgrestClient(retry_enabled=False)`  | `AsyncPostgrestClient(retry=False)`, and the same for the sync one. |

`PostgrestRequest.retry` is `None` by default, no longer `True`, and leaves it
to the client.

Storage retries a request that only reads, a download, a listing or a GET of a
bucket, which it did not before. A request is retried up to twice after a
`SupabaseTransportError` or a 408, 429, 500, 502, 503, 504 or Cloudflare 52x
response, and a 429 only when its `Retry-After` says when. An upload, a move, a
removal or another write is always sent once. Set the retry count with
`StorageClientOptions(max_retries=...)`, where 0 turns retries off.

The global `retry` of the client applies to auth and edge functions only, so
`retry=RetryPolicy(max_retries=0)` no longer turns the database and storage
retries off. Use the options of those services for that, as below.

Auth and edge functions retry a GET or HEAD request as the `RetryPolicy` they
are given says, exported from `supabase` and defined in
`supabase_utils.http.retry`. Pass it as the `retry` argument of the client for
both, on `AuthClientOptions` or `FunctionsClientOptions` for one of them, or
with the `retry` argument of `functions.invoke()`. `RetryPolicy(max_retries=0)`
turns retries off:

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

## Logs go through the `supabase` logger

Every package logs under the `supabase` logger instead of a logger named after
its module, so `logging.getLogger("supabase")` configures all of them. The
realtime logs moved from `realtime.client` and `realtime.channel` to
`supabase.realtime` and `supabase.realtime.channel`, the websocket logs from
`websockets.client` to `supabase.realtime.websockets`, the auth logs from
`supabase_auth.session` to `supabase.auth`, and the retry logs from
`supabase_utils.http.io` to `supabase.http`, which also logs every request at
`DEBUG`. Heartbeats are logged at `DEBUG` instead of `INFO`, and realtime
messages and websocket frames are logged without their payload. The
[logging](src/supabase/README.md#logging) section of the README has the details.

## One exception hierarchy

Every exception the packages raise themselves inherits from
`supabase_utils.errors.SupabaseError`, re-exported as `supabase.SupabaseError`,
so `except SupabaseError` catches any failure the SDK reports. The hierarchy is
described in the [error handling](src/supabase/README.md#error-handling) section
of the README. A send on a lost realtime connection raises
`RealtimeNotConnectedError`, with the `websockets.ConnectionClosed` or built-in
`TimeoutError` that dropped it as the `__cause__`.

An invalid argument raises the built-in `ValueError`, or `TypeError` for an
argument of the wrong type, as in the standard library. The supabase client
raises them instead of `SupabaseException` for a missing or invalid URL or key.

Errors a service answered with inherit from `SupabaseAPIError` and expose the
HTTP status as `status_code`, with the `response` next to it. The `status`
attributes are renamed and the constructors take the status as a keyword
argument.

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
| `storage3`           | `StorageApiError.status`                                    | `StorageAPIError.status_code`                                                                                                                        |
| `supabase_functions` | `FunctionsError(message, name, status)`, `.name`, `.status` | `FunctionsError(message)`. Use `type(error).__name__` for the name; the status lives on the response errors                                          |
| `supabase_functions` | `FunctionsHttpError(message, code)`, `.status`              | `FunctionsHTTPError(message, status_code=..., response=...)`, `.status_code`                                                                         |
| `supabase_functions` | `FunctionsRelayError(message, code)`, `.status`             | `FunctionsRelayError(message, status_code=..., response=...)`, `.status_code`                                                                        |
| `realtime`           | `realtime.client.MaxRetriesExceeded`, an `Exception`        | Removed. `RealtimeClient` reconnects on its own                                                                                                      |
| `realtime`           | A failed `subscribe()` raised `Exception`                   | It raises a `RealtimeError`: `RealtimeChannelJoinError`, `RealtimeAuthorizationError`, `RealtimeTimeoutError` or `RealtimeNotConnectedError`         |
| `realtime`           | `AuthorizationError(message)`, never raised                 | `RealtimeAuthorizationError(topic, reason)`, a `RealtimeChannelJoinError` raised when the server rejects the token or the RLS policies deny the join |

The auth errors are no longer dataclasses. `str(error)` returns the message for
every error, as it does for the built-in exceptions, and `==` compares identity.

A request that fails before a response can be read, because the connection
failed, the request timed out or the HTTP client gave up on a redirect loop,
raises `supabase.SupabaseTransportError` instead of an httpx or aiohttp
exception, with that exception chained as `__cause__`.
`SupabaseRequestTimeoutError` is a subclass of it, and still a subclass of the
built-in `TimeoutError`. Code that caught `httpx.ConnectError` or
`aiohttp.ClientConnectorError` around a call of the SDK should catch
`SupabaseTransportError` instead. The outcome of such a request is unknown,
since it may have reached the service.
