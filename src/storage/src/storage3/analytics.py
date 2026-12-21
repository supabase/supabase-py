from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import (
    EmptyRequest,
    JSONRequest,
)
from yarl import URL

from .exceptions import _validate_adapter, _validate_model
from .file_api import _bucket_id_segment, _HeadersSource
from .types import (
    AnalyticsBucket,
    AnalyticsBucketsParser,
    MessageResponse,
    SortColumn,
    SortOrder,
)

if TYPE_CHECKING:
    from pyiceberg.catalog.rest import RestCatalog
    from supabase_utils.http.headers import Headers


@dataclass
class StorageAnalyticsClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    base_url: URL
    executor: HttpIO
    client: _HeadersSource
    """The storage client whose current headers every request sends."""

    @property
    def default_headers(self) -> Headers:
        """The current headers of the storage client."""
        return self.client.default_headers

    @handle_http_io
    def create_bucket(self, bucket_name: str) -> HttpMethod[AnalyticsBucket]:
        body = {"name": bucket_name}
        response = yield JSONRequest(
            method="POST",
            path=["bucket"],
            body=body,
        )
        return _validate_model(response, AnalyticsBucket)

    @handle_http_io
    def list_buckets(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
        search: str | None = None,
        sort_column: SortColumn | None = None,
        sort_order: SortOrder | None = None,
    ) -> HttpMethod[list[AnalyticsBucket]]:
        """Retrieves the analytics buckets.

        Args:
            limit: The maximum number of buckets to return.
            offset: The number of buckets to skip.
            search: Only returns the buckets whose name contains this text.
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
        filtered_params = URLQuery.from_mapping(
            {k: v for k, v in params.items() if v is not None}
        )
        response = yield EmptyRequest(
            method="GET",
            path=["bucket"],
            query=filtered_params,
        )
        return _validate_adapter(response, AnalyticsBucketsParser)

    @handle_http_io
    def delete_bucket(self, bucket_name: str) -> HttpMethod[MessageResponse]:
        response = yield EmptyRequest(
            method="DELETE",
            path=["bucket", _bucket_id_segment(bucket_name)],
        )
        return _validate_model(response, MessageResponse)

    def catalog(
        self, catalog_name: str, access_key_id: str, secret_access_key: str
    ) -> RestCatalog:
        try:
            from ._iceberg import SupabaseRestCatalog
        except ImportError as err:
            raise ImportError(
                "pyiceberg is required for storage analytics catalog support, "
                "install it with `pip install storage3[iceberg]`"
            ) from err

        catalog_uri = self.base_url
        s3_endpoint = self.base_url.parent.joinpath("s3")
        service_key = self.default_headers.get("apiKey")
        if not service_key:
            raise ValueError("apiKey must be passed in the headers.")
        return SupabaseRestCatalog(
            catalog_name,
            warehouse=catalog_name,
            uri=str(catalog_uri),
            token=service_key,
            **{
                "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
                "s3.endpoint": str(s3_endpoint),
                "s3.access-key-id": access_key_id,
                "s3.secret-access-key": secret_access_key,
                "s3.force-virtual-addressing": "False",
            },
        )
