from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING, override

from supabase_utils._logging import get_logger
from supabase_utils.http.io import (
    AsyncHttpSession,
    HttpSession,
    _SharedAsyncHttpSession,
    _SharedHttpSession,
)
from supabase_utils.http.redirects import TRACE_CONTEXT_HEADERS

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager, AbstractContextManager

    from supabase_utils.http.request import (
        AsyncStreamedResponse,
        Request,
        Response,
        StreamedResponse,
    )
    from yarl import URL

    from .types import TracePropagationOptions

logger = get_logger("tracing")

_TRACEPARENT = re.compile(
    r"(?P<version>[0-9a-f]{2})-(?P<trace_id>[0-9a-f]{32})"
    r"-(?P<parent_id>[0-9a-f]{16})-(?P<flags>[0-9a-f]{2})(?P<rest>-.*)?"
)
_SUPABASE_DOMAINS = (".supabase.co", ".supabase.in")
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _is_valid_traceparent(value: str) -> bool:
    match = _TRACEPARENT.fullmatch(value)
    if match is None or match["version"] == "ff":
        return False
    if match["version"] == "00" and match["rest"] is not None:
        return False
    return match["trace_id"] != "0" * 32 and match["parent_id"] != "0" * 16


def _is_sampled(traceparent: str) -> bool:
    return bool(int(traceparent.split("-")[3], 16) & 0x01)


def _opentelemetry_inject() -> Callable[[dict[str, str]], None]:
    try:
        from opentelemetry import propagate
    except ImportError as error:
        raise ImportError(
            "trace_propagation needs the opentelemetry-api package, install it"
            ' with pip install "supabase[opentelemetry]"'
        ) from error
    return propagate.inject


def require_opentelemetry(options: TracePropagationOptions | None) -> None:
    """Raise `ImportError` when `options` turn on trace propagation without
    the opentelemetry-api package installed."""
    if options is not None:
        _opentelemetry_inject()


class TracePropagation:
    """Adds the active W3C trace context to the requests sent to a Supabase
    host, as `TracePropagationOptions` describes."""

    def __init__(self, project_url: URL, options: TracePropagationOptions) -> None:
        self._inject = _opentelemetry_inject()
        self._project_host = project_url.host
        self._respect_sampling_decision = options.respect_sampling_decision
        self._reported_invalid_traceparent = False

    def _is_supabase_host(self, url: URL) -> bool:
        host = url.host
        if host is None:
            return False
        return (
            host == self._project_host
            or host.endswith(_SUPABASE_DOMAINS)
            or host in _LOOPBACK_HOSTS
        )

    def _active_context(self) -> dict[str, str]:
        carrier: dict[str, str] = {}
        self._inject(carrier)
        return {name.lower(): value for name, value in carrier.items() if value}

    def apply(self, request: Request) -> Request:
        """`request` with the trace headers of the active context added."""
        if "traceparent" in request.headers or not self._is_supabase_host(request.url):
            return request
        context = self._active_context()
        traceparent = context.get("traceparent")
        if traceparent is None:
            return request
        if not _is_valid_traceparent(traceparent):
            if not self._reported_invalid_traceparent:
                self._reported_invalid_traceparent = True
                logger.warning(
                    "The active trace context has a traceparent that is not"
                    " valid W3C trace context, so no trace headers are sent"
                )
            return request
        names = (
            TRACE_CONTEXT_HEADERS
            if _is_sampled(traceparent) or not self._respect_sampling_decision
            else ("traceparent",)
        )
        headers = request.headers
        for name in names:
            value = context.get(name)
            if value is not None and name not in headers:
                headers = headers.override(name, value)
        return replace(request, headers=headers)


class TracingHttpSession(_SharedHttpSession):
    """Sends the requests with a session that another client closes, adding
    the active trace context to each."""

    def __init__(self, session: HttpSession, propagation: TracePropagation) -> None:
        super().__init__(session)
        self.propagation = propagation

    @override
    def send(self, request: Request) -> Response:
        return super().send(self.propagation.apply(request))

    @override
    def stream(self, request: Request) -> AbstractContextManager[StreamedResponse]:
        return super().stream(self.propagation.apply(request))


class TracingAsyncHttpSession(_SharedAsyncHttpSession):
    """Sends the requests with a session that another client closes, adding
    the active trace context to each."""

    def __init__(
        self, session: AsyncHttpSession, propagation: TracePropagation
    ) -> None:
        super().__init__(session)
        self.propagation = propagation

    @override
    async def send(self, request: Request) -> Response:
        return await super().send(self.propagation.apply(request))

    @override
    def stream(
        self, request: Request
    ) -> AbstractAsyncContextManager[AsyncStreamedResponse]:
        return super().stream(self.propagation.apply(request))
