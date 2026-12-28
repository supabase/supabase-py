import asyncio
from collections.abc import AsyncIterator

import pytest
from supabase_utils.types import JSON
from websockets.asyncio.server import Server, ServerConnection, serve

from realtime import (
    ChannelStates,
    RealtimeChannelJoinError,
    RealtimeChannelOptions,
    RealtimeTimeoutError,
)
from realtime._serializer import decode, encode
from realtime.client import connect_once
from realtime.message import Message
from realtime.types import ChannelEvents, RealtimePostgresChangesListenEvent

HOST = "127.0.0.1"
TODOS = RealtimeChannelOptions().postgres_changes(
    RealtimePostgresChangesListenEvent.INSERT, table="todos"
)


class JoinServer:
    def __init__(self) -> None:
        self.ws_server: Server | None = None
        self.url = ""
        self.joins: list[Message] = []
        self.join_delay = 0.0
        self.silent = False
        self.join_reply: dict[str, JSON] = {
            "status": "ok",
            "response": {
                "postgres_changes": [
                    {"id": 1, "event": "INSERT", "schema": "public", "table": "todos"}
                ]
            },
        }

    async def __aenter__(self) -> "JoinServer":
        self.ws_server = await serve(self.handler, HOST, 0)
        port = next(iter(self.ws_server.sockets)).getsockname()[1]
        self.url = f"http://{HOST}:{port}"
        await self.ws_server.start_serving()
        return self

    async def __aexit__(self, *exc: object) -> None:
        assert self.ws_server is not None
        self.ws_server.close()
        await self.ws_server.wait_closed()

    async def handler(self, connection: ServerConnection) -> None:
        async for frame in connection:
            message = decode(frame)
            if message.event != ChannelEvents.JOIN:
                continue
            self.joins.append(message)
            if self.silent:
                continue
            await asyncio.sleep(self.join_delay)
            await connection.send(
                encode(
                    Message(
                        event=ChannelEvents.REPLY,
                        topic=message.topic,
                        ref=message.ref,
                        payload=self.join_reply,
                    )
                )
            )

    def postgres_changes_options(self) -> JSON:
        (join,) = self.joins
        config = join.payload["config"]
        assert isinstance(config, dict)
        return config.get("postgres_changes_options")


@pytest.fixture
async def server() -> AsyncIterator[JoinServer]:
    async with JoinServer() as server:
        yield server


async def test_the_join_does_not_ask_the_server_to_wait_by_default(
    server: JoinServer,
) -> None:
    async with connect_once(server.url) as client:
        await client.channel("room", TODOS).subscribe()

    assert server.postgres_changes_options() is None


async def test_the_join_leaves_the_wait_timeout_to_the_server(
    server: JoinServer,
) -> None:
    options = TODOS.wait_for_postgres_changes()

    async with connect_once(server.url) as client:
        await client.channel("room", options).subscribe()

    assert server.postgres_changes_options() == {"wait": True}


async def test_the_join_outlasts_the_client_timeout_while_the_server_waits(
    server: JoinServer,
) -> None:
    server.join_delay = 0.3
    options = TODOS.wait_for_postgres_changes(timeout=0.05)

    async with connect_once(server.url, request_timeout=0.1) as client:
        channel = client.channel("room", options)
        await channel.subscribe()
        joined = channel.joined

    assert joined
    assert server.postgres_changes_options() == {"wait": True, "timeout": 50}


@pytest.mark.parametrize(("wait_timeout", "join_timeout"), [(0.3, 0.5), (None, 0.6)])
async def test_the_join_times_out_after_the_wait_and_the_server_backoff(
    server: JoinServer,
    monkeypatch: pytest.MonkeyPatch,
    wait_timeout: float | None,
    join_timeout: float,
) -> None:
    monkeypatch.setattr("realtime.channel._SERVER_POSTGRES_CHANGES_WAIT_TIMEOUT", 0.4)
    monkeypatch.setattr("realtime.channel._POSTGRES_CHANGES_WAIT_GRACE", 0.2)
    server.silent = True
    options = TODOS.wait_for_postgres_changes(timeout=wait_timeout)

    async with connect_once(server.url, request_timeout=0.1) as client:
        with pytest.raises(RealtimeTimeoutError) as error:
            await client.channel("room", options).subscribe()

    assert error.value.timeout == pytest.approx(join_timeout)


async def test_the_wait_keeps_a_longer_client_timeout(
    server: JoinServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("realtime.channel._POSTGRES_CHANGES_WAIT_GRACE", 0.1)
    server.silent = True
    options = TODOS.wait_for_postgres_changes(timeout=0.1)

    async with connect_once(server.url, request_timeout=0.3) as client:
        with pytest.raises(RealtimeTimeoutError) as error:
            await client.channel("room", options).subscribe()

    assert error.value.timeout == 0.3


async def test_the_wait_keeps_the_client_timeout_without_postgres_changes(
    server: JoinServer,
) -> None:
    server.silent = True
    options = RealtimeChannelOptions().wait_for_postgres_changes(timeout=0.05)

    async with connect_once(server.url, request_timeout=0.1) as client:
        with pytest.raises(RealtimeTimeoutError) as error:
            await client.channel("room", options).subscribe()

    assert error.value.timeout == 0.1


async def test_a_subscription_the_server_could_not_confirm_rejects_the_join(
    server: JoinServer,
) -> None:
    reason = (
        "PostgresChangesSubscribeTimeout: Timed out after 50ms waiting for the "
        "postgres_changes subscription"
    )
    server.join_reply = {"status": "error", "response": {"reason": reason}}
    options = TODOS.wait_for_postgres_changes(timeout=0.05)

    async with connect_once(server.url) as client:
        channel = client.channel("room", options)
        with pytest.raises(RealtimeChannelJoinError) as error:
            await channel.subscribe()

    assert error.value.code == "PostgresChangesSubscribeTimeout"
    assert error.value.reason == reason
    assert channel.state == ChannelStates.CLOSED
