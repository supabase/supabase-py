from collections.abc import Awaitable, Callable, Mapping

from httpx import AsyncClient as AsyncHttpxClient
from httpx import Client as SyncHttpxClient
from supabase_auth import AsyncSupportedStorage, SyncSupportedStorage
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.request import validate_request_timeout
from supabase_utils.http.retry import RetryPolicy

from ._defaults import DEFAULT_REQUEST_TIMEOUT
from ._keys import _validate_access_token, _validate_string_argument
from ._tracing import require_opentelemetry
from .client import AsyncClient, Client, _parse_supabase_url
from .types import (
    AuthClientOptions,
    FunctionsClientOptions,
    PostgrestClientOptions,
    RealtimeClientOptions,
    StorageClientOptions,
    TracePropagationOptions,
)


def create_client(
    supabase_url: str,
    supabase_key: str,
    *,
    http_session: SyncHttpxClient | None = None,
    headers: Mapping[str, str] | None = None,
    request_timeout: float | None = None,
    retry: RetryPolicy | None = None,
    postgrest: PostgrestClientOptions | None = None,
    auth: AuthClientOptions[SyncSupportedStorage] | None = None,
    storage: StorageClientOptions | None = None,
    functions: FunctionsClientOptions | None = None,
    trace_propagation: TracePropagationOptions | None = None,
    allow_insecure_http: bool = False,
    originate_traces: bool = True,
    access_token: Callable[[], str | None] | None = None,
) -> Client:
    """Create a sync client that sends its requests with httpx.

    `http_session` defaults to a new httpx client with a 60 second timeout,
    which is closed with the client. An httpx client passed in keeps its own
    timeout and is left open. Like `Client.create`, it uses the session in
    the session storage, if any. See `Client` for the other arguments.
    """
    _parse_supabase_url(supabase_url, allow_insecure_http=allow_insecure_http)
    _validate_string_argument("supabase_key", supabase_key)
    validate_request_timeout(request_timeout)
    require_opentelemetry(trace_propagation)
    _validate_access_token(
        uses_access_token=access_token is not None, auth=auth, headers=headers
    )
    httpx_client = http_session or SyncHttpxClient(
        http2=True,
        verify=True,
        follow_redirects=True,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    client = Client(
        supabase_url,
        supabase_key,
        HttpxSession(client=httpx_client, owns_client=http_session is None),
        headers=headers,
        request_timeout=request_timeout,
        retry=retry,
        postgrest=postgrest,
        auth=auth,
        storage=storage,
        functions=functions,
        trace_propagation=trace_propagation,
        allow_insecure_http=allow_insecure_http,
        originate_traces=originate_traces,
        access_token=access_token,
    )
    client._owns_http_session = http_session is None
    try:
        client._restore_session(headers)
    except BaseException:
        client.close()
        raise
    return client


async def create_async_client(
    supabase_url: str,
    supabase_key: str,
    *,
    http_session: AsyncHttpxClient | None = None,
    headers: Mapping[str, str] | None = None,
    request_timeout: float | None = None,
    retry: RetryPolicy | None = None,
    postgrest: PostgrestClientOptions | None = None,
    auth: AuthClientOptions[AsyncSupportedStorage] | None = None,
    storage: StorageClientOptions | None = None,
    functions: FunctionsClientOptions | None = None,
    realtime: RealtimeClientOptions | None = None,
    trace_propagation: TracePropagationOptions | None = None,
    allow_insecure_http: bool = False,
    originate_traces: bool = True,
    access_token: Callable[[], Awaitable[str | None]] | None = None,
) -> AsyncClient:
    """Create an async client that sends its requests with httpx.

    `http_session` defaults to a new httpx client with a 60 second timeout,
    which is closed with the client. An httpx client passed in keeps its own
    timeout and is left open. Like `AsyncClient.create`, it uses the session in
    the session storage, if any. See `AsyncClient` for the other arguments.
    """
    _parse_supabase_url(supabase_url, allow_insecure_http=allow_insecure_http)
    _validate_string_argument("supabase_key", supabase_key)
    validate_request_timeout(request_timeout)
    require_opentelemetry(trace_propagation)
    _validate_access_token(
        uses_access_token=access_token is not None, auth=auth, headers=headers
    )
    httpx_client = http_session or AsyncHttpxClient(
        http2=True,
        verify=True,
        follow_redirects=True,
        timeout=DEFAULT_REQUEST_TIMEOUT,
    )
    client = AsyncClient(
        supabase_url,
        supabase_key,
        AsyncHttpxSession(client=httpx_client, owns_client=http_session is None),
        headers=headers,
        request_timeout=request_timeout,
        retry=retry,
        postgrest=postgrest,
        auth=auth,
        storage=storage,
        functions=functions,
        realtime=realtime,
        trace_propagation=trace_propagation,
        allow_insecure_http=allow_insecure_http,
        originate_traces=originate_traces,
        access_token=access_token,
    )
    client._owns_http_session = http_session is None
    try:
        await client._restore_session(headers)
    except BaseException:
        await client.aclose()
        raise
    return client
