from __future__ import annotations

from collections.abc import AsyncIterable, Iterable
from datetime import datetime
from os import PathLike
from typing import Any, BinaryIO, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, TypeAdapter
from pydantic.dataclasses import dataclass
from supabase_utils.types import JSON

type UploadBody = (
    bytes | str | PathLike[str] | BinaryIO | Iterable[bytes] | AsyncIterable[bytes]
)
"""What an upload sends: the bytes themselves, the path of a file as a `str`
or `Path`, a binary file opened for reading, or an iterator over the bytes.
A file is streamed from disk, and an iterator is streamed as it is read. Only
the async client takes an async iterator."""


class Bucket(BaseModel, extra="ignore"):
    """Represents a file storage bucket."""

    id: str
    name: str
    owner: str
    public: bool
    created_at: datetime
    updated_at: datetime
    file_size_limit: int | None
    allowed_mime_types: list[str] | None
    type: Literal["STANDARD", "ANALYTICS"] | str | None = None  # noqa: PYI051
    versioning_status: Literal["DISABLED", "ENABLED", "SUSPENDED"] | str | None = None  # noqa: PYI051
    """Whether writes keep the previous versions of a file. ``None`` on servers
    without object versioning. A status this client does not know is kept as
    the string the server sent."""


class BucketName(BaseModel, extra="ignore"):
    name: str


class SignedUploadUrlResponse(BaseModel):
    url: str
    token: str


@dataclass
class SignedUploadURL:
    signed_url: str
    token: str


@dataclass(frozen=True)
class TransformOptions:
    height: int | None = None
    width: int | None = None
    resize: Literal["cover", "contain", "fill"] | None = None
    format: Literal["origin", "avif"] | None = None
    quality: int | None = None


class CreateSignedUrlBody(BaseModel):
    expiresIn: int
    download: str | bool | None
    transform: TransformOptions | None
    versionId: str | None = None


class CreateSignedUrlsBody(BaseModel):
    paths: list[str]
    expiresIn: int
    download: str | bool | None


def transform_to_dict(t: TransformOptions) -> dict[str, str]:
    return {key: str(val) for key, val in t.__dict__.items() if val}


class CreateOrUpdateBucketBody(BaseModel):
    id: str
    name: str | None
    public: bool | None
    file_size_limit: int | None
    allowed_mime_types: list[str] | None
    versioning_status: str | None = None


class MessageResponse(BaseModel):
    message: str


LifecycleRuleStatus = Literal["Enabled", "Disabled"]


class NoncurrentVersionExpiration(BaseModel):
    """When a lifecycle rule deletes the previous versions of an object.

    ``noncurrent_days`` is how many days a version is kept after a newer one
    replaces it. ``newer_noncurrent_versions`` is how many of the newest
    previous versions are kept regardless of their age; ``None`` leaves it
    out of the request.
    """

    model_config = ConfigDict(
        extra="allow", frozen=True, validate_by_name=True, serialize_by_alias=True
    )

    noncurrent_days: int = Field(alias="noncurrentDays")
    newer_noncurrent_versions: int | None = Field(
        default=None, alias="newerNoncurrentVersions"
    )


class LifecycleRule(BaseModel):
    """A rule of a bucket's lifecycle policy.

    A rule applies to every object in the bucket. Its only action,
    ``noncurrent_version_expiration``, has nothing to delete until versioning
    has kept previous versions. Storage generates an ``id`` for a rule that
    has none. ``status`` is ``"Enabled"`` or ``"Disabled"``. Fields Storage
    returns that this model does not declare are kept, so the rules read with
    ``get_bucket_lifecycle`` can be sent back unchanged.
    """

    model_config = ConfigDict(
        extra="allow", frozen=True, validate_by_name=True, serialize_by_alias=True
    )

    noncurrent_version_expiration: NoncurrentVersionExpiration = Field(
        alias="noncurrentVersionExpiration"
    )
    id: str | None = None
    status: LifecycleRuleStatus | str = "Enabled"
    filter: dict[str, Any] = Field(default_factory=dict)


class _LifecycleConfiguration(BaseModel, extra="ignore"):
    rules: list[LifecycleRule]


class FileObject(BaseModel):
    id: str
    version: str
    name: str
    bucket_id: str
    created_at: datetime
    metadata: dict[str, Any] | None
    last_modified: datetime | None = None
    size: int | None = None
    cache_control: str | None = None
    content_type: str | None = None
    etag: str | None = None
    archived_at: datetime | None = None
    """When this version stopped being the current one, or ``None`` while it is."""
    is_delete_marker: bool | None = None
    """Whether this entry marks a deletion instead of holding file contents."""
    is_versioned: bool | None = None
    """Whether the file was written while its bucket had versioning enabled."""


@dataclass(frozen=True)
class FileVersion:
    """One version of a file, which `remove` deletes whether it is the
    current version or not."""

    path: str
    version_id: str


ListInclusion = Literal["exclude", "include", "only"]


@dataclass(frozen=True)
class SortBy:
    column: Literal["name", "updated_at", "created_at"] = "name"
    order: Literal["asc", "desc"] = "asc"


class ListBody(BaseModel):
    prefix: str | None = None
    limit: int | None = None
    cursor: str | None = None
    with_delimiter: bool | None = None
    sortBy: SortBy | None = None
    noncurrentVersions: ListInclusion | None = None
    deleteMarkers: ListInclusion | None = None


class ListObject(BaseModel):
    """An object of a listing page. ``name`` is the full key.

    ``created_at`` and ``last_accessed_at`` are ``None`` on Supabase Storage
    releases before v1.27.0, which do not send them.
    """

    id: str
    name: str
    created_at: datetime | None = None
    updated_at: datetime
    last_accessed_at: datetime | None = None
    metadata: dict[str, Any] | None
    key: str | None = None
    version: str | None = None
    archived_at: datetime | None = None
    """When this version stopped being the current one, or ``None`` while it is."""
    is_delete_marker: bool | None = None
    """Whether this entry marks a deletion instead of holding file contents."""
    is_versioned: bool | None = None
    """Whether the file was written while its bucket had versioning enabled."""


class ListFolder(BaseModel):
    """A folder of a listing page. ``name`` is the full prefix ending in ``/``.

    The server sends a folder as a row with a null ``id`` and no metadata. Its
    timestamps, when present, are those of one of the objects below it.
    """

    name: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    last_accessed_at: datetime | None = None
    key: str | None = None


class ListResult(BaseModel, validate_by_name=True):
    has_next: bool = Field(alias="hasNext")
    folders: list[ListFolder]
    objects: list[ListObject]
    next_cursor: str | None = Field(default=None, alias="nextCursor")


class UploadResponse(BaseModel):
    """The object written by an upload, update or copy.

    ``path`` is the object key within the bucket and ``full_path`` is prefixed
    with the bucket name. ``id`` is ``None`` for an upload to a signed URL,
    whose response has no object id.
    """

    id: str | None
    path: str
    full_path: str
    version: str | None


@dataclass
class CreateSignedUrlResponse:
    error: str | None
    path: str
    signed_url: str | None


class SignedUrlJsonResponse(BaseModel, extra="ignore", validate_by_name=True):
    signed_url: str = Field(alias="signedURL")


class SignedUrlsJsonItem(BaseModel, extra="ignore", validate_by_name=True):
    error: str | None
    path: str
    signed_url: str | None = Field(alias="signedURL")


SignedUrlsJsonResponse = TypeAdapter(list[SignedUrlsJsonItem])

DistanceMetric = Literal["cosine", "euclidean"]


class MetadataConfiguration(BaseModel, extra="ignore"):
    non_filterable_metadata_keys: list[str] | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "non_filterable_metadata_keys", "nonFilterableMetadataKeys"
        ),
        serialization_alias="nonFilterableMetadataKeys",
    )


class ListIndexesResponseItem(BaseModel, extra="ignore", validate_by_name=True):
    index_name: str = Field(alias="indexName")


class ListVectorIndexesResponse(BaseModel, extra="ignore", validate_by_name=True):
    indexes: list[ListIndexesResponseItem]
    next_token: str | None = Field(default=None, alias="nextToken")


class VectorIndex(BaseModel, extra="ignore", validate_by_name=True):
    index_name: str = Field(alias="indexName")
    bucket_name: str = Field(alias="vectorBucketName")
    data_type: str = Field(alias="dataType")
    dimension: int
    distance_metric: DistanceMetric | str = Field(alias="distanceMetric")
    metadata: MetadataConfiguration | None = Field(
        alias="metadataConfiguration", default=None
    )
    creation_time: datetime | None = Field(alias="creationTime", default=None)


class GetVectorIndexResponse(BaseModel, extra="ignore"):
    index: VectorIndex


VectorFilter = dict[str, Any]


class VectorData(BaseModel, extra="ignore"):
    float32: list[float]


class VectorObject(BaseModel, extra="ignore"):
    key: str
    data: VectorData
    metadata: dict[str, JSON] | None = None


class VectorMatch(BaseModel, extra="ignore"):
    key: str
    data: VectorData | None = None
    distance: float | None = None
    metadata: dict[str, JSON] | None = None


class GetVectorsResponse(BaseModel, extra="ignore"):
    vectors: list[VectorMatch]


class ListVectorsResponse(BaseModel, extra="ignore", validate_by_name=True):
    vectors: list[VectorMatch]
    next_token: str | None = Field(default=None, alias="nextToken")


class QueryVectorsResponse(BaseModel, extra="ignore"):
    vectors: list[VectorMatch]


class AnalyticsBucket(BaseModel, extra="ignore"):
    name: str
    type: Literal["ANALYTICS"] | str | None = None  # noqa: PYI051
    format: str | None = None
    created_at: datetime
    updated_at: datetime


SortColumn = Literal["id", "name", "created_at", "updated_at"]
SortOrder = Literal["asc", "desc"]

AnalyticsBucketsParser = TypeAdapter(list[AnalyticsBucket])


class AnalyticsBucketDeleteResponse(BaseModel, extra="ignore"):
    message: str


class VectorBucketEncryptionConfiguration(
    BaseModel, extra="ignore", validate_by_name=True
):
    kms_key_arn: str | None = Field(default=None, alias="kmsKeyArn")
    sse_type: str | None = Field(default=None, alias="sseType")


class VectorBucket(BaseModel, extra="ignore", validate_by_name=True):
    bucket_name: str = Field(alias="vectorBucketName")
    creation_time: datetime | None = Field(default=None, alias="creationTime")
    encryption_configuration: VectorBucketEncryptionConfiguration | None = Field(
        default=None, alias="encryptionConfiguration"
    )


class GetVectorBucketResponse(BaseModel, extra="ignore", validate_by_name=True):
    vector_bucket: VectorBucket = Field(alias="vectorBucket")


class ListVectorBucketsItem(BaseModel, extra="ignore", validate_by_name=True):
    bucket_name: str = Field(alias="vectorBucketName")


class ListVectorBucketsResponse(BaseModel, extra="ignore", validate_by_name=True):
    vector_buckets: list[ListVectorBucketsItem] = Field(alias="vectorBuckets")
    next_token: str | None = Field(default=None, alias="nextToken")
