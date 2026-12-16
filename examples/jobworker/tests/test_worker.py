from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from opentelemetry import baggage, context, trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF
from opentelemetry.trace import SpanKind, StatusCode
from supabase import StorageAPIError

from jobworker.supabase_schema import JobqueueJobStatus
from jobworker.worker import INPUTS_BUCKET

if TYPE_CHECKING:
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from .conftest import Traced


def trace_id(span: ReadableSpan) -> str:
    assert span.context is not None
    return trace.format_trace_id(span.context.trace_id)


def span_id(span: ReadableSpan) -> str:
    assert span.context is not None
    return trace.format_span_id(span.context.span_id)


def job_spans(spans: InMemorySpanExporter) -> list[ReadableSpan]:
    return [
        span
        for span in spans.get_finished_spans()
        if span.name == "jobworker.job" and (span.attributes or {}).get("job.claimed")
    ]


async def test_every_request_of_a_job_carries_its_trace(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    await traced.worker.enqueue("note.txt", "one two three")
    traced.sent.requests.clear()

    job = await traced.worker.run_one()

    assert job is not None
    assert job.status is JobqueueJobStatus.DONE
    assert job.word_count == 3
    (span,) = job_spans(spans)
    assert {request.trace_id for request in traced.sent.requests} == {trace_id(span)}
    assert all(r.sampled for r in traced.sent.requests)
    assert [(r.method, r.path.split("/")[1]) for r in traced.sent.requests] == [
        ("POST", "rest"),
        ("GET", "storage"),
        ("POST", "storage"),
        ("PATCH", "rest"),
    ]
    assert job.claim_trace_id == job.finish_trace_id == trace_id(span)
    assert await traced.worker.output(job) == {"job_id": job.id, "word_count": 3}


async def test_a_request_names_the_span_that_sent_it_as_parent(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    """Storage records no span, so its request names the worker's span. The
    database records a client span, which the request names instead."""
    await traced.worker.enqueue("note.txt", "hello")
    traced.sent.requests.clear()
    spans.clear()

    await traced.worker.run_one()

    finished = spans.get_finished_spans()
    download = next(span for span in finished if span.name == "jobworker.download")
    storage_get = next(r for r in traced.sent.requests if r.method == "GET")
    assert storage_get.parent_id == span_id(download)

    (job,) = job_spans(spans)
    claim = next(
        span
        for span in finished
        if (span.attributes or {}).get("supabase.postgrest.operation") == "rpc"
    )
    assert claim.kind is SpanKind.CLIENT
    assert claim.parent is not None
    assert trace.format_span_id(claim.parent.span_id) == span_id(job)
    rpc = next(r for r in traced.sent.requests if r.path.endswith("/claim_job"))
    assert rpc.parent_id == span_id(claim)


async def test_concurrent_jobs_never_share_a_trace(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    for number in range(6):
        await traced.worker.enqueue(f"{number}.txt", "word " * number)

    jobs = await traced.worker.drain(concurrency=3)

    assert [job.word_count for job in jobs] == [0, 1, 2, 3, 4, 5]
    by_job = {
        (span.attributes or {})["job.id"]: trace_id(span) for span in job_spans(spans)
    }
    assert len(set(by_job.values())) == 6
    for job in jobs:
        assert job.claim_trace_id == job.finish_trace_id == by_job[job.id]


async def test_a_failed_job_records_the_trace_of_the_failed_request(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    await traced.worker.enqueue_missing("missing/nowhere.txt")

    job = await traced.worker.run_one()

    assert job is not None
    assert job.status is JobqueueJobStatus.FAILED
    (span,) = job_spans(spans)
    assert span.status.status_code is StatusCode.ERROR
    assert [event.name for event in span.events] == ["exception"]
    assert job.error is not None
    assert job.error.endswith(f"(trace {trace_id(span)})")
    assert job.finish_trace_id == trace_id(span)


async def test_without_a_span_each_call_gets_a_trace_of_its_own(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    """A database call roots a sampled trace in its client span. Storage
    records no span, so the client originates a trace that is not sampled."""
    await traced.worker.enqueue_missing("a.txt")
    with pytest.raises(StorageAPIError):
        await traced.client.storage.from_(INPUTS_BUCKET).download("missing.txt")

    insert, download = traced.sent.requests
    (insert_span,) = spans.get_finished_spans()
    assert insert_span.parent is None
    assert insert.trace_id == trace_id(insert_span)
    assert insert.sampled is True
    assert download.sampled is False
    assert download.trace_id != insert.trace_id


async def test_without_trace_propagation_client_spans_and_logs_part_ways(
    untraced: Traced, spans: InMemorySpanExporter
) -> None:
    """Without `trace_propagation`, the database client span still joins the
    active trace, but the request tells the service another trace id. The
    Supabase logs of the request then cannot be found from the span."""
    spans.clear()
    with trace.get_tracer("test").start_as_current_span("outside") as outside:
        await untraced.worker.enqueue_missing("c.txt")

    (request,) = untraced.sent.requests
    insert_span = next(s for s in spans.get_finished_spans() if s.name != "outside")
    outside_trace = trace.format_trace_id(outside.get_span_context().trace_id)
    assert trace_id(insert_span) == outside_trace
    assert request.trace_id is not None
    assert request.trace_id != outside_trace
    assert request.sampled is False


async def test_an_unsampled_span_sends_only_its_traceparent(traced: Traced) -> None:
    unsampled = TracerProvider(sampler=ALWAYS_OFF).get_tracer("test")
    token = context.attach(baggage.set_baggage("tenant", "acme"))
    try:
        with trace.get_tracer("test").start_as_current_span("sampled"):
            await traced.worker.enqueue_missing("sampled.txt")
        with unsampled.start_as_current_span("unsampled") as span:
            await traced.worker.enqueue_missing("unsampled.txt")
    finally:
        context.detach(token)

    sampled_request, unsampled_request = traced.sent.requests
    assert sampled_request.headers.get("baggage") == "tenant=acme"
    assert unsampled_request.trace_id == trace.format_trace_id(
        span.get_span_context().trace_id
    )
    assert unsampled_request.sampled is False
    assert "baggage" not in unsampled_request.headers
