"""A worker that scans new attachments, with one OpenTelemetry span per scan.

Every new attachment queues a scan, which checks the file against the size
recorded on the attachment and records its checksum. The client is created
with the secret key and `trace_propagation`, so every request a scan makes to
the database and to storage carries the `traceparent` of the scan's span. The
database records the trace id of the requests that claim and finish a scan, so
a row leads to its trace, and an error leads to the request in the Supabase
logs through `trace_id`.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import TYPE_CHECKING

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from supabase import SupabaseAPIError

from .board import ATTACHMENTS_BUCKET
from .supabase_schema import (
    Functions,
    TaskAttachments,
    WorkerScans,
    WorkerScansRow,
    WorkerScanStatus,
)

if TYPE_CHECKING:
    from supabase import AsyncClient

tracer = trace.get_tracer("taskboard.scanner")


class Scanner:
    """Drains the queue of attachment scans."""

    def __init__(self, client: AsyncClient) -> None:
        """Act through `client`, created with the secret key and
        `trace_propagation`."""
        self._client = client

    async def run_one(self) -> WorkerScansRow | None:
        """Claim the oldest queued scan and run it, or return None without one.

        A scan that a Supabase service fails ends as `failed`, with the error
        and the trace id of the failed request in `error`. So does a scan of
        a path that the storage client rejects, like one with a `.` segment,
        without a request. A scan whose
        attachment was deleted, or whose expired claim another worker took
        over, comes back as claimed, still `running`.
        """
        with tracer.start_as_current_span("taskboard.scan") as span:
            claimed = await self._client.rpc(Functions.worker_claim_scan()).execute()
            if not claimed:
                span.set_attribute("scan.claimed", False)
                return None
            scan = claimed[0]
            span.set_attribute("scan.claimed", True)
            span.set_attribute("scan.id", scan.id)
            span.set_attribute("scan.attempt", scan.attempts)
            try:
                finished = await self._scan(scan)
            except SupabaseAPIError as error:
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR, error.message))
                finished = await self._finish(
                    scan,
                    WorkerScanStatus.FAILED,
                    error=f"{error.code}: {error.message} (trace {error.trace_id})",
                )
            except ValueError as error:
                span.record_exception(error)
                span.set_status(Status(StatusCode.ERROR, str(error)))
                finished = await self._finish(
                    scan, WorkerScanStatus.FAILED, error=str(error)
                )
            span.set_attribute("scan.cancelled", finished is None)
            return finished or scan

    async def _scan(self, scan: WorkerScansRow) -> WorkerScansRow | None:
        path, size = await (
            self._client.select(TaskAttachments.object_path, TaskAttachments.size_bytes)
            .where(TaskAttachments.id == scan.attachment_id)
            .single()
            .execute()
        )
        with tracer.start_as_current_span("taskboard.download"):
            content = await self._client.storage.from_(ATTACHMENTS_BUCKET).download(
                path
            )
        if len(content) != size:
            return await self._finish(
                scan,
                WorkerScanStatus.FAILED,
                error=f"The file has {len(content)} bytes, not {size}",
            )
        return await self._finish(
            scan,
            WorkerScanStatus.DONE,
            sha256=hashlib.sha256(content).hexdigest(),
        )

    async def _finish(
        self,
        scan: WorkerScansRow,
        status: WorkerScanStatus,
        *,
        sha256: str | None = None,
        error: str | None = None,
    ) -> WorkerScansRow | None:
        """Record the result, unless the scan is gone or claimed again."""
        return await (
            self._client.update(WorkerScans)
            .values({"status": status, "sha256": sha256, "error": error})
            .where(WorkerScans.id == scan.id)
            .where(WorkerScans.attempts == scan.attempts)
            .returning()
            .maybe_single()
            .execute()
        )

    async def drain(self, *, concurrency: int = 4) -> list[WorkerScansRow]:
        """Run scans with `concurrency` loops at once until the queue is empty.

        Each loop runs its scans in spans of their own, so concurrent scans
        never share a trace.
        """

        async def loop() -> list[WorkerScansRow]:
            finished: list[WorkerScansRow] = []
            while (scan := await self.run_one()) is not None:
                finished.append(scan)
            return finished

        results = await asyncio.gather(*(loop() for _ in range(concurrency)))
        return sorted((scan for scans in results for scan in scans), key=lambda s: s.id)
