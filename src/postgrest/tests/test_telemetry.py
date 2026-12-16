import importlib
import sys
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient, Client, ConnectError, MockTransport, Request, Response
from opentelemetry import metrics, propagate, trace
from opentelemetry.sdk.metrics import Histogram, MeterProvider
from opentelemetry.sdk.metrics.export import (
    AggregationTemporality,
    HistogramDataPoint,
    InMemoryMetricReader,
)
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanContext,
    SpanKind,
    StatusCode,
    TraceFlags,
)
from supabase_utils.http import io
from supabase_utils.http._tracing import TracePropagator
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.errors import SupabaseTransportError
from supabase_utils.http.headers import Headers
from supabase_utils.http.request import Request as SupabaseRequest
from yarl import URL

from postgrest import AsyncPostgrestClient, PostgrestAPIError, SyncPostgrestClient
from postgrest._telemetry import redacted_url, supabase_attributes

SERVICE_URL = "https://example.supabase.co/rest/v1"

type Handler = Callable[[Request], Response]

_spans = InMemorySpanExporter()
_metrics = InMemoryMetricReader(
    preferred_temporality={Histogram: AggregationTemporality.DELTA}
)
_tracer_provider = TracerProvider()
_tracer_provider.add_span_processor(SimpleSpanProcessor(_spans))
trace.set_tracer_provider(_tracer_provider)
metrics.set_meter_provider(MeterProvider(metric_readers=[_metrics]))


@pytest.fixture(autouse=True)
def spans() -> Iterator[InMemorySpanExporter]:
    _spans.clear()
    _metrics.get_metrics_data()
    yield _spans
    _spans.clear()


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(io, "time", SimpleNamespace(sleep=sleeps.append))
    return sleeps


def ok(request: Request) -> Response:
    return Response(200, json=[])


def sync_client(handler: Handler = ok) -> SyncPostgrestClient:
    return SyncPostgrestClient(
        SERVICE_URL,
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
    )


def only_span(spans: InMemorySpanExporter) -> ReadableSpan:
    (span,) = spans.get_finished_spans()
    return span


def duration_points() -> list[HistogramDataPoint]:
    data = _metrics.get_metrics_data()
    if data is None:
        return []
    return [
        point
        for resource in data.resource_metrics
        for scope in resource.scope_metrics
        if scope.scope.name == "supabase.postgrest"
        for metric in scope.metrics
        if metric.name == "http.client.request.duration"
        for point in metric.data.data_points
        if isinstance(point, HistogramDataPoint)
    ]


def query_pairs(url: str) -> set[str]:
    return set(url.partition("?")[2].split("&"))


def test_a_select_records_a_client_span(spans: InMemorySpanExporter) -> None:
    sync_client().from_("users").select("id,email").eq("email", "john@doe.com").order(
        "created_at", desc=True
    ).limit(10).execute()

    span = only_span(spans)
    assert span.name == "GET /rest/v1/users"
    assert span.kind == SpanKind.CLIENT
    assert span.instrumentation_scope is not None
    assert span.instrumentation_scope.name == "supabase.postgrest"
    assert span.status.status_code == StatusCode.UNSET
    attributes = dict(span.attributes or {})
    url = str(attributes.pop("url.full"))
    assert url.startswith("https://example.supabase.co/rest/v1/users?")
    assert query_pairs(url) == {
        "email=REDACTED",
        "limit=10",
        "order=created_at.desc",
        "select=id,email",
    }
    assert attributes == {
        "http.request.method": "GET",
        "server.address": "example.supabase.co",
        "server.port": 443,
        "supabase.postgrest.operation": "select",
        "supabase.postgrest.table": "users",
        "http.response.status_code": 200,
    }


def test_a_call_records_its_duration() -> None:
    sync_client().from_("users").select("*").execute()

    (point,) = duration_points()
    assert point.count == 1
    assert dict(point.attributes or {}) == {
        "http.request.method": "GET",
        "server.address": "example.supabase.co",
        "server.port": 443,
        "url.scheme": "https",
        "supabase.postgrest.operation": "select",
        "supabase.postgrest.table": "users",
        "http.response.status_code": 200,
    }


def test_an_rpc_call_redacts_every_query_value(spans: InMemorySpanExporter) -> None:
    sync_client().rpc("get_scores", {"player": "john"}, read_only=True).select(
        "id"
    ).execute()

    span = only_span(spans)
    assert span.name == "GET /rest/v1/rpc/get_scores"
    attributes = dict(span.attributes or {})
    assert query_pairs(str(attributes["url.full"])) == {
        "player=REDACTED",
        "select=REDACTED",
    }
    assert attributes["supabase.postgrest.operation"] == "rpc"
    assert attributes["supabase.postgrest.function"] == "get_scores"
    assert "supabase.postgrest.table" not in attributes


def test_an_error_response_fails_the_span(spans: InMemorySpanExporter) -> None:
    def not_found(request: Request) -> Response:
        return Response(404, json={"message": "missing"})

    with pytest.raises(PostgrestAPIError):
        sync_client(not_found).from_("users").select("*").execute()

    span = only_span(spans)
    assert span.status.status_code == StatusCode.ERROR
    attributes = dict(span.attributes or {})
    assert attributes["http.response.status_code"] == 404
    assert attributes["error.type"] == "404"
    (point,) = duration_points()
    assert (point.attributes or {})["error.type"] == "404"


def test_a_transport_failure_fails_the_span(
    spans: InMemorySpanExporter, sleeps: list[float]
) -> None:
    def unreachable(request: Request) -> Response:
        raise ConnectError("unreachable", request=request)

    with pytest.raises(SupabaseTransportError) as error:
        sync_client(unreachable).from_("users").select("*").execute()

    span = only_span(spans)
    assert span.status.status_code == StatusCode.ERROR
    attributes = dict(span.attributes or {})
    assert attributes["error.type"] == type(error.value).__qualname__
    assert "http.response.status_code" not in attributes


def test_retries_share_one_span(
    spans: InMemorySpanExporter, sleeps: list[float]
) -> None:
    seen: list[Request] = []

    def flaky(request: Request) -> Response:
        seen.append(request)
        if len(seen) < 3:
            return Response(503, json={"message": "unavailable"})
        return Response(200, json=[])

    sync_client(flaky).from_("users").select("*").execute()

    assert len(seen) == 3
    assert (only_span(spans).attributes or {})["http.response.status_code"] == 200
    (point,) = duration_points()
    assert point.count == 1


def test_a_call_rejected_before_sending_records_nothing(
    spans: InMemorySpanExporter,
) -> None:
    with pytest.raises(ValueError, match="no filter"):
        sync_client().from_("users").update({"name": "x"}).execute()

    assert spans.get_finished_spans() == ()
    assert duration_points() == []


def test_without_opentelemetry_no_call_is_instrumented(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    monkeypatch.delitem(sys.modules, "postgrest._telemetry")
    monkeypatch.delitem(sys.modules, "postgrest.client")
    client = importlib.import_module("postgrest.client")

    assert client.call_instrumentation is None


def test_a_service_url_with_a_trailing_slash(spans: InMemorySpanExporter) -> None:
    attributes = supabase_attributes(
        request("GET", "rpc/get_scores"), URL(f"{SERVICE_URL}/")
    )

    assert attributes == {
        "supabase.postgrest.operation": "rpc",
        "supabase.postgrest.function": "get_scores",
    }


def propagating_client(seen: list[Request]) -> SyncPostgrestClient:
    def handler(request: Request) -> Response:
        seen.append(request)
        return Response(200, json=[])

    client = sync_client(handler)
    client.executor.trace_propagator = TracePropagator(inject=propagate.inject)
    return client


def test_the_propagated_trace_names_the_span_as_parent(
    spans: InMemorySpanExporter,
) -> None:
    seen: list[Request] = []
    with trace.get_tracer("app").start_as_current_span("app"):
        propagating_client(seen).from_("users").select("*").execute()

    postgrest = next(s for s in spans.get_finished_spans() if s.name != "app")
    assert postgrest.context is not None
    _, trace_id, parent_id, _ = seen[0].headers["traceparent"].split("-")
    assert int(trace_id, 16) == postgrest.context.trace_id
    assert int(parent_id, 16) == postgrest.context.span_id


def test_a_span_that_does_not_record_leaves_the_active_trace(
    spans: InMemorySpanExporter,
) -> None:
    seen: list[Request] = []
    app = SpanContext(
        trace_id=0x0AF7651916CD43DD8448EB211C80319C,
        span_id=0xB7AD6B7169203331,
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.DEFAULT),
    )
    with trace.use_span(NonRecordingSpan(app)):
        propagating_client(seen).from_("users").select("*").execute()

    assert spans.get_finished_spans() == ()
    assert seen[0].headers["traceparent"] == (
        "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-00"
    )


async def test_an_async_call_records_a_client_span(
    spans: InMemorySpanExporter,
) -> None:
    seen: list[Request] = []

    def handler(request: Request) -> Response:
        seen.append(request)
        return Response(201, json=[])

    client = AsyncPostgrestClient(
        SERVICE_URL,
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
    )
    client.executor.trace_propagator = TracePropagator(inject=propagate.inject)
    await client.from_("users").insert({"name": "x"}).execute()

    span = only_span(spans)
    assert span.name == "POST /rest/v1/users"
    assert span.context is not None
    assert (span.attributes or {})["supabase.postgrest.operation"] == "insert"
    _, _, parent_id, _ = seen[0].headers["traceparent"].split("-")
    assert int(parent_id, 16) == span.context.span_id


def request(method: Any, path: str, **headers: str) -> SupabaseRequest:
    return SupabaseRequest(
        url=URL(f"{SERVICE_URL}/{path}"),
        method=method,
        headers=Headers.from_mapping(headers),
        content=None,
        delay=None,
    )


@pytest.mark.parametrize(
    ("method", "path", "headers", "expected"),
    [
        ("GET", "users", {}, {"operation": "select", "table": "users"}),
        ("HEAD", "users", {}, {"operation": "select", "table": "users"}),
        ("POST", "users", {}, {"operation": "insert", "table": "users"}),
        (
            "POST",
            "users",
            {"Prefer": "return=minimal,resolution=merge-duplicates"},
            {"operation": "upsert", "table": "users"},
        ),
        (
            "POST",
            "users",
            {"Prefer": "return=minimal, Resolution=ignore-duplicates"},
            {"operation": "upsert", "table": "users"},
        ),
        (
            "POST",
            "users",
            {"Prefer": "missing=default"},
            {"operation": "insert", "table": "users"},
        ),
        ("PUT", "users", {}, {"operation": "upsert", "table": "users"}),
        ("PATCH", "users", {}, {"operation": "update", "table": "users"}),
        ("DELETE", "users", {}, {"operation": "delete", "table": "users"}),
        ("POST", "rpc/get_scores", {}, {"operation": "rpc", "function": "get_scores"}),
        ("HEAD", "rpc/get_scores", {}, {"operation": "rpc", "function": "get_scores"}),
    ],
)
def test_supabase_attributes(
    method: str, path: str, headers: dict[str, str], expected: dict[str, str]
) -> None:
    assert supabase_attributes(request(method, path, **headers), URL(SERVICE_URL)) == {
        f"supabase.postgrest.{name}": value for name, value in expected.items()
    }


@pytest.mark.parametrize(
    ("url", "rpc", "expected"),
    [
        (
            "https://example.supabase.co/rest/v1/users"
            "?select=id%2Cemail&email=eq.john@doe.com&order=created_at.desc&limit=10",
            False,
            "https://example.supabase.co/rest/v1/users"
            "?select=id%2Cemail&email=REDACTED&order=created_at.desc&limit=10",
        ),
        (
            "https://example.supabase.co/rest/v1/users"
            "?posts.order=id&offset=5&id=eq.1&id=eq.2",
            False,
            "https://example.supabase.co/rest/v1/users"
            "?posts.order=REDACTED&offset=5&id=REDACTED&id=REDACTED",
        ),
        (
            "https://user:secret@example.supabase.co:8443/rest/v1/users"
            "?Select=id&flag#fragment",
            False,
            "https://example.supabase.co:8443/rest/v1/users?Select=REDACTED&flag",
        ),
        (
            "http://localhost:54321/rest/v1/rpc/f?select=id&limit=1&order=a",
            True,
            "http://localhost:54321/rest/v1/rpc/f"
            "?select=REDACTED&limit=REDACTED&order=REDACTED",
        ),
        (
            "https://example.supabase.co/rest/v1/users",
            False,
            "https://example.supabase.co/rest/v1/users",
        ),
    ],
)
def test_redacted_url(url: str, rpc: bool, expected: str) -> None:
    assert redacted_url(URL(url, encoded=True), rpc=rpc) == expected
