"""A worker that drains the job queue, with one OpenTelemetry span per job.

The client is created with `trace_propagation`, so every request a job makes
to the database and to storage carries the `traceparent` of the job's span.
The database records the trace id of the requests that claim and finish a
job, so a row leads to its trace, and an error leads to the request in the
Supabase logs through `trace_id`.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import TYPE_CHECKING

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from supabase import SupabaseAPIError

from .supabase_schema import Functions, JobqueueJobs, JobqueueJobsRow, JobqueueJobStatus

if TYPE_CHECKING:
    from supabase import AsyncClient

INPUTS_BUCKET = "job-inputs"
OUTPUTS_BUCKET = "job-outputs"

tracer = trace.get_tracer("jobworker")


def trace_id_of_current_span() -> str:
    """The trace id of the active span, as 32 hexadecimal digits."""
    return trace.format_trace_id(trace.get_current_span().get_span_context().trace_id)


class Worker:
    """Enqueues text files and counts their words in the background."""

    def __init__(self, client: AsyncClient) -> None:
        """Act through `client`, created with the secret key and
        `trace_propagation`."""
        self._client = client

    async def enqueue(self, name: str, text: str) -> JobqueueJobsRow:
        """Upload `text` as the file `name` and queue a job for it."""
        with tracer.start_as_current_span("jobworker.enqueue") as span:
            path = f"{uuid.uuid4()}/{name}"
            await self._client.storage.from_(INPUTS_BUCKET).upload(path, text.encode())
            job = await (
                self._client.insert(JobqueueJobs)
                .values({"input_path": path})
                .returning()
                .single()
                .execute()
            )
            span.set_attribute("job.id", job.id)
            return job

    async def enqueue_missing(self, path: str) -> JobqueueJobsRow:
        """Queue a job for a file that is not in the bucket, which fails."""
        return await (
            self._client.insert(JobqueueJobs)
            .values({"input_path": path})
            .returning()
            .single()
            .execute()
        )

    async def run_one(self) -> JobqueueJobsRow | None:
        """Claim the oldest queued job and run it, or return None without one.

        A job that a Supabase service fails ends as `failed`, with the error
        and the trace id of the failed request in `error`.
        """
        with tracer.start_as_current_span("jobworker.job") as span:
            claimed = await self._client.rpc(Functions.jobqueue_claim_job()).execute()
            if not claimed:
                span.set_attribute("job.claimed", False)
                return None
            job = claimed[0]
            span.set_attribute("job.claimed", True)
            span.set_attribute("job.id", job.id)
            span.set_attribute("job.attempt", job.attempts)
            try:
                return await self._count_words(job)
            except SupabaseAPIError as error:
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR, error.message))
                return await self._finish(
                    job.id,
                    JobqueueJobStatus.FAILED,
                    error=f"{error.code}: {error.message} (trace {error.trace_id})",
                )

    async def _count_words(self, job: JobqueueJobsRow) -> JobqueueJobsRow:
        with tracer.start_as_current_span("jobworker.download"):
            content = await self._client.storage.from_(INPUTS_BUCKET).download(
                job.input_path
            )
        words = len(content.decode().split())
        output_path = f"{job.id}.json"
        with tracer.start_as_current_span("jobworker.upload"):
            await self._client.storage.from_(OUTPUTS_BUCKET).upload(
                output_path,
                json.dumps({"job_id": job.id, "word_count": words}).encode(),
                content_type="application/json",
                upsert=True,
            )
        return await self._finish(
            job.id,
            JobqueueJobStatus.DONE,
            word_count=words,
            output_path=output_path,
        )

    async def _finish(
        self,
        job_id: int,
        status: JobqueueJobStatus,
        *,
        word_count: int | None = None,
        output_path: str | None = None,
        error: str | None = None,
    ) -> JobqueueJobsRow:
        return await (
            self._client.update(JobqueueJobs)
            .values(
                {
                    "status": status,
                    "word_count": word_count,
                    "output_path": output_path,
                    "error": error,
                }
            )
            .where(JobqueueJobs.id == job_id)
            .returning()
            .single()
            .execute()
        )

    async def drain(self, *, concurrency: int = 4) -> list[JobqueueJobsRow]:
        """Run jobs with `concurrency` loops at once until the queue is empty.

        Each loop runs its jobs in spans of their own, so concurrent jobs
        never share a trace.
        """

        async def loop() -> list[JobqueueJobsRow]:
            finished: list[JobqueueJobsRow] = []
            while (job := await self.run_one()) is not None:
                finished.append(job)
            return finished

        results = await asyncio.gather(*(loop() for _ in range(concurrency)))
        return sorted((job for jobs in results for job in jobs), key=lambda job: job.id)

    async def output(self, job: JobqueueJobsRow) -> dict[str, int]:
        """The result file of a finished job."""
        if job.output_path is None:
            raise ValueError(f"Job {job.id} has no output")
        content = await self._client.storage.from_(OUTPUTS_BUCKET).download(
            job.output_path
        )
        result: dict[str, int] = json.loads(content)
        return result
