from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from storage3 import StorageAPIError
from storage3.types import MetadataConfiguration, VectorData, VectorObject

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from supabase_utils.http.io import AsyncHttpIO

    from storage3 import AsyncStorageClient
    from storage3.vectors import (
        StorageVectorsClient,
        VectorBucketScope,
        VectorIndexScope,
    )

VECTORS = [
    VectorObject(
        key="red",
        data=VectorData(float32=[1.0, 0.0, 0.0]),
        metadata={"color": "red", "note": "first"},
    ),
    VectorObject(
        key="green",
        data=VectorData(float32=[0.0, 1.0, 0.0]),
        metadata={"color": "green"},
    ),
    VectorObject(
        key="blue",
        data=VectorData(float32=[0.0, 0.0, 1.0]),
        metadata={"color": "blue"},
    ),
]


@pytest.fixture
def vectors(storage: AsyncStorageClient) -> StorageVectorsClient[AsyncHttpIO]:
    return storage.vectors()


@pytest.fixture
async def bucket(
    vectors: StorageVectorsClient[AsyncHttpIO],
) -> AsyncGenerator[VectorBucketScope[AsyncHttpIO]]:
    bucket_name = f"vectors-{uuid4().hex[:8]}"
    await vectors.create_bucket(bucket_name)
    scope = vectors.from_(bucket_name)
    yield scope
    async for page in scope.index_pages():
        for item in page.indexes:
            await scope.delete_index(item.index_name)
    await vectors.delete_bucket(bucket_name)


@pytest.fixture
async def index(
    bucket: VectorBucketScope[AsyncHttpIO],
) -> VectorIndexScope[AsyncHttpIO]:
    await bucket.create_index(
        "colors",
        dimension=3,
        distance_metric="cosine",
        data_type="float32",
        metadata=MetadataConfiguration(non_filterable_metadata_keys=["note"]),
    )
    index = bucket.index("colors")
    await index.put(VECTORS)
    return index


async def test_creates_gets_lists_and_deletes_a_bucket(
    vectors: StorageVectorsClient[AsyncHttpIO],
) -> None:
    prefix = f"vectors-{uuid4().hex[:8]}"
    names = [f"{prefix}-a", f"{prefix}-b"]
    for name in names:
        await vectors.create_bucket(name)

    response = await vectors.get_bucket(names[0])
    assert response is not None
    assert response.vector_bucket.bucket_name == names[0]
    assert response.vector_bucket.creation_time is not None

    listed = await vectors.list_buckets(prefix=prefix)
    assert sorted(item.bucket_name for item in listed.vector_buckets) == names
    pages = [page async for page in vectors.bucket_pages(prefix=prefix, max_results=1)]
    assert (
        sorted(item.bucket_name for page in pages for item in page.vector_buckets)
        == names
    )

    for name in names:
        await vectors.delete_bucket(name)
    assert await vectors.get_bucket(names[0]) is None


async def test_lists_every_bucket_without_options(
    vectors: StorageVectorsClient[AsyncHttpIO],
    bucket: VectorBucketScope[AsyncHttpIO],
) -> None:
    listed = await vectors.list_buckets()

    assert bucket.bucket_name in [item.bucket_name for item in listed.vector_buckets]


async def test_refuses_a_duplicate_bucket(
    vectors: StorageVectorsClient[AsyncHttpIO],
    bucket: VectorBucketScope[AsyncHttpIO],
) -> None:
    with pytest.raises(StorageAPIError) as caught:
        await vectors.create_bucket(bucket.bucket_name)

    assert caught.value.status_code == 409


async def test_creates_gets_lists_and_deletes_an_index(
    bucket: VectorBucketScope[AsyncHttpIO],
) -> None:
    await bucket.create_index(
        "colors",
        dimension=3,
        distance_metric="euclidean",
        data_type="float32",
        metadata=MetadataConfiguration(non_filterable_metadata_keys=["note"]),
    )

    response = await bucket.get_index("colors")
    assert response is not None
    assert response.index.index_name == "colors"
    assert response.index.bucket_name == bucket.bucket_name
    assert response.index.dimension == 3
    assert response.index.distance_metric == "euclidean"
    assert response.index.data_type == "float32"
    assert response.index.metadata == MetadataConfiguration(
        non_filterable_metadata_keys=["note"]
    )
    listed = await bucket.list_indexes(prefix="col")
    assert [item.index_name for item in listed.indexes] == ["colors"]

    await bucket.delete_index("colors")
    assert await bucket.get_index("colors") is None


async def test_puts_and_gets_vectors(index: VectorIndexScope[AsyncHttpIO]) -> None:
    response = await index.get(["red", "missing"])

    assert [vector.key for vector in response.vectors] == ["red"]
    assert response.vectors[0].data == VectorData(float32=[1.0, 0.0, 0.0])
    assert response.vectors[0].metadata == {"color": "red", "note": "first"}


async def test_gets_vectors_without_data_or_metadata(
    index: VectorIndexScope[AsyncHttpIO],
) -> None:
    response = await index.get(["red"], return_data=False, return_metadata=False)

    assert response.vectors[0].data is None
    assert response.vectors[0].metadata is None


async def test_lists_vectors_page_by_page(index: VectorIndexScope[AsyncHttpIO]) -> None:
    pages = [page async for page in index.pages(max_results=2)]

    assert all(len(page.vectors) <= 2 for page in pages)
    assert sorted(vector.key for page in pages for vector in page.vectors) == sorted(
        vector.key for vector in VECTORS
    )


async def test_queries_the_nearest_vectors(
    index: VectorIndexScope[AsyncHttpIO],
) -> None:
    response = await index.query(VectorData(float32=[0.9, 0.1, 0.0]), 2)

    red, green = response.vectors
    assert (red.key, green.key) == ("red", "green")
    assert red.distance is not None
    assert green.distance is not None
    assert red.distance < green.distance


async def test_queries_with_a_metadata_filter(
    index: VectorIndexScope[AsyncHttpIO],
) -> None:
    response = await index.query(
        VectorData(float32=[1.0, 0.0, 0.0]), 3, filter={"color": "blue"}
    )

    assert [vector.key for vector in response.vectors] == ["blue"]


async def test_deletes_vectors(index: VectorIndexScope[AsyncHttpIO]) -> None:
    await index.delete(["red", "green"])

    response = await index.get([vector.key for vector in VECTORS])
    assert [vector.key for vector in response.vectors] == ["blue"]
