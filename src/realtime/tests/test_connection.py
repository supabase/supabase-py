import asyncio
import contextlib
import datetime
import os
from collections.abc import AsyncIterator
from typing import override
from unittest.mock import AsyncMock

import aiohttp
import pytest
from dotenv import load_dotenv
from postgrest import Column, NullableColumn, Table
from pydantic import BaseModel
from supabase_utils.http.adapters.aiohttp import AsyncAiohttpSession
from yarl import URL

from realtime import (
    BroadcastPersistence,
    ChannelStateChange,
    ChannelStates,
    ConnectionState,
    RealtimeChannelJoinError,
    RealtimeChannelNotJoinedError,
    RealtimeClient,
    RealtimeError,
    RealtimePostgresChangesListenEvent,
    TableChangesMessage,
)
from realtime._serializer import decode
from realtime.channel import RealtimeChannelOptions
from realtime.client import connect_once, normalize_url
from realtime.message import (
    BroadcastMessage,
    ChannelCloseMessage,
    Message,
    PostgresChangesMessage,
    SystemMessage,
)
from realtime.types import ChannelEvents

load_dotenv()


SUPABASE_URL = os.getenv("SUPABASE_URL") or "http://127.0.0.1:23321"
SCHEMA = "realtime_tests"
PUBLISHABLE_KEY = (
    os.getenv("SUPABASE_PUBLISHABLE_KEY")
    or "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6ImFub24iLCJleHAiOjE5ODM4MTI5OTZ9.CRXP1A7WOeoJeXxjNni43kdQwgnWNReilDMblYTn_I0"
)


async def get_token() -> str:
    return PUBLISHABLE_KEY


@pytest.fixture
async def socket() -> AsyncIterator[RealtimeClient]:
    url = f"{SUPABASE_URL}/realtime/v1"
    async with connect_once(url, get_token) as client:
        yield client


class SignupMessageResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    expires_at: int
    refresh_token: str


async def access_token() -> str:
    url = f"{SUPABASE_URL}/auth/v1/signup"
    headers = {"apikey": PUBLISHABLE_KEY, "Content-Type": "application/json"}
    data = {
        "email": os.getenv("SUPABASE_TEST_EMAIL")
        or f"test_{datetime.datetime.now(datetime.UTC).strftime('%Y%m%d%H%M%S.%f')}@example.com",
        "password": os.getenv("SUPABASE_TEST_PASSWORD") or "test.123",
    }

    async with (
        aiohttp.ClientSession() as session,
        session.post(url, headers=headers, json=data) as response,
    ):
        if response.status == 200:
            response_content = await response.read()
            signup_response = SignupMessageResponse.model_validate_json(
                response_content
            )
            return signup_response.access_token
        raise Exception(f"Failed to get access token. Status: {response.status}")


async def realtime_send(
    token: str, topic: str, event: str, payload: dict[str, str]
) -> None:
    """
    Trigger a `realtime.send` through PostgREST's rpc endpoint.
    This is done through a function created in the migration,
    `send_realtime`, that internally calls the unexposed counterpart.
    """
    url = f"{SUPABASE_URL}/rest/v1/rpc/send_realtime"
    headers = {
        "apikey": PUBLISHABLE_KEY,
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Content-Profile": SCHEMA,
    }
    data = {
        "payload": payload,
        "topic": topic,
        "event": event,
        "private": True,
    }

    async with (
        aiohttp.ClientSession() as session,
        session.post(url, headers=headers, json=data) as response,
    ):
        response.raise_for_status()


@pytest.mark.asyncio
async def test_broadcast_events(socket: RealtimeClient) -> None:
    channel_options = (
        RealtimeChannelOptions()
        .broadcast(listen_self=True, ack=True)
        .presence(enabled=True)
    )
    async with socket.channel(
        "test-broadcast",
        options=channel_options,
    ) as chan:
        # Send 3 broadcast events
        for i in range(3):
            await chan.send_broadcast("test-event", {"message": f"Event {i + 1}"})

        message_stream = chan.messages()
        msg1 = await message_stream.__anext__()
        assert isinstance(msg1, BroadcastMessage)
        msg2 = await message_stream.__anext__()
        assert isinstance(msg2, BroadcastMessage)
        msg3 = await message_stream.__anext__()
        assert isinstance(msg3, BroadcastMessage)
        assert msg1.payload.event == "test-event"
        assert msg2.payload.event == "test-event"
        assert msg3.payload.event == "test-event"
        assert msg1.payload.payload == {"message": "Event 1"}
        assert msg2.payload.payload == {"message": "Event 2"}
        assert msg3.payload.payload == {"message": "Event 3"}


@pytest.mark.asyncio
async def test_binary_broadcast_events(socket: RealtimeClient) -> None:
    channel_options = RealtimeChannelOptions().broadcast(listen_self=True, ack=True)
    data = bytes(range(256))
    async with socket.channel("test-binary-broadcast", channel_options) as chan:
        reply = await chan.send_broadcast("binary-event", data)
        assert reply is not None
        assert reply.payload.status == "ok"

        message = await chan.messages().__anext__()
        assert isinstance(message, BroadcastMessage)
        assert message.payload.event == "binary-event"
        assert message.payload.payload == data


@pytest.mark.asyncio
async def test_connect_after_aclose_joins_the_channel_again(
    socket: RealtimeClient,
) -> None:
    options = RealtimeChannelOptions().broadcast(listen_self=True, ack=True)
    channel = socket.channel("test-aclose-rejoin", options)
    await channel.subscribe()

    await socket.aclose()
    await socket.connect()
    messages = channel.messages()
    async with asyncio.timeout(10):
        errored = await anext(messages)
        joined = await anext(messages)
        await channel.send_broadcast("after-connect", {"message": "back"})
        message = await anext(messages)
    await channel.unsubscribe()

    assert errored == ChannelStateChange(ChannelStates.ERRORED)
    assert joined == ChannelStateChange(ChannelStates.JOINED)
    assert isinstance(message, BroadcastMessage)
    assert message.payload.event == "after-connect"
    assert message.payload.payload == {"message": "back"}


@pytest.mark.asyncio
async def test_http_send_reaches_subscribers_without_subscribing(
    socket: RealtimeClient,
) -> None:
    async with (
        socket.channel("test-http-send") as receiver,
        AsyncAiohttpSession(aiohttp.ClientSession()) as session,
    ):
        sender = RealtimeClient(
            f"{SUPABASE_URL}/realtime/v1",
            get_token,
            http_session=session,
            headers={"apikey": PUBLISHABLE_KEY},
        )
        channel = sender.channel("test-http-send")

        await channel.http_send("http-event", {"message": "over http"})
        await channel.http_send("binary-event", bytes(range(256)))

        assert not channel.joined
        assert sender.connection_state == ConnectionState.CLOSED
        message = await anext(receiver.messages())
        assert isinstance(message, BroadcastMessage)
        assert message.payload.event == "http-event"
        assert message.payload.payload == {"message": "over http"}
        message = await anext(receiver.messages())
        assert isinstance(message, BroadcastMessage)
        assert message.payload.event == "binary-event"
        assert message.payload.payload == bytes(range(256))


@pytest.mark.asyncio
async def test_persisted_broadcasts_are_replayed(socket: RealtimeClient) -> None:
    token = await access_token()
    await socket.set_auth(token)
    topic = f"test-persist-{datetime.datetime.now(datetime.UTC).timestamp()}"
    a_minute_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=1)
    since = int(a_minute_ago.timestamp() * 1000)
    private = RealtimeChannelOptions().private()

    async with (
        socket.channel(topic, private.broadcast(ack=True)) as sender,
        AsyncAiohttpSession(aiohttp.ClientSession()) as session,
    ):
        await sender.send_broadcast(
            "websocket", {"i": 1}, persist=BroadcastPersistence()
        )
        await sender.send_broadcast("not-stored", {"i": 2})
        http_sender = RealtimeClient(
            f"{SUPABASE_URL}/realtime/v1",
            lambda: _token(token),
            http_session=session,
            headers={"apikey": PUBLISHABLE_KEY},
        )
        await http_sender.channel(topic, private).http_send(
            "http", {"i": 3}, persist=BroadcastPersistence(ttl=3600)
        )

    replay = private.broadcast(replay_since=since, replay_limit=10)
    expected = [("websocket", {"i": 1}), ("http", {"i": 3})]
    replayed: list[tuple[str, object]] = []
    for _ in range(10):
        replayed = await _replayed_broadcasts(socket, topic, replay)
        assert replayed == expected[: len(replayed)]
        if replayed == expected:
            break
    assert replayed == expected


async def _replayed_broadcasts(
    socket: RealtimeClient, topic: str, options: RealtimeChannelOptions
) -> list[tuple[str, object]]:
    """Join `topic` and collect every message that arrives within a second."""
    received: list[object] = []
    async with socket.channel(topic, options) as receiver:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(1):
                while True:
                    received.append(await anext(receiver.messages()))
    return [
        (message.payload.event, message.payload.payload)
        if isinstance(message, BroadcastMessage)
        else ("unexpected", message)
        for message in received
    ]


async def _token(token: str) -> str:
    return token


@pytest.mark.asyncio
async def test_send_broadcast_raises_on_an_unjoined_channel(
    socket: RealtimeClient,
) -> None:
    channel = socket.channel("test-unjoined-broadcast")

    with pytest.raises(RealtimeChannelNotJoinedError):
        await channel.send_broadcast("event", {"message": "lost"})


@pytest.mark.asyncio
async def test_postgrest_changes(socket: RealtimeClient) -> None:
    token = await access_token()
    await socket.set_auth(token)

    channel_options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.ALL, table="todos", schema=SCHEMA
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT, table="todos", schema=SCHEMA
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.UPDATE, table="todos", schema=SCHEMA
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.DELETE, table="todos", schema=SCHEMA
        )
    )

    async with socket.channel("test-postgres-changes", channel_options) as chan:
        message_stream = chan.messages()
        system_msg = await message_stream.__anext__()
        assert isinstance(system_msg, SystemMessage)
        assert system_msg.payload.status == "ok"
        created_todo_id = await create_todo(
            token, {"description": "Test todo", "is_completed": False}
        )
        insert = await message_stream.__anext__()
        assert isinstance(insert, PostgresChangesMessage)
        await update_todo(
            token,
            created_todo_id,
            {"description": "Updated todo", "is_completed": True},
        )
        update = await message_stream.__anext__()
        assert isinstance(update, PostgresChangesMessage)

        await delete_todo(token, created_todo_id)
        delete = await message_stream.__anext__()
        assert isinstance(delete, PostgresChangesMessage)

    assert insert.payload.event == RealtimePostgresChangesListenEvent.INSERT
    assert insert.payload.schema_ == SCHEMA
    assert insert.payload.table == "todos"
    assert insert.payload.commit_timestamp.tzinfo is not None
    assert insert.payload.old_record is None
    assert insert.payload.errors == []
    insert_record = insert.payload.record
    assert insert_record is not None
    assert insert_record["id"] == created_todo_id
    assert insert_record["description"] == "Test todo"
    assert not insert_record["is_completed"]

    assert update.payload.event == RealtimePostgresChangesListenEvent.UPDATE
    update_record = update.payload.record
    assert update_record is not None
    assert update_record["id"] == created_todo_id
    assert update_record["description"] == "Updated todo"
    assert update_record["is_completed"]

    assert delete.payload.event == RealtimePostgresChangesListenEvent.DELETE
    assert delete.payload.record is None
    delete_record = delete.payload.old_record
    assert delete_record is not None
    assert delete_record["id"] == created_todo_id


@pytest.mark.asyncio
async def test_postgrest_changes_on_different_tables(socket: RealtimeClient) -> None:
    token = await access_token()

    await socket.set_auth(token)

    channel_options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT, table="todos", schema=SCHEMA
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT, table="messages", schema=SCHEMA
        )
    )
    async with socket.channel(
        "test-postgres-changes", options=channel_options
    ) as channel:
        message_stream = channel.messages()
        system_msg = await message_stream.__anext__()
        assert isinstance(system_msg, SystemMessage)
        assert system_msg.payload.status == "ok"
        created_todo_id = await create_todo(
            token, {"description": "Test todo", "is_completed": False}
        )
        insert_todo = await message_stream.__anext__()
        assert isinstance(insert_todo, PostgresChangesMessage)
        created_message_id = await create_message(
            token, {"title": "Test message", "message": "This is a test message"}
        )
        insert_message = await message_stream.__anext__()
        assert isinstance(insert_message, PostgresChangesMessage)

    insert_todo_record = insert_todo.payload.record
    assert insert_todo_record is not None
    assert insert_todo_record["id"] == created_todo_id
    assert insert_todo_record["description"] == "Test todo"
    assert insert_todo_record["is_completed"] is False

    insert_message_record = insert_message.payload.record
    assert insert_message_record is not None
    assert insert_message_record["id"] == created_message_id
    assert insert_message_record["title"] == "Test message"
    assert insert_message_record["message"] == "This is a test message"


class MessagesRow(BaseModel):
    id: int
    title: str | None = None
    message: str | None = None
    inserted_at: datetime.datetime


class Messages(Table[MessagesRow]):
    __tablename__ = "messages"
    id = Column[MessagesRow, int]("id")
    title = NullableColumn[MessagesRow, str]("title")
    message = NullableColumn[MessagesRow, str]("message")
    inserted_at = Column[MessagesRow, datetime.datetime]("inserted_at")
    __primary_key__ = (id,)
    __schema__ = SCHEMA


@pytest.mark.asyncio
async def test_postgres_changes_with_a_typed_filter_and_columns(
    socket: RealtimeClient,
) -> None:
    token = await access_token()
    await socket.set_auth(token)
    title = f"typed, {datetime.datetime.now(datetime.UTC).isoformat()}"

    channel_options = RealtimeChannelOptions().postgres_changes(
        RealtimePostgresChangesListenEvent.INSERT,
        Messages,
        filter=Messages.title.eq(title) & ~Messages.message.is_null(),
        select=[Messages.title],
    )

    async with socket.channel("test-typed-postgres-changes", channel_options) as chan:
        message_stream = chan.messages()
        system_msg = await message_stream.__anext__()
        assert isinstance(system_msg, SystemMessage)
        assert system_msg.payload.status == "ok"
        await create_message(token, {"title": "other", "message": "not this one"})
        await create_message(token, {"title": title, "message": None})
        first_id = await create_message(
            token, {"title": title, "message": "this one, too"}
        )
        created_id = await create_message(
            token, {"title": title, "message": "this one matches"}
        )
        async with asyncio.timeout(10):
            first = await message_stream.__anext__()
            second = await message_stream.__anext__()

    assert isinstance(first, TableChangesMessage)
    assert isinstance(second, TableChangesMessage)
    assert first.payload.record is not None
    assert first.payload.record.to_dict().keys() == {"id", "title"}
    assert first.payload.record[Messages.id] == first_id
    assert second.payload.record is not None
    assert second.payload.record[Messages.id] == created_id
    assert second.payload.record[Messages.title] == title


@pytest.mark.asyncio
async def test_postgres_changes_can_wait_for_the_server_to_stream_them(
    socket: RealtimeClient,
) -> None:
    token = await access_token()
    await socket.set_auth(token)
    options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT, table="todos", schema=SCHEMA
        )
        .wait_for_postgres_changes()
    )

    async with socket.channel("test-postgres-changes-wait", options) as channel:
        created_todo_id = await create_todo(
            token, {"description": "Right after subscribing", "is_completed": False}
        )
        async with asyncio.timeout(10):
            insert = await anext(
                message
                async for message in channel.messages()
                if isinstance(message, PostgresChangesMessage)
            )

    assert insert.payload.record is not None
    assert insert.payload.record["id"] == created_todo_id


@pytest.mark.asyncio
async def test_waiting_for_postgres_changes_raises_the_reason_of_the_server(
    socket: RealtimeClient,
) -> None:
    await socket.set_auth(await access_token())
    options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT,
            table="does_not_exist",
            schema=SCHEMA,
        )
        .wait_for_postgres_changes()
    )
    channel = socket.channel("test-postgres-changes-wait-missing-table", options)

    with pytest.raises(RealtimeChannelJoinError) as error:
        await channel.subscribe()

    assert error.value.code == "RealtimeDisabledForConfiguration"
    assert channel.state == ChannelStates.CLOSED


class CreateTodoResponse(BaseModel):
    id: str


async def create_todo(access_token: str, todo: dict[str, object]) -> str:
    url = f"{SUPABASE_URL}/rest/v1/todos?select=id"
    headers = {
        "apikey": PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Content-Profile": SCHEMA,
        "Accept": "application/vnd.pgrst.object+json",
        "Prefer": "return=representation",
    }

    async with (
        aiohttp.ClientSession() as session,
        session.post(url, headers=headers, json=todo) as response,
    ):
        if response.status == 201:
            response_content = await response.read()
            create_todo_response = CreateTodoResponse.model_validate_json(
                response_content
            )
            return create_todo_response.id
        raise Exception(f"Failed to create todo. Status: {response.status}")


async def update_todo(access_token: str, id: str, todo: dict[str, object]) -> None:
    url = f"{SUPABASE_URL}/rest/v1/todos?id=eq.{id}"
    headers = {
        "apikey": PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Content-Profile": SCHEMA,
    }

    async with (
        aiohttp.ClientSession() as session,
        session.patch(url, headers=headers, json=todo) as response,
    ):
        if response.status != 204:
            raise Exception(f"Failed to update todo. Status: {response.status}")


class CreateMsgResponse(BaseModel):
    id: int


async def create_message(access_token: str, message: dict[str, object]) -> int:
    url = f"{SUPABASE_URL}/rest/v1/messages?select=id"
    headers = {
        "apikey": PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Content-Profile": SCHEMA,
        "Accept": "application/vnd.pgrst.object+json",
        "Prefer": "return=representation",
    }

    async with (
        aiohttp.ClientSession() as session,
        session.post(url, headers=headers, json=message) as response,
    ):
        if response.status == 201:
            response_content = await response.read()
            create_msg_response = CreateMsgResponse.model_validate_json(
                response_content
            )
            return create_msg_response.id
        raise Exception(f"Failed to create message. Status: {response.status}")


async def delete_todo(access_token: str, id: str) -> None:
    url = f"{SUPABASE_URL}/rest/v1/todos?id=eq.{id}"
    headers = {
        "apikey": PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Content-Profile": SCHEMA,
    }

    async with (
        aiohttp.ClientSession() as session,
        session.delete(url, headers=headers) as response,
    ):
        if response.status != 204:
            raise Exception(f"Failed to delete todo. Status: {response.status}")


@pytest.mark.asyncio
async def test_subscribe_to_private_channel_with_broadcast_replay(
    socket: RealtimeClient,
) -> None:
    """Test that channel subscription sends correct payload with broadcast replay configuration."""
    token = await access_token()

    await socket.set_auth(token)

    messages = 10

    topic = "test-channel"
    event = "broadcast"

    # Calculate replay timestamp
    ten_mins_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=10)
    ten_mins_ago_ms = int(ten_mins_ago.timestamp() * 1000)

    channel_options = (
        RealtimeChannelOptions()
        .private()
        .broadcast(replay_since=ten_mins_ago_ms, replay_limit=messages)
    )

    for i in range(messages):
        await realtime_send(token, topic, event, {"i": str(i)})

    async with socket.channel(topic, options=channel_options) as chan:
        message_stream = chan.messages()
        for i in range(messages):
            broadcast = await message_stream.__anext__()
            assert isinstance(broadcast, BroadcastMessage)
            assert isinstance(broadcast.payload.payload, dict)
            assert broadcast.payload.payload["i"] == str(i)
            meta = broadcast.payload.meta
            assert meta
            assert meta.replayed


def test_normalize_url_includes_connection_params() -> None:
    url = normalize_url(
        URL("https://project.supabase.co/realtime/v1?log_level=info"),
        "publishable-key",
    )

    assert url.scheme == "wss"
    assert url.path == "/realtime/v1/websocket"
    assert dict(url.query) == {
        "apikey": "publishable-key",
        "log_level": "info",
        "vsn": "2.0.0",
    }


def test_postgres_changes_binding_includes_select_only_when_set() -> None:
    options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT,
            table="todos",
            schema="public",
            filter="id=eq.1",
            select=["id", "description"],
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.ALL, table="todos", schema="public"
        )
    )

    payload = options.to_payload().model_dump(mode="json", exclude_none=True)

    assert payload["config"]["postgres_changes"] == [
        {
            "event": "INSERT",
            "schema": "public",
            "table": "todos",
            "filter": "id=eq.1",
            "select": ["id", "description"],
        },
        {
            "event": "*",
            "schema": "public",
            "table": "todos",
        },
    ]


def test_broadcast_replication_ready_is_forwarded_only_when_set() -> None:
    enabled = RealtimeChannelOptions().broadcast(replication_ready=True)
    disabled = RealtimeChannelOptions().broadcast()

    enabled_payload = enabled.to_payload().model_dump(exclude_none=True)
    disabled_payload = disabled.to_payload().model_dump(exclude_none=True)

    assert enabled_payload["config"]["broadcast"]["replication_ready"] is True
    assert "replication_ready" not in disabled_payload["config"]["broadcast"]


class FakeConnectionClient(RealtimeClient):
    def __init__(self, ws: AsyncMock) -> None:
        super().__init__("ws://localhost/realtime/v1")
        self.fake_ws = ws

    @override
    async def connect(self) -> None:
        if not self._is_connected():
            self._ws_connection = self.fake_ws
            self._connection_failure = asyncio.get_running_loop().create_future()


def fake_client() -> tuple[RealtimeClient, list[Message]]:
    """A client over a mocked websocket that acks every message carrying a ref.

    Like the Realtime server, it does not reply to access_token messages.
    """
    sent: list[Message] = []
    ws = AsyncMock()
    client = FakeConnectionClient(ws)

    async def send(frame: str | bytes) -> None:
        message = decode(frame)
        sent.append(message)
        if message.ref is not None and message.event != ChannelEvents.ACCESS_TOKEN:
            reply = Message(
                topic=message.topic,
                event=ChannelEvents.REPLY,
                ref=message.ref,
                payload={"status": "ok", "response": {"postgres_changes": []}},
            )
            client.message_refs[message.ref].set_result(reply)

    ws.configure_mock(send=AsyncMock(side_effect=send))
    return client, sent


async def test_channel_returns_existing_channel_for_same_topic() -> None:
    client, _ = fake_client()

    first = client.channel("room")

    assert client.channel("room") is first
    assert client.get_channels() == [first]


async def test_second_channel_call_keeps_first_subscription_receiving() -> None:
    client, _ = fake_client()

    channel = client.channel("room")
    await channel.subscribe()

    assert client.channel("room") is channel
    assert client.channels["realtime:room"] is channel


async def test_channel_after_unsubscribe_creates_new_channel() -> None:
    client, _ = fake_client()

    first = client.channel("room")
    await first.subscribe()
    await first.unsubscribe()

    second = client.channel("room")

    assert second is not first
    assert client.get_channels() == [second]


async def test_set_auth_updates_join_payload_used_on_rejoin() -> None:
    client, sent = fake_client()

    channel = client.channel("test-set-auth-rejoin")
    await channel.subscribe()

    await asyncio.wait_for(client.set_auth("refreshed-token"), timeout=1)

    assert sent[-1].event == ChannelEvents.ACCESS_TOKEN
    assert sent[-1].payload == {"access_token": "refreshed-token"}

    await channel.unsubscribe()
    await client.channel("test-set-auth-rejoin").subscribe()

    assert sent[-1].event == ChannelEvents.JOIN
    assert sent[-1].payload["access_token"] == "refreshed-token"


async def test_messages_receive_close_after_unsubscribe() -> None:
    client, _ = fake_client()

    channel = client.channel("room")
    await channel.subscribe()
    await channel.unsubscribe()

    message = await asyncio.wait_for(channel.messages().__anext__(), timeout=1)

    assert isinstance(message, ChannelCloseMessage)


async def test_channel_warns_when_options_for_existing_topic_differ() -> None:
    client, _ = fake_client()
    client.channel("room")

    with pytest.warns(UserWarning, match="already exists"):
        client.channel("room", RealtimeChannelOptions().private())


async def test_remove_channel_ignores_a_replaced_channel() -> None:
    client, _sent = fake_client()

    first = client.channel("room")
    await first.subscribe()
    await first.unsubscribe()
    second = client.channel("room")
    await second.subscribe()

    await client.remove_channel(first)

    assert second.joined
    assert client.get_channels() == [second]


async def test_remove_all_channels_twice() -> None:
    client, _ = fake_client()
    await client.channel("room").subscribe()

    await client.remove_all_channels()
    await client.remove_all_channels()

    assert client.get_channels() == []


async def test_resubscribing_the_same_channel_keeps_receiving() -> None:
    client, _ = fake_client()

    channel = client.channel("room")
    await channel.subscribe()
    await channel.unsubscribe()
    await channel.subscribe()

    assert client.channels["realtime:room"] is channel
    assert channel._unread_messages.empty()


async def test_aclose_with_a_join_reply_not_yet_handled_stops_the_join() -> None:
    client, _ = fake_client()
    channel = client.channel("room")
    join = asyncio.create_task(channel.subscribe())
    await asyncio.sleep(0)

    await client.aclose()

    with pytest.raises(RealtimeError, match="was stopped"):
        await join
    assert channel.state == ChannelStates.CLOSED


async def test_subscribe_does_not_store_the_token_in_shared_options() -> None:
    client, sent = fake_client()
    client.last_token = "user-token"
    options = RealtimeChannelOptions()

    await client.channel("room", options).subscribe()

    assert options.token is None
    assert sent[-1].payload["access_token"] == "user-token"
