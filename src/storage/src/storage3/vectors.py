from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, overload

from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.request import JSONRequest
from yarl import URL

from .exceptions import (
    StorageError,
    StorageVectorBucketError,
    _validate_model,
    parse_api_error,
)
from .file_api import _HeadersSource
from .types import (
    DistanceMetric,
    GetVectorBucketResponse,
    GetVectorIndexResponse,
    GetVectorsResponse,
    ListVectorBucketsResponse,
    ListVectorIndexesResponse,
    ListVectorsResponse,
    MetadataConfiguration,
    QueryVectorsResponse,
    VectorData,
    VectorFilter,
    VectorObject,
)

if TYPE_CHECKING:
    import builtins
    from collections.abc import (
        AsyncIterator,
        Awaitable,
        Callable,
        Iterator,
        Sequence,
    )

    from supabase_utils.http.headers import Headers
    from supabase_utils.http.request import Response
    from supabase_utils.types import JSON


def remove_none(**kwargs: JSON) -> JSON:
    return {key: val for key, val in kwargs.items() if val is not None}


def _none_if_not_found(response: Response) -> None:
    error = parse_api_error(response)
    if error.code != "NotFoundException":
        raise error


class _TokenPage(Protocol):
    @property
    def next_token(self) -> str | None: ...


def _next_token(page: _TokenPage, token: str | None) -> str | None:
    if page.next_token is None:
        return None
    if page.next_token == token:
        raise StorageError(f"The listing did not advance past token {token!r}")
    return page.next_token


def _sync_pages[Page: _TokenPage](
    fetch: Callable[[str | None], Page],
) -> Iterator[Page]:
    token = None
    while True:
        page = fetch(token)
        yield page
        token = _next_token(page, token)
        if token is None:
            return


async def _async_pages[Page: _TokenPage](
    fetch: Callable[[str | None], Awaitable[Page]],
) -> AsyncIterator[Page]:
    token = None
    while True:
        page = await fetch(token)
        yield page
        token = _next_token(page, token)
        if token is None:
            return


@dataclass
class VectorBucketScope[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    base_url: URL
    bucket_name: str
    executor: HttpIO
    client: _HeadersSource
    """The storage client whose current headers every request sends."""

    @property
    def default_headers(self) -> Headers:
        """The current headers of the storage client."""
        return self.client.default_headers

    def _with_metadata(self, **data: JSON) -> JSON:
        return remove_none(vectorBucketName=self.bucket_name, **data)

    @handle_http_io
    def create_index(
        self,
        index_name: str,
        dimension: int,
        distance_metric: DistanceMetric,
        data_type: str,
        metadata: MetadataConfiguration | None = None,
    ) -> HttpMethod[None]:
        metadata_configuration = (
            metadata.model_dump(by_alias=True, exclude_none=True) if metadata else None
        )
        body = self._with_metadata(
            indexName=index_name,
            dimension=dimension,
            distanceMetric=distance_metric,
            dataType=data_type,
            metadataConfiguration=metadata_configuration or None,
        )
        response = yield JSONRequest(
            method="POST",
            path=["CreateIndex"],
            body=body,
        )
        if not response.is_success:
            raise parse_api_error(response)

    @handle_http_io
    def get_index(self, index_name: str) -> HttpMethod[GetVectorIndexResponse | None]:
        """Retrieves an index of the bucket.

        Args:
            index_name: The name of the index.

        Returns:
            The index, or `None` when the bucket or the index does not exist.

        Raises:
            StorageAPIError: If the request fails for another reason, such as an
                expired token.
        """
        body = self._with_metadata(indexName=index_name)
        response = yield JSONRequest(
            method="POST",
            path=["GetIndex"],
            body=body,
        )
        if response.is_success:
            return GetVectorIndexResponse.model_validate_json(response.content)
        return _none_if_not_found(response)

    @handle_http_io
    def list_indexes(
        self,
        *,
        prefix: str | None = None,
        max_results: int | None = None,
        next_token: str | None = None,
    ) -> HttpMethod[ListVectorIndexesResponse]:
        """Lists one page of the indexes of the bucket.

        Args:
            prefix: Only lists the indexes whose name starts with this text.
            max_results: The page size.
            next_token: The `next_token` of the previous page. Pass it with the
                same arguments as the first page.

        Returns:
            One page of the indexes, with the token of the next page.
        """
        body = self._with_metadata(
            prefix=prefix, maxResults=max_results, nextToken=next_token
        )
        response = yield JSONRequest(
            method="POST",
            path=["ListIndexes"],
            body=body,
        )
        return _validate_model(response, ListVectorIndexesResponse)

    @overload
    def index_pages(
        self: VectorBucketScope[SyncHttpIO],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> Iterator[ListVectorIndexesResponse]: ...

    @overload
    def index_pages(
        self: VectorBucketScope[AsyncHttpIO],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> AsyncIterator[ListVectorIndexesResponse]: ...

    def index_pages(
        self: VectorBucketScope[Any],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> Iterator[ListVectorIndexesResponse] | AsyncIterator[ListVectorIndexesResponse]:
        """Lists the indexes of the bucket page by page, following the token of
        each page.

        Iterate with `for` on the sync client and with `async for` on the async
        client. Each page is fetched only when the loop reaches it. The
        parameters are those of `list_indexes`.

        Args:
            prefix: Only lists the indexes whose name starts with this text.
            max_results: The page size.

        Returns:
            The pages of the indexes.

        Raises:
            StorageError: If a page returns the token it was fetched with,
                instead of fetching it forever.
        """

        if isinstance(self.executor, AsyncHttpIO):
            async_client: VectorBucketScope[AsyncHttpIO] = self
            return _async_pages(
                lambda token: async_client.list_indexes(
                    prefix=prefix, max_results=max_results, next_token=token
                )
            )
        sync_client: VectorBucketScope[SyncHttpIO] = self
        return _sync_pages(
            lambda token: sync_client.list_indexes(
                prefix=prefix, max_results=max_results, next_token=token
            )
        )

    @handle_http_io
    def delete_index(self, index_name: str) -> HttpMethod[None]:
        body = self._with_metadata(indexName=index_name)
        response = yield JSONRequest(method="POST", path=["DeleteIndex"], body=body)
        if not response.is_success:
            raise parse_api_error(response)

    def index(self, index_name: str) -> VectorIndexScope[HttpIO]:
        return VectorIndexScope(
            bucket_name=self.bucket_name,
            index_name=index_name,
            base_url=self.base_url,
            executor=self.executor,
            client=self.client,
        )


@dataclass
class VectorIndexScope[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    executor: HttpIO
    bucket_name: str
    index_name: str
    base_url: URL
    client: _HeadersSource
    """The storage client whose current headers every request sends."""

    @property
    def default_headers(self) -> Headers:
        """The current headers of the storage client."""
        return self.client.default_headers

    def _with_metadata(self, **data: JSON) -> JSON:
        return remove_none(
            vectorBucketName=self.bucket_name,
            indexName=self.index_name,
            **data,
        )

    @handle_http_io
    def put(self, vectors: Sequence[VectorObject]) -> HttpMethod[None]:
        body = self._with_metadata(
            vectors=[v.model_dump(exclude_none=True) for v in vectors]
        )
        response = yield JSONRequest(
            method="POST",
            path=["PutVectors"],
            body=body,
        )
        if not response.is_success:
            raise parse_api_error(response)

    @handle_http_io
    def get(
        self,
        keys: builtins.list[str],
        *,
        return_data: bool = True,
        return_metadata: bool = True,
    ) -> HttpMethod[GetVectorsResponse]:
        body = self._with_metadata(
            keys=keys,
            returnData=return_data,
            returnMetadata=return_metadata,
        )
        response = yield JSONRequest(
            method="POST",
            path=["GetVectors"],
            body=body,
        )
        return _validate_model(response, GetVectorsResponse)

    @handle_http_io
    def list(
        self,
        *,
        max_results: int | None = None,
        next_token: str | None = None,
        return_data: bool = True,
        return_metadata: bool = True,
        segment_count: int | None = None,
        segment_index: int | None = None,
    ) -> HttpMethod[ListVectorsResponse]:
        """Lists one page of the vectors of the index.

        Args:
            max_results: The page size.
            next_token: The `next_token` of the previous page. Pass it with the
                same arguments as the first page.
            return_data: Whether the vector data is returned.
            return_metadata: Whether the metadata of the vectors is returned.
            segment_count: The number of segments the listing is split into,
                to scan them in parallel.
            segment_index: The segment to list, from 0 to `segment_count` - 1.

        Returns:
            One page of the vectors, with the token of the next page.
        """
        body = self._with_metadata(
            maxResults=max_results,
            nextToken=next_token,
            returnData=return_data,
            returnMetadata=return_metadata,
            segmentCount=segment_count,
            segmentIndex=segment_index,
        )
        response = yield JSONRequest(
            method="POST",
            path=["ListVectors"],
            body=body,
        )
        return _validate_model(response, ListVectorsResponse)

    @overload
    def pages(
        self: VectorIndexScope[SyncHttpIO],
        *,
        max_results: int | None = None,
        return_data: bool = True,
        return_metadata: bool = True,
        segment_count: int | None = None,
        segment_index: int | None = None,
    ) -> Iterator[ListVectorsResponse]: ...

    @overload
    def pages(
        self: VectorIndexScope[AsyncHttpIO],
        *,
        max_results: int | None = None,
        return_data: bool = True,
        return_metadata: bool = True,
        segment_count: int | None = None,
        segment_index: int | None = None,
    ) -> AsyncIterator[ListVectorsResponse]: ...

    def pages(
        self: VectorIndexScope[Any],
        *,
        max_results: int | None = None,
        return_data: bool = True,
        return_metadata: bool = True,
        segment_count: int | None = None,
        segment_index: int | None = None,
    ) -> Iterator[ListVectorsResponse] | AsyncIterator[ListVectorsResponse]:
        """Lists the vectors of the index page by page, following the token of
        each page.

        Iterate with `for` on the sync client and with `async for` on the async
        client. Each page is fetched only when the loop reaches it. The
        parameters are those of `list`.

        Args:
            max_results: The page size.
            return_data: Whether the vector data is returned.
            return_metadata: Whether the metadata of the vectors is returned.
            segment_count: The number of segments the listing is split into,
                to scan them in parallel.
            segment_index: The segment to list, from 0 to `segment_count` - 1.

        Returns:
            The pages of the vectors.

        Raises:
            StorageError: If a page returns the token it was fetched with,
                instead of fetching it forever.
        """

        if isinstance(self.executor, AsyncHttpIO):
            async_client: VectorIndexScope[AsyncHttpIO] = self
            return _async_pages(
                lambda token: async_client.list(
                    max_results=max_results,
                    next_token=token,
                    return_data=return_data,
                    return_metadata=return_metadata,
                    segment_count=segment_count,
                    segment_index=segment_index,
                )
            )
        sync_client: VectorIndexScope[SyncHttpIO] = self
        return _sync_pages(
            lambda token: sync_client.list(
                max_results=max_results,
                next_token=token,
                return_data=return_data,
                return_metadata=return_metadata,
                segment_count=segment_count,
                segment_index=segment_index,
            )
        )

    @handle_http_io
    def query(
        self,
        query_vector: VectorData,
        top_k: int,
        *,
        filter: VectorFilter | None = None,
        return_distance: bool = True,
        return_metadata: bool = True,
    ) -> HttpMethod[QueryVectorsResponse]:
        body = self._with_metadata(
            queryVector=dict(query_vector),
            topK=top_k,
            filter=filter,
            returnDistance=return_distance,
            returnMetadata=return_metadata,
        )
        response = yield JSONRequest(
            method="POST",
            path=["QueryVectors"],
            body=body,
        )
        return _validate_model(response, QueryVectorsResponse)

    @handle_http_io
    def delete(self, keys: builtins.list[str]) -> HttpMethod[None]:
        if len(keys) < 1 or len(keys) > 500:
            raise StorageVectorBucketError("Keys batch size must be between 1 and 500.")
        body = self._with_metadata(keys=keys)
        response = yield JSONRequest(
            method="POST",
            path=["DeleteVectors"],
            body=body,
        )
        if not response.is_success:
            raise parse_api_error(response)


@dataclass
class StorageVectorsClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    base_url: URL
    executor: HttpIO
    client: _HeadersSource
    """The storage client whose current headers every request sends."""

    @property
    def default_headers(self) -> Headers:
        """The current headers of the storage client."""
        return self.client.default_headers

    def from_(self, bucket_name: str) -> VectorBucketScope[HttpIO]:
        return VectorBucketScope(
            bucket_name=bucket_name,
            base_url=self.base_url,
            executor=self.executor,
            client=self.client,
        )

    @handle_http_io
    def create_bucket(self, bucket_name: str) -> HttpMethod[None]:
        body = {"vectorBucketName": bucket_name}
        response = yield JSONRequest(
            method="POST",
            path=["CreateVectorBucket"],
            body=body,
        )
        if not response.is_success:
            raise parse_api_error(response)

    @handle_http_io
    def get_bucket(
        self, bucket_name: str
    ) -> HttpMethod[GetVectorBucketResponse | None]:
        """Retrieves a vector bucket.

        Args:
            bucket_name: The name of the bucket.

        Returns:
            The bucket, or `None` when it does not exist.

        Raises:
            StorageAPIError: If the request fails for another reason, such as an
                expired token.
        """
        body = {"vectorBucketName": bucket_name}
        response = yield JSONRequest(
            method="POST",
            path=["GetVectorBucket"],
            body=body,
        )
        if response.is_success:
            return GetVectorBucketResponse.model_validate_json(response.content)
        return _none_if_not_found(response)

    @handle_http_io
    def list_buckets(
        self,
        *,
        prefix: str | None = None,
        max_results: int | None = None,
        next_token: str | None = None,
    ) -> HttpMethod[ListVectorBucketsResponse]:
        """Lists one page of the vector buckets.

        Args:
            prefix: Only lists the buckets whose name starts with this text.
            max_results: The page size.
            next_token: The `next_token` of the previous page. Pass it with the
                same arguments as the first page.

        Returns:
            One page of the buckets, with the token of the next page.
        """
        body = remove_none(prefix=prefix, maxResults=max_results, nextToken=next_token)
        response = yield JSONRequest(
            method="POST",
            path=["ListVectorBuckets"],
            body=body,
        )
        return _validate_model(response, ListVectorBucketsResponse)

    @overload
    def bucket_pages(
        self: StorageVectorsClient[SyncHttpIO],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> Iterator[ListVectorBucketsResponse]: ...

    @overload
    def bucket_pages(
        self: StorageVectorsClient[AsyncHttpIO],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> AsyncIterator[ListVectorBucketsResponse]: ...

    def bucket_pages(
        self: StorageVectorsClient[Any],
        *,
        prefix: str | None = None,
        max_results: int | None = None,
    ) -> Iterator[ListVectorBucketsResponse] | AsyncIterator[ListVectorBucketsResponse]:
        """Lists the vector buckets page by page, following the token of each
        page.

        Iterate with `for` on the sync client and with `async for` on the async
        client. Each page is fetched only when the loop reaches it. The
        parameters are those of `list_buckets`.

        Args:
            prefix: Only lists the buckets whose name starts with this text.
            max_results: The page size.

        Returns:
            The pages of the buckets.

        Raises:
            StorageError: If a page returns the token it was fetched with,
                instead of fetching it forever.
        """

        if isinstance(self.executor, AsyncHttpIO):
            async_client: StorageVectorsClient[AsyncHttpIO] = self
            return _async_pages(
                lambda token: async_client.list_buckets(
                    prefix=prefix, max_results=max_results, next_token=token
                )
            )
        sync_client: StorageVectorsClient[SyncHttpIO] = self
        return _sync_pages(
            lambda token: sync_client.list_buckets(
                prefix=prefix, max_results=max_results, next_token=token
            )
        )

    @handle_http_io
    def delete_bucket(self, bucket_name: str) -> HttpMethod[None]:
        body = {"vectorBucketName": bucket_name}
        response = yield JSONRequest(
            method="POST",
            path=["DeleteVectorBucket"],
            body=body,
        )
        if not response.is_success:
            raise parse_api_error(response)
