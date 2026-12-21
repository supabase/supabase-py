import asyncio
from collections.abc import AsyncIterator

import pytest
from supabase_utils.types import JSON
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from realtime import (
    ChannelStateChange,
    ChannelStates,
    RealtimeChannel,
    RealtimeChannelClosedError,
    RealtimeClient,
    RealtimeError,
    RealtimeNotConnectedError,
)
from realtime._serializer import decode, encode
from realtime.channel import _rejoin_delay
from realtime.message import (
    BroadcastMessage,
    ChannelCloseMessage,
    ChannelErrorMessage,
    Message,
)
from realtime.types import ChannelEvents

HOST = "127.0.0.1"


class FakeServer:
    def __init__(self) -> None:
        self.ws_server: Server | None = None
        self.url = ""
        self.connections: list[ServerConnection] = []
        self.received: list[Message] = []
        self.reply_heartbeats = True
        self.errors_after_join = 0
        self.errors_instead_of_reply = 0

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
            self.received.append(message)
            if message.ref is None:
                continue
            if message.event == ChannelEvents.HEARTBEAT and not self.reply_heartbeats:
                continue
            reply = Message(
                event=ChannelEvents.REPLY,
                topic=message.topic,
                ref=message.ref,
                payload={"status": "ok", "response": {"postgres_changes": []}},
            )
            error = Message(
                event=ChannelEvents.ERROR,
                topic=message.topic,
                ref=message.ref,
                join_ref=message.ref,
                payload={},
            )
            frames = [encode(reply)]
            if message.event == ChannelEvents.JOIN and self.errors_instead_of_reply:
                self.errors_instead_of_reply -= 1
                frames = [encode(error)]
            elif message.event == ChannelEvents.JOIN and self.errors_after_join:
                self.errors_after_join -= 1
                frames.append(encode(error))
            try:
                for frame in frames:
                    await connection.send(frame)
            except ConnectionClosed:
                return

    async def send(
        self,
        topic: str,
        event: ChannelEvents,
        join_ref: str | None,
        payload: dict[str, JSON] | None = None,
    ) -> None:
        message = Message(
            event=event,
            topic=topic,
            ref=join_ref,
            join_ref=join_ref,
            payload=payload or {},
        )
        await self.connections[-1].send(encode(message))

    async def drop_connections(self) -> None:
        for connection in self.connections:
            await connection.close()

    def joins(self) -> list[Message]:
        return [
            message for message in self.received if message.event == ChannelEvents.JOIN
        ]

    def events(self) -> list[str]:
        return [
            message.event
            for message in self.received
            if message.event != ChannelEvents.HEARTBEAT
        ]


def wait_an_hour(attempt: int) -> float:
    return 3600.0


def reconnect_at_once(attempt: int) -> float:
    return 0.01


class RejoinDelays:
    def __init__(self) -> None:
        self.seconds = 3600.0
        self.attempts: list[int] = []

    def __call__(self, attempt: int) -> float:
        self.attempts.append(attempt)
        return self.seconds


@pytest.fixture(autouse=True)
def no_reconnect(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("realtime.client.reconnect_delay", wait_an_hour)


@pytest.fixture(autouse=True)
def rejoin_delays(monkeypatch: pytest.MonkeyPatch) -> RejoinDelays:
    delays = RejoinDelays()
    monkeypatch.setattr("realtime.channel._rejoin_delay", delays)
    return delays


async def next_message(channel: RealtimeChannel) -> object:
    return await asyncio.wait_for(channel.messages().__anext__(), timeout=1)


@pytest.fixture
async def server() -> AsyncIterator[FakeServer]:
    async with FakeServer() as server:
        yield server


async def wait_for_failure(
    client: RealtimeClient, exception: type[Exception] = ConnectionClosed
) -> None:
    assert client._connection_failure is not None
    with pytest.raises(exception):
        await asyncio.wait_for(client._connection_failure, timeout=1)


async def test_phx_error_moves_the_channel_to_errored(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    message = await asyncio.wait_for(channel.messages().__anext__(), timeout=1)
    state = channel.state
    await client.aclose()

    assert isinstance(message, ChannelErrorMessage)
    assert state == ChannelStates.ERRORED


async def test_phx_close_moves_the_channel_to_closed(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    message = await asyncio.wait_for(channel.messages().__anext__(), timeout=1)
    state = channel.state
    await client.aclose()

    assert isinstance(message, ChannelCloseMessage)
    assert state == ChannelStates.CLOSED


async def test_phx_close_removes_the_channel_and_closes_the_unused_client(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url, disconnect_on_empty_channels_after=0)
    channel = client.channel("room")
    broadcasts = channel.broadcasts("cursor")
    await channel.subscribe()

    await server.send(
        channel.topic,
        ChannelEvents.SYSTEM,
        None,
        {"status": "error", "message": "rate limited"},
    )
    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    with pytest.raises(RealtimeChannelClosedError) as error:
        await asyncio.wait_for(broadcasts.__anext__(), timeout=1)
    assert channel._close_task is not None
    await asyncio.wait_for(channel._close_task, timeout=1)

    assert error.value.reason == "rate limited"
    assert client.get_channels() == []
    assert not client._is_connected()


async def test_a_channel_the_server_closed_can_subscribe_again(
    server: FakeServer,
) -> None:
    async def get_token() -> str:
        await asyncio.sleep(0.01)
        return "token"

    client = RealtimeClient(server.url, get_token, disconnect_on_empty_channels_after=0)
    channel = client.channel("room")
    await channel.subscribe()

    channel._receive(
        Message(
            topic=channel.topic,
            event=ChannelEvents.CLOSE,
            payload={},
            ref=channel.join_ref,
            join_ref=channel.join_ref,
        )
    )
    await channel.subscribe()
    await asyncio.sleep(0.05)
    joined = channel.joined
    connected = client._is_connected()
    await client.aclose()

    assert joined
    assert connected


async def test_a_phx_close_during_a_second_subscribe_keeps_the_channel(
    server: FakeServer,
) -> None:
    refreshed = asyncio.Event()

    async def get_token() -> str:
        refreshed.set()
        await asyncio.sleep(0.01)
        return "token"

    client = RealtimeClient(server.url, get_token, disconnect_on_empty_channels_after=0)
    channel = client.channel("room")
    await channel.subscribe()

    refreshed.clear()
    subscribe = asyncio.create_task(channel.subscribe())
    await refreshed.wait()
    channel._receive(
        Message(
            topic=channel.topic,
            event=ChannelEvents.CLOSE,
            payload={},
            ref=channel.join_ref,
            join_ref=channel.join_ref,
        )
    )
    await asyncio.wait_for(subscribe, timeout=1)
    joined = channel.joined
    channels = client.get_channels()
    await client.aclose()

    assert joined
    assert channel in channels


async def test_a_phx_close_at_the_end_of_subscribe_removes_the_channel(
    server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = RealtimeClient(server.url, disconnect_on_empty_channels_after=0)
    channel = client.channel("room")

    async def close_channel(*_: object) -> None:
        channel._receive(
            Message(
                topic=channel.topic,
                event=ChannelEvents.CLOSE,
                payload={},
                ref=channel.join_ref,
                join_ref=channel.join_ref,
            )
        )

    monkeypatch.setattr(client, "_send_token_if_changed", close_channel)
    await channel.subscribe()
    assert channel._close_task is not None
    await asyncio.wait_for(channel._close_task, timeout=1)

    assert channel.state == ChannelStates.CLOSED
    assert client.get_channels() == []
    assert not client._is_connected()


async def test_a_reader_added_after_a_phx_close_raises_the_close(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    first = channel.messages()
    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    await asyncio.wait_for(first.__anext__(), timeout=1)

    with pytest.raises(RealtimeChannelClosedError):
        await asyncio.wait_for(channel.messages().__anext__(), timeout=1)
    with pytest.raises(RealtimeChannelClosedError):
        await asyncio.wait_for(channel.broadcasts("cursor").__anext__(), timeout=1)
    await client.aclose()


async def test_a_late_unsubscribe_does_not_end_a_newer_join(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    unsubscribe = asyncio.create_task(channel.unsubscribe())
    await asyncio.sleep(0)
    await channel.subscribe()
    await unsubscribe
    joined = channel.joined
    channels = client.get_channels()
    await client.aclose()

    assert joined
    assert channel in channels


async def test_a_subscribe_to_a_taken_topic_does_not_stop_an_unsubscribe(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await client.channel("other").subscribe()

    unsubscribe = asyncio.create_task(channel.unsubscribe())
    await asyncio.sleep(0)
    replacement = client.channel("room")
    with pytest.raises(ValueError, match="already registered"):
        await channel.subscribe()
    await unsubscribe
    state = channel.state
    await client.aclose()

    assert replacement is not channel
    assert state == ChannelStates.CLOSED


async def test_messages_yields_the_phx_close_then_raises(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    messages = channel.messages()

    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    closed = await asyncio.wait_for(messages.__anext__(), timeout=1)
    with pytest.raises(RealtimeChannelClosedError):
        await asyncio.wait_for(messages.__anext__(), timeout=1)
    await client.aclose()

    assert isinstance(closed, ChannelCloseMessage)


@pytest.mark.parametrize("event", [ChannelEvents.ERROR, ChannelEvents.CLOSE])
async def test_a_message_for_an_earlier_join_is_dropped(
    server: FakeServer, event: ChannelEvents
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    await server.send(channel.topic, event, "stale-join-ref")
    await server.send(
        channel.topic, ChannelEvents.BROADCAST, None, {"event": "a", "payload": {}}
    )
    message = await asyncio.wait_for(channel.messages().__anext__(), timeout=1)
    state = channel.state
    await client.aclose()

    assert isinstance(message, BroadcastMessage)
    assert state == ChannelStates.JOINED


async def test_phx_error_on_a_joined_channel_joins_it_again(
    server: FakeServer, rejoin_delays: RejoinDelays
) -> None:
    rejoin_delays.seconds = 0.01
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    error = await next_message(channel)
    joined = await next_message(channel)
    state = channel.state
    await client.aclose()

    assert isinstance(error, ChannelErrorMessage)
    assert joined == ChannelStateChange(ChannelStates.JOINED)
    assert state == ChannelStates.JOINED
    assert len(server.joins()) == 2
    assert rejoin_delays.attempts == [1]


async def test_the_rejoin_waits_longer_while_the_server_keeps_failing(
    server: FakeServer, rejoin_delays: RejoinDelays
) -> None:
    rejoin_delays.seconds = 0.01
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    server.errors_instead_of_reply = 3

    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    messages = [await next_message(channel) for _ in range(5)]
    await client.aclose()

    assert all(isinstance(message, ChannelErrorMessage) for message in messages[:4])
    assert messages[4] == ChannelStateChange(ChannelStates.JOINED)
    assert len(server.joins()) == 5
    assert rejoin_delays.attempts == [1, 2, 3, 4]


async def test_a_confirmed_rejoin_resets_the_rejoin_delay(
    server: FakeServer, rejoin_delays: RejoinDelays
) -> None:
    rejoin_delays.seconds = 0.01
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    for _ in range(2):
        await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
        await next_message(channel)
        await next_message(channel)
    await client.aclose()

    assert rejoin_delays.attempts == [1, 1]


@pytest.mark.parametrize("errors_after_join", [0, 1])
async def test_phx_error_on_a_join_in_flight_retries_the_join(
    server: FakeServer, rejoin_delays: RejoinDelays, errors_after_join: int
) -> None:
    rejoin_delays.seconds = 0.01
    server.errors_instead_of_reply = 1 - errors_after_join
    server.errors_after_join = errors_after_join
    client = RealtimeClient(server.url)
    channel = client.channel("room")

    reply = await channel.subscribe()
    error = await next_message(channel)
    if len(server.joins()) < 2:
        assert await next_message(channel) == ChannelStateChange(ChannelStates.JOINED)
    joined = channel.joined
    await client.aclose()

    assert reply.payload.status == "ok"
    assert isinstance(error, ChannelErrorMessage)
    assert joined
    assert len(server.joins()) == 2
    assert client.get_channels() == [channel]


async def test_unsubscribe_stops_a_waiting_subscribe(server: FakeServer) -> None:
    server.errors_instead_of_reply = 1
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await client.connect()
    subscribe = asyncio.create_task(channel.subscribe())
    await next_message(channel)

    await channel.unsubscribe()

    with pytest.raises(RealtimeError, match="stopped by unsubscribe"):
        await asyncio.wait_for(subscribe, timeout=1)
    assert len(server.joins()) == 1


async def test_a_dropped_connection_ends_a_waiting_subscribe(
    server: FakeServer,
) -> None:
    server.errors_instead_of_reply = 1
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await client.connect()
    subscribe = asyncio.create_task(channel.subscribe())
    await next_message(channel)

    await server.drop_connections()

    with pytest.raises(RealtimeNotConnectedError):
        await asyncio.wait_for(subscribe, timeout=1)
    await client.aclose()
    assert len(server.joins()) == 1


async def test_unsubscribe_stops_the_rejoin_after_phx_error(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    await channel.unsubscribe()

    assert channel._rejoin_task is not None
    await asyncio.wait_for(channel._rejoin_task, timeout=1)
    assert channel.state == ChannelStates.CLOSED
    assert len(server.joins()) == 1


async def test_a_dropped_connection_during_the_rejoin_delay_rejoins_on_reconnect(
    server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("realtime.client.reconnect_delay", reconnect_at_once)
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    await server.drop_connections()
    joined = await next_message(channel)
    await client.aclose()

    assert joined == ChannelStateChange(ChannelStates.JOINED)
    assert len(server.connections) == 2
    assert len(server.joins()) == 2


async def test_aclose_during_the_rejoin_delay_rejoins_on_the_next_connect(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    await client.aclose()
    assert channel._rejoin_task is not None
    await asyncio.wait_for(channel._rejoin_task, timeout=1)
    errored = channel.state
    await client.connect()
    joined = await next_message(channel)
    await client.aclose()

    assert errored == ChannelStates.ERRORED
    assert joined == ChannelStateChange(ChannelStates.JOINED)
    assert len(server.joins()) == 2


async def test_phx_close_during_the_rejoin_delay_ends_the_rejoin(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    closed = await next_message(channel)
    assert channel._rejoin_task is not None
    await asyncio.wait_for(channel._rejoin_task, timeout=1)
    state = channel.state
    await client.aclose()

    assert isinstance(closed, ChannelCloseMessage)
    assert state == ChannelStates.CLOSED
    assert len(server.joins()) == 1


async def test_a_repeated_phx_error_does_not_cut_the_rejoin_delay(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)
    state = channel.state
    await client.aclose()

    assert state == ChannelStates.ERRORED
    assert len(server.joins()) == 1


async def test_the_rejoin_after_phx_error_joins_with_a_fresh_token(
    server: FakeServer, rejoin_delays: RejoinDelays
) -> None:
    rejoin_delays.seconds = 0.01
    calls = 0
    heartbeat_refreshed = asyncio.Event()

    async def get_token() -> str:
        nonlocal calls
        calls += 1
        if calls == 3:
            heartbeat_refreshed.set()
        return f"token-{calls}"

    client = RealtimeClient(server.url, get_token)
    channel = client.channel("room")
    await channel.subscribe()
    await asyncio.wait_for(heartbeat_refreshed.wait(), timeout=1)
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await next_message(channel)

    joined = await next_message(channel)
    await client.aclose()

    assert joined == ChannelStateChange(ChannelStates.JOINED)
    assert server.joins()[-1].payload["access_token"] == "token-4"


async def test_a_failing_token_callback_delays_the_retry(
    server: FakeServer, rejoin_delays: RejoinDelays
) -> None:
    rejoin_delays.seconds = 0.01
    server.errors_instead_of_reply = 1
    calls = 0

    async def get_token() -> str:
        nonlocal calls
        calls += 1
        if calls in (3, 4):
            raise RuntimeError("token service down")
        return "token"

    client = RealtimeClient(server.url, get_token)
    channel = client.channel("room")

    reply = await channel.subscribe()
    await client.aclose()

    assert reply.payload.status == "ok"
    assert len(server.joins()) == 2
    assert len(rejoin_delays.attempts) >= 2


def test_the_rejoin_delays() -> None:
    assert [_rejoin_delay(attempt) for attempt in range(1, 7)] == [
        1.0,
        2.0,
        5.0,
        10.0,
        10.0,
        10.0,
    ]


async def test_unsubscribe_after_phx_error_sends_no_leave(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await asyncio.wait_for(channel.messages().__anext__(), timeout=1)

    await channel.unsubscribe()

    assert channel.state == ChannelStates.CLOSED
    assert server.events() == [ChannelEvents.JOIN]


async def test_an_errored_channel_can_subscribe_again(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.send(channel.topic, ChannelEvents.ERROR, channel.join_ref)
    await asyncio.wait_for(channel.messages().__anext__(), timeout=1)

    await channel.subscribe()
    joined = channel.joined
    await client.aclose()

    assert len(server.joins()) == 2
    assert joined


async def test_a_dropped_connection_moves_joined_channels_to_errored(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    first = client.channel("first")
    second = client.channel("second")
    await first.subscribe()
    await second.subscribe()

    await server.drop_connections()
    await wait_for_failure(client)
    states = (first.state, second.state)
    await client.aclose()

    assert states == (ChannelStates.ERRORED, ChannelStates.ERRORED)


async def test_unsubscribe_after_a_dropped_connection_does_not_raise(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.drop_connections()
    await wait_for_failure(client)

    await channel.unsubscribe()

    assert channel.state == ChannelStates.CLOSED
    assert client.get_channels() == []
    assert server.events() == [ChannelEvents.JOIN]


async def test_a_heartbeat_timeout_moves_joined_channels_to_errored(
    server: FakeServer,
) -> None:
    server.reply_heartbeats = False
    client = RealtimeClient(server.url, heartbeat_interval=0.05, heartbeat_timeout=0.05)
    channel = client.channel("room")
    await channel.subscribe()

    await wait_for_failure(client, TimeoutError)
    errored = channel.state
    await server.send(channel.topic, ChannelEvents.CLOSE, channel.join_ref)
    await asyncio.sleep(0.05)
    after_close = channel.state
    await client.aclose()

    assert errored == ChannelStates.ERRORED
    assert after_close == ChannelStates.ERRORED
    queued = channel._unread_messages.get_nowait()
    assert isinstance(queued, ChannelStateChange)
    assert queued.state == ChannelStates.ERRORED
    assert channel._unread_messages.empty()


async def test_aclose_moves_joined_channels_to_errored(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    await client.aclose()

    assert channel.state == ChannelStates.ERRORED


async def test_set_auth_skips_the_channels_of_a_dropped_connection(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    await server.drop_connections()
    await wait_for_failure(client)

    await client.set_auth("new-token")
    await channel.subscribe()
    await client.aclose()

    assert client.last_token == "new-token"
    assert server.events() == [ChannelEvents.JOIN, ChannelEvents.JOIN]
    assert server.joins()[1].payload["access_token"] == "new-token"


@pytest.mark.parametrize(
    ("event", "state", "expected"),
    [
        (ChannelEvents.ERROR, ChannelStates.JOINED, ChannelStates.ERRORED),
        (ChannelEvents.ERROR, ChannelStates.JOINING, ChannelStates.ERRORED),
        (ChannelEvents.ERROR, ChannelStates.LEAVING, ChannelStates.LEAVING),
        (ChannelEvents.ERROR, ChannelStates.CLOSED, ChannelStates.CLOSED),
        (ChannelEvents.CLOSE, ChannelStates.JOINED, ChannelStates.CLOSED),
        (ChannelEvents.CLOSE, ChannelStates.ERRORED, ChannelStates.CLOSED),
        (ChannelEvents.CLOSE, ChannelStates.LEAVING, ChannelStates.LEAVING),
    ],
)
async def test_state_transitions(
    event: ChannelEvents, state: ChannelStates, expected: ChannelStates
) -> None:
    channel = RealtimeClient("ws://localhost").channel("room")
    channel.state = state

    channel._receive(Message(event=event, topic=channel.topic, payload={}))
    if channel._rejoin_task is not None:
        await channel._rejoin_task

    assert channel.state == expected
    queued = channel._unread_messages.get_nowait()
    assert isinstance(queued, Message)
    assert queued.event == event


async def broadcast(server: FakeServer, channel: RealtimeChannel, event: str) -> None:
    await server.send(
        channel.topic, ChannelEvents.BROADCAST, None, {"event": event, "payload": {}}
    )


def broadcast_event(message: object) -> str | None:
    assert isinstance(message, BroadcastMessage)
    return message.payload.event


async def broadcast_events(
    messages: AsyncIterator[object], count: int
) -> list[str | None]:
    return [
        broadcast_event(await asyncio.wait_for(anext(messages), timeout=1))
        for _ in range(count)
    ]


async def start_reading(
    messages: AsyncIterator[object],
) -> "asyncio.Future[object]":
    first = asyncio.ensure_future(anext(messages))
    await asyncio.sleep(0)
    return first


async def test_every_message_iterator_gets_every_message(server: FakeServer) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    first = channel.messages()
    second = channel.messages()
    first_a = await start_reading(first)
    second_a = await start_reading(second)

    await broadcast(server, channel, "a")
    await broadcast(server, channel, "b")
    first_events = [broadcast_event(await first_a), *await broadcast_events(first, 1)]
    second_events = [
        broadcast_event(await second_a),
        *await broadcast_events(second, 1),
    ]
    await client.aclose()

    assert first_events == ["a", "b"]
    assert second_events == ["a", "b"]


async def test_messages_before_the_first_iterator_are_kept_for_it(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()

    for event in ("a", "b"):
        channel._receive(
            Message(
                event=ChannelEvents.BROADCAST,
                topic=channel.topic,
                payload={"event": event, "payload": {}},
            )
        )
    first = channel.messages()
    second = channel.messages()
    first_events = await broadcast_events(first, 2)
    second_c = await start_reading(second)
    await broadcast(server, channel, "c")
    first_events += await broadcast_events(first, 1)
    second_event = broadcast_event(await asyncio.wait_for(second_c, timeout=1))
    await client.aclose()

    assert first_events == ["a", "b", "c"]
    assert second_event == "c"


async def test_the_last_closed_iterator_leaves_its_unread_messages(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    first = channel.messages()
    await broadcast(server, channel, "a")
    await broadcast(server, channel, "b")
    first_events = await broadcast_events(first, 1)
    await first.aclose()

    second_events = await broadcast_events(channel.messages(), 1)
    await client.aclose()

    assert first_events == ["a"]
    assert second_events == ["b"]


async def test_an_unread_iterator_does_not_take_the_messages() -> None:
    channel = RealtimeClient("http://localhost").channel("room")
    channel._receive(
        Message(
            event=ChannelEvents.BROADCAST,
            topic=channel.topic,
            payload={"event": "a", "payload": {}},
        )
    )
    unread = channel.messages()
    await unread.aclose()

    events = await broadcast_events(channel.messages(), 1)

    assert events == ["a"]


async def test_an_abandoned_message_iterator_is_removed() -> None:
    channel = RealtimeClient("http://localhost").channel("room")
    channel._receive(
        Message(
            event=ChannelEvents.BROADCAST,
            topic=channel.topic,
            payload={"event": "a", "payload": {}},
        )
    )
    messages = channel.messages()
    await anext(messages)
    assert len(channel._message_listeners) == 1

    del messages

    assert channel._message_listeners == {}


async def test_a_collected_iterator_keeps_its_successor_registered(
    server: FakeServer,
) -> None:
    client = RealtimeClient(server.url)
    channel = client.channel("room")
    await channel.subscribe()
    first = channel.messages()
    await broadcast(server, channel, "a")
    await broadcast_events(first, 1)
    await first.aclose()
    second = channel.messages()
    third = channel.messages()
    second_b = await start_reading(second)
    third_b = await start_reading(third)

    del first
    await broadcast(server, channel, "b")
    events = [
        broadcast_event(await asyncio.wait_for(second_b, timeout=1)),
        broadcast_event(await asyncio.wait_for(third_b, timeout=1)),
    ]
    await client.aclose()

    assert events == ["b", "b"]
