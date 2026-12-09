import logging
import sys
from collections.abc import Generator
from contextlib import contextmanager

import httpx
import pytest
from opentelemetry import baggage, context, trace
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanContext,
    TraceFlags,
    TraceState,
)
from supabase_utils.http.headers import Headers
from supabase_utils.http.request import Request
from yarl import URL

from supabase import TracePropagationOptions
from supabase._tracing import (
    TracePropagation,
    TracingAsyncHttpSession,
    _is_valid_traceparent,
)
from supabase.httpx import create_async_client, create_client

PROJECT_URL = "https://project.supabase.co"
KEY = "publishable-key"
TRACE_ID = 0x0AF7651916CD43DD8448EB211C80319C
SPAN_ID = 0xB7AD6B7169203331
SAMPLED = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
UNSAMPLED = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-00"


@contextmanager
def active_span(*, sampled: bool) -> Generator[None]:
    span = NonRecordingSpan(
        SpanContext(
            trace_id=TRACE_ID,
            span_id=SPAN_ID,
            is_remote=False,
            trace_flags=TraceFlags(TraceFlags.SAMPLED if sampled else 0),
            trace_state=TraceState([("vendor", "value")]),
        )
    )
    active_context = baggage.set_baggage(
        "user", "alice", context=trace.set_span_in_context(span)
    )
    token = context.attach(active_context)
    try:
        yield
    finally:
        context.detach(token)


def recording_client(
    seen: list[httpx.Request],
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    return httpx.Client(transport=httpx.MockTransport(handler))


def trace_headers(request: httpx.Request) -> dict[str, str]:
    return {
        name: request.headers[name]
        for name in ("traceparent", "tracestate", "baggage")
        if name in request.headers
    }


def test_sends_the_active_trace_context_to_every_service() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()
        client.functions.invoke("hello")
        client.storage.list_buckets()

    assert len(seen) == 3
    for request in seen:
        assert trace_headers(request) == {
            "traceparent": SAMPLED,
            "tracestate": "vendor=value",
            "baggage": "user=alice",
        }


async def test_async_client_sends_the_active_trace_context() -> None:
    seen: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[])

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client,
        await create_async_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
    ):
        with active_span(sampled=True):
            await client.table("countries").select("*").execute()

    assert trace_headers(seen[0])["traceparent"] == SAMPLED


def test_sends_no_trace_headers_by_default() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(PROJECT_URL, KEY, http_session=http_client) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {}


def test_sends_no_trace_headers_without_an_active_span() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {}


def test_unsampled_trace_sends_only_its_traceparent() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=False),
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {"traceparent": UNSAMPLED}


def test_unsampled_trace_sends_everything_when_sampling_is_not_respected() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(respect_sampling_decision=False),
        ) as client,
        active_span(sampled=False),
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {
        "traceparent": UNSAMPLED,
        "tracestate": "vendor=value",
        "baggage": "user=alice",
    }


def test_keeps_a_traceparent_set_through_the_headers() -> None:
    own = "00-11111111111111111111111111111111-2222222222222222-01"
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            headers={"Traceparent": own},
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {"traceparent": own}


def test_with_token_keeps_trace_propagation() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
    ):
        client.with_token("user-jwt").table("countries").select("*").execute()

    assert trace_headers(seen[0])["traceparent"] == SAMPLED


def test_every_retry_attempt_carries_the_trace_context() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(503 if len(seen) == 1 else 200, json=[])

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert len(seen) == 2
    assert all(trace_headers(request)["traceparent"] == SAMPLED for request in seen)


def request_to(url: str) -> Request:
    return Request(
        url=URL(url),
        method="GET",
        headers=Headers.empty(),
        content=None,
        delay=None,
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/rest/v1/countries",
        "https://other.supabase.co/rest/v1/countries",
        "https://project.supabase.in/rest/v1/countries",
        "http://localhost:54321/rest/v1/countries",
        "http://127.0.0.1:54321/rest/v1/countries",
        "http://[::1]:54321/rest/v1/countries",
    ],
)
def test_adds_trace_headers_for_supabase_hosts(url: str) -> None:
    propagation = TracePropagation(
        URL("https://api.example.com"), TracePropagationOptions()
    )
    with active_span(sampled=True):
        request = propagation.apply(request_to(url))

    assert request.headers.get("traceparent") == SAMPLED


@pytest.mark.parametrize(
    "url",
    [
        "https://attacker.example/upload",
        "https://supabase.co.attacker.example/upload",
        "https://notsupabase.co/upload",
    ],
)
def test_adds_no_trace_headers_for_other_hosts(url: str) -> None:
    propagation = TracePropagation(URL(PROJECT_URL), TracePropagationOptions())
    with active_span(sampled=True):
        request = propagation.apply(request_to(url))

    assert "traceparent" not in request.headers


@pytest.mark.parametrize(
    ("traceparent", "valid"),
    [
        (SAMPLED, True),
        (UNSAMPLED, True),
        ("01-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01-future", True),
        ("00-0AF7651916CD43DD8448EB211C80319C-b7ad6b7169203331-01", False),
        ("00-00000000000000000000000000000000-b7ad6b7169203331-01", False),
        ("00-0af7651916cd43dd8448eb211c80319c-0000000000000000-01", False),
        ("ff-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01", False),
        ("00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01-extra", False),
        ("00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331", False),
    ],
)
def test_validates_traceparent(traceparent: str, valid: bool) -> None:
    assert _is_valid_traceparent(traceparent) is valid


def test_sends_no_trace_headers_for_an_invalid_traceparent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    propagation = TracePropagation(URL(PROJECT_URL), TracePropagationOptions())
    propagation._inject = lambda carrier: carrier.update(
        {
            "traceparent": "00-00000000000000000000000000000000-b7ad6b7169203331-01",
            "tracestate": "vendor=value",
        }
    )

    with caplog.at_level(logging.WARNING, logger="supabase.tracing"):
        first = propagation.apply(request_to(PROJECT_URL))
        second = propagation.apply(request_to(PROJECT_URL))

    assert len(first.headers) == 0
    assert len(second.headers) == 0
    assert len(caplog.records) == 1


def test_trace_propagation_needs_opentelemetry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)

    with pytest.raises(ImportError, match=r"supabase\[opentelemetry\]"):
        create_client(PROJECT_URL, KEY, trace_propagation=TracePropagationOptions())


async def test_realtime_broadcasts_go_through_trace_propagation() -> None:
    async with await create_async_client(
        PROJECT_URL, KEY, trace_propagation=TracePropagationOptions()
    ) as client:
        assert isinstance(client.realtime.http_session, TracingAsyncHttpSession)
        assert client.realtime.http_session.session is client.http_session


def test_without_opentelemetry_no_http_client_is_created(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    created: list[object] = []

    def record(**kwargs: object) -> None:
        created.append(kwargs)

    monkeypatch.setattr("supabase.httpx.SyncHttpxClient", record)

    with pytest.raises(ImportError):
        create_client(PROJECT_URL, KEY, trace_propagation=TracePropagationOptions())

    assert created == []


def test_with_token_shares_the_trace_propagation_of_its_client() -> None:
    with create_client(
        PROJECT_URL, KEY, trace_propagation=TracePropagationOptions()
    ) as client:
        derived = client.with_token("user-jwt")

        assert derived._trace_propagation is client._trace_propagation
