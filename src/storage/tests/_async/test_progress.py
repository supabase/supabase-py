from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator
    from pathlib import Path

    from supabase_utils.http.io import AsyncHttpIO

    from storage3 import AsyncStorageClient, StorageFileApiClient

DATA = bytes(index % 251 for index in range(256 * 1024))


@pytest.fixture
async def bucket(
    storage: AsyncStorageClient,
) -> AsyncGenerator[StorageFileApiClient[AsyncHttpIO]]:
    bucket_id = f"progress-{uuid4().hex[:8]}"
    await storage.create_bucket(id=bucket_id)
    yield storage.from_(bucket_id)
    await storage.empty_bucket(bucket_id)
    await storage.delete_bucket(bucket_id)


class Reports(list[tuple[int, int | None]]):
    def __call__(self, moved: int, total: int | None) -> None:
        self.append((moved, total))


def assert_counts_up_to(reports: Reports, total: int | None) -> None:
    moved = [entry[0] for entry in reports]
    assert moved == sorted(moved)
    assert reports[-1] == (len(DATA), total)
    assert all(entry[1] == total for entry in reports)


async def test_reports_the_progress_of_an_upload_of_a_file(
    bucket: StorageFileApiClient[AsyncHttpIO], tmp_path: Path
) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(DATA)
    reports = Reports()

    await bucket.upload("data.bin", path, on_progress=reports)

    assert_counts_up_to(reports, len(DATA))
    assert await bucket.download("data.bin") == DATA


async def test_reports_the_progress_of_an_upload_of_an_iterator(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for start in range(0, len(DATA), 64 * 1024):
            yield DATA[start : start + 64 * 1024]

    reports = Reports()

    await bucket.upload("data.bin", chunks(), on_progress=reports)

    assert_counts_up_to(reports, None)
    assert await bucket.download("data.bin") == DATA


async def test_reports_the_progress_of_a_download(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    await bucket.upload("data.bin", DATA)
    reports = Reports()

    assert await bucket.download("data.bin", on_progress=reports) == DATA

    assert_counts_up_to(reports, len(DATA))


async def test_reports_the_progress_of_a_streamed_download(
    bucket: StorageFileApiClient[AsyncHttpIO], tmp_path: Path
) -> None:
    await bucket.upload("data.bin", DATA)
    reports = Reports()
    destination = tmp_path / "data.bin"

    async with bucket.download_stream("data.bin", on_progress=reports) as download:
        await download.write_to(destination)

    assert destination.read_bytes() == DATA
    assert_counts_up_to(reports, len(DATA))
