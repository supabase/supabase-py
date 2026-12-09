from collections.abc import (
    AsyncGenerator,
    AsyncIterable,
    AsyncIterator,
    Generator,
    Iterable,
    Iterator,
)
from contextlib import asynccontextmanager, contextmanager
from types import TracebackType

from httpx import (
    AsyncClient,
    Auth,
    Client,
    RequestError,
    Timeout,
    TimeoutException,
    TooManyRedirects,
)
from httpx import Request as HttpxRequest
from httpx import Response as HttpxResponse
from yarl import URL

from .._tracing import with_sent_trace
from ..body import async_chunks
from ..errors import SupabaseRequestTimeoutError, SupabaseTransportError
from ..headers import Headers
from ..redirects import dropped_headers
from ..request import AsyncStreamedResponse, Request, Response, StreamedResponse
from ..retry import _is_replayable


def to_httpx_request(req: Request) -> HttpxRequest:
    content = req.content
    if content is not None and not isinstance(content, (bytes, Iterable)):
        raise TypeError("HttpxSession cannot send an async iterable body")
    return _httpx_request(req, content)


class _AsyncBody:
    """A body httpx can iterate again, as it does when it follows a redirect
    that keeps the body, with every iteration reading `content` anew."""

    def __init__(self, content: Iterable[bytes] | AsyncIterable[bytes]) -> None:
        self.content = content

    def __aiter__(self) -> AsyncIterator[bytes]:
        return async_chunks(self.content)


def to_async_httpx_request(req: Request) -> HttpxRequest:
    content = req.content
    if content is not None and not isinstance(content, bytes):
        content = _AsyncBody(content)
    return _httpx_request(req, content)


def _follows(request: Request, next_request: HttpxRequest) -> bool:
    """Whether to follow a redirect to `next_request`. httpx sends the body
    again whenever the redirect keeps the method, so such a redirect is not
    followed for a body that can be sent only once, and the caller gets the
    redirect response instead."""
    return next_request.method != request.method or _is_replayable(request)


def _httpx_request(
    req: Request,
    content: bytes | Iterable[bytes] | AsyncIterable[bytes] | None,
) -> HttpxRequest:
    return HttpxRequest(
        method=req.method,
        url=str(req.url),
        headers=req.headers.iter_items(),
        content=content,
        extensions={}
        if req.timeout is None
        else {"timeout": Timeout(req.timeout).as_dict()},
    )


def _request_auth(client: Client | AsyncClient, request: HttpxRequest) -> Auth | None:
    if "Authorization" in request.headers:
        return Auth()
    return client.auth


def to_supabase_response(req: Request, resp: HttpxResponse) -> Response:
    return Response(
        status_code=resp.status_code,
        content=resp.content,
        headers=Headers.from_mapping(resp.headers),
        request=req,
    )


def _sent(request: Request, httpx_request: HttpxRequest) -> Request:
    """`request` with the trace headers of `httpx_request`, the last request
    httpx sent for it, which an instrumentation of the httpx transport sets
    in place."""
    return with_sent_trace(request, httpx_request.headers)


def _failed(request: Request, first: HttpxRequest, error: RequestError) -> Request:
    """`request` with the trace headers of the request that raised `error`,
    which is `first` unless a redirect was followed."""
    try:
        failed = error.request
    except RuntimeError:
        failed = first
    return _sent(request, failed)


def _transport_error(request: Request, error: RequestError) -> SupabaseTransportError:
    if isinstance(error, TimeoutException):
        return SupabaseRequestTimeoutError(request)
    return SupabaseTransportError(request)


def _sync_body(request: Request, response: HttpxResponse) -> Iterator[bytes]:
    try:
        yield from response.iter_bytes()
    except RequestError as error:
        raise _transport_error(request, error) from error


async def _async_body(
    request: Request, response: HttpxResponse
) -> AsyncIterator[bytes]:
    try:
        async for chunk in response.aiter_bytes():
            yield chunk
    except RequestError as error:
        raise _transport_error(request, error) from error


def redirect_request(
    origin: URL, request: HttpxRequest, redirects: int, max_redirects: int
) -> HttpxRequest:
    if redirects > max_redirects:
        raise TooManyRedirects("Exceeded maximum allowed redirects.", request=request)
    for name in dropped_headers(origin, URL(str(request.url))):
        request.headers.pop(name, None)
    return request


class HttpxSession:
    """Sends the requests with an httpx client.

    Leaving the session closes `client` unless `owns_client` is false, for a
    client that its owner closes.
    """

    def __init__(self, client: Client, *, owns_client: bool = True) -> None:
        self.client = client
        self.owns_client = owns_client

    def send(self, request: Request) -> Response:
        httpx_request = to_httpx_request(request)
        try:
            response = self._send(request, httpx_request, stream=False)
        except RequestError as error:
            raise _transport_error(
                _failed(request, httpx_request, error), error
            ) from error
        return to_supabase_response(_sent(request, response.request), response)

    @contextmanager
    def stream(self, request: Request) -> Generator[StreamedResponse]:
        httpx_request = to_httpx_request(request)
        try:
            response = self._send(request, httpx_request, stream=True)
        except RequestError as error:
            raise _transport_error(
                _failed(request, httpx_request, error), error
            ) from error
        sent = _sent(request, response.request)
        try:
            yield StreamedResponse(
                headers=Headers.from_mapping(response.headers),
                status_code=response.status_code,
                request=sent,
                body=_sync_body(sent, response),
            )
        finally:
            response.close()

    def _send(
        self, request: Request, httpx_request: HttpxRequest, *, stream: bool
    ) -> HttpxResponse:
        response = self.client.send(
            httpx_request,
            auth=_request_auth(self.client, httpx_request),
            follow_redirects=False,
            stream=stream,
        )
        redirects = 0
        while (
            self.client.follow_redirects
            and (next_request := response.next_request)
            and _follows(request, next_request)
        ):
            redirects += 1
            response.close()
            response = self.client.send(
                redirect_request(
                    request.url, next_request, redirects, self.client.max_redirects
                ),
                auth=None,
                follow_redirects=False,
                stream=stream,
            )
        return response

    def __enter__(self) -> "HttpxSession":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.owns_client:
            self.client.close()


class AsyncHttpxSession:
    """Sends the requests with an httpx client.

    Leaving the session closes `client` unless `owns_client` is false, for a
    client that its owner closes.
    """

    def __init__(self, client: AsyncClient, *, owns_client: bool = True) -> None:
        self.client = client
        self.owns_client = owns_client

    async def send(self, request: Request) -> Response:
        httpx_request = to_async_httpx_request(request)
        try:
            response = await self._send(request, httpx_request, stream=False)
        except RequestError as error:
            raise _transport_error(
                _failed(request, httpx_request, error), error
            ) from error
        return to_supabase_response(_sent(request, response.request), response)

    @asynccontextmanager
    async def stream(self, request: Request) -> AsyncGenerator[AsyncStreamedResponse]:
        httpx_request = to_async_httpx_request(request)
        try:
            response = await self._send(request, httpx_request, stream=True)
        except RequestError as error:
            raise _transport_error(
                _failed(request, httpx_request, error), error
            ) from error
        sent = _sent(request, response.request)
        try:
            yield AsyncStreamedResponse(
                headers=Headers.from_mapping(response.headers),
                status_code=response.status_code,
                request=sent,
                body=_async_body(sent, response),
            )
        finally:
            await response.aclose()

    async def _send(
        self, request: Request, httpx_request: HttpxRequest, *, stream: bool
    ) -> HttpxResponse:
        response = await self.client.send(
            httpx_request,
            auth=_request_auth(self.client, httpx_request),
            follow_redirects=False,
            stream=stream,
        )
        redirects = 0
        while (
            self.client.follow_redirects
            and (next_request := response.next_request)
            and _follows(request, next_request)
        ):
            redirects += 1
            await response.aclose()
            response = await self.client.send(
                redirect_request(
                    request.url, next_request, redirects, self.client.max_redirects
                ),
                auth=None,
                follow_redirects=False,
                stream=stream,
            )
        return response

    async def __aenter__(self) -> "AsyncHttpxSession":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.owns_client:
            await self.client.aclose()
