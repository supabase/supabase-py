import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import override
from unittest.mock import AsyncMock

import pytest
from supabase_utils.types import JSON
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed, ConnectionClosedError

from realtime import (
    RealtimeChannelNotJoinedError,
    RealtimeError,
    RealtimeNotConnectedError,
    RealtimePushRejectedError,
    RealtimeTimeoutError,
)
from realtime._serializer import decode, encode
from realtime.channel import RealtimeChannel, RealtimeChannelOptions
from realtime.client import RealtimeClient, connect_once
from realtime.message import Message
from realtime.types import ChannelEvents

HOST = "127.0.0.1"


def connection_failure(client: RealtimeClient) -> asyncio.Future[Message]:
    assert client._connection_failure is not None
    return client._connection_failure


async def get_token() -> str:
    return "my-publishable-key"


class FakeServer:
    def __init__(self) -> None:
        self.ws_server: Server | None = None
        self.url = ""
        self.connections: list[ServerConnection] = []

    async def __aenter__(self) -> "FakeServer":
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
        self.connections.append(connection)
        async for raw in connection:
            message = decode(raw)
            if message.ref is None:
                continue
            reply = Message(
                event=ChannelEvents.REPLY,
                topic=message.topic,
                ref=message.ref,
                payload=self.reply_payload(message),
            )
            try:
                await connection.send(encode(reply))
            except ConnectionClosed:
                return

    def reply_payload(self, message: Message) -> dict[str, JSON]:
        return {"status": "ok", "response": {"postgres_changes": []}}

    async def drop_connections(self) -> None:
        for connection in self.connections:
            await connection.close()


@pytest.fixture
async def server() -> AsyncIterator[FakeServer]:
    async with FakeServer() as server:
        yield server


SENDS: dict[str, Callable[[RealtimeChannel], Awaitable[object]]] = {
    "send_broadcast": lambda channel: channel.send_broadcast("event", {"a": 1}),
    "track": lambda channel: channel.track({"user": "a"}),
    "untrack": lambda channel: channel.untrack(),
}


CLOSED_CONNECTION_ERRORS: dict[str, type[Exception]] = {
    "send_broadcast": RealtimeChannelNotJoinedError,
    "track": RealtimeChannelNotJoinedError,
    "untrack": RealtimeChannelNotJoinedError,
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SENDS.keys())
async def test_send_raises_when_the_connection_is_closed(
    server: FakeServer, name: str
) -> None:
    async with connect_once(server.url, get_token) as client:
        channel = client.channel("room")
        await channel.subscribe()

        await server.drop_connections()
        with pytest.raises(ConnectionClosed):
            await asyncio.wait_for(connection_failure(client), timeout=1)

        with pytest.raises(CLOSED_CONNECTION_ERRORS[name]):
            await SENDS[name](channel)


CONNECTION_FAILURES: dict[str, Exception] = {
    "timeout": TimeoutError(),
    "heartbeat_timeout": RealtimeTimeoutError("heartbeat", "phoenix", 1.0),
    "invalid_reply": ValueError("invalid reply"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("send", SENDS.values(), ids=SENDS.keys())
@pytest.mark.parametrize(
    "failure", CONNECTION_FAILURES.values(), ids=CONNECTION_FAILURES.keys()
)
async def test_send_raises_when_the_connection_already_failed(
    server: FakeServer,
    send: Callable[[RealtimeChannel], Awaitable[object]],
    failure: Exception,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with connect_once(server.url, get_token) as client:
        channel = client.channel("room")
        await channel.subscribe()
        ws_send = AsyncMock()
        monkeypatch.setattr(client._ws_connection, "send", ws_send)

        connection_failure(client).set_exception(failure)
        with pytest.raises(RealtimeNotConnectedError) as error:
            await send(channel)

        assert error.value.__cause__ is failure
        ws_send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("send", SENDS.values(), ids=SENDS.keys())
async def test_send_raises_a_realtime_error_when_the_websocket_send_fails(
    server: FakeServer,
    send: Callable[[RealtimeChannel], Awaitable[object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with connect_once(server.url, get_token) as client:
        channel = client.channel("room")
        await channel.subscribe()
        closed = ConnectionClosedError(None, None)
        monkeypatch.setattr(
            client._ws_connection, "send", AsyncMock(side_effect=closed)
        )

        with pytest.raises(RealtimeError) as error:
            await send(channel)

        assert isinstance(error.value, RealtimeNotConnectedError)
        assert error.value.__cause__ is closed


@pytest.mark.asyncio
async def test_acknowledged_broadcast_raises_when_the_connection_is_closed(
    server: FakeServer,
) -> None:
    async with connect_once(server.url, get_token) as client:
        channel = client.channel("room", RealtimeChannelOptions().broadcast(ack=True))
        await channel.subscribe()

        await server.drop_connections()
        with pytest.raises(ConnectionClosed):
            await asyncio.wait_for(connection_failure(client), timeout=1)

        with pytest.raises(RealtimeChannelNotJoinedError):
            await channel.send_broadcast("event", {"a": 1})


class RejectingServer(FakeServer):
    @override
    def reply_payload(self, message: Message) -> dict[str, JSON]:
        if message.event == ChannelEvents.BROADCAST:
            return {"status": "error", "response": {"reason": "rate limited"}}
        return super().reply_payload(message)


@pytest.mark.asyncio
async def test_acknowledged_broadcast_raises_when_the_server_rejects_it() -> None:
    async with (
        RejectingServer() as server,
        connect_once(server.url, get_token) as client,
    ):
        channel = client.channel("room", RealtimeChannelOptions().broadcast(ack=True))
        await channel.subscribe()

        with pytest.raises(RealtimePushRejectedError, match="rate limited") as error:
            await channel.send_broadcast("event", {"a": 1})

        assert error.value.reason == "rate limited"


@pytest.mark.asyncio
async def test_set_auth_raises_and_keeps_the_previous_token_when_the_send_fails(
    server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with connect_once(server.url) as client:
        await client.channel("room").subscribe()
        await client.set_auth("first-token")
        assert client.last_token == "first-token"

        async def fail(message: Message) -> None:
            raise OSError("socket closed")

        monkeypatch.setattr(client, "_send_no_wait", fail)

        with pytest.raises(RealtimeNotConnectedError) as error:
            await client.set_auth("second-token")
        assert isinstance(error.value.__cause__, OSError)
        assert client.last_token == "first-token"
