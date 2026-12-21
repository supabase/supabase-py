import asyncio
import contextlib
from collections.abc import AsyncGenerator, Sequence
from typing import Any, assert_type

import pytest
from postgrest import Column, Table
from pydantic import BaseModel, ValidationError
from supabase_utils.types import JSON

from realtime import (
    BroadcastEvent,
    BroadcastEventMessage,
    BroadcastMessage,
    RealtimeChannelOptions,
    RealtimeClient,
    RealtimeError,
    RealtimeNotConnectedError,
    RealtimePostgresChangesListenEvent,
    TableChangesMessage,
    WebSocketConnection,
    connect_once,
)
from realtime._serializer import decode, encode
from realtime.message import Message
from realtime.types import ChannelEvents

INSERT = RealtimePostgresChangesListenEvent.INSERT
URL = "wss://example.supabase.co/realtime/v1"


class TasksRow(BaseModel):
    id: int
    title: str


class Tasks(Table[TasksRow]):
    __tablename__ = "tasks"
    id = Column[TasksRow, int]("id")
    title = Column[TasksRow, str]("title")
    __primary_key__ = (id,)


class NotesRow(BaseModel):
    id: int


class Notes(Table[NotesRow]):
    __tablename__ = "notes"
    id = Column[NotesRow, int]("id")
    __primary_key__ = (id,)


class Cursor(BroadcastEvent):
    __event__ = "cursor"
    x: float
    y: float


class Event(BroadcastEvent):
    __event__ = "event"
    event: str


def change(
    ids: list[int], table: str, record: JSON, type: str = "INSERT"
) -> tuple[str, JSON]:
    return (
        ChannelEvents.POSTGRES_CHANGES,
        {
            "ids": list[JSON](ids),
            "data": {
                "schema": "public",
                "table": table,
                "commit_timestamp": "2026-12-03T12:30:00Z",
                "type": type,
                "errors": None,
                "columns": [{"name": "id", "type": "int8"}],
                "record": record,
                "old_record": None,
            },
        },
    )


def broadcast(event: str, payload: JSON) -> tuple[str, JSON]:
    return (
        ChannelEvents.BROADCAST,
        {"type": "broadcast", "event": event, "payload": payload},
    )


class StreamConnection:
    """Replies to the join with an id for each binding, in the order of
    `ids`, and sends `messages` along with the reply."""

    def __init__(
        self, messages: Sequence[tuple[str, JSON]], ids: Sequence[int] = ()
    ) -> None:
        self.ids = ids
        self.messages = messages
        self.frames: asyncio.Queue[str | bytes | None] = asyncio.Queue()

    async def send(self, frame: str | bytes, /) -> None:
        message = decode(frame)
        if message.ref is None or message.event == ChannelEvents.ACCESS_TOKEN:
            return
        joined = message.event == ChannelEvents.JOIN
        response: dict[str, JSON] = {}
        if joined:
            config = message.payload["config"]
            assert isinstance(config, dict)
            sent = config["postgres_changes"]
            assert isinstance(sent, list)
            response = {
                "postgres_changes": [
                    {"id": id, **binding}
                    for id, binding in zip(self.ids, sent, strict=True)
                    if isinstance(binding, dict)
                ]
            }
        self.put(
            message.topic,
            ChannelEvents.REPLY,
            {"status": "ok", "response": response},
            message.ref,
        )
        if joined:
            for event, payload in self.messages:
                self.put(message.topic, event, payload)

    def put(
        self, topic: str, event: str, payload: JSON, ref: str | None = None
    ) -> None:
        assert isinstance(payload, dict)
        self.frames.put_nowait(
            encode(Message(event=event, topic=topic, payload=payload, ref=ref))
        )

    async def recv(self) -> str | bytes:
        frame = await self.frames.get()
        if frame is None:
            raise ConnectionError("the connection is closed")
        return frame

    async def close(self) -> None:
        self.frames.put_nowait(None)

    async def __call__(self, url: str) -> WebSocketConnection:
        return self


async def read[T](messages: AsyncGenerator[T], count: int) -> list[T]:
    async with contextlib.aclosing(messages):
        return [await anext(messages) for _ in range(count)]


class TestPostgresChanges:
    async def test_yields_the_changes_of_one_table(self) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, Tasks)
            .postgres_changes(INSERT, Notes)
        )
        transport = StreamConnection(
            [
                change([2], "notes", {"id": 7}),
                broadcast("cursor", {"x": 1, "y": 2}),
                change([1], "tasks", {"id": 1, "title": "Write"}),
            ],
            ids=[1, 2],
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room", options) as channel,
        ):
            changes = channel.postgres_changes(Tasks)
            (message,) = await read(changes, 1)

        assert_type(message, TableChangesMessage[TasksRow])
        assert message.payload.record is not None
        assert message.payload.record.to_row() == TasksRow(id=1, title="Write")

    async def test_a_change_of_a_named_binding_is_not_yielded(self) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, "notes")
            .postgres_changes(INSERT, Tasks)
        )
        transport = StreamConnection(
            [
                change([1], "notes", {"id": 1, "title": "Named"}),
                change([2], "tasks", {"id": 2, "title": "Typed"}),
            ],
            ids=[1, 2],
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room", options) as channel,
        ):
            (message,) = await read(channel.postgres_changes(Tasks), 1)

        assert message.payload.record is not None
        assert message.payload.record[Tasks.title] == "Typed"

    def test_a_table_without_a_binding_is_refused(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Tasks)
        channel = RealtimeClient(URL).channel("room", options)

        with pytest.raises(ValueError, match="Notes"):
            channel.postgres_changes(Notes)

    def test_a_table_given_by_name_is_not_a_binding_of_the_type(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, "tasks")
        channel = RealtimeClient(URL).channel("room", options)

        with pytest.raises(ValueError, match="Tasks"):
            channel.postgres_changes(Tasks)


class TestBroadcasts:
    async def test_a_name_yields_the_raw_broadcasts_of_its_event(self) -> None:
        transport = StreamConnection(
            [
                broadcast("other", {"a": 1}),
                change([1], "tasks", {"id": 1}),
                broadcast("cursor", {"x": 1, "y": 2}),
            ]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.broadcasts("cursor"), 1)

        assert_type(message, BroadcastMessage)
        assert message.payload.payload == {"x": 1, "y": 2}

    async def test_a_model_decodes_the_broadcasts_of_its_event(self) -> None:
        transport = StreamConnection(
            [
                broadcast("other", {"x": 0, "y": 0}),
                broadcast("cursor", {"x": 1, "y": 2}),
            ]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.broadcasts(Cursor), 1)

        assert_type(message, BroadcastEventMessage[Cursor])
        assert message.topic == "realtime:room"
        assert message.decode() == Cursor(x=1, y=2)

    async def test_a_payload_that_does_not_validate_ends_nothing(self) -> None:
        transport = StreamConnection(
            [broadcast("cursor", {"x": "left"}), broadcast("cursor", {"x": 3, "y": 4})]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            invalid, valid = await read(channel.broadcasts(Cursor), 2)

        with pytest.raises(ValidationError):
            invalid.decode()
        assert invalid.payload.payload == {"x": "left"}
        assert valid.decode() == Cursor(x=3, y=4)

    async def test_a_model_can_have_a_field_named_event(self) -> None:
        transport = StreamConnection([broadcast("event", {"event": "click"})])

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.broadcasts(Event), 1)

        assert message.decode().event == "click"


class TestMessagesThatDoNotValidate:
    @pytest.mark.parametrize("event", ["new_event", ChannelEvents.PRESENCE])
    async def test_messages_yields_an_unknown_event_as_a_raw_message(
        self, event: str
    ) -> None:
        transport = StreamConnection(
            [(event, {"a": 1}), broadcast("cursor", {"x": 1, "y": 2})]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            unknown, known = await read(channel.messages(), 2)

        assert isinstance(unknown, Message)
        assert unknown.event == event
        assert unknown.payload == {"a": 1}
        assert isinstance(known, BroadcastMessage)

    async def test_messages_skips_a_message_that_does_not_validate(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        transport = StreamConnection(
            [
                change([1], "tasks", {"id": 1}, type="TRUNCATE"),
                broadcast("cursor", {"x": 1, "y": 2}),
            ]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.messages(), 1)

        assert isinstance(message, BroadcastMessage)
        assert "Ignoring an invalid postgres_changes" in caplog.text

    @pytest.mark.parametrize("payload", [[1, 2], "hi", 3, None])
    async def test_a_broadcast_whose_payload_is_not_an_object_is_yielded(
        self, payload: JSON
    ) -> None:
        transport = StreamConnection([broadcast("cursor", payload)])

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.broadcasts(Cursor), 1)

        assert message.payload.payload == payload
        with pytest.raises(ValidationError):
            message.decode()

    async def test_broadcasts_skips_a_broadcast_that_does_not_validate(self) -> None:
        transport = StreamConnection(
            [
                (
                    ChannelEvents.BROADCAST,
                    {"event": "cursor", "payload": {}, "meta": "not an object"},
                ),
                broadcast("cursor", {"x": 1, "y": 2}),
            ]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            (message,) = await read(channel.broadcasts("cursor"), 1)

        assert message.payload.payload == {"x": 1, "y": 2}

    async def test_postgres_changes_skips_a_change_that_does_not_validate(
        self,
    ) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Tasks)
        transport = StreamConnection(
            [
                change([1], "tasks", {"id": 1, "title": "Old"}, type="TRUNCATE"),
                change([1], "tasks", {"id": 2, "title": "New"}),
            ],
            ids=[1],
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room", options) as channel,
        ):
            (message,) = await read(channel.postgres_changes(Tasks), 1)

        assert message.payload.record is not None
        assert message.payload.record[Tasks.title] == "New"


class TestSharedQueue:
    async def test_streams_and_messages_read_the_same_broadcasts(self) -> None:
        transport = StreamConnection(
            [broadcast("cursor", {"x": 1, "y": 2}), broadcast("chat", {"text": "hi"})]
        )

        async with connect_once(URL, transport=transport) as client:
            channel = client.channel("room")
            cursors = channel.broadcasts(Cursor)
            chats = channel.broadcasts("chat")
            everything = channel.messages()
            readers = [
                asyncio.create_task(read(stream, count))
                for stream, count in (
                    (cursors, 1),
                    (chats, 1),
                    (everything, 2),
                )
            ]
            await asyncio.sleep(0)
            await channel.subscribe()
            results: list[list[Any]] = await asyncio.gather(*readers)
            await channel.unsubscribe()

        (cursor,), (chat,), messages = results
        assert cursor.decode() == Cursor(x=1, y=2)
        assert chat.payload.payload == {"text": "hi"}
        assert [message.payload.event for message in messages] == ["cursor", "chat"]

    async def test_a_stream_listens_from_the_call(self) -> None:
        transport = StreamConnection([broadcast("cursor", {"x": 1, "y": 2})])

        async with connect_once(URL, transport=transport) as client:
            channel = client.channel("room")
            everything = channel.messages()
            reader = asyncio.create_task(read(everything, 1))
            await asyncio.sleep(0)
            cursors = channel.broadcasts(Cursor)
            await channel.subscribe()
            await reader
            (cursor,) = await read(cursors, 1)
            await channel.unsubscribe()

        assert cursor.decode() == Cursor(x=1, y=2)

    async def test_a_stream_takes_only_its_messages_of_the_unread_ones(
        self,
    ) -> None:
        transport = StreamConnection(
            [broadcast("chat", {"text": "hi"}), broadcast("cursor", {"x": 1, "y": 2})]
        )

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            await asyncio.sleep(0.01)
            (cursor,) = await read(channel.broadcasts(Cursor), 1)
            (chat,) = await read(channel.broadcasts("chat"), 1)

        assert cursor.decode() == Cursor(x=1, y=2)
        assert chat.payload.payload == {"text": "hi"}

    async def test_a_waiting_stream_ends_when_the_channel_is_unsubscribed(
        self,
    ) -> None:
        transport = StreamConnection([])

        async with connect_once(URL, transport=transport) as client:
            channel = client.channel("room")
            await channel.subscribe()
            reader = asyncio.create_task(read(channel.broadcasts("cursor"), 1))
            await asyncio.sleep(0)
            await channel.unsubscribe()

            with pytest.raises(RealtimeNotConnectedError):
                await reader

    async def test_a_stream_raises_the_error_that_ended_the_unread_channel(
        self,
    ) -> None:
        transport = StreamConnection([])

        async with (
            connect_once(URL, transport=transport) as client,
            client.channel("room") as channel,
        ):
            channel._fail(RealtimeError("the rejoin was rejected"))

            with pytest.raises(RealtimeError, match="rejected"):
                await read(channel.broadcasts("cursor"), 1)
            with pytest.raises(RealtimeError, match="rejected"):
                await read(channel.messages(), 1)


class TestTypedBroadcastEvents:
    def test_a_model_without_an_event_name_is_refused(self) -> None:
        class Unnamed(BroadcastEvent):
            x: float

        channel = RealtimeClient(URL).channel("room")

        with pytest.raises(TypeError, match="Unnamed"):
            channel.broadcasts(Unnamed)


class TaskTitlesRow(BaseModel):
    title: str


class TaskTitles(Table[TaskTitlesRow]):
    __tablename__ = "tasks"
    title = Column[TaskTitlesRow, str]("title")


class TestTablesOfOneName:
    async def test_a_change_of_two_typed_bindings_reaches_both_streams(
        self,
    ) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, Tasks)
            .postgres_changes(RealtimePostgresChangesListenEvent.ALL, TaskTitles)
        )
        transport = StreamConnection(
            [change([1, 2], "tasks", {"id": 1, "title": "Both"})],
            ids=[1, 2],
        )

        async with connect_once(URL, transport=transport) as client:
            channel = client.channel("room", options)
            tasks = channel.postgres_changes(Tasks)
            titles = channel.postgres_changes(TaskTitles)
            await channel.subscribe()
            (task,) = await read(tasks, 1)
            (title,) = await read(titles, 1)
            await channel.unsubscribe()

        assert task.payload.record is not None
        assert task.payload.record.to_row() == TasksRow(id=1, title="Both")
        assert title.payload.record is not None
        assert title.payload.record.to_row() == TaskTitlesRow(title="Both")
