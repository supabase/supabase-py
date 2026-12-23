import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.types import JSON

from supabase_auth import AsyncSupabaseAuthClient, SyncSupabaseAuthClient
from supabase_auth.errors import AuthSessionMissingError
from supabase_auth.types import (
    AuthChangeEvent,
    AuthStateChange,
    Session,
    User,
    UserAttributes,
)

USER: dict[str, JSON] = {
    "id": "11111111-1111-1111-1111-111111111111",
    "aud": "authenticated",
    "app_metadata": {},
    "user_metadata": {},
    "created_at": "2026-01-01T00:00:00Z",
}


def expired_session() -> Session:
    return Session(
        access_token="old-access",
        refresh_token="old-refresh",
        token_type="bearer",
        expires_in=3600,
        expires_at=round(time.time()) - 60,
        user=User.model_validate(USER),
    )


def refreshed(request: Request) -> Response:
    return Response(
        200,
        json={
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "token_type": "bearer",
            "expires_in": 3600,
            "user": USER,
        },
    )


class AsyncRefreshGate:
    """A token endpoint that holds every refresh until `release` is called."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.started = asyncio.Event()
        self.gate = asyncio.Event()

    async def handle(self, request: Request) -> Response:
        self.requests.append(request)
        self.started.set()
        await self.gate.wait()
        return refreshed(request)

    def client(self) -> AsyncSupabaseAuthClient:
        return AsyncSupabaseAuthClient(
            url="http://auth.test",
            http_session=AsyncHttpxSession(
                client=AsyncClient(transport=MockTransport(self.handle))
            ),
            auto_refresh_token=False,
        )


async def test_concurrent_get_session_calls_share_one_refresh() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    await client._session_manager.save_session(expired_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    waiters = [asyncio.create_task(client.get_session()) for _ in range(5)]
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    endpoint.gate.set()
    sessions = await asyncio.gather(*waiters)

    assert len(endpoint.requests) == 1
    assert {session.access_token for session in sessions if session} == {"new-access"}
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.TOKEN_REFRESHED,
    ]


async def test_cancelling_one_waiter_keeps_the_refresh_for_the_others() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    await client._session_manager.save_session(expired_session())

    first = asyncio.create_task(client.get_session())
    second = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    first.cancel()
    await asyncio.sleep(0)
    endpoint.gate.set()
    session = await asyncio.wait_for(second, timeout=1)

    assert first.cancelled()
    assert session is not None
    assert session.access_token == "new-access"
    assert len(endpoint.requests) == 1


async def test_a_refresh_started_by_a_cancelled_caller_is_still_saved() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(expired_session())

    only = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    only.cancel()
    await asyncio.sleep(0)
    endpoint.gate.set()
    refresh = manager._refresh_tasks[None]
    await asyncio.wait_for(refresh, timeout=1)

    stored = await manager.storage.get_item(manager.storage_key)
    assert stored is not None
    assert Session.model_validate_json(stored).access_token == "new-access"


async def test_refresh_with_a_token_does_not_share_a_refresh_of_another() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    await client._session_manager.save_session(expired_session())

    stored = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    explicit = asyncio.create_task(client.refresh_session("other-refresh"))
    await asyncio.sleep(0)
    endpoint.gate.set()
    await asyncio.wait_for(asyncio.gather(stored, explicit), timeout=1)

    sent = [
        json.loads(request.content)["refresh_token"] for request in endpoint.requests
    ]
    assert sent == ["old-refresh", "other-refresh"]


async def test_refresh_with_the_stored_token_shares_the_stored_refresh() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    await client._session_manager.save_session(expired_session())

    stored = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    explicit = asyncio.create_task(client.refresh_session("old-refresh"))
    await asyncio.sleep(0)
    endpoint.gate.set()
    await asyncio.wait_for(asyncio.gather(stored, explicit), timeout=1)

    assert len(endpoint.requests) == 1


async def test_concurrent_refreshes_with_the_same_token_share_one_refresh() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()

    first = asyncio.create_task(client.refresh_session("other-refresh"))
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    second = asyncio.create_task(client.refresh_session("other-refresh"))
    await asyncio.sleep(0)
    endpoint.gate.set()
    responses = await asyncio.wait_for(asyncio.gather(first, second), timeout=1)

    assert len(endpoint.requests) == 1
    assert {
        response.session.access_token for response in responses if response.session
    } == {"new-access"}


def test_concurrent_sync_get_session_calls_share_one_refresh() -> None:
    requests: list[Request] = []
    lock = threading.Lock()

    def handler(request: Request) -> Response:
        with lock:
            requests.append(request)
        time.sleep(0.1)
        return refreshed(request)

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    client._session_manager.save_session(expired_session())

    def get_session(_worker: int) -> Session | None:
        return client.get_session()

    with ThreadPoolExecutor(max_workers=5) as pool:
        sessions = list(pool.map(get_session, range(5)))

    assert len(requests) == 1
    assert {session.access_token for session in sessions if session} == {"new-access"}


def test_concurrent_sync_refresh_session_calls_never_reuse_a_rotated_token() -> None:
    requests: list[dict[str, str]] = []
    lock = threading.Lock()

    def handler(request: Request) -> Response:
        body: dict[str, str] = json.loads(request.content)
        with lock:
            requests.append(body)
            rotation = len(requests)
        time.sleep(0.05)
        return Response(
            200,
            json={
                "access_token": f"access-{rotation}",
                "refresh_token": f"refresh-{rotation}",
                "token_type": "bearer",
                "expires_in": 3600,
                "user": USER,
            },
        )

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    client._session_manager.save_session(expired_session())

    def refresh_session(_worker: int) -> Session | None:
        return client.refresh_session().session

    with ThreadPoolExecutor(max_workers=3) as pool:
        sessions = list(pool.map(refresh_session, range(3)))

    sent = [body["refresh_token"] for body in requests]
    assert sent == ["old-refresh", "refresh-1", "refresh-2"]
    assert {session.access_token for session in sessions if session} == {
        "access-1",
        "access-2",
        "access-3",
    }


async def test_get_session_after_closing_the_client_starts_a_new_refresh() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(expired_session())

    waiter = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    await manager.__aexit__(None, None, None)
    await asyncio.gather(waiter, return_exceptions=True)
    endpoint.gate.set()

    assert waiter.cancelled()
    session = await asyncio.wait_for(client.get_session(), timeout=1)
    assert session is not None
    assert session.access_token == "new-access"
    assert len(endpoint.requests) == 2


async def test_a_refresh_in_flight_does_not_undo_a_sign_out() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(expired_session())

    refresh = asyncio.create_task(client.get_session())
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    sign_out = asyncio.create_task(client.sign_out("local"))
    await asyncio.sleep(0)
    endpoint.gate.set()
    await asyncio.wait_for(asyncio.gather(refresh, sign_out), timeout=1)

    assert await manager.storage.get_item(manager.storage_key) is None
    assert [request.url.path for request in endpoint.requests] == [
        "/token",
        "/logout",
    ]


async def test_a_refresh_started_during_a_sign_out_finds_no_session() -> None:
    endpoint = AsyncRefreshGate()
    client = endpoint.client()
    manager = client._session_manager
    session = expired_session()
    session.expires_at = round(time.time()) + 3600
    await manager.save_session(session)

    sign_out = asyncio.create_task(client.sign_out("global"))
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    refresh = asyncio.create_task(client.refresh_session())
    await asyncio.sleep(0)
    endpoint.gate.set()
    await asyncio.wait_for(sign_out, timeout=1)

    with pytest.raises(AuthSessionMissingError):
        await asyncio.wait_for(refresh, timeout=1)
    assert await manager.storage.get_item(manager.storage_key) is None
    assert [request.url.path for request in endpoint.requests] == ["/logout"]


def test_a_sync_refresh_in_flight_does_not_undo_a_sign_out() -> None:
    started = threading.Event()
    gate = threading.Event()
    paths: list[str] = []

    def handler(request: Request) -> Response:
        paths.append(request.url.path)
        if request.url.path == "/logout":
            return Response(204)
        started.set()
        gate.wait(timeout=1)
        return refreshed(request)

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    manager = client._session_manager
    manager.save_session(expired_session())

    with ThreadPoolExecutor(max_workers=2) as pool:
        refresh = pool.submit(client.get_session)
        assert started.wait(timeout=1)
        sign_out = pool.submit(client.sign_out, "local")
        time.sleep(0.05)
        gate.set()
        refresh.result(timeout=1)
        sign_out.result(timeout=1)

    assert manager.storage.get_item(manager.storage_key) is None
    assert paths == ["/token", "/logout"]


UPDATED_USER: dict[str, JSON] = {**USER, "user_metadata": {"name": "updated"}}


def valid_session() -> Session:
    session = expired_session()
    session.expires_at = round(time.time()) + 3600
    return session


class AsyncUpdateUserGate:
    """An auth service that holds `PUT /user` until `release` is called and
    answers every other request at once."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.gate = asyncio.Event()

    async def handle(self, request: Request) -> Response:
        if request.url.path == "/user":
            self.started.set()
            await self.gate.wait()
            return Response(200, json=UPDATED_USER)
        if request.url.path == "/logout":
            return Response(204)
        return refreshed(request)

    def client(self) -> AsyncSupabaseAuthClient:
        return AsyncSupabaseAuthClient(
            url="http://auth.test",
            http_session=AsyncHttpxSession(
                client=AsyncClient(transport=MockTransport(self.handle))
            ),
            auto_refresh_token=False,
        )


async def test_update_user_keeps_a_refresh_that_completed_during_the_request() -> None:
    endpoint = AsyncUpdateUserGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    update = asyncio.create_task(
        client.update_user(UserAttributes(data={"name": "updated"}))
    )
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    await client.refresh_session()
    endpoint.gate.set()
    await asyncio.wait_for(update, timeout=1)

    stored = await manager.storage.get_item(manager.storage_key)
    assert stored is not None
    session = Session.model_validate_json(stored)
    assert session.access_token == "new-access"
    assert session.refresh_token == "new-refresh"
    assert session.user.user_metadata == {"name": "updated"}
    assert changes[-1].event == AuthChangeEvent.USER_UPDATED
    assert changes[-1].session == session


async def test_update_user_does_not_restore_a_session_removed_during_the_request() -> (
    None
):
    endpoint = AsyncUpdateUserGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    update = asyncio.create_task(
        client.update_user(UserAttributes(data={"name": "updated"}))
    )
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    await client.sign_out("local")
    endpoint.gate.set()
    response = await asyncio.wait_for(update, timeout=1)

    assert response.user.user_metadata == {"name": "updated"}
    assert await manager.storage.get_item(manager.storage_key) is None
    assert AuthChangeEvent.USER_UPDATED not in [change.event for change in changes]


def test_sync_update_user_keeps_a_refresh_that_completed_during_the_request() -> None:
    started = threading.Event()
    gate = threading.Event()

    def handler(request: Request) -> Response:
        if request.url.path == "/user":
            started.set()
            gate.wait(timeout=1)
            return Response(200, json=UPDATED_USER)
        return refreshed(request)

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    manager = client._session_manager
    manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    with ThreadPoolExecutor(max_workers=1) as pool:
        update = pool.submit(
            client.update_user, UserAttributes(data={"name": "updated"})
        )
        assert started.wait(timeout=1)
        client.refresh_session()
        gate.set()
        update.result(timeout=1)

    stored = manager.storage.get_item(manager.storage_key)
    assert stored is not None
    session = Session.model_validate_json(stored)
    assert session.access_token == "new-access"
    assert session.refresh_token == "new-refresh"
    assert session.user.user_metadata == {"name": "updated"}
    assert changes[-1].event == AuthChangeEvent.USER_UPDATED
    assert changes[-1].session == session


def test_sync_update_user_does_not_restore_a_session_removed_during_the_request() -> (
    None
):
    started = threading.Event()
    gate = threading.Event()

    def handler(request: Request) -> Response:
        if request.url.path == "/user":
            started.set()
            gate.wait(timeout=1)
            return Response(200, json=UPDATED_USER)
        return Response(204)

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    manager = client._session_manager
    manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    with ThreadPoolExecutor(max_workers=1) as pool:
        update = pool.submit(
            client.update_user, UserAttributes(data={"name": "updated"})
        )
        assert started.wait(timeout=1)
        client.sign_out("local")
        gate.set()
        response = update.result(timeout=1)

    assert response.user.user_metadata == {"name": "updated"}
    assert manager.storage.get_item(manager.storage_key) is None
    assert AuthChangeEvent.USER_UPDATED not in [change.event for change in changes]


def other_user_session() -> Session:
    session = valid_session()
    session.access_token = "other-access"
    session.user = User.model_validate(
        {**USER, "id": "22222222-2222-2222-2222-222222222222"}
    )
    return session


async def test_update_user_does_not_store_the_user_in_another_users_session() -> None:
    endpoint = AsyncUpdateUserGate()
    client = endpoint.client()
    manager = client._session_manager
    await manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    update = asyncio.create_task(
        client.update_user(UserAttributes(data={"name": "updated"}))
    )
    await asyncio.wait_for(endpoint.started.wait(), timeout=1)
    await manager.save_session(other_user_session())
    endpoint.gate.set()
    await asyncio.wait_for(update, timeout=1)

    stored = await manager.storage.get_item(manager.storage_key)
    assert stored is not None
    assert Session.model_validate_json(stored) == other_user_session()
    assert AuthChangeEvent.USER_UPDATED not in [change.event for change in changes]


def test_sync_update_user_does_not_store_the_user_in_another_users_session() -> None:
    started = threading.Event()
    gate = threading.Event()

    def handler(request: Request) -> Response:
        started.set()
        gate.wait(timeout=1)
        return Response(200, json=UPDATED_USER)

    client = SyncSupabaseAuthClient(
        url="http://auth.test",
        http_session=HttpxSession(client=Client(transport=MockTransport(handler))),
        auto_refresh_token=False,
    )
    manager = client._session_manager
    manager.save_session(valid_session())
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    with ThreadPoolExecutor(max_workers=1) as pool:
        update = pool.submit(
            client.update_user, UserAttributes(data={"name": "updated"})
        )
        assert started.wait(timeout=1)
        manager.save_session(other_user_session())
        gate.set()
        update.result(timeout=1)

    stored = manager.storage.get_item(manager.storage_key)
    assert stored is not None
    assert Session.model_validate_json(stored) == other_user_session()
    assert AuthChangeEvent.USER_UPDATED not in [change.event for change in changes]
