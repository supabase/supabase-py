from __future__ import annotations

import warnings
from typing import TYPE_CHECKING, Literal, Self

from pydantic import TypeAdapter
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    AsyncHttpSession,
    HttpMethod,
    HttpSession,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import EmptyRequest, JSONRequest
from supabase_utils.http.retry import StorageRetry
from yarl import URL

from .analytics import StorageAnalyticsClient
from .exceptions import StorageAPIError, _validate_adapter, _validate_model
from .file_api import StorageFileApiClient, _bucket_id_segment, _purge_query
from .types import (
    Bucket,
    BucketName,
    CreateOrUpdateBucketBody,
    LifecycleRule,
    MessageResponse,
    SortColumn,
    SortOrder,
    _LifecycleConfiguration,
)
from .vectors import StorageVectorsClient
from .version import __version__

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from types import TracebackType

__all__ = [
    "StorageClient",
]

ListBucketAdapter = TypeAdapter(list[Bucket])


class StorageClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """Manage storage buckets and files."""

    def __init__(
        self,
        url: str,
        executor: HttpIO,
        headers: Mapping[str, str] | None,
    ) -> None:
        supabase_headers = Headers.supabase_client_headers("storage3", __version__)
        user_headers = Headers.from_mapping(headers) if headers else Headers.empty()
        self.executor: HttpIO = executor
        if url and url[-1] != "/":
            warnings.warn(
                "Storage endpoint URL should have a trailing slash.", stacklevel=3
            )
            url += "/"
        self.base_url = URL(url)
        self.default_headers = supabase_headers.update(user_headers)

    def from_(self, id: str) -> StorageFileApiClient[HttpIO]:
        """Run a storage file operation.

        Args:
            id: The unique identifier of the bucket

        Returns:
            A client for the files in the bucket.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        return StorageFileApiClient(id, self.base_url, self.executor, self)

    def vectors(self) -> StorageVectorsClient[HttpIO]:
        return StorageVectorsClient(
            base_url=self.base_url.joinpath("vector"),
            client=self,
            executor=self.executor,
        )

    def analytics(self) -> StorageAnalyticsClient[HttpIO]:
        return StorageAnalyticsClient(
            client=self,
            base_url=self.base_url.joinpath("iceberg"),
            executor=self.executor,
        )

    @handle_http_io
    def list_buckets(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
        search: str | None = None,
        sort_column: SortColumn | None = None,
        sort_order: SortOrder | None = None,
    ) -> HttpMethod[list[Bucket]]:
        """Retrieves the details of the storage buckets.

        Without arguments, every bucket is returned. The arguments need
        Supabase Storage v1.25.0 or newer; older releases ignore them.

        Args:
            limit: The maximum number of buckets to return.
            offset: The number of buckets to skip.
            search: Only returns the buckets whose name contains this text, ignoring case.
            sort_column: The column to sort the buckets by.
            sort_order: The direction to sort the buckets in.

        Returns:
            The buckets.
        """
        params = {
            "limit": limit,
            "offset": offset,
            "search": search,
            "sortColumn": sort_column,
            "sortOrder": sort_order,
        }
        response = yield EmptyRequest(
            method="GET",
            path=["bucket"],
            query=URLQuery.from_mapping(
                {key: value for key, value in params.items() if value is not None}
            ),
        )
        return _validate_adapter(response, ListBucketAdapter)

    @handle_http_io
    def get_bucket(self, id: str) -> HttpMethod[Bucket]:
        """Retrieves the details of an existing storage bucket.

        Args:
            id: The unique identifier of the bucket you would like to retrieve.

        Returns:
            The bucket.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield EmptyRequest(
            method="GET",
            path=["bucket", _bucket_id_segment(id)],
        )
        return _validate_model(response, Bucket)

    @handle_http_io
    def create_bucket(
        self,
        id: str,
        name: str | None = None,
        public: bool | None = None,
        file_size_limit: int | None = None,
        allowed_mime_types: list[str] | None = None,
        *,
        versioning_status: Literal["DISABLED", "ENABLED"] | None = None,
    ) -> HttpMethod[BucketName]:
        """Creates a new storage bucket.

        Args:
            id: A unique identifier for the bucket you are creating.
            name: A name for the bucket you are creating. If not passed, the id is used as the name as well.
            public: Whether the bucket is public. Downloading from a public bucket needs no
                authorization token, but every other operation does. Buckets are private by default.
            file_size_limit: The maximum size in bytes of a file uploaded to the bucket. The global
                file size limit takes precedence. When `None`, the bucket has no limit of its own.
            allowed_mime_types: The MIME types the bucket accepts on upload, each a wildcard such as
                `image/*` or a type such as `image/png`. When `None`, every MIME type is accepted.
            versioning_status: `ENABLED` keeps the previous versions of a file when it is
                overwritten or removed. The server creates the bucket `DISABLED` when omitted.

        Returns:
            The name of the new bucket.
        """
        body = CreateOrUpdateBucketBody(
            id=id,
            name=name or id,
            public=public,
            file_size_limit=file_size_limit,
            allowed_mime_types=allowed_mime_types,
            versioning_status=versioning_status,
        )
        response = yield JSONRequest(
            method="POST",
            path=["bucket"],
            body=body,
            exclude_none=True,
        )

        return _validate_model(response, BucketName)

    @handle_http_io
    def update_bucket(
        self,
        id: str,
        public: bool | None = None,
        file_size_limit: int | None = None,
        allowed_mime_types: list[str] | None = None,
        *,
        versioning_status: Literal["ENABLED", "SUSPENDED"] | None = None,
    ) -> HttpMethod[MessageResponse]:
        """Update a storage bucket.

        Args:
            id: The unique identifier of the bucket you would like to update.
            public: Whether the bucket is public. Downloading from a public bucket needs no
                authorization token, but every other operation does. When `None`, it is not changed.
            file_size_limit: The maximum size in bytes of a file uploaded to the bucket. The global
                file size limit takes precedence. When `None`, it is not changed.
            allowed_mime_types: The MIME types the bucket accepts on upload, each a wildcard such as
                `image/*` or a type such as `image/png`. When `None`, they are not changed.
            versioning_status: `ENABLED` starts keeping the previous versions of a file, and
                `SUSPENDED` stops keeping new ones: a write replaces the null version of the
                file, written before versioning was enabled or while it was suspended, and the
                other versions stay. Once enabled, versioning cannot go back to `DISABLED`.

        Returns:
            The message the server answers with.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        body = CreateOrUpdateBucketBody(
            id=id,
            name=id,
            public=public,
            file_size_limit=file_size_limit,
            allowed_mime_types=allowed_mime_types,
            versioning_status=versioning_status,
        )
        response = yield JSONRequest(
            method="PUT",
            path=["bucket", _bucket_id_segment(id)],
            body=body,
            exclude_none=True,
        )
        return _validate_model(response, MessageResponse)

    @handle_http_io
    def empty_bucket(self, id: str) -> HttpMethod[MessageResponse]:
        """Removes all objects inside a single bucket.

        Args:
            id: The unique identifier of the bucket you would like to empty.

        Returns:
            The message the server answers with.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield EmptyRequest(
            method="POST",
            path=["bucket", _bucket_id_segment(id), "empty"],
        )

        return _validate_model(response, MessageResponse)

    @handle_http_io
    def delete_bucket(self, id: str) -> HttpMethod[MessageResponse]:
        """Deletes an existing bucket. Note that you cannot delete buckets with existing objects inside. You must first
        `empty()` the bucket.

        Args:
            id: The unique identifier of the bucket you would like to delete.

        Returns:
            The message the server answers with.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield EmptyRequest(
            method="DELETE",
            path=["bucket", _bucket_id_segment(id)],
        )
        return _validate_model(response, MessageResponse)

    @handle_http_io
    def get_bucket_lifecycle(self, id: str) -> HttpMethod[list[LifecycleRule]]:
        """Retrieves the rules of the lifecycle policy of a standard bucket.

        Returns an empty list when the bucket has no lifecycle policy.

        Args:
            id: The unique identifier of the bucket.

        Returns:
            The rules of the policy, or an empty list when the bucket has none.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
            StorageAPIError: If lifecycle policies are not enabled on the storage
                service, the bucket is not a standard bucket, or the caller is not
                authorized.
        """
        response = yield EmptyRequest(
            method="GET",
            path=["bucket", _bucket_id_segment(id), "lifecycle"],
        )
        try:
            return _validate_model(response, _LifecycleConfiguration).rules
        except StorageAPIError as error:
            if error.code == "NoSuchLifecycleConfiguration":
                return []
            raise

    @handle_http_io
    def update_bucket_lifecycle(
        self, id: str, rules: Sequence[LifecycleRule]
    ) -> HttpMethod[list[LifecycleRule]]:
        """Replaces the lifecycle policy of a standard bucket with `rules`.

        The rules replace the whole stored policy. Use
        `delete_bucket_lifecycle` to remove the policy instead.

        Args:
            id: The unique identifier of the bucket.
            rules: The rules of the policy. Storage accepts between 1 and 1000
                rules.

        Returns:
            The stored rules, with the identifiers Storage generated for the
            rules that had none.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield JSONRequest(
            method="PUT",
            path=["bucket", _bucket_id_segment(id), "lifecycle"],
            body=_LifecycleConfiguration(rules=list(rules)),
        )
        return _validate_model(response, _LifecycleConfiguration).rules

    @handle_http_io
    def delete_bucket_lifecycle(self, id: str) -> HttpMethod[MessageResponse]:
        """Removes the lifecycle policy of a standard bucket. Succeeds when the
        bucket has no policy.

        Args:
            id: The unique identifier of the bucket.

        Returns:
            The message the server answers with.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield EmptyRequest(
            method="DELETE",
            path=["bucket", _bucket_id_segment(id), "lifecycle"],
        )
        return _validate_model(response, MessageResponse)

    @handle_http_io
    def purge_bucket_cache(
        self, id: str, *, transformations_only: bool = False
    ) -> HttpMethod[MessageResponse]:
        """Purges the CDN cache for every file in a bucket.

        The next request for a file is served from Storage again. The CDN can
        take up to 60 seconds to apply the purge. Needs the service role key
        and the `purgeCache` feature of the project.

        Args:
            id: The unique identifier of the bucket.
            transformations_only: When `True`, purges only the resized and
                reformatted variants of the files and keeps the originals
                cached. When `False`, purges the originals and all their
                variants.

        Returns:
            The message the server answers with.

        Raises:
            ValueError: If `id` is empty, `.`, `..` or contains a `/`.
        """
        response = yield EmptyRequest(
            method="DELETE",
            path=["cdn", _bucket_id_segment(id)],
            query=_purge_query(transformations_only),
        )
        return _validate_model(response, MessageResponse)

    @handle_http_io
    def purge_project_cache(
        self, *, transformations_only: bool = False
    ) -> HttpMethod[MessageResponse]:
        """Purges the CDN cache for every file in every bucket of the project.

        The next request for a file is served from Storage again. The CDN can
        take up to 60 seconds to apply the purge. Needs the service role key
        and the `purgeCache` feature of the project.

        Args:
            transformations_only: When `True`, purges only the resized and
                reformatted variants of the files and keeps the originals
                cached. When `False`, purges the originals and all their
                variants.

        Returns:
            The message the server answers with.
        """
        response = yield EmptyRequest(
            method="DELETE",
            path=["cdn", ""],
            query=_purge_query(transformations_only),
        )
        return _validate_model(response, MessageResponse)


class AsyncStorageClient(StorageClient[AsyncHttpIO]):
    def __init__(
        self,
        url: str,
        http_session: AsyncHttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        max_retries: int = 2,
        originate_traces: bool = True,
    ) -> None:
        """Create a storage client.

        Args:
            url: The URL of the storage service, ending with a slash.
            http_session: The HTTP session that sends the requests.
            headers: Headers sent with every request.
            request_timeout: Seconds a request may go without progress before it fails with
                `SupabaseRequestTimeoutError`. None leaves the timeout to the HTTP client.
            max_retries: How many times a request that only reads, like a
                download or a listing, is sent again after a network error or
                a response that a later attempt may not repeat. 0 sends every
                request once. A request that writes, like an upload, is always
                sent once. Only the count can be tuned, since the storage
                service fixes the rest of the rule.
            originate_traces: Whether a request without a `traceparent` gets
                one with a new trace id, flagged as not sampled, so the
                Supabase logs of every request have a trace id. The error of
                a failed request has it as `trace_id`.
        """
        super().__init__(
            url=url,
            headers=headers,
            executor=AsyncHttpIO(
                session=http_session,
                request_timeout=request_timeout,
                retry=StorageRetry(max_retries=max_retries),
                originate_traces=originate_traces,
            ),
        )

    async def aclose(self) -> None:
        """Close the HTTP session the client was created with."""
        await self.executor.session.__aexit__(None, None, None)

    async def __aenter__(self) -> Self:
        await self.executor.session.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()


class SyncStorageClient(StorageClient[SyncHttpIO]):
    def __init__(
        self,
        url: str,
        http_session: HttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        max_retries: int = 2,
        originate_traces: bool = True,
    ) -> None:
        """Create a storage client.

        Args:
            url: The URL of the storage service, ending with a slash.
            http_session: The HTTP session that sends the requests.
            headers: Headers sent with every request.
            request_timeout: Seconds a request may go without progress before it fails with
                `SupabaseRequestTimeoutError`. None leaves the timeout to the HTTP client.
            max_retries: How many times a request that only reads, like a
                download or a listing, is sent again after a network error or
                a response that a later attempt may not repeat. 0 sends every
                request once. A request that writes, like an upload, is always
                sent once. Only the count can be tuned, since the storage
                service fixes the rest of the rule.
            originate_traces: Whether a request without a `traceparent` gets
                one with a new trace id, flagged as not sampled, so the
                Supabase logs of every request have a trace id. The error of
                a failed request has it as `trace_id`.
        """
        super().__init__(
            url=url,
            headers=headers,
            executor=SyncHttpIO(
                session=http_session,
                request_timeout=request_timeout,
                retry=StorageRetry(max_retries=max_retries),
                originate_traces=originate_traces,
            ),
        )

    def close(self) -> None:
        """Close the HTTP session the client was created with."""
        self.executor.session.__exit__(None, None, None)

    def __enter__(self) -> Self:
        self.executor.session.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
