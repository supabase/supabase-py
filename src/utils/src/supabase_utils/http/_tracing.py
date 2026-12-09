"""W3C Trace Context for the requests the SDK sends to Supabase hosts.

See https://www.w3.org/TR/trace-context/.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import replace
from typing import TYPE_CHECKING

from .._urls import is_loopback_host

if TYPE_CHECKING:
    from yarl import URL

    from .headers import Headers
    from .request import Request

TRACE_HEADERS = ("traceparent", "tracestate", "baggage")

_SUPABASE_DOMAINS = (".supabase.co", ".supabase.in")
_TRACEPARENT = re.compile(
    r"([0-9a-f]{2})-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}(-[0-9a-zA-Z.-]*)?"
)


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


def originate_trace(request: Request, project_url: URL) -> tuple[Request, str | None]:
    """`request` with a `traceparent` the SDK originated, and its trace id.

    A request that carries a `traceparent` already, or goes to a host that
    `is_trace_host` rejects, is returned as it is, with None.
    """
    if "traceparent" in request.headers or not is_trace_host(
        request.url.host, project_url.host
    ):
        return request, None
    trace_id = new_trace_id()
    return with_traceparent(request, trace_id), trace_id


def with_traceparent(request: Request, trace_id: str) -> Request:
    """`request` with a `traceparent` in `trace_id` and a new parent id."""
    return replace(
        request,
        headers=request.headers.override(
            "traceparent", originated_traceparent(trace_id)
        ),
    )


def trace_id_of(headers: Headers) -> str | None:
    """The trace id of the `traceparent` in `headers`, or None without a
    valid one."""
    traceparent = headers.get("traceparent")
    if traceparent is None:
        return None
    match = _TRACEPARENT.fullmatch(traceparent.strip())
    if match is None or match[1] == "ff" or not match[2].strip("0"):
        return None
    if match[1] == "00" and match[3] is not None:
        return None
    return match[2]
