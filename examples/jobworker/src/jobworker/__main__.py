"""Command line of the jobworker example.

jobworker demo    queue a few files, drain the queue and print the spans
jobworker drain   drain the queue once, printing the spans

Set SUPABASE_URL and SUPABASE_SECRET_KEY. The spans go to the console, so no
collector is needed. Point OTEL_EXPORTER_* at a collector in a real
deployment, with the exporter of your choice.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from typing import TYPE_CHECKING, override

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from supabase import AsyncClient, TracePropagationOptions, create_async_client

from .worker import Worker

if TYPE_CHECKING:
    from collections.abc import Sequence

    from opentelemetry.sdk.trace import ReadableSpan

SAMPLE_FILES = {
    "haiku.txt": "an old silent pond a frog jumps into the pond splash silence again",
    "empty.txt": "",
    "pangram.txt": "the quick brown fox jumps over the lazy dog",
}


class OneLineExporter(SpanExporter):
    """Prints each finished span on one line, with its trace id."""

    @override
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            context = span.get_span_context()
            trace_id = trace.format_trace_id(context.trace_id) if context else "?"
            attributes = " ".join(
                f"{k}={v}" for k, v in (span.attributes or {}).items()
            )
            print(f"span {span.name:<20} trace {trace_id} {attributes}")
        return SpanExportResult.SUCCESS


def setup_tracing() -> None:
    provider = TracerProvider(resource=Resource.create({"service.name": "jobworker"}))
    provider.add_span_processor(SimpleSpanProcessor(OneLineExporter()))
    trace.set_tracer_provider(provider)


async def connect() -> AsyncClient:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise SystemExit("Set SUPABASE_URL and SUPABASE_SECRET_KEY")
    return await create_async_client(
        url, key, trace_propagation=TracePropagationOptions()
    )


async def demo() -> None:
    async with await connect() as client:
        worker = Worker(client)
        for name, text in SAMPLE_FILES.items():
            job = await worker.enqueue(name, text)
            print(f"Queued job {job.id} for {name}")
        await worker.enqueue_missing("missing/nowhere.txt")
        for job in await worker.drain(concurrency=2):
            print(
                f"Job {job.id}: {job.status.value}, words {job.word_count}, "
                f"claim trace {job.claim_trace_id}, finish trace {job.finish_trace_id}"
            )
            if job.error:
                print(f"  error: {job.error}")


async def drain() -> None:
    async with await connect() as client:
        jobs = await Worker(client).drain()
        print(f"Ran {len(jobs)} jobs")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jobworker", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="queue a few files and drain the queue")
    commands.add_parser("drain", help="drain the queue once")
    arguments = parser.parse_args(argv)

    setup_tracing()
    try:
        match arguments.command:
            case "demo":
                asyncio.run(demo())
            case _:
                asyncio.run(drain())
    finally:
        provider = trace.get_tracer_provider()
        if isinstance(provider, TracerProvider):
            provider.shutdown()


if __name__ == "__main__":
    main()
