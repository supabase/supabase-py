from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from types import TracebackType

from aiohttp import (
    ClientError,
    ClientHandlerType,
    ClientMiddlewareType,
    ClientRequest,
    ClientSession,
    ClientTimeout,
)
from aiohttp import ClientResponse as AioResponse
from yarl import URL

from .._tracing import with_sent_trace
from ..body import CHUNK_SIZE, async_chunks
from ..errors import SupabaseRequestTimeoutError, SupabaseTransportError
from ..headers import Headers
from ..redirects import dropped_headers
from ..request import AsyncStreamedResponse, Request, Response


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


def _strip_cross_origin_headers(origin: URL) -> ClientMiddlewareType:
    dropped: set[str] = set()

    async def middleware(
        request: ClientRequest, handler: ClientHandlerType
    ) -> AioResponse:
        dropped.update(dropped_headers(origin, request.url))
        for name in dropped:
            request.headers.popall(name, None)
        return await handler(request)

    return middleware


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


class AsyncAiohttpSession:
    """Sends the requests with an aiohttp client session.

    Leaving the session closes `client` unless `owns_client` is false, for a
    client that its owner closes.
    """

    def __init__(self, client: ClientSession, *, owns_client: bool = True) -> None:
        self.client = client
        self.owns_client = owns_client

    def _timeout(self, request_timeout: float | None) -> ClientTimeout:
        session_timeout = self.client.timeout
        if request_timeout is None:
            return session_timeout
        return ClientTimeout(
            total=session_timeout.total,
            connect=request_timeout,
            sock_connect=request_timeout,
            sock_read=request_timeout,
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
        content = request.content
        if content is not None and not isinstance(content, bytes):
            content = async_chunks(content)
        return await self.client.request(
            method=request.method,
            url=str(request.url),
            data=content,
            headers=dict(request.headers),
            timeout=self._timeout(request.timeout),
            # The packages read the status themselves, so an error status
            # must come back as a response even on a session that raises.
            raise_for_status=False,
            middlewares=(
                # Per request middlewares replace the session ones, so keep those.
                *self.client._middlewares,
                _strip_cross_origin_headers(request.url),
                sent,
            ),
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
