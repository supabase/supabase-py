from types import SimpleNamespace

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http import io, retry
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.retry import StorageRetry

from storage3 import AsyncStorageClient, StorageApiError, SyncStorageClient

from .utils import STORAGE_URL


def flaky_transport(
    seen: list[Request], failures: int, status: int = 503, **headers: str
) -> MockTransport:
    def handler(request: Request) -> Response:
        seen.append(request)
        if len(seen) <= failures:
            return Response(
                status,
                json={"statusCode": str(status), "error": "x", "message": "down"},
                headers=headers,
            )
        if request.method == "GET":
            return Response(200, content=b"file")
        if request.url.path.endswith("/object/list-v2/photos"):
            return Response(200, json={"hasNext": False, "objects": [], "folders": []})
        return Response(200, json={"Key": "photos/a.png", "Id": "1"})

    return MockTransport(handler)


def sync_client(transport: MockTransport, max_retries: int = 2) -> SyncStorageClient:
    return SyncStorageClient(
        STORAGE_URL,
        {},
        http_session=HttpxSession(Client(transport=transport)),
        max_retries=max_retries,
    )


@pytest.fixture(autouse=True)
def upper_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    def upper_bound(low: float, high: float) -> float:
        return high

    monkeypatch.setattr(retry, "random", SimpleNamespace(uniform=upper_bound))


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(io, "time", SimpleNamespace(sleep=sleeps.append))
    return sleeps


def retry_counts(seen: list[Request]) -> list[str | None]:
    return [request.headers.get("X-Retry-Count") for request in seen]


def test_download_is_sent_three_times_at_most(sleeps: list[float]) -> None:
    seen: list[Request] = []
    with pytest.raises(StorageApiError):
        sync_client(flaky_transport(seen, 5)).from_("photos").download("a.png")
    assert retry_counts(seen) == [None, "1", "2"]
    assert sleeps == [0.5, 1]


@pytest.mark.parametrize("status", [500, 502, 408])
def test_download_is_retried_on_a_transient_status(
    sleeps: list[float], status: int
) -> None:
    seen: list[Request] = []
    client = sync_client(flaky_transport(seen, 1, status=status))
    assert client.from_("photos").download("a.png") == b"file"
    assert len(seen) == 2


def test_listing_is_retried(sleeps: list[float]) -> None:
    seen: list[Request] = []
    sync_client(flaky_transport(seen, 1)).from_("photos").list()
    assert [request.method for request in seen] == ["POST", "POST"]
    assert retry_counts(seen) == [None, "1"]


def test_upload_is_never_retried(sleeps: list[float]) -> None:
    seen: list[Request] = []
    client = sync_client(flaky_transport(seen, 1), max_retries=4)
    with pytest.raises(StorageApiError):
        client.from_("photos").upload("a.png", b"bytes")
    assert len(seen) == 1
    assert sleeps == []


def test_a_rate_limit_is_retried_only_after_retry_after(sleeps: list[float]) -> None:
    seen: list[Request] = []
    with pytest.raises(StorageApiError):
        sync_client(flaky_transport(seen, 1, status=429)).from_("photos").download(
            "a.png"
        )
    transport = flaky_transport(seen, 2, status=429, **{"Retry-After": "3"})
    assert sync_client(transport).from_("photos").download("a.png") == b"file"
    assert len(seen) == 3
    assert sleeps == [3]


def test_zero_retries_send_every_request_once(sleeps: list[float]) -> None:
    seen: list[Request] = []
    client = sync_client(flaky_transport(seen, 1), max_retries=0)
    with pytest.raises(StorageApiError):
        client.from_("photos").download("a.png")
    assert len(seen) == 1
    assert sleeps == []


def test_an_invalid_retry_count_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_retries must be a non-negative integer"):
        sync_client(flaky_transport([], 0), max_retries=-1)


async def test_async_client_takes_an_attempt_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(io, "asyncio", SimpleNamespace(sleep=fake_sleep))
    seen: list[Request] = []
    async with AsyncClient(transport=flaky_transport(seen, 5)) as http_client:
        client = AsyncStorageClient(
            STORAGE_URL,
            {},
            http_session=AsyncHttpxSession(http_client),
            max_retries=1,
        )
        assert client.executor.retry_policy == StorageRetry(max_retries=1)
        with pytest.raises(StorageApiError):
            await client.from_("photos").download("a.png")
    assert len(seen) == 2
    assert sleeps == [0.5]
