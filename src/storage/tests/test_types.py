from datetime import UTC, datetime

from storage3.exceptions import StorageAPIErrorMessage
from storage3.types import (
    AnalyticsBucket,
    Bucket,
    GetVectorBucketResponse,
    ListResult,
    ListVectorBucketsResponse,
    ListVectorIndexesResponse,
    ListVectorsResponse,
    VectorIndex,
)


def test_list_result_exposes_snake_case_pagination() -> None:
    page = ListResult.model_validate(
        {"hasNext": True, "nextCursor": "next", "folders": [], "objects": []}
    )

    assert page.has_next
    assert page.next_cursor == "next"


def test_vector_bucket_responses_expose_snake_case_fields() -> None:
    bucket = GetVectorBucketResponse.model_validate(
        {
            "vectorBucket": {
                "vectorBucketName": "catalog",
                "creationTime": 1735689600,
                "encryptionConfiguration": {
                    "kmsKeyArn": "arn:aws:kms:key",
                    "sseType": "aws:kms",
                },
            }
        }
    ).vector_bucket

    assert bucket.bucket_name == "catalog"
    assert bucket.creation_time == datetime(2025, 1, 1, tzinfo=UTC)
    assert bucket.encryption_configuration is not None
    assert bucket.encryption_configuration.kms_key_arn == "arn:aws:kms:key"
    assert bucket.encryption_configuration.sse_type == "aws:kms"


def test_vector_listings_expose_snake_case_fields() -> None:
    buckets = ListVectorBucketsResponse.model_validate(
        {"vectorBuckets": [{"vectorBucketName": "catalog"}], "nextToken": "b"}
    )
    indexes = ListVectorIndexesResponse.model_validate(
        {"indexes": [{"indexName": "products"}], "nextToken": "i"}
    )
    vectors = ListVectorsResponse.model_validate({"vectors": [], "nextToken": "v"})

    assert buckets.vector_buckets[0].bucket_name == "catalog"
    assert buckets.next_token == "b"
    assert indexes.indexes[0].index_name == "products"
    assert indexes.next_token == "i"
    assert vectors.next_token == "v"


def test_storage_api_error_message_exposes_status_code() -> None:
    message = StorageAPIErrorMessage.model_validate(
        {"statusCode": "404", "error": "not_found", "message": "gone"}
    )

    assert message.status_code == "404"


def test_responses_keep_unknown_enum_values() -> None:
    bucket = Bucket.model_validate(
        {
            "id": "photos",
            "name": "photos",
            "owner": "",
            "public": False,
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2025-01-01T00:00:00Z",
            "file_size_limit": None,
            "allowed_mime_types": None,
            "type": "VECTOR",
        }
    )
    analytics = AnalyticsBucket.model_validate(
        {
            "name": "events",
            "type": "LAKEHOUSE",
            "created_at": "2025-01-01T00:00:00Z",
            "updated_at": "2025-01-01T00:00:00Z",
        }
    )
    index = VectorIndex.model_validate(
        {
            "indexName": "products",
            "vectorBucketName": "catalog",
            "dataType": "float32",
            "dimension": 2,
            "distanceMetric": "dotproduct",
        }
    )

    assert bucket.type == "VECTOR"
    assert analytics.type == "LAKEHOUSE"
    assert index.distance_metric == "dotproduct"


def test_renamed_models_are_built_from_their_field_names() -> None:
    page = ListResult(has_next=False, next_cursor=None, folders=[], objects=[])

    assert ListResult.model_validate(page.model_dump()) == page
