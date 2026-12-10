from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from storage3 import StorageAPIError
from storage3.types import FileVersion

if TYPE_CHECKING:
    from collections.abc import Generator

    from supabase_utils.http.io import SyncHttpIO

    from storage3 import StorageFileApiClient, SyncStorageClient


@pytest.fixture
def bucket(
    storage: SyncStorageClient,
) -> Generator[StorageFileApiClient[SyncHttpIO]]:
    bucket_id = f"versioned-{uuid4().hex[:8]}"
    storage.create_bucket(id=bucket_id, versioning_status="ENABLED")
    yield storage.from_(bucket_id)
    storage.empty_bucket(bucket_id)
    storage.delete_bucket(bucket_id)


def test_creates_and_suspends_a_versioned_bucket(
    storage: SyncStorageClient, bucket: StorageFileApiClient[SyncHttpIO]
) -> None:
    assert (storage.get_bucket(bucket.id)).versioning_status == "ENABLED"

    storage.update_bucket(bucket.id, versioning_status="SUSPENDED")

    assert (storage.get_bucket(bucket.id)).versioning_status == "SUSPENDED"


def test_keeps_the_previous_version_of_an_overwritten_file(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    first = bucket.upload("file.txt", b"first")
    second = bucket.upload("file.txt", b"second", upsert=True)
    assert first.version is not None
    assert second.version is not None
    assert first.version != second.version

    assert bucket.download("file.txt") == b"second"
    assert bucket.download("file.txt", version_id=first.version) == b"first"
    info = bucket.info("file.txt", version_id=first.version)
    assert info.version == first.version
    assert info.is_versioned
    assert info.archived_at is not None

    current = bucket.list("file.txt")
    assert [entry.version for entry in current.objects] == [second.version]
    every = bucket.list("file.txt", noncurrent_versions="include")
    assert sorted(entry.version or "" for entry in every.objects) == sorted(
        [first.version, second.version]
    )
    noncurrent = bucket.list("file.txt", noncurrent_versions="only")
    assert [entry.version for entry in noncurrent.objects] == [first.version]


def test_removing_a_file_leaves_a_delete_marker(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    uploaded = bucket.upload("file.txt", b"content")
    assert uploaded.version is not None

    removed = bucket.remove(["file.txt"])

    assert [entry.is_delete_marker for entry in removed] == [True]
    assert not bucket.exists("file.txt")
    markers = bucket.list("file.txt", delete_markers="only")
    assert [entry.is_delete_marker for entry in markers.objects] == [True]
    assert bucket.download("file.txt", version_id=uploaded.version) == b"content"


def test_restores_a_version_by_moving_it_onto_its_path(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    uploaded = bucket.upload("file.txt", b"content")
    assert uploaded.version is not None
    bucket.remove(["file.txt"])

    bucket.move("file.txt", "file.txt", source_version_id=uploaded.version)

    assert bucket.download("file.txt") == b"content"


def test_copies_a_previous_version(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    first = bucket.upload("file.txt", b"first")
    assert first.version is not None
    bucket.upload("file.txt", b"second", upsert=True)

    bucket.copy("file.txt", "copy.txt", source_version_id=first.version)

    assert bucket.download("copy.txt") == b"first"


def test_removes_one_version_for_good(
    bucket: StorageFileApiClient[SyncHttpIO],
) -> None:
    first = bucket.upload("file.txt", b"first")
    assert first.version is not None
    bucket.upload("file.txt", b"second", upsert=True)

    bucket.remove([FileVersion("file.txt", first.version)])

    with pytest.raises(StorageAPIError):
        bucket.download("file.txt", version_id=first.version)
    assert bucket.download("file.txt") == b"second"
