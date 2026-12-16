"""W3C Trace Context for the requests the SDK sends to Supabase hosts.

See https://www.w3.org/TR/trace-context/.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

from .._logging import get_logger
from .._urls import is_loopback_host

if TYPE_CHECKING:
    from yarl import URL

    from .headers import Headers
    from .request import Request, Response

TRACE_HEADERS = ("traceparent", "tracestate", "baggage")

_SUPABASE_DOMAINS = (".supabase.co", ".supabase.in")
_TRACEPARENT = re.compile(
    r"([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(-[0-9a-zA-Z.-]*)?"
)

logger = get_logger("tracing")


def _random_hex(length: int) -> str:
    while True:
        value = secrets.token_hex(length)
        if value.strip("0"):
            return value


def new_trace_id() -> str:
    """A random trace id: 32 lowercase hexadecimal digits, not all zeros."""
    return _random_hex(16)


def originated_traceparent(trace_id: str) -> str:
    """A `traceparent` in `trace_id` with a new parent id, flagged as not
    sampled, since the SDK records nothing for it."""
    return f"00-{trace_id}-{_random_hex(8)}-00"


def is_trace_host(host: str | None, project_host: str | None) -> bool:
    """Whether a request to `host` may carry trace headers: the host of the
    project, a Supabase host or a loopback host."""
    if not host:
        return False
    return (
        host == project_host
        or host.endswith(_SUPABASE_DOMAINS)
        or is_loopback_host(host)
    )


def with_traceparent(request: Request, trace_id: str) -> Request:
    """`request` with a `traceparent` in `trace_id` and a new parent id."""
    return replace(
        request,
        headers=request.headers.override(
            "traceparent", originated_traceparent(trace_id)
        ),
    )


def with_sent_trace(request: Request, sent: Mapping[str, str]) -> Request:
    """`request` with the trace headers in `sent`, the headers the HTTP
    client sent it with, since an HTTP client instrumentation such as
    OpenTelemetry's can replace the ones the SDK added."""
    headers = request.headers
    for name in TRACE_HEADERS:
        value = sent.get(name)
        if value is not None and value != headers.get(name):
            headers = headers.override(name, value)
    if headers is request.headers:
        return request
    return replace(request, headers=headers)


def _parse_traceparent(traceparent: str) -> re.Match[str] | None:
    match = _TRACEPARENT.fullmatch(traceparent.strip())
    if match is None or match[1] == "ff":
        return None
    if not match[2].strip("0") or not match[3].strip("0"):
        return None
    if match[1] == "00" and match[5] is not None:
        return None
    return match


def trace_id_of(headers: Headers) -> str | None:
    """The trace id of the `traceparent` in `headers`, or None without a
    valid one."""
    traceparent = headers.get("traceparent")
    if traceparent is None:
        return None
    match = _parse_traceparent(traceparent)
    return None if match is None else match[2]


class CallObserver(Protocol):
    """Records how one call, its retries included, turned out."""

    def response(self, response: Response) -> None:
        """Record the final response of the call."""
        ...


type InstrumentCall = Callable[[Request], AbstractContextManager[CallObserver]]
"""Wraps one call, its retries included, in a context that observes it. An
exception raised in the context is the failure of the call."""


@dataclass(eq=False)
class TracePropagator:
    """Forwards the active trace context of the application, which `inject`
    writes into the carrier it is given, as an OpenTelemetry propagator
    does."""

    inject: Callable[[dict[str, str]], None]
    respect_sampling_decision: bool = True
    _reported_invalid_traceparent: bool = field(default=False, init=False)

    def forward(self, request: Request) -> Request | None:
        """`request` with the active trace context, or None when there is no
        active `traceparent`. An active `traceparent` that is not valid is
        not sent, and neither is a trace originated in its place, so
        `request` is returned as it is."""
        carrier: dict[str, str] = {}
        self.inject(carrier)
        context = {name.lower(): value for name, value in carrier.items() if value}
        traceparent = context.get("traceparent")
        if traceparent is None:
            return None
        match = _parse_traceparent(traceparent)
        if match is None:
            if not self._reported_invalid_traceparent:
                self._reported_invalid_traceparent = True
                logger.warning(
                    "The active trace context has a traceparent that is not"
                    " valid W3C trace context, so no trace headers are sent"
                )
            return request
        sampled = bool(int(match[4], 16) & 0x01)
        names = (
            TRACE_HEADERS
            if sampled or not self.respect_sampling_decision
            else ("traceparent",)
        )
        headers = request.headers
        for name in names:
            value = context.get(name)
            if value is not None and name not in headers:
                headers = headers.override(name, value)
        return replace(request, headers=headers)


def trace_request(
    request: Request,
    project_url: URL,
    *,
    propagator: TracePropagator | None,
    originate: bool,
) -> tuple[Request, str | None]:
    """`request` with its trace context, and the id of the trace when the
    SDK originated it.

    A request that carries a `traceparent` already, or goes to a host that
    `is_trace_host` rejects, is returned as it is. Otherwise the active trace
    of `propagator` wins, and a trace is originated only without one.
    """
    if "traceparent" in request.headers or not is_trace_host(
        request.url.host, project_url.host
    ):
        return request, None
    if propagator is not None:
        forwarded = propagator.forward(request)
        if forwarded is not None:
            return forwarded, None
    if not originate:
        return request, None
    trace_id = new_trace_id()
    return with_traceparent(request, trace_id), trace_id
