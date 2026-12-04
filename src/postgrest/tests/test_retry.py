from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient, Client, ConnectError, MockTransport, Request, Response
from supabase_utils.http import io, retry
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.errors import SupabaseTransportError
from supabase_utils.http.retry import DatabaseRetry, RetryPolicy

from postgrest import AsyncPostgrestClient, PostgrestAPIError, SyncPostgrestClient


def flaky_transport(
    seen: list[Request], failures: int, status: int = 503, **headers: str
) -> MockTransport:
    def handler(request: Request) -> Response:
        seen.append(request)
        if len(seen) <= failures:
            return Response(status, json={"message": "unavailable"}, headers=headers)
        return Response(200, json=[])

    return MockTransport(handler)


def sync_client(transport: MockTransport, *, retry: bool = True) -> SyncPostgrestClient:
    return SyncPostgrestClient(
        "https://example.com",
        http_session=HttpxSession(client=Client(transport=transport)),
        retry=retry,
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


def test_select_is_retried_up_to_three_times(sleeps: list[float]) -> None:
    seen: list[Request] = []
    with pytest.raises(PostgrestAPIError):
        sync_client(flaky_transport(seen, 5)).from_("users").select("*").execute()
    assert retry_counts(seen) == [None, "1", "2", "3"]
    assert sleeps == [1, 2, 4]


def test_select_is_retried_after_retry_after(sleeps: list[float]) -> None:
    seen: list[Request] = []
    transport = flaky_transport(seen, 1, status=520, **{"Retry-After": "4"})
    sync_client(transport).from_("users").select("*").execute()
    assert len(seen) == 2
    assert sleeps == [4]


@pytest.mark.parametrize("status", [429, 500, 502, 504])
def test_other_statuses_are_the_answer_of_the_database(
    sleeps: list[float], status: int
) -> None:
    seen: list[Request] = []
    with pytest.raises(PostgrestAPIError):
        sync_client(flaky_transport(seen, 1, status=status)).from_("users").select(
            "*"
        ).execute()
    assert len(seen) == 1
    assert sleeps == []


def test_select_is_retried_on_a_network_error(sleeps: list[float]) -> None:
    seen: list[Request] = []

    def handler(request: Request) -> Response:
        seen.append(request)
        if len(seen) == 1:
            raise ConnectError("refused", request=request)
        return Response(200, json=[])

    sync_client(MockTransport(handler)).from_("users").select("*").execute()
    assert retry_counts(seen) == [None, "1"]
    assert sleeps == [1]


def test_insert_is_not_retried(sleeps: list[float]) -> None:
    seen: list[Request] = []
    with pytest.raises(PostgrestAPIError):
        sync_client(flaky_transport(seen, 1)).from_("users").insert(
            {"name": "x"}
        ).execute()
    assert len(seen) == 1
    assert sleeps == []


def test_insert_with_retry_switched_on_is_still_sent_once(
    sleeps: list[float],
) -> None:
    seen: list[Request] = []
    with pytest.raises(PostgrestAPIError):
        sync_client(flaky_transport(seen, 1)).from_("users").insert(
            {"name": "x"}
        ).retry(True).execute()
    assert len(seen) == 1
    assert sleeps == []


def test_rpc_post_is_not_retried_on_a_network_error() -> None:
    seen: list[Request] = []

    def handler(request: Request) -> Response:
        seen.append(request)
        raise ConnectError("refused", request=request)

    with pytest.raises(SupabaseTransportError):
        sync_client(MockTransport(handler)).rpc("fn", {}).retry(True).execute()
    assert len(seen) == 1


def test_a_query_can_switch_retries_off(sleeps: list[float]) -> None:
    seen: list[Request] = []
    client = sync_client(flaky_transport(seen, 1))
    with pytest.raises(PostgrestAPIError):
        client.from_("users").select("*").retry(False).execute()
    assert len(seen) == 1
    assert sleeps == []


def test_a_query_can_switch_retries_on_for_a_client_without_them(
    sleeps: list[float],
) -> None:
    seen: list[Request] = []
    client = sync_client(flaky_transport(seen, 2), retry=False)
    with pytest.raises(PostgrestAPIError):
        client.from_("users").select("*").execute()
    client.from_("users").select("*").retry(True).execute()
    assert retry_counts(seen) == [None, None, "1"]
    assert sleeps == [1]


@pytest.mark.parametrize("enabled", [True, False])
def test_schema_keeps_the_retry_switch(enabled: bool) -> None:
    client = sync_client(flaky_transport([], 0), retry=enabled)
    assert client.schema("private").executor.retry_policy == DatabaseRetry(
        enabled=enabled
    )


async def test_async_client_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(io, "asyncio", SimpleNamespace(sleep=fake_sleep))
    seen: list[Request] = []
    async with AsyncClient(transport=flaky_transport(seen, 1)) as http_client:
        client = AsyncPostgrestClient(
            "https://example.com",
            http_session=AsyncHttpxSession(client=http_client),
            retry=False,
        )
        assert client.schema("private").executor.retry_policy == DatabaseRetry(
            enabled=False
        )
        await client.from_("users").select("*").retry(True).execute()
    assert retry_counts(seen) == [None, "1"]
    assert sleeps == [1]


@pytest.mark.parametrize("enabled", [None, RetryPolicy(max_retries=0)])
def test_the_switch_must_be_a_bool(enabled: Any) -> None:
    with pytest.raises(TypeError, match="retry must be True or False"):
        sync_client(flaky_transport([], 0), retry=enabled)
    query = sync_client(flaky_transport([], 0)).from_("users").select("*")
    with pytest.raises(TypeError, match="retry must be True or False"):
        query.retry(enabled)
