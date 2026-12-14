import time
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from types import TracebackType

from aiohttp import (
    ClientError,
    ClientHandlerType,
    ClientRequest,
    ClientSession,
    ClientTimeout,
    TooManyRedirects,
    hdrs,
)
from aiohttp import ClientResponse as AioResponse
from yarl import URL

from .._tracing import with_sent_trace
from ..body import CHUNK_SIZE, async_chunks
from ..errors import SupabaseRequestTimeoutError, SupabaseTransportError
from ..headers import Headers
from ..redirects import same_origin
from ..request import AsyncStreamedResponse, Request, Response
from ..retry import _is_replayable

_MAX_REDIRECTS = 10


async def to_supabase_response(req: Request, resp: AioResponse) -> Response:
    return Response(
        status_code=resp.status,
        content=await resp.read(),
        headers=Headers.from_mapping(resp.headers),
        request=req,
    )


def _transport_error(
    request: Request, error: TimeoutError | ClientError
) -> SupabaseTransportError:
    if isinstance(error, TimeoutError):
        return SupabaseRequestTimeoutError(request)
    return SupabaseTransportError(request)


async def _body(request: Request, response: AioResponse) -> AsyncIterator[bytes]:
    try:
        async for chunk in response.content.iter_chunked(CHUNK_SIZE):
            yield chunk
    except (TimeoutError, ClientError) as error:
        raise _transport_error(request, error) from error


def _redirect(origin: URL, request: Request, response: AioResponse) -> Request | None:
    """The request that follows the redirect `response` to `request`, or
    `None` when the caller gets `response` instead: when it is no redirect,
    when it leaves `origin`, or when it sends again a body that can be sent
    only once."""
    location = response.headers.get(hdrs.LOCATION)
    if response.status not in (301, 302, 303, 307, 308) or location is None:
        return None
    try:
        url = request.url.join(URL(location))
    except ValueError:
        return None
    if not same_origin(origin, url):
        return None
    if (response.status == 303 and request.method != "HEAD") or (
        response.status in (301, 302) and request.method == "POST"
    ):
        headers = request.headers.remove("Content-Length").remove("Transfer-Encoding")
        return replace(request, url=url, method="GET", headers=headers, content=None)
    if not _is_replayable(request):
        return None
    return replace(request, url=url)


class _SentHeaders:
    """A middleware that keeps the headers of the first request aiohttp
    sends, so the trace headers that an instrumentation of aiohttp set in
    them can be read back."""

    def __init__(self) -> None:
        self.headers: Mapping[str, str] | None = None

    async def __call__(
        self, request: ClientRequest, handler: ClientHandlerType
    ) -> AioResponse:
        if self.headers is None:
            self.headers = request.headers.copy()
        return await handler(request)

    def applied_to(self, request: Request) -> Request:
        """`request` with the trace headers aiohttp sent it with."""
        if self.headers is None:
            return request
        return with_sent_trace(request, self.headers)


class _Deadline:
    """The total timeout of a session, which covers every redirect hop and
    the read of the last body, as it does when aiohttp follows the
    redirects itself. A total that is `None` or not positive is no limit."""

    def __init__(self, total: float | None) -> None:
        self.end = None if total is None or total <= 0 else time.monotonic() + total

    def remaining(self) -> float | None:
        if self.end is None:
            return None
        remaining = self.end - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        return remaining


class AsyncAiohttpSession:
    """Sends the requests with an aiohttp client session.

    Leaving the session closes `client` unless `owns_client` is false, for a
    client that its owner closes.
    """

    def __init__(self, client: ClientSession, *, owns_client: bool = True) -> None:
        self.client = client
        self.owns_client = owns_client

    def _timeout(
        self, request_timeout: float | None, total: float | None
    ) -> ClientTimeout:
        session_timeout = self.client.timeout
        if request_timeout is None:
            connect = session_timeout.connect
            sock_connect = session_timeout.sock_connect
            sock_read = session_timeout.sock_read
        else:
            connect = sock_connect = sock_read = request_timeout
        return ClientTimeout(
            total=total,
            connect=connect,
            sock_connect=sock_connect,
            sock_read=sock_read,
            ceil_threshold=session_timeout.ceil_threshold,
        )

    async def send(self, request: Request) -> Response:
        sent = _SentHeaders()
        try:
            response = await self._request(request, sent)
            return await to_supabase_response(sent.applied_to(request), response)
        except (TimeoutError, ClientError) as error:
            raise _transport_error(sent.applied_to(request), error) from error

    @asynccontextmanager
    async def stream(self, request: Request) -> AsyncGenerator[AsyncStreamedResponse]:
        sent = _SentHeaders()
        try:
            response = await self._request(request, sent)
        except (TimeoutError, ClientError) as error:
            raise _transport_error(sent.applied_to(request), error) from error
        sent_request = sent.applied_to(request)
        try:
            yield AsyncStreamedResponse(
                headers=Headers.from_mapping(response.headers),
                status_code=response.status,
                request=sent_request,
                body=_body(sent_request, response),
            )
        finally:
            response.release()

    async def _request(self, request: Request, sent: _SentHeaders) -> AioResponse:
        deadline = _Deadline(self.client.timeout.total)
        response = await self._send(request, sent, deadline)
        redirects = 0
        hop = request
        while (next_hop := _redirect(request.url, hop, response)) is not None:
            redirects += 1
            if redirects > _MAX_REDIRECTS:
                response.close()
                raise TooManyRedirects(response.request_info, (response,))
            response.release()
            hop = next_hop
            response = await self._send(hop, sent, deadline)
        return response

    async def _send(
        self, request: Request, sent: _SentHeaders, deadline: "_Deadline"
    ) -> AioResponse:
        content = request.content
        if content is not None and not isinstance(content, bytes):
            content = async_chunks(content)
        return await self.client.request(
            method=request.method,
            url=str(request.url),
            data=content,
            headers=dict(request.headers),
            timeout=self._timeout(request.timeout, deadline.remaining()),
            # The packages read the status themselves, so an error status
            # must come back as a response even on a session that raises.
            raise_for_status=False,
            allow_redirects=False,
            # Per request middlewares replace the session ones, so keep those.
            middlewares=(*self.client._middlewares, sent),
        )

    async def __aenter__(self) -> "AsyncAiohttpSession":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.owns_client:
            await self.client.__aexit__(exc_type, exc, tb)
