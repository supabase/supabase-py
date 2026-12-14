# supabase_utils

The shared HTTP layer of the supabase-py packages. It lets `supabase_functions`,
`supabase_auth`, `postgrest`, `storage3` and `supabase` run on the HTTP client
of your choice, sync or async.

Most users never import it. Install the extra for your HTTP client next to the
package you use:

```bash
pip install supabase_functions "supabase_utils[httpx]"
pip install supabase_functions "supabase_utils[aiohttp]"
```

| Extra     | Adapters                            | Mode        |
| --------- | ----------------------------------- | ----------- |
| `httpx`   | `HttpxSession`, `AsyncHttpxSession` | sync, async |
| `aiohttp` | `AsyncAiohttpSession`               | async       |
| `all`     | all of the above                    | sync, async |

## Using an adapter

Wrap an HTTP client in an adapter and pass it to a package. Leaving the
adapter's context manager closes the client.

```python
from httpx import AsyncClient
from supabase_functions import AsyncFunctionsClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession

async with AsyncHttpxSession(AsyncClient()) as session:
    functions = AsyncFunctionsClient(
        "https://<project_ref>.functions.supabase.co",
        {"Authorization": "Bearer <key>"},
        http_session=session,
    )
    await functions.invoke("hello")
```

`HttpxSession` does the same for the sync clients, and `AsyncAiohttpSession`
wraps an aiohttp `ClientSession`.

The adapters follow a redirect only within the scheme, host and port of the
request. A redirect to another origin, an upgrade from `http` to `https`
included, comes back as the `3xx` response, so another origin never receives the
headers or the body.

## How it works

The packages never call an HTTP library themselves. Each operation is a
generator that yields a request, receives the `Response`, and returns a result:

```python
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.request import EmptyRequest
from yarl import URL


class ItemsClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    def __init__(
        self, executor: HttpIO, base_url: URL, default_headers: Headers
    ) -> None:
        self.executor: HttpIO = executor
        self.base_url = base_url
        self.default_headers = default_headers

    @handle_http_io
    def get_item(self, item_id: str) -> HttpMethod[bytes]:
        response = yield EmptyRequest(path=["items", item_id], method="GET")
        return response.content
```

`handle_http_io` runs the generator on the client's `executor`. `SyncHttpIO`
returns the result and `AsyncHttpIO` returns an awaitable, so one method backs
both the `Sync*` and the `Async*` client.

### Retries

The executor retries requests as its `RetryRule` says. A retried request carries
an `X-Retry-Count` header, and a streamed body is never retried. There are three
rules:

- `RetryPolicy`, for auth and edge functions. A `GET` or `HEAD` request is
  retried up to three times on a 408, 429, 502, 503, 504 or Cloudflare 52x
  status, or on a `SupabaseTransportError`. It waits as `Retry-After` asks, up
  to `max_delay`, or with a jittered exponential backoff otherwise. Other
  methods are only retried when the policy lists them or the request opts in.
  `RetryPolicy(max_retries=0)` sends every request once.
- `DatabaseRetry`, for PostgREST. A `GET` or `HEAD` request is retried up to
  three times on a `SupabaseTransportError`, or a 503 or 520 status.
- `StorageRetry`, for storage. A read is retried up to `max_retries` times,
  twice by default, on a `SupabaseTransportError` or a transient status.

### Tracing

Every request the executor sends to the host of its base URL, a `*.supabase.co`
or `*.supabase.in` host or a loopback host carries a W3C `traceparent`, so the
Supabase logs of the request have a trace id. When the request has no
`traceparent` of its own, the executor forwards the active trace of its
`trace_propagator`, which the `supabase` client sets when trace propagation is
on, and sends it unchanged on every attempt. Without an active trace, it
originates one with a random trace id, flagged as not sampled. The attempts of a
retried request share an originated trace id, each with a parent id of its own.
An active `traceparent` that is not valid is not sent, and nothing is originated
in its place. Pass `originate_traces=False` to an executor to send no
`traceparent` the request does not carry already. `SupabaseAPIError.trace_id`
and `SupabaseTransportError.trace_id` give the trace id a failed request was
sent with.

### Modules

| Module                          | Contents                                                    |
| ------------------------------- | ----------------------------------------------------------- |
| `supabase_utils.http.request`   | `Request`, `Response`, streamed responses, request builders |
| `supabase_utils.http.body`      | `RequestContent`, `FileContent` and `async_chunks`          |
| `supabase_utils.http.headers`   | `Headers`, an immutable, case insensitive multi map         |
| `supabase_utils.http.query`     | `URLQuery`, an immutable multi map of query parameters      |
| `supabase_utils.http.io`        | Session protocols, executors and `handle_http_io`           |
| `supabase_utils.http.retry`     | `RetryRule` and its rules                                   |
| `supabase_utils.http.sse`       | `ServerSentEvent` and `ServerSentEventDecoder`              |
| `supabase_utils.errors`         | `SupabaseError`, the base of every exception                |
| `supabase_utils.http.errors`    | `SupabaseAPIError`, `SupabaseTransportError` and timeouts   |
| `supabase_utils.http.redirects` | `same_origin`, which redirects an adapter may follow        |
| `supabase_utils.http.adapters`  | The httpx and aiohttp adapters                              |

## Writing an adapter

An adapter connects another HTTP library. It implements `HttpSession` or
`AsyncHttpSession` from `supabase_utils.http.io`: a context manager with a
`send(request)` method that returns a `Response`, and a `stream(request)` method
that returns a context manager of a streamed response.

`send` gets a fully built `Request`:

| Field     | Meaning                                                           |
| --------- | ----------------------------------------------------------------- |
| `url`     | The absolute URL as a `yarl.URL`, query string included.          |
| `method`  | `GET`, `POST`, `PATCH`, `PUT`, `DELETE` or `HEAD`.                |
| `headers` | `Headers`. `iter_items()` yields each value of a repeated header. |
| `content` | `bytes`, an iterable of `bytes` to stream, or `None`.             |
| `timeout` | Seconds a request may go without progress, or `None`.             |
| `delay`   | Seconds to wait first. The executor handles it, not the adapter.  |
| `retry`   | Whether to retry. The executor handles it, not the adapter.       |

Rules for an adapter:

- Return error statuses as a `Response`. Never raise for them.
- Raise `SupabaseRequestTimeoutError` for every timeout. Without a client
  timeout, set a default, or `None` waits forever.
- Wrap every other transport error in `SupabaseTransportError` with
  `raise ... from error`. Do not copy its message, since it can hold a signed
  URL.
- Do not follow a redirect to another origin, and return the redirect response
  instead. Follow one only if `same_origin(request.url, target)` holds.
- Close the underlying client when the context manager exits.

A minimal adapter for `requests`:

```python
from collections.abc import Generator, Iterable, Iterator
from contextlib import contextmanager
from types import TracebackType

import requests
from supabase_utils.http.errors import (
    SupabaseRequestTimeoutError,
    SupabaseTransportError,
)
from supabase_utils.http.headers import Headers
from supabase_utils.http.request import Request, Response, StreamedResponse
from urllib3.exceptions import MaxRetryError, ReadTimeoutError


def is_read_timeout(error: requests.ConnectionError) -> bool:
    reason = error.args[0] if error.args else None
    if isinstance(reason, MaxRetryError):
        reason = reason.reason
    return isinstance(reason, ReadTimeoutError)


def transport_error(
    request: Request, error: requests.RequestException
) -> SupabaseTransportError:
    if isinstance(error, requests.Timeout) or (
        isinstance(error, requests.ConnectionError) and is_read_timeout(error)
    ):
        return SupabaseRequestTimeoutError(request)
    return SupabaseTransportError(request)


class RequestsSession:
    def __init__(self, session: requests.Session) -> None:
        self.session = session

    def _request(self, request: Request, stream: bool) -> requests.Response:
        content = request.content
        if content is not None and not isinstance(content, Iterable):
            raise TypeError("RequestsSession cannot send an async body")
        headers = dict(request.headers)
        if not isinstance(content, bytes):
            headers.pop("content-length", None)
        return self.session.request(
            method=request.method,
            url=str(request.url),
            headers=headers,
            data=content,
            timeout=request.timeout or 60,
            allow_redirects=False,
            stream=stream,
        )

    def send(self, request: Request) -> Response:
        try:
            response = self._request(request, stream=False)
            content = response.content
        except requests.RequestException as error:
            raise transport_error(request, error) from error
        return Response(
            status_code=response.status_code,
            content=content,
            headers=Headers.from_mapping(response.headers),
            request=request,
        )

    @contextmanager
    def stream(self, request: Request) -> Generator[StreamedResponse]:
        try:
            response = self._request(request, stream=True)
        except requests.RequestException as error:
            raise transport_error(request, error) from error

        def body() -> Iterator[bytes]:
            try:
                yield from response.iter_content(64 * 1024)
            except requests.RequestException as error:
                raise transport_error(request, error) from error

        with response:
            yield StreamedResponse(
                status_code=response.status_code,
                headers=Headers.from_mapping(response.headers),
                request=request,
                body=body(),
            )

    def __enter__(self) -> "RequestsSession":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.session.close()
```

`requests` sends an iterable body chunked, so the example drops `Content-Length`
for it. It also reports some read timeouts as a `ConnectionError`, which
`is_read_timeout` detects. The adapters in
[`src/supabase_utils/http/adapters`](src/supabase_utils/http/adapters) are
complete examples.

## Development

```bash
make utils.tests   # pyrefly and pytest
```
