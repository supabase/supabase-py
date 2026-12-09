from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from storage3 import StorageAPIError
from storage3.types import FileVersion

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from supabase_utils.http.io import AsyncHttpIO

    from storage3 import AsyncStorageClient, StorageFileApiClient


@pytest.fixture
async def bucket(
    storage: AsyncStorageClient,
) -> AsyncGenerator[StorageFileApiClient[AsyncHttpIO]]:
    bucket_id = f"versioned-{uuid4().hex[:8]}"
    await storage.create_bucket(id=bucket_id, versioning_status="ENABLED")
    yield storage.from_(bucket_id)
    await storage.empty_bucket(bucket_id)
    await storage.delete_bucket(bucket_id)


async def test_creates_and_suspends_a_versioned_bucket(
    storage: AsyncStorageClient, bucket: StorageFileApiClient[AsyncHttpIO]
) -> None:
    assert (await storage.get_bucket(bucket.id)).versioning_status == "ENABLED"

    await storage.update_bucket(bucket.id, versioning_status="SUSPENDED")

    assert (await storage.get_bucket(bucket.id)).versioning_status == "SUSPENDED"


async def test_keeps_the_previous_version_of_an_overwritten_file(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    first = await bucket.upload("file.txt", b"first")
    second = await bucket.upload("file.txt", b"second", upsert=True)
    assert first.version is not None
    assert second.version is not None
    assert first.version != second.version

    assert await bucket.download("file.txt") == b"second"
    assert await bucket.download("file.txt", version_id=first.version) == b"first"
    info = await bucket.info("file.txt", version_id=first.version)
    assert info.version == first.version
    assert info.is_versioned
    assert info.archived_at is not None

    current = await bucket.list("file.txt")
    assert [entry.version for entry in current.objects] == [second.version]
    every = await bucket.list("file.txt", noncurrent_versions="include")
    assert sorted(entry.version or "" for entry in every.objects) == sorted(
        [first.version, second.version]
    )
    noncurrent = await bucket.list("file.txt", noncurrent_versions="only")
    assert [entry.version for entry in noncurrent.objects] == [first.version]


async def test_removing_a_file_leaves_a_delete_marker(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    uploaded = await bucket.upload("file.txt", b"content")
    assert uploaded.version is not None

    removed = await bucket.remove(["file.txt"])

    assert [entry.is_delete_marker for entry in removed] == [True]
    assert not await bucket.exists("file.txt")
    markers = await bucket.list("file.txt", delete_markers="only")
    assert [entry.is_delete_marker for entry in markers.objects] == [True]
    assert await bucket.download("file.txt", version_id=uploaded.version) == b"content"


async def test_restores_a_version_by_moving_it_onto_its_path(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    uploaded = await bucket.upload("file.txt", b"content")
    assert uploaded.version is not None
    await bucket.remove(["file.txt"])

    await bucket.move("file.txt", "file.txt", source_version_id=uploaded.version)

    assert await bucket.download("file.txt") == b"content"


async def test_copies_a_previous_version(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    first = await bucket.upload("file.txt", b"first")
    assert first.version is not None
    await bucket.upload("file.txt", b"second", upsert=True)

    await bucket.copy("file.txt", "copy.txt", source_version_id=first.version)

    assert await bucket.download("copy.txt") == b"first"


async def test_removes_one_version_for_good(
    bucket: StorageFileApiClient[AsyncHttpIO],
) -> None:
    first = await bucket.upload("file.txt", b"first")
    assert first.version is not None
    await bucket.upload("file.txt", b"second", upsert=True)

    await bucket.remove([FileVersion("file.txt", first.version)])

    with pytest.raises(StorageAPIError):
        await bucket.download("file.txt", version_id=first.version)
    assert await bucket.download("file.txt") == b"second"
