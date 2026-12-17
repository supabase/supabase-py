from __future__ import annotations

import datetime
import hashlib
from typing import TYPE_CHECKING

import pytest
from opentelemetry import baggage, context, trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_OFF
from opentelemetry.trace import SpanKind, StatusCode
from supabase import PostgrestAPIError, PostgrestErrorCode, StorageAPIError

from taskboard.board import ATTACHMENTS_BUCKET, NewTask
from taskboard.supabase_schema import (
    Functions,
    TaskAttachments,
    TaskAttachmentsRow,
    WorkerScans,
    WorkerScanStatus,
)

if TYPE_CHECKING:
    from opentelemetry.sdk.trace import ReadableSpan
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from taskboard.supabase_schema import ProjectsRow

    from .conftest import Traced, User


def trace_id(span: ReadableSpan) -> str:
    assert span.context is not None
    return trace.format_trace_id(span.context.trace_id)


def span_id(span: ReadableSpan) -> str:
    assert span.context is not None
    return trace.format_span_id(span.context.span_id)


def scan_spans(spans: InMemorySpanExporter) -> list[ReadableSpan]:
    return [
        span
        for span in spans.get_finished_spans()
        if span.name == "taskboard.scan" and (span.attributes or {}).get("scan.claimed")
    ]


async def attach(
    user: User, project: ProjectsRow, name: str, content: bytes
) -> TaskAttachmentsRow:
    task = await user.board.add_task(project.id, NewTask(title=f"Task for {name}"))
    return await user.board.attach(task.id, name, content, "text/plain")


async def attach_missing(
    user: User, project: ProjectsRow, name: str = "missing.txt"
) -> TaskAttachmentsRow:
    """Record an attachment whose upload never happened."""
    task = await user.board.add_task(project.id, NewTask(title="Lost upload"))
    return await (
        user.client.insert(TaskAttachments)
        .values(
            {
                "task_id": task.id,
                "object_path": f"{project.id}/{task.id}/{name}",
                "file_name": "missing.txt",
                "content_type": "text/plain",
                "size_bytes": 3,
            }
        )
        .returning()
        .single()
        .execute()
    )


async def test_every_request_of_a_scan_carries_its_trace(
    traced: Traced, spans: InMemorySpanExporter, alice: User, project: ProjectsRow
) -> None:
    await attach(alice, project, "note.txt", b"one two three")

    scan = await traced.scanner.run_one()

    assert scan is not None
    assert scan.status is WorkerScanStatus.DONE
    assert scan.sha256 == hashlib.sha256(b"one two three").hexdigest()
    (span,) = scan_spans(spans)
    assert {request.trace_id for request in traced.sent.requests} == {trace_id(span)}
    assert all(request.sampled for request in traced.sent.requests)
    assert [(r.method, r.path.split("/")[1]) for r in traced.sent.requests] == [
        ("POST", "rest"),
        ("GET", "rest"),
        ("GET", "storage"),
        ("PATCH", "rest"),
    ]
    assert scan.claim_trace_id == scan.finish_trace_id == trace_id(span)


async def test_a_request_names_the_span_that_sent_it_as_parent(
    traced: Traced, spans: InMemorySpanExporter, alice: User, project: ProjectsRow
) -> None:
    """Storage records no span, so its request names the scanner's span. The
    database records a client span, which the request names instead."""
    await attach(alice, project, "note.txt", b"hello")

    await traced.scanner.run_one()

    finished = spans.get_finished_spans()
    download = next(span for span in finished if span.name == "taskboard.download")
    storage_get = next(r for r in traced.sent.requests if r.path.startswith("/storage"))
    assert storage_get.parent_id == span_id(download)

    (scan,) = scan_spans(spans)
    claim = next(
        span
        for span in finished
        if (span.attributes or {}).get("supabase.postgrest.operation") == "rpc"
    )
    assert claim.kind is SpanKind.CLIENT
    assert claim.parent is not None
    assert trace.format_span_id(claim.parent.span_id) == span_id(scan)
    rpc = next(r for r in traced.sent.requests if r.path.endswith("/claim_scan"))
    assert rpc.parent_id == span_id(claim)


async def test_concurrent_scans_never_share_a_trace(
    traced: Traced, spans: InMemorySpanExporter, alice: User, project: ProjectsRow
) -> None:
    for number in range(6):
        await attach(alice, project, f"{number}.txt", b"x" * number)

    scans = await traced.scanner.drain(concurrency=3)

    assert [scan.status for scan in scans] == [WorkerScanStatus.DONE] * 6
    by_scan = {
        (span.attributes or {})["scan.id"]: trace_id(span) for span in scan_spans(spans)
    }
    assert len(set(by_scan.values())) == 6
    for scan in scans:
        assert scan.claim_trace_id == scan.finish_trace_id == by_scan[scan.id]


async def test_a_failed_scan_records_the_trace_of_the_failed_request(
    traced: Traced, spans: InMemorySpanExporter, alice: User, project: ProjectsRow
) -> None:
    await attach_missing(alice, project)

    scan = await traced.scanner.run_one()

    assert scan is not None
    assert scan.status is WorkerScanStatus.FAILED
    (span,) = scan_spans(spans)
    assert span.status.status_code is StatusCode.ERROR
    assert [event.name for event in span.events] == ["exception"]
    assert scan.error is not None
    assert scan.error.endswith(f"(trace {trace_id(span)})")
    assert scan.finish_trace_id == trace_id(span)


async def test_a_path_the_storage_client_rejects_fails_only_its_scan(
    traced: Traced, alice: User, project: ProjectsRow
) -> None:
    dotted = await attach_missing(alice, project, "./dot.txt")
    await attach(alice, project, "note.txt", b"abc")

    try:
        rejected, scanned = await traced.scanner.drain()
    finally:
        await (
            alice.client.delete(TaskAttachments)
            .where(TaskAttachments.id == dotted.id)
            .execute()
        )

    assert rejected.status is WorkerScanStatus.FAILED
    assert rejected.error is not None
    assert "dot segments" in rejected.error
    assert scanned.status is WorkerScanStatus.DONE


async def test_a_scan_whose_worker_died_is_claimed_again(
    traced: Traced, alice: User, project: ProjectsRow
) -> None:
    await attach(alice, project, "note.txt", b"abc")
    (abandoned,) = await traced.client.rpc(Functions.worker_claim_scan()).execute()
    assert await traced.scanner.run_one() is None

    an_hour_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=1)
    await (
        traced.client.update(WorkerScans)
        .values({"claimed_at": an_hour_ago})
        .where(WorkerScans.id == abandoned.id)
        .execute()
    )
    scan = await traced.scanner.run_one()

    assert scan is not None
    assert (scan.id, scan.attempts) == (abandoned.id, 2)
    assert scan.status is WorkerScanStatus.DONE


async def test_an_attachment_must_lie_in_the_folder_of_its_project(
    alice: User, project: ProjectsRow
) -> None:
    task = await alice.board.add_task(project.id, NewTask(title="Foreign file"))
    with pytest.raises(PostgrestAPIError) as caught:
        await (
            alice.client.insert(TaskAttachments)
            .values(
                {
                    "task_id": task.id,
                    "object_path": f"{project.id + 1}/1/secret.txt",
                    "file_name": "secret.txt",
                    "content_type": "text/plain",
                    "size_bytes": 3,
                }
            )
            .execute()
        )
    assert caught.value.code == PostgrestErrorCode.INSUFFICIENT_PRIVILEGE


async def test_without_a_span_each_call_gets_a_trace_of_its_own(
    traced: Traced, spans: InMemorySpanExporter
) -> None:
    """A database call roots a sampled trace in its client span. Storage
    records no span, so the client originates a trace that is not sampled."""
    await traced.client.select(TaskAttachments.id).limit(1).execute()
    with pytest.raises(StorageAPIError):
        await traced.client.storage.from_(ATTACHMENTS_BUCKET).download("missing.txt")

    select, download = traced.sent.requests
    (select_span,) = spans.get_finished_spans()
    assert select_span.parent is None
    assert select.trace_id == trace_id(select_span)
    assert select.sampled is True
    assert download.sampled is False
    assert download.trace_id != select.trace_id


async def test_without_trace_propagation_client_spans_and_logs_part_ways(
    untraced: Traced, spans: InMemorySpanExporter
) -> None:
    """Without `trace_propagation`, the database client span still joins the
    active trace, but the request tells the service another trace id. The
    Supabase logs of the request then cannot be found from the span."""
    spans.clear()
    with trace.get_tracer("test").start_as_current_span("outside") as outside:
        await untraced.client.select(TaskAttachments.id).limit(1).execute()

    (request,) = untraced.sent.requests
    select_span = next(s for s in spans.get_finished_spans() if s.name != "outside")
    outside_trace = trace.format_trace_id(outside.get_span_context().trace_id)
    assert trace_id(select_span) == outside_trace
    assert request.trace_id is not None
    assert request.trace_id != outside_trace
    assert request.sampled is False


async def test_an_unsampled_span_sends_only_its_traceparent(traced: Traced) -> None:
    unsampled = TracerProvider(sampler=ALWAYS_OFF).get_tracer("test")
    token = context.attach(baggage.set_baggage("tenant", "acme"))
    try:
        with trace.get_tracer("test").start_as_current_span("sampled"):
            await traced.client.select(TaskAttachments.id).limit(1).execute()
        with unsampled.start_as_current_span("unsampled") as span:
            await traced.client.select(TaskAttachments.id).limit(1).execute()
    finally:
        context.detach(token)

    sampled_request, unsampled_request = traced.sent.requests
    assert sampled_request.headers.get("baggage") == "tenant=acme"
    assert unsampled_request.trace_id == trace.format_trace_id(
        span.get_span_context().trace_id
    )
    assert unsampled_request.sampled is False
    assert "baggage" not in unsampled_request.headers
