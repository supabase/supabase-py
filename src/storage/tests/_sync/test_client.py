from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from httpx import Client as HttpxClient
from httpx import Response

from storage3.exceptions import StorageApiError
from storage3.types import FileVersion, TransformOptions

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator
    from pathlib import Path

    from supabase_utils.http.io import SyncHttpIO

    from storage3 import StorageFileApiClient, SyncStorageClient


@pytest.fixture
def uuid_factory() -> Callable[[], str]:
    def method() -> str:
        """Generate a 8 digits long UUID"""
        return uuid4().hex[:8]

    return method


@pytest.fixture
def bucket(
    storage: SyncStorageClient, uuid_factory: Callable[[], str]
) -> Generator[str]:
    """Creates a test bucket which will be used in the whole storage tests run and deleted at the end"""
    bucket_id = uuid_factory()

    storage.create_bucket(id=bucket_id)

    yield bucket_id

    storage.empty_bucket(bucket_id)
    storage.delete_bucket(bucket_id)


@pytest.fixture
def public_bucket(
    storage: SyncStorageClient, uuid_factory: Callable[[], str]
) -> Generator[str]:
    """Creates a test public bucket which will be used in the whole storage tests run and deleted at the end"""
    bucket_id = uuid_factory()

    storage.create_bucket(id=bucket_id, public=True)

    yield bucket_id

    storage.empty_bucket(bucket_id)
    storage.delete_bucket(bucket_id)


@pytest.fixture
def storage_file_client(
    storage: SyncStorageClient, bucket: str
) -> StorageFileApiClient[SyncHttpIO]:
    """Creates the storage file client for the whole storage tests run"""
    return storage.from_(bucket)


@pytest.fixture
def storage_file_client_public(
    storage: SyncStorageClient, public_bucket: str
) -> StorageFileApiClient[SyncHttpIO]:
    """Creates the storage file client for the whole storage tests run"""
    return storage.from_(public_bucket)


@dataclass
class FileForTesting:
    name: str
    local_path: str
    bucket_folder: str
    bucket_path: str
    mime_type: str
    file_content: bytes


@pytest.fixture
def file(tmp_path: Path, uuid_factory: Callable[[], str]) -> FileForTesting:
    """Creates a different test file (same content but different path) for each test"""
    file_name = "test_image.svg"
    file_content = (
        b'<svg width="109" height="113" viewBox="0 0 109 113" fill="none" xmlns="http://www.w3.org/2000/svg"> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint0_linear)"/> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint1_linear)" '
        b'fill-opacity="0.2"/> <path d="M45.317 2.07103C48.1765 -1.53037 53.9745 0.442937 54.0434 5.041L54.4849 '
        b'72.2922H9.83113C1.64038 72.2922 -2.92775 62.8321 2.1655 56.4175L45.317 2.07103Z" fill="#3ECF8E"/> <defs>'
        b'<linearGradient id="paint0_linear" x1="53.9738" y1="54.974" x2="94.1635" y2="71.8295"'
        b'gradientUnits="userSpaceOnUse"> <stop stop-color="#249361"/> <stop offset="1" stop-color="#3ECF8E"/> '
        b'</linearGradient> <linearGradient id="paint1_linear" x1="36.1558" y1="30.578" x2="54.4844" y2="65.0806" '
        b'gradientUnits="userSpaceOnUse"> <stop/> <stop offset="1" stop-opacity="0"/> </linearGradient> </defs> </svg>'
    )
    bucket_folder = uuid_factory()
    bucket_path = f"{bucket_folder}/{file_name}"
    file_path = tmp_path / file_name
    with open(file_path, "wb") as f:
        f.write(file_content)

    return FileForTesting(
        name=file_name,
        local_path=str(file_path),
        bucket_folder=bucket_folder,
        bucket_path=bucket_path,
        mime_type="image/svg+xml",
        file_content=file_content,
    )


@pytest.fixture
def two_files(tmp_path: Path, uuid_factory: Callable[[], str]) -> list[FileForTesting]:
    """Creates multiple test files (different content, same bucket/folder path, different file names)"""
    file_name_1 = "test_image_1.svg"
    file_name_2 = "test_image_2.svg"
    file_content = (
        b'<svg width="109" height="113" viewBox="0 0 109 113" fill="none" xmlns="http://www.w3.org/2000/svg"> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint0_linear)"/> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint1_linear)" '
        b'fill-opacity="0.2"/> <path d="M45.317 2.07103C48.1765 -1.53037 53.9745 0.442937 54.0434 5.041L54.4849 '
        b'72.2922H9.83113C1.64038 72.2922 -2.92775 62.8321 2.1655 56.4175L45.317 2.07103Z" fill="#3ECF8E"/> <defs>'
        b'<linearGradient id="paint0_linear" x1="53.9738" y1="54.974" x2="94.1635" y2="71.8295"'
        b'gradientUnits="userSpaceOnUse"> <stop stop-color="#249361"/> <stop offset="1" stop-color="#3ECF8E"/> '
        b'</linearGradient> <linearGradient id="paint1_linear" x1="36.1558" y1="30.578" x2="54.4844" y2="65.0806" '
        b'gradientUnits="userSpaceOnUse"> <stop/> <stop offset="1" stop-opacity="0"/> </linearGradient> </defs> </svg>'
    )
    file_content_2 = (
        b'<svg width="119" height="123" viewBox="0 0 119 123" fill="none" xmlns="http://www.w3.org/2000/svg"> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint0_linear)"/> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint1_linear)" '
        b'fill-opacity="0.2"/> <path d="M45.317 2.07103C48.1765 -1.53037 53.9745 0.442937 54.0434 5.041L54.4849 '
        b'72.2922H9.83113C1.64038 72.2922 -2.92775 62.8321 2.1655 56.4175L45.317 2.07103Z" fill="#3FDF8E"/> <defs>'
        b'<linearGradient id="paint0_linear" x1="53.9738" y1="54.974" x2="94.1635" y2="71.8295"'
        b'gradientUnits="userSpaceOnUse"> <stop stop-color="#249361"/> <stop offset="1" stop-color="#3FDF8E"/> '
        b'</linearGradient> <linearGradient id="paint1_linear" x1="36.1558" y1="30.578" x2="54.4844" y2="65.0806" '
        b'gradientUnits="userSpaceOnUse"> <stop/> <stop offset="1" stop-opacity="0"/> </linearGradient> </defs> </svg>'
    )
    bucket_folder = uuid_factory()
    bucket_path_1 = f"{bucket_folder}/{file_name_1}"
    bucket_path_2 = f"{bucket_folder}/{file_name_2}"
    file_path_1 = tmp_path / file_name_1
    file_path_2 = tmp_path / file_name_2
    with open(file_path_1, "wb") as f:
        f.write(file_content)
    with open(file_path_2, "wb") as f:
        f.write(file_content_2)

    return [
        FileForTesting(
            name=file_name_1,
            local_path=str(file_path_1),
            bucket_folder=bucket_folder,
            bucket_path=bucket_path_1,
            mime_type="image/svg+xml",
            file_content=file_content,
        ),
        FileForTesting(
            name=file_name_2,
            local_path=str(file_path_2),
            bucket_folder=bucket_folder,
            bucket_path=bucket_path_2,
            mime_type="image/svg+xml",
            file_content=file_content_2,
        ),
    ]


@pytest.fixture
def multi_file(tmp_path: Path, uuid_factory: Callable[[], str]) -> list[FileForTesting]:
    """Creates multiple test files (same content, same bucket/folder path, different file names)"""
    file_name_1 = "test_image_1.svg"
    file_name_2 = "test_image_2.svg"
    file_content = (
        b'<svg width="109" height="113" viewBox="0 0 109 113" fill="none" xmlns="http://www.w3.org/2000/svg"> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint0_linear)"/> '
        b'<path d="M63.7076 110.284C60.8481 113.885 55.0502 111.912 54.9813 107.314L53.9738 40.0627L99.1935 '
        b'40.0627C107.384 40.0627 111.952 49.5228 106.859 55.9374L63.7076 110.284Z" fill="url(#paint1_linear)" '
        b'fill-opacity="0.2"/> <path d="M45.317 2.07103C48.1765 -1.53037 53.9745 0.442937 54.0434 5.041L54.4849 '
        b'72.2922H9.83113C1.64038 72.2922 -2.92775 62.8321 2.1655 56.4175L45.317 2.07103Z" fill="#3ECF8E"/> <defs>'
        b'<linearGradient id="paint0_linear" x1="53.9738" y1="54.974" x2="94.1635" y2="71.8295"'
        b'gradientUnits="userSpaceOnUse"> <stop stop-color="#249361"/> <stop offset="1" stop-color="#3ECF8E"/> '
        b'</linearGradient> <linearGradient id="paint1_linear" x1="36.1558" y1="30.578" x2="54.4844" y2="65.0806" '
        b'gradientUnits="userSpaceOnUse"> <stop/> <stop offset="1" stop-opacity="0"/> </linearGradient> </defs> </svg>'
    )
    bucket_folder = uuid_factory()
    bucket_path_1 = f"{bucket_folder}/{file_name_1}"
    bucket_path_2 = f"{bucket_folder}/{file_name_2}"
    file_path_1 = tmp_path / file_name_1
    file_path_2 = tmp_path / file_name_2
    with open(file_path_1, "wb") as f:
        f.write(file_content)
    with open(file_path_2, "wb") as f:
        f.write(file_content)

    return [
        FileForTesting(
            name=file_name_1,
            local_path=str(file_path_1),
            bucket_folder=bucket_folder,
            bucket_path=bucket_path_1,
            mime_type="image/svg+xml",
            file_content=file_content,
        ),
        FileForTesting(
            name=file_name_2,
            local_path=str(file_path_2),
            bucket_folder=bucket_folder,
            bucket_path=bucket_path_2,
            mime_type="image/svg+xml",
            file_content=file_content,
        ),
    ]


def test_client_upload(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can upload files to a bucket"""
    storage_file_client.upload(
        path=file.bucket_path, file=file.local_path, content_type=file.mime_type
    )

    image = storage_file_client.download(file.bucket_path)
    page = storage_file_client.list(f"{file.bucket_folder}/")
    image_info = next((f for f in page.objects if f.name == file.bucket_path), None)

    assert image == file.file_content
    assert image_info is not None
    assert image_info.metadata is not None
    assert image_info.metadata.get("mimetype") == file.mime_type

    # Default cache-control is "3600" seconds and must be stored as max-age=3600
    info = storage_file_client.info(file.bucket_path)
    assert info.cache_control == "max-age=3600"


def test_client_download_byte_range(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    file: FileForTesting,
    tmp_path: Path,
) -> None:
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    part = storage_file_client.download(file.bucket_path, offset=1, length=4)
    assert part == file.file_content[1:5]

    with storage_file_client.download_stream(file.bucket_path) as first:
        etag = first.etag
    assert etag is not None

    partial = tmp_path / "partial"
    partial.write_bytes(file.file_content[:3])
    with storage_file_client.download_stream(
        file.bucket_path, offset=3, if_match=etag
    ) as download:
        assert download.status_code == 206
        download.write_to(partial, resume=True)
    assert partial.read_bytes() == file.file_content

    with (
        pytest.raises(StorageApiError) as caught,
        storage_file_client.download_stream(
            file.bucket_path, offset=3, if_match='"stale"'
        ),
    ):
        pytest.fail("a changed file must not be returned")
    assert caught.value.code == "PreconditionFailed"


def test_client_upload_with_query(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can upload files to a bucket, even with query parameters"""
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    image = storage_file_client.download(
        file.bucket_path, query_params={"my-param": "test"}
    )
    page = storage_file_client.list(f"{file.bucket_folder}/")
    image_info = next((f for f in page.objects if f.name == file.bucket_path), None)

    assert image == file.file_content
    assert image_info is not None
    assert image_info.metadata is not None
    assert image_info.metadata.get("mimetype") == file.mime_type


def test_client_download_with_query_doesnt_lose_params(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure query params aren't lost"""
    from yarl import URL

    params = {"my-param": "test"}
    mock_response = Mock()
    mock_response.headers = dict[str, str]()
    mock_response.status_code = 200
    with patch.object(HttpxClient, "send") as mock_request:
        mock_request.return_value = mock_response
        storage_file_client.download(file.bucket_path, query_params=params)
        expected_url = storage_file_client.base_url.joinpath(
            "object", storage_file_client.id, *URL(file.bucket_path).parts
        ).with_query(params)

        (actual_request,) = mock_request.call_args[0]
        actual_url = str(actual_request.url)

        assert URL(actual_url).query == params
        assert str(expected_url) == actual_url


def test_client_update(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    two_files: list[FileForTesting],
) -> None:
    """Ensure we can upload files to a bucket"""
    storage_file_client.upload(
        two_files[0].bucket_path,
        two_files[0].local_path,
        content_type=two_files[0].mime_type,
    )

    storage_file_client.update(
        two_files[0].bucket_path,
        two_files[1].local_path,
        content_type=two_files[1].mime_type,
        cache_control="7200",
    )

    image = storage_file_client.download(two_files[0].bucket_path)
    page = storage_file_client.list(f"{two_files[0].bucket_folder}/")
    image_info = next(
        (f for f in page.objects if f.name == two_files[0].bucket_path), None
    )

    assert image == two_files[1].file_content
    assert image_info is not None
    assert image_info.metadata is not None
    assert image_info.metadata.get("mimetype") == two_files[1].mime_type
    info = storage_file_client.info(two_files[0].bucket_path)
    assert info.cache_control == "max-age=7200"


@pytest.mark.parametrize(
    "path", ["foobar.txt", "example/nested.jpg", "/leading/slash.png"]
)
def test_client_create_signed_upload_url(
    storage_file_client: StorageFileApiClient[SyncHttpIO], path: str
) -> None:
    """Ensure we can create signed URLs to upload files to a bucket"""
    data = storage_file_client.create_signed_upload_url(path)
    expected_url = storage_file_client.base_url.joinpath(
        "object", "upload", "sign", storage_file_client.id, *path.lstrip("/").split("/")
    )
    assert data.signed_url.startswith(str(expected_url))


def test_client_upload_to_signed_url(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can upload to a signed URL with various options"""
    # Test with content-type
    data = storage_file_client.create_signed_upload_url(file.bucket_path)

    storage_file_client.upload_to_signed_url(
        file.bucket_path,
        data.token,
        file.file_content,
        content_type=file.mime_type,
        metadata={"source": "signed-upload"},
    )
    image = storage_file_client.download(file.bucket_path)
    page = storage_file_client.list(f"{file.bucket_folder}/")
    image_info = next((f for f in page.objects if f.name == file.bucket_path), None)

    assert image == file.file_content
    assert image_info is not None
    assert image_info.metadata is not None
    assert image_info.metadata.get("mimetype") == file.mime_type
    info = storage_file_client.info(file.bucket_path)
    assert info.metadata == {"source": "signed-upload"}

    # Test with no options, still applies default cache-control max-age=3600
    data = storage_file_client.create_signed_upload_url(
        f"no_options_{file.bucket_path}"
    )
    storage_file_client.upload_to_signed_url(
        f"no_options_{file.bucket_path}", data.token, file.file_content
    )
    image = storage_file_client.download(f"no_options_{file.bucket_path}")
    assert image == file.file_content
    no_options_info = storage_file_client.info(f"no_options_{file.bucket_path}")
    assert no_options_info.cache_control == "max-age=3600"

    # Test with explicit cache-control
    data = storage_file_client.create_signed_upload_url(f"cached_{file.bucket_path}")
    storage_file_client.upload_to_signed_url(
        f"cached_{file.bucket_path}",
        token=data.token,
        file=file.file_content,
        cache_control="86400",
    )
    cached_info = storage_file_client.info(f"cached_{file.bucket_path}")
    assert cached_info.cache_control == "max-age=86400"


def test_client_create_signed_url(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can create and use signed URLs with various options"""
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    # Test basic signed URL
    signed_url = storage_file_client.create_signed_url(file.bucket_path, 60)
    assert signed_url
    with HttpxClient(timeout=None) as client:
        response = client.get(signed_url)
    response.raise_for_status()
    assert response.content == file.file_content

    # Test with download option
    download_signed_url = storage_file_client.create_signed_url(
        file.bucket_path, 60, download="custom_download.svg"
    )
    assert download_signed_url
    with HttpxClient(timeout=None) as client:
        response = client.get(download_signed_url)

    response.raise_for_status()
    assert (
        response.headers["content-disposition"]
        == "attachment; filename=custom_download.svg; filename*=UTF-8''custom_download.svg"
    )
    assert response.content == file.file_content

    # Test with transform options
    transform_signed_url = storage_file_client.create_signed_url(
        file.bucket_path,
        60,
        transform=TransformOptions(width=200, height=200, resize="cover"),
    )
    # assert "width=200" in transform_signed_url["signedURL"]
    # assert "height=200" in transform_signed_url["signedURL"]
    # assert "resize=cover" in transform_signed_url["signedURL"]
    # assert "format=png" in transform_signed_url["signedURL"]
    assert transform_signed_url
    with HttpxClient(timeout=None) as client:
        response = client.get(transform_signed_url)
    response.raise_for_status()


def test_client_create_signed_urls(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    multi_file: list[FileForTesting],
) -> None:
    """Ensure we can create signed urls for files in a bucket"""
    paths = []
    for file in multi_file:
        paths.append(file.bucket_path)
        storage_file_client.upload(
            file.bucket_path, file.local_path, content_type=file.mime_type
        )

    signed_urls = storage_file_client.create_signed_urls(paths, 10)

    with HttpxClient() as client:
        for url in signed_urls:
            assert url.signed_url
            response = client.get(url.signed_url)
            response.raise_for_status()
            assert response.content == multi_file[0].file_content


def test_client_get_public_url(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can get the public url of a file in a bucket with various options"""
    storage_file_client_public.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    # Test basic public URL
    public_url = storage_file_client_public.get_public_url(file.bucket_path)
    with HttpxClient(timeout=None) as client:
        response = client.get(public_url)
    response.raise_for_status()
    assert response.content == file.file_content

    # Test with download option
    download_url = storage_file_client_public.get_public_url(
        file.bucket_path, download="custom_name.svg"
    )
    with HttpxClient(timeout=None) as client:
        response = client.get(download_url)
    response.raise_for_status()
    assert (
        response.headers["content-disposition"]
        == "attachment; filename=custom_name.svg; filename*=UTF-8''custom_name.svg"
    )
    assert response.content == file.file_content

    # Test with transform options
    transform_url = storage_file_client_public.get_public_url(
        file.bucket_path,
        transform=TransformOptions(width=100, height=100, resize="contain"),
    )
    assert "width=100" in transform_url
    assert "height=100" in transform_url
    assert "resize=contain" in transform_url


def test_client_upload_with_custom_metadata(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can get the public url of a file in a bucket"""
    storage_file_client_public.upload(
        file.bucket_path,
        file.local_path,
        content_type=file.mime_type,
        metadata={"custom": "metadata", "second": "second", "third": "third"},
    )

    info = storage_file_client_public.info(file.bucket_path)
    assert info.name == file.bucket_path
    assert info.metadata == {
        "custom": "metadata",
        "second": "second",
        "third": "third",
    }


def test_client_upload_streams_an_iterator_and_downloads_a_stream(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    file: FileForTesting,
    tmp_path: Path,
) -> None:
    """Ensure a streamed upload and a streamed download round trip"""

    def chunks() -> Iterator[bytes]:
        for start in range(0, len(file.file_content), 100):
            yield file.file_content[start : start + 100]

    storage_file_client.upload(
        file.bucket_path,
        chunks(),
        content_type=file.mime_type,
        metadata={"source": "stream"},
    )

    destination = tmp_path / "download"
    with storage_file_client.download_stream(file.bucket_path) as download:
        assert download.status_code == 200
        assert download.content_type == file.mime_type
        download.write_to(destination)
    assert destination.read_bytes() == file.file_content

    info = storage_file_client.info(file.bucket_path)
    assert info.metadata == {"source": "stream"}


def test_client_download_stream_raises_for_a_missing_file(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
) -> None:
    with (
        pytest.raises(StorageApiError) as caught,
        storage_file_client.download_stream("missing.txt"),
    ):
        pass
    assert caught.value.code == "NoSuchKey"


def test_client_info(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can get the public url of a file in a bucket"""
    storage_file_client_public.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    info = storage_file_client_public.info(file.bucket_path)
    assert info.name == file.bucket_path
    assert info.content_type == file.mime_type


def test_client_info_with_error(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can get the public url of a file in a bucket"""
    storage_file_client_public.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    """Ensure StorageException is raised when signed URL creation fails"""
    mock_error_response = Mock(spec=Response)
    mock_error_response.status_code = 404
    mock_error_response.is_success = False
    mock_error_response.content = b'{"error": "Custom error message", "statusCode": 404, "message": "File not found"}'

    with patch.object(
        storage_file_client_public.executor.session, "send", new_callable=Mock
    ) as mock_request:
        mock_request.return_value = mock_error_response

        with pytest.raises(StorageApiError) as exc_info:
            storage_file_client_public.info(file.bucket_path)

    err = exc_info.value
    assert err.message == "File not found"
    assert err.code == "Custom error message"
    assert err.status_code == 404


def test_client_exists(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can get the public url of a file in a bucket"""
    storage_file_client_public.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    exists = storage_file_client_public.exists(file.bucket_path)

    assert exists


def test_client_exists_is_false_for_a_missing_file(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
) -> None:
    assert not storage_file_client.exists("missing/file.txt")


def test_client_exists_raises_for_a_missing_bucket(
    storage: SyncStorageClient, uuid_factory: Callable[[], str]
) -> None:
    with pytest.raises(StorageApiError) as exc_info:
        storage.from_(uuid_factory()).exists("file.txt")
    assert exc_info.value.code == "NoSuchBucket"


def test_client_copy(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can copy files within a bucket"""
    # Upload original file
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    # Copy to new path
    new_path = f"{file.bucket_folder}/copied_{file.name}"
    storage_file_client.copy(file.bucket_path, new_path)

    # Verify both files exist and have same content
    original = storage_file_client.download(file.bucket_path)
    copied = storage_file_client.download(new_path)
    assert original == copied == file.file_content

    # Verify metadata was copied
    page = storage_file_client.list(f"{file.bucket_folder}/")
    copied_info = next((f for f in page.objects if f.name == new_path), None)
    assert copied_info is not None
    assert copied_info.metadata is not None
    assert copied_info.metadata.get("mimetype") == file.mime_type


def test_client_move(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can move files within a bucket"""
    # Upload original file
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    # Move to new path
    new_path = f"{file.bucket_folder}/moved_{file.name}"
    storage_file_client.move(file.bucket_path, new_path)

    # Verify original doesn't exist
    assert not storage_file_client.exists(file.bucket_path)

    # Verify moved file exists with correct content
    moved = storage_file_client.download(new_path)
    assert moved == file.file_content

    # Verify metadata was preserved
    page = storage_file_client.list(f"{file.bucket_folder}/")
    moved_info = next((f for f in page.objects if f.name == new_path), None)
    assert moved_info is not None
    assert moved_info.metadata is not None
    assert moved_info.metadata.get("mimetype") == file.mime_type


def test_client_upload_returns_the_object(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    result = storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    info = storage_file_client.info(file.bucket_path)
    assert result.id == info.id
    assert result.path == file.bucket_path
    assert result.full_path == f"{storage_file_client.id}/{file.bucket_path}"
    assert result.version in (None, info.version)


def test_client_copy_to_another_bucket(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    storage_file_client_public: StorageFileApiClient[SyncHttpIO],
    file: FileForTesting,
) -> None:
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    result = storage_file_client.copy(
        file.bucket_path,
        file.bucket_path,
        destination_bucket=storage_file_client_public.id,
    )

    copied = storage_file_client_public.download(file.bucket_path)
    assert copied == file.file_content
    info = storage_file_client_public.info(file.bucket_path)
    assert result.id == info.id
    assert result.path == file.bucket_path
    assert result.full_path == f"{storage_file_client_public.id}/{file.bucket_path}"


def test_client_copy_upsert(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    two_files: list[FileForTesting],
) -> None:
    for each in two_files:
        storage_file_client.upload(
            each.bucket_path, each.local_path, content_type=each.mime_type
        )

    with pytest.raises(StorageApiError):
        storage_file_client.copy(two_files[0].bucket_path, two_files[1].bucket_path)

    storage_file_client.copy(
        two_files[0].bucket_path, two_files[1].bucket_path, upsert=True
    )
    copied = storage_file_client.download(two_files[1].bucket_path)
    assert copied == two_files[0].file_content


def test_client_copy_overrides_metadata(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    storage_file_client.upload(
        file.bucket_path,
        file.local_path,
        content_type=file.mime_type,
        metadata={"source": "upload"},
    )

    new_path = f"{file.bucket_folder}/copied_{file.name}"
    storage_file_client.copy(
        file.bucket_path,
        new_path,
        copy_metadata=False,
        metadata={"source": "copy"},
        cache_control="60",
        content_type="text/plain",
    )

    info = storage_file_client.info(new_path)
    assert info.metadata == {"source": "copy"}
    assert info.cache_control == "max-age=60"
    assert info.content_type == "text/plain"


def test_client_move_to_another_bucket(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    storage_file_client_public: StorageFileApiClient[SyncHttpIO],
    file: FileForTesting,
) -> None:
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    storage_file_client.move(
        file.bucket_path,
        file.bucket_path,
        destination_bucket=storage_file_client_public.id,
    )

    assert not storage_file_client.exists(file.bucket_path)
    moved = storage_file_client_public.download(file.bucket_path)
    assert moved == file.file_content


def test_client_remove(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure we can remove files from a bucket"""
    # Upload file
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    # Verify file exists
    assert storage_file_client.exists(file.bucket_path)

    # Remove file
    storage_file_client.remove([file.bucket_path])

    # Verify file no longer exists
    assert not storage_file_client.exists(file.bucket_path)


def test_client_remove_multiple(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    multi_file: list[FileForTesting],
) -> None:
    """Ensure we can remove multiple files from a bucket"""
    # Upload files
    paths = []
    for file in multi_file:
        storage_file_client.upload(
            file.bucket_path, file.local_path, content_type=file.mime_type
        )
        paths.append(file.bucket_path)

    # Verify files exist
    for path in paths:
        assert storage_file_client.exists(path)

    # Remove files
    storage_file_client.remove(paths)

    # Verify files no longer exist
    for path in paths:
        assert not storage_file_client.exists(path)


def test_client_create_signed_urls_with_download(
    storage_file_client: StorageFileApiClient[SyncHttpIO],
    multi_file: list[FileForTesting],
) -> None:
    """Ensure we can create signed urls with download options for files in a bucket"""
    paths = []
    for file in multi_file:
        paths.append(file.bucket_path)
        storage_file_client.upload(
            file.bucket_path, file.local_path, content_type=file.mime_type
        )

    signed_urls = storage_file_client.create_signed_urls(paths, 10, download=True)

    with HttpxClient() as client:
        for i, url in enumerate(signed_urls):
            assert url.signed_url
            response = client.get(url.signed_url)
            response.raise_for_status()
            assert response.content == multi_file[i].file_content


def test_client_list(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure list() returns every object at every depth without a delimiter"""
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    result = storage_file_client.list()

    assert not result.has_next
    assert len(result.folders) == 0
    assert len(result.objects) == 1
    object = result.objects[0]
    assert object.name == file.bucket_path
    assert object.metadata is not None
    assert object.metadata.get("mimetype") == file.mime_type


def test_client_list_folder(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure list() collapses the keys below the delimiter into a folder"""
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )

    result = storage_file_client.list(with_delimiter=True)

    assert not result.has_next
    assert len(result.objects) == 0
    assert len(result.folders) == 1
    folder = result.folders[0]
    assert folder.name == file.bucket_folder + "/"


def test_client_list_folder_and_object(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure a prefix that holds a folder and a file lists both"""
    nested_path = f"{file.bucket_folder}/nested/{file.name}"
    for path in (file.bucket_path, nested_path):
        storage_file_client.upload(path, file.local_path, content_type=file.mime_type)

    result = storage_file_client.list(f"{file.bucket_folder}/", with_delimiter=True)

    assert not result.has_next
    assert [folder.name for folder in result.folders] == [
        f"{file.bucket_folder}/nested/"
    ]
    assert [object.name for object in result.objects] == [file.bucket_path]
    assert result.objects[0].metadata is not None
    assert result.objects[0].metadata.get("mimetype") == file.mime_type


def test_client_list_paginated(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure list() pages with the cursor of the previous page"""
    suffixes = ["zz", "bb", "xx", "ww", "cc", "aa", "yy", "oo"]
    for suffix in suffixes:
        storage_file_client.upload(
            file.bucket_path + suffix, file.local_path, content_type=file.mime_type
        )

    has_next = True
    cursor = ""
    pages = 0
    while has_next:
        result = storage_file_client.list(
            f"{file.bucket_folder}/",
            with_delimiter=True,
            limit=2,
            cursor=cursor,
        )
        has_next = result.has_next
        cursor = result.next_cursor or ""

        assert len(result.objects) == 2
        assert all(f.name.startswith(file.bucket_path) for f in result.objects)
        pages += 1
    assert pages == 4


def test_client_pages(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    """Ensure pages() follows the cursors through every page"""
    suffixes = ["zz", "bb", "xx", "ww", "cc", "aa", "yy", "oo"]
    for suffix in suffixes:
        storage_file_client.upload(
            file.bucket_path + suffix, file.local_path, content_type=file.mime_type
        )

    pages = list(
        storage_file_client.pages(
            f"{file.bucket_folder}/", with_delimiter=True, limit=3
        )
    )

    assert [len(page.objects) for page in pages] == [3, 3, 2]
    assert sorted(o.name for page in pages for o in page.objects) == sorted(
        file.bucket_path + suffix for suffix in suffixes
    )


def test_client_reads_and_signs_a_version(
    storage_file_client_public: StorageFileApiClient[SyncHttpIO],
    file: FileForTesting,
) -> None:
    storage_file_client_public.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )
    version = storage_file_client_public.info(file.bucket_path).version

    info = storage_file_client_public.info(file.bucket_path, version_id=version)
    assert info.version == version
    with pytest.raises(StorageApiError):
        storage_file_client_public.info(file.bucket_path, version_id=str(uuid4()))

    downloaded = storage_file_client_public.download(
        file.bucket_path, version_id=version
    )
    assert downloaded == file.file_content

    signed_url = storage_file_client_public.create_signed_url(
        file.bucket_path, 60, version_id=version
    )
    public_url = storage_file_client_public.get_public_url(
        file.bucket_path, version_id=version
    )
    with HttpxClient(timeout=None) as client:
        for url in (signed_url, public_url):
            response = client.get(url)
            response.raise_for_status()
            assert response.content == file.file_content


def test_client_copies_moves_and_removes_a_version(
    storage_file_client: StorageFileApiClient[SyncHttpIO], file: FileForTesting
) -> None:
    storage_file_client.upload(
        file.bucket_path, file.local_path, content_type=file.mime_type
    )
    version = storage_file_client.info(file.bucket_path).version

    copied_path = f"{file.bucket_folder}/copied_{file.name}"
    storage_file_client.copy(file.bucket_path, copied_path, source_version_id=version)
    copied_version = storage_file_client.info(copied_path).version
    moved_path = f"{file.bucket_folder}/moved_{file.name}"
    storage_file_client.move(copied_path, moved_path, source_version_id=copied_version)
    assert not storage_file_client.exists(copied_path)
    assert storage_file_client.download(moved_path) == file.file_content

    moved_version = storage_file_client.info(moved_path).version
    removed = storage_file_client.remove(
        [file.bucket_path, FileVersion(moved_path, moved_version)]
    )
    assert sorted(entry.name for entry in removed) == sorted(
        [file.bucket_path, moved_path]
    )
    assert not storage_file_client.exists(file.bucket_path)
    assert not storage_file_client.exists(moved_path)
