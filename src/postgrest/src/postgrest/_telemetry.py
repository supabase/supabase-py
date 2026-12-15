"""The client span and the `http.client.request.duration` measurement of
each PostgREST call, as the `database.observability.client_spans`
capability of https://github.com/supabase/sdk defines them."""

from __future__ import annotations

from contextlib import AbstractContextManager, contextmanager
from time import perf_counter
from typing import TYPE_CHECKING, Literal, assert_never

from opentelemetry import context, metrics, trace
from opentelemetry.trace import SpanKind, StatusCode

from .request_builder import _preference_name
from .version import __version__

if TYPE_CHECKING:
    from collections.abc import Generator

    from opentelemetry.util.types import AttributeValue
    from supabase_utils.http._tracing import InstrumentCall
    from supabase_utils.http.request import Request, Response
    from yarl import URL

type Operation = Literal["select", "insert", "update", "upsert", "delete", "rpc"]

SCOPE = "supabase.postgrest"
REDACTED = "REDACTED"
SHAPING_KEYS = frozenset(("select", "order", "limit", "offset"))
DURATION_BUCKETS = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.075,
    0.1,
    0.25,
    0.5,
    0.75,
    1.0,
    2.5,
    5.0,
    7.5,
    10.0,
)

_tracer = trace.get_tracer(SCOPE, __version__)
_meter = metrics.get_meter(SCOPE, __version__)
try:
    _duration = _meter.create_histogram(
        "http.client.request.duration",
        unit="s",
        description="Duration of HTTP client requests.",
        explicit_bucket_boundaries_advisory=DURATION_BUCKETS,
    )
except TypeError:
    _duration = _meter.create_histogram(
        "http.client.request.duration",
        unit="s",
        description="Duration of HTTP client requests.",
    )


def _relative_path(url: URL, service_url: URL) -> tuple[str, ...]:
    base = tuple(part for part in service_url.parts if part not in ("/", ""))
    parts = tuple(part for part in url.parts if part not in ("/", ""))
    return parts[len(base) :] if parts[: len(base)] == base else parts


def _resolves_duplicates(request: Request) -> bool:
    return any(
        _preference_name(preference) == "resolution"
        for value in request.headers.get_list("Prefer") or []
        for preference in value.split(",")
    )


def _operation(request: Request) -> Operation:
    match request.method:
        case "GET" | "HEAD":
            return "select"
        case "POST":
            return "upsert" if _resolves_duplicates(request) else "insert"
        case "PUT":
            return "upsert"
        case "PATCH":
            return "update"
        case "DELETE":
            return "delete"
        case method:
            assert_never(method)


def supabase_attributes(request: Request, service_url: URL) -> dict[str, str]:
    """The `supabase.postgrest.*` attributes of `request`, a call to the
    PostgREST service at `service_url`."""
    path = _relative_path(request.url, service_url)
    if len(path) == 2 and path[0] == "rpc":
        return {
            "supabase.postgrest.operation": "rpc",
            "supabase.postgrest.function": path[1],
        }
    attributes: dict[str, str] = {"supabase.postgrest.operation": _operation(request)}
    if path:
        attributes["supabase.postgrest.table"] = path[-1]
    return attributes


def redacted_url(url: URL, *, rpc: bool) -> str:
    """`url` without user info and fragment, and with every query value
    replaced by `REDACTED`, except the values of the shaping keys of a
    call that is not `rpc`."""
    bare = str(url.with_user(None).with_query(None).with_fragment(None))
    if not url.raw_query_string:
        return bare
    pairs: list[str] = []
    for pair in url.raw_query_string.split("&"):
        key, separator, _ = pair.partition("=")
        if not separator or (not rpc and key in SHAPING_KEYS):
            pairs.append(pair)
        else:
            pairs.append(f"{key}={REDACTED}")
    return f"{bare}?{'&'.join(pairs)}"


def _error_type(outcome: Response | BaseException | None) -> str | None:
    if isinstance(outcome, BaseException):
        return type(outcome).__qualname__
    if outcome is not None and outcome.status_code >= 400:
        return str(outcome.status_code)
    return None


class _Call:
    def __init__(self) -> None:
        self.outcome: Response | BaseException | None = None

    def response(self, response: Response) -> None:
        self.outcome = response


def call_instrumentation(service_url: URL) -> InstrumentCall:
    """Records the client span and the duration of each call to the
    PostgREST service at `service_url`."""

    def instrument_call(request: Request) -> AbstractContextManager[_Call]:
        return _instrument_call(request, service_url)

    return instrument_call


@contextmanager
def _instrument_call(request: Request, service_url: URL) -> Generator[_Call]:
    """The span is the active one while the call runs, so the trace context
    sent with the call names it as the parent, but only when it records."""
    url = request.url
    supabase = supabase_attributes(request, service_url)
    common: dict[str, AttributeValue] = {
        "http.request.method": request.method,
        "server.address": url.host or "",
        "server.port": url.port or 0,
        **supabase,
    }
    span = _tracer.start_span(
        f"{request.method} {url.raw_path}",
        kind=SpanKind.CLIENT,
        attributes={
            **common,
            "url.full": redacted_url(
                url, rpc=supabase["supabase.postgrest.operation"] == "rpc"
            ),
        },
    )
    token = (
        context.attach(trace.set_span_in_context(span)) if span.is_recording() else None
    )
    call = _Call()
    started = perf_counter()
    try:
        yield call
    except BaseException as error:
        call.outcome = error
        raise
    finally:
        duration = perf_counter() - started
        if token is not None:
            context.detach(token)
        outcome = call.outcome
        attributes = {**common, "url.scheme": url.scheme}
        if outcome is not None and not isinstance(outcome, BaseException):
            span.set_attribute("http.response.status_code", outcome.status_code)
            attributes["http.response.status_code"] = outcome.status_code
        error_type = _error_type(outcome)
        if error_type is not None:
            span.set_attribute("error.type", error_type)
            span.set_status(StatusCode.ERROR)
            attributes["error.type"] = error_type
        span.end()
        _duration.record(duration, attributes)
