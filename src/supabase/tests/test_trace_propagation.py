import re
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
from supabase_functions import FunctionsHTTPError

from supabase import TracePropagationOptions
from supabase.httpx import create_async_client, create_client

PROJECT_URL = "https://project.supabase.co"
KEY = "publishable-key"
TRACE_ID = 0x0AF7651916CD43DD8448EB211C80319C
SPAN_ID = 0xB7AD6B7169203331
SAMPLED = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
UNSAMPLED = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-00"
ORIGINATED = re.compile(r"00-[0-9a-f]{32}-[0-9a-f]{16}-00")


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
    seen: list[httpx.Request], *, status_codes: tuple[int, ...] = ()
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status = status_codes[len(seen) - 1] if len(seen) <= len(status_codes) else 200
        return httpx.Response(status, json=[])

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


def test_the_active_trace_wins_over_origination() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
            originate_traces=True,
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert seen[0].headers["traceparent"] == SAMPLED


def test_without_trace_propagation_the_active_trace_is_not_forwarded() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(PROJECT_URL, KEY, http_session=http_client) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert ORIGINATED.fullmatch(seen[0].headers["traceparent"])
    assert "tracestate" not in seen[0].headers
    assert "baggage" not in seen[0].headers


def test_originates_a_trace_without_an_active_span() -> None:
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

    assert ORIGINATED.fullmatch(seen[0].headers["traceparent"])


def test_sends_no_trace_headers_without_an_active_span_or_origination() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
            originate_traces=False,
        ) as client,
    ):
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {}


def test_forwards_the_active_trace_with_origination_off() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
            originate_traces=False,
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert seen[0].headers["traceparent"] == SAMPLED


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


def test_an_invalid_active_traceparent_is_dropped_and_not_replaced() -> None:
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
        propagator = client.postgrest.executor.trace_propagator
        assert propagator is not None
        propagator.inject = lambda carrier: carrier.update(
            {
                "traceparent": "00-00000000000000000000000000000000-b7ad6b7169203331-01",
                "tracestate": "vendor=value",
            }
        )
        client.table("countries").select("*").execute()

    assert trace_headers(seen[0]) == {}


def test_schema_keeps_trace_propagation() -> None:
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
        client.schema("private").table("countries").select("*").execute()

    assert seen[0].headers["traceparent"] == SAMPLED


def test_with_token_shares_trace_propagation() -> None:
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
        derived = client.with_token("user-jwt")
        derived.table("countries").select("*").execute()

        assert (
            derived.postgrest.executor.trace_propagator
            is client.postgrest.executor.trace_propagator
        )
    assert seen[0].headers["traceparent"] == SAMPLED


def test_every_retry_attempt_forwards_the_same_traceparent() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen, status_codes=(503,)) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
    ):
        client.table("countries").select("*").execute()

    assert [request.headers["traceparent"] for request in seen] == [SAMPLED, SAMPLED]


def test_the_error_of_a_failed_request_has_the_forwarded_trace_id() -> None:
    seen: list[httpx.Request] = []
    with (
        recording_client(seen, status_codes=(500,)) as http_client,
        create_client(
            PROJECT_URL,
            KEY,
            http_session=http_client,
            trace_propagation=TracePropagationOptions(),
        ) as client,
        active_span(sampled=True),
        pytest.raises(FunctionsHTTPError) as raised,
    ):
        client.functions.invoke("hello", retry=False)

    assert raised.value.trace_id == f"{TRACE_ID:032x}"


async def test_realtime_broadcasts_use_the_trace_propagator() -> None:
    async with await create_async_client(
        PROJECT_URL, KEY, trace_propagation=TracePropagationOptions()
    ) as client:
        assert client.realtime.trace_propagator is not None
        assert client.realtime.trace_propagator is client.auth.executor.trace_propagator


def test_trace_propagation_needs_opentelemetry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "opentelemetry", None)

    with pytest.raises(ImportError, match=r"supabase\[opentelemetry\]"):
        create_client(PROJECT_URL, KEY, trace_propagation=TracePropagationOptions())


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
