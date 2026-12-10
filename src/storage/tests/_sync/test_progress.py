from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from pathlib import Path

    from supabase_utils.http.io import SyncHttpIO

    from storage3 import StorageFileApiClient, SyncStorageClient

DATA = bytes(index % 251 for index in range(256 * 1024))


@pytest.fixture
def bucket(
    storage: SyncStorageClient,
) -> Generator[StorageFileApiClient[SyncHttpIO]]:
    bucket_id = f"progress-{uuid4().hex[:8]}"
    storage.create_bucket(id=bucket_id)
    yield storage.from_(bucket_id)
    storage.empty_bucket(bucket_id)
    storage.delete_bucket(bucket_id)


class Reports(list[tuple[int, int | None]]):
    def __call__(self, moved: int, total: int | None) -> None:
        self.append((moved, total))


def assert_counts_up_to(reports: Reports, total: int | None) -> None:
    moved = [entry[0] for entry in reports]
    assert moved == sorted(moved)
    assert reports[-1] == (len(DATA), total)
    assert all(entry[1] == total for entry in reports)


def test_reports_the_progress_of_an_upload_of_a_file(
    bucket: StorageFileApiClient[SyncHttpIO], tmp_path: Path
) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(DATA)
    reports = Reports()

    bucket.upload("data.bin", path, on_progress=reports)

    assert_counts_up_to(reports, len(DATA))
    assert bucket.download("data.bin") == DATA


def test_reports_the_progress_of_an_upload_of_an_iterator(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    def chunks() -> Iterator[bytes]:
        for start in range(0, len(DATA), 64 * 1024):
            yield DATA[start : start + 64 * 1024]

    reports = Reports()

    bucket.upload("data.bin", chunks(), on_progress=reports)

    assert_counts_up_to(reports, None)
    assert bucket.download("data.bin") == DATA


def test_reports_the_progress_of_a_download(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    bucket.upload("data.bin", DATA)
    reports = Reports()

    assert bucket.download("data.bin", on_progress=reports) == DATA

    assert_counts_up_to(reports, len(DATA))


def test_reports_the_progress_of_a_streamed_download(
    bucket: StorageFileApiClient[SyncHttpIO], tmp_path: Path
) -> None:
    bucket.upload("data.bin", DATA)
    reports = Reports()
    destination = tmp_path / "data.bin"

    with bucket.download_stream("data.bin", on_progress=reports) as download:
        download.write_to(destination)

    assert destination.read_bytes() == DATA
    assert_counts_up_to(reports, len(DATA))
