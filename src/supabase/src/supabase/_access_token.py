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


class _AccessTokenHttpSession:
    """Sends each request with the `Authorization` header `authorization`
    returns when it is called, unless the request carries one already."""

    def __init__(
        self, session: HttpSession, authorization: Callable[[], str | None]
    ) -> None:
        self.session = session
        self.authorization = authorization

    def _authorized(self, request: Request) -> Request:
        if "Authorization" in request.headers:
            return request
        return _authorize(request, self.authorization())

    def send(self, request: Request) -> Response:
        return self.session.send(self._authorized(request))

    def stream(self, request: Request) -> AbstractContextManager[StreamedResponse]:
        return self.session.stream(self._authorized(request))

    def __enter__(self) -> Self:
        self.session.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.session.__exit__(exc_type, exc, tb)


class _AsyncAccessTokenHttpSession:
    """Sends each request with the `Authorization` header `authorization`
    resolves to when it is awaited, unless the request carries one already."""

    def __init__(
        self,
        session: AsyncHttpSession,
        authorization: Callable[[], Awaitable[str | None]],
    ) -> None:
        self.session = session
        self.authorization = authorization

    async def _authorized(self, request: Request) -> Request:
        if "Authorization" in request.headers:
            return request
        return _authorize(request, await self.authorization())

    async def send(self, request: Request) -> Response:
        return await self.session.send(await self._authorized(request))

    @asynccontextmanager
    async def stream(self, request: Request) -> AsyncGenerator[AsyncStreamedResponse]:
        async with self.session.stream(await self._authorized(request)) as response:
            yield response

    async def __aenter__(self) -> Self:
        await self.session.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.session.__aexit__(exc_type, exc, tb)
