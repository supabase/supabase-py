from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable
    from contextlib import AbstractContextManager
    from types import TracebackType

    from supabase_utils.http.io import AsyncHttpSession, HttpSession
    from supabase_utils.http.request import (
        AsyncStreamedResponse,
        Request,
        Response,
        StreamedResponse,
    )


def _authorize(request: Request, authorization: str | None) -> Request:
    if authorization is None:
        return request
    return replace(
        request, headers=request.headers.override("Authorization", authorization)
    )


class _AuthorizingHttpSession:
    """Sends each request with the `Authorization` header that
    `authorization` returns when the request is sent, unless the request sets
    one itself. When `authorization` returns None, the request is sent
    without one. The session it wraps is closed by another client."""

    def __init__(
        self, session: HttpSession, authorization: Callable[[], str | None]
    ) -> None:
        self.session = session
        self.authorization = authorization

    def _authorize(self, request: Request) -> Request:
        if "Authorization" in request.headers:
            return request
        return _authorize(request, self.authorization())

    def send(self, request: Request) -> Response:
        return self.session.send(self._authorize(request))

    def stream(self, request: Request) -> AbstractContextManager[StreamedResponse]:
        return self.session.stream(self._authorize(request))

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass


class _AsyncAuthorizingHttpSession:
    """The async `_AuthorizingHttpSession`, whose `authorization` is awaited."""

    def __init__(
        self,
        session: AsyncHttpSession,
        authorization: Callable[[], Awaitable[str | None]],
    ) -> None:
        self.session = session
        self.authorization = authorization

    async def _authorize(self, request: Request) -> Request:
        if "Authorization" in request.headers:
            return request
        return _authorize(request, await self.authorization())

    async def send(self, request: Request) -> Response:
        return await self.session.send(await self._authorize(request))

    @asynccontextmanager
    async def stream(self, request: Request) -> AsyncGenerator[AsyncStreamedResponse]:
        async with self.session.stream(await self._authorize(request)) as response:
            yield response

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass
