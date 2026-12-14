import asyncio
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, assert_type

import pytest
from postgrest import Column, Filter, NullableColumn, Table
from pydantic import BaseModel, ValidationError
from supabase_utils.types import JSON

from realtime import (
    ChannelMessage,
    PostgresChangesMessage,
    RealtimeChannel,
    RealtimeClient,
    TableChangesMessage,
    WebSocketConnection,
    connect_once,
)
from realtime._serializer import decode, encode
from realtime.channel import RealtimeChannelOptions
from realtime.message import Message
from realtime.types import (
    ChannelEvents,
    PostgresChangesBinding,
    RealtimePostgresChangesListenEvent,
)

INSERT = RealtimePostgresChangesListenEvent.INSERT
DELETE = RealtimePostgresChangesListenEvent.DELETE
URL = "wss://example.supabase.co/realtime/v1"


class BooksRow(BaseModel):
    id: int
    title: str
    subtitle: str | None = None
    pages: int
    is_done: bool
    tags: list[str]
    published_at: datetime | None = None


class Books(Table[BooksRow]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    subtitle = NullableColumn[BooksRow, str]("subtitle")
    pages = Column[BooksRow, int]("pages")
    is_done = Column[BooksRow, bool]("is_done")
    tags = Column[BooksRow, list[str]]("tags")
    published_at = NullableColumn[BooksRow, datetime]("published_at")
    __primary_key__ = (id,)
    __schema__ = "library"


def binding(**arguments: Any) -> PostgresChangesBinding:
    options = RealtimeChannelOptions().postgres_changes(INSERT, Books, **arguments)
    (only,) = options.postgres_changes_bindings
    return only


def rendered(filter: Filter[BooksRow]) -> str | None:
    return binding(filter=filter).filter


class TestTable:
    def test_a_typed_table_sends_its_name_and_schema(self) -> None:
        sent = binding()

        assert (sent.table, sent.schema, sent.filter, sent.select) == (
            "books",
            "library",
            None,
            None,
        )

    def test_an_explicit_schema_overrides_the_table_schema(self) -> None:
        assert binding(schema="archive").schema == "archive"

    def test_a_table_without_a_schema_is_listened_to_in_public(self) -> None:
        class Unkeyed(Table[BooksRow]):
            __tablename__ = "books"

        options = RealtimeChannelOptions().postgres_changes(INSERT, Unkeyed)

        assert options.postgres_changes_bindings[0].schema == "public"

    def test_a_class_that_is_not_a_table_is_refused(self) -> None:
        not_a_table: Any = BooksRow
        with pytest.raises(TypeError, match="BooksRow is not a Table subclass"):
            RealtimeChannelOptions().postgres_changes(INSERT, not_a_table)

    def test_an_empty_schema_is_sent_as_given(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, "books", schema="")

        assert options.postgres_changes_bindings[0].schema == ""

    def test_the_string_overload_is_unchanged(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(
            INSERT, "books", filter="id=eq.1", select=["title"]
        )

        assert options.postgres_changes_bindings == (
            PostgresChangesBinding(
                event=INSERT,
                table="books",
                schema="public",
                filter="id=eq.1",
                select=("title",),
            ),
        )


class TestFilter:
    @pytest.mark.parametrize(
        ("filter", "expected"),
        [
            (Books.id.eq(1), "id=eq.1"),
            (Books.id.neq(1), "id=neq.1"),
            (Books.pages.lt(10), "pages=lt.10"),
            (Books.pages.lte(10), "pages=lte.10"),
            (Books.pages.gt(10), "pages=gt.10"),
            (Books.pages.gte(10), "pages=gte.10"),
            (Books.title.is_distinct("Dune"), "title=isdistinct.Dune"),
            (Books.id.in_([1, 2]), "id=in.(1,2)"),
            (Books.title.like("%Dune%"), "title=like.%Dune%"),
            (Books.title.ilike("%dune%"), "title=ilike.%dune%"),
            (Books.title.match_regex("^D"), "title=match.^D"),
            (Books.title.imatch_regex("^d"), "title=imatch.^d"),
            (Books.subtitle.is_null(), "subtitle=is.null"),
            (Books.is_done.is_true(), "is_done=is.true"),
            (Books.is_done.is_false(), "is_done=is.false"),
        ],
    )
    def test_a_comparison_renders_as_one_condition(
        self, filter: Filter[BooksRow], expected: str
    ) -> None:
        assert rendered(filter) == expected

    def test_a_negated_comparison_renders_not(self) -> None:
        assert rendered(~Books.id.in_([1, 2])) == "id=not.in.(1,2)"

    def test_a_double_negation_collapses(self) -> None:
        assert rendered(~~Books.id.eq(1)) == "id=eq.1"

    def test_an_and_renders_its_conditions_separated_by_commas(self) -> None:
        filter = Books.pages.gt(100) & ~Books.subtitle.is_null() & Books.id.lt(9)

        assert rendered(filter) == "pages=gt.100,subtitle=not.is.null,id=lt.9"

    def test_a_value_with_reserved_characters_is_quoted(self) -> None:
        assert rendered(Books.title.eq('a,b "c"')) == r'title=eq."a,b \"c\""'

    def test_an_empty_value_is_quoted(self) -> None:
        assert rendered(Books.title.eq("")) == 'title=eq.""'

    def test_an_in_member_with_reserved_characters_is_quoted(self) -> None:
        assert rendered(Books.title.in_(["a,b", "c"])) == 'title=in.("a,b",c)'

    @pytest.mark.parametrize(
        ("value", "expected"),
        [(" Dune", 'title=eq." Dune"'), ("Dune ", 'title=eq."Dune "')],
    )
    def test_a_value_with_surrounding_whitespace_is_quoted(
        self, value: str, expected: str
    ) -> None:
        assert rendered(Books.title.eq(value)) == expected

    def test_a_negated_value_with_surrounding_whitespace_is_quoted(self) -> None:
        assert rendered(~Books.title.eq("Dune ")) == 'title=not.eq."Dune "'

    @pytest.mark.parametrize(
        ("members", "expected"),
        [
            ([""], 'title=in.("")'),
            (["NULL"], 'title=in.("NULL")'),
            (["null"], 'title=in.("null")'),
            (["a b"], 'title=in.("a b")'),
            (["{a}"], 'title=in.("{a}")'),
            (["a)b", "c"], 'title=in.("a)b",c)'),
            (['a"b'], r'title=in.("a\"b")'),
        ],
    )
    def test_an_in_member_is_quoted_as_an_array_element(
        self, members: list[str], expected: str
    ) -> None:
        assert rendered(Books.title.in_(members)) == expected

    def test_a_negated_in_member_is_quoted_as_an_array_element(self) -> None:
        assert rendered(~Books.title.in_(["NULL"])) == 'title=not.in.("NULL")'

    def test_a_datetime_is_sent_with_its_offset(self) -> None:
        moment = datetime(2026, 11, 18, 12, 30, tzinfo=UTC)

        assert rendered(Books.published_at.gt(moment)) == (
            'published_at=gt."2026-11-18T12:30:00+00:00"'
        )

    def test_an_operator_the_server_judges_is_sent(self) -> None:
        assert rendered(Books.tags.contains(["sf"])) == "tags=cs.{sf}"

    def test_a_raw_filter_is_sent_as_written(self) -> None:
        assert rendered(Filter.raw("title", "eq.Dune")) == "title=eq.Dune"

    def test_a_raw_operand_on_a_column_is_sent_as_written(self) -> None:
        assert rendered(Books.title.raw("eq.Dune")) == "title=eq.Dune"

    def test_a_negated_raw_filter_gains_not(self) -> None:
        assert rendered(~Filter.raw("title", "eq.Dune")) == "title=not.eq.Dune"

    def test_a_negated_raw_not_filter_loses_it(self) -> None:
        assert rendered(~Filter.raw("title", "not.eq.Dune")) == "title=eq.Dune"

    def test_a_string_filter_is_sent_unchanged(self) -> None:
        assert binding(filter="id=eq.1").filter == "id=eq.1"

    @pytest.mark.parametrize(
        "filter",
        [
            Books.id.eq(1) | Books.id.eq(2),
            Books.pages.gt(1) & (Books.id.eq(1) | Books.id.eq(2)),
        ],
    )
    def test_an_or_raises(self, filter: Filter[BooksRow]) -> None:
        with pytest.raises(ValueError, match=re.escape("cannot use |")):
            rendered(filter)

    @pytest.mark.parametrize(
        "filter",
        [
            ~(Books.id.eq(1) & Books.pages.gt(2)),
            ~(Books.id.eq(1) | Books.id.eq(2)),
        ],
    )
    def test_a_negated_group_raises(self, filter: Filter[BooksRow]) -> None:
        with pytest.raises(ValueError, match="cannot negate a group"):
            rendered(filter)


class TestSelect:
    def test_columns_are_sent_by_name_with_the_primary_key(self) -> None:
        assert binding(select=[Books.title, Books.subtitle]).select == (
            "title",
            "subtitle",
            "id",
        )

    def test_a_selected_primary_key_is_not_repeated(self) -> None:
        assert binding(select=[Books.id, Books.title]).select == ("id", "title")

    def test_names_on_a_typed_table_gain_the_primary_key(self) -> None:
        assert binding(select=["title"]).select == ("title", "id")

    def test_a_table_without_a_primary_key_sends_the_columns_only(self) -> None:
        class Unkeyed(Table[BooksRow]):
            __tablename__ = "books"

        options = RealtimeChannelOptions().postgres_changes(
            INSERT, Unkeyed, select=[Books.title]
        )

        assert options.postgres_changes_bindings[0].select == ("title",)


class AuthorsRow(BaseModel):
    id: int
    name: str


class Authors(Table[AuthorsRow]):
    __tablename__ = "authors"
    id = Column[AuthorsRow, int]("id")
    name = Column[AuthorsRow, str]("name")
    __primary_key__ = (id,)


BOOK: dict[str, JSON] = {
    "id": 1,
    "title": "Dune",
    "subtitle": None,
    "pages": 412,
    "is_done": False,
    "tags": ["sf"],
    "published_at": "1965-08-01T00:00:00+00:00",
}


def change(
    ids: list[int],
    event: str = "INSERT",
    record: JSON = None,
    old_record: JSON = None,
    table: str = "books",
) -> dict[str, JSON]:
    return {
        "ids": list[JSON](ids),
        "data": {
            "schema": "library",
            "table": table,
            "commit_timestamp": "2026-12-03T12:30:00Z",
            "type": event,
            "errors": None,
            "columns": [{"name": "id", "type": "int8"}],
            "record": record,
            "old_record": old_record,
        },
    }


class ChangesConnection:
    """Replies to the join with an id for each binding, in the order of
    `ids`, and sends `changes` along with the reply, so the client reads
    them in one go."""

    def __init__(self, ids: Sequence[int], changes: Sequence[JSON]) -> None:
        self.ids = ids
        self.changes = changes
        self.frames: asyncio.Queue[str | bytes | None] = asyncio.Queue()

    async def send(self, frame: str | bytes, /) -> None:
        message = decode(frame)
        if message.ref is None or message.event == ChannelEvents.ACCESS_TOKEN:
            return
        joined = message.event == ChannelEvents.JOIN
        response: dict[str, JSON] = {}
        if joined:
            response = {"postgres_changes": self.bindings(message)}
        reply = Message(
            event=ChannelEvents.REPLY,
            topic=message.topic,
            ref=message.ref,
            payload={"status": "ok", "response": response},
        )
        self.frames.put_nowait(encode(reply))
        if joined:
            for payload in self.changes:
                self.frames.put_nowait(self.change(message.topic, payload))

    async def recv(self) -> str | bytes:
        frame = await self.frames.get()
        if frame is None:
            raise ConnectionError("the connection is closed")
        return frame

    async def close(self) -> None:
        self.frames.put_nowait(None)

    def bindings(self, join: Message) -> list[JSON]:
        config = join.payload["config"]
        assert isinstance(config, dict)
        sent = config["postgres_changes"]
        assert isinstance(sent, list)
        bindings: list[JSON] = []
        for id, binding in zip(self.ids, sent, strict=True):
            assert isinstance(binding, dict)
            bindings.append({"id": id, **binding})
        return bindings

    def change(self, topic: str, payload: JSON) -> str | bytes:
        assert isinstance(payload, dict)
        return encode(
            Message(event=ChannelEvents.POSTGRES_CHANGES, topic=topic, payload=payload)
        )

    async def __call__(self, url: str) -> WebSocketConnection:
        return self


async def received[Change](
    options: RealtimeChannelOptions[Change],
    ids: Sequence[int],
    changes: Sequence[JSON],
) -> list[ChannelMessage | Change]:
    transport = ChangesConnection(ids, changes)
    async with (
        connect_once(URL, transport=transport) as client,
        client.channel("room", options) as channel,
    ):
        messages: AsyncIterator[ChannelMessage | Change] = channel.messages()
        return [await anext(messages) for _ in changes]


class TestTypes:
    def test_each_typed_binding_adds_its_message_type(self) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, Books)
            .postgres_changes(INSERT, "notes")
            .postgres_changes(DELETE, Authors)
            .private()
        )

        assert_type(
            options,
            RealtimeChannelOptions[
                TableChangesMessage[BooksRow] | TableChangesMessage[AuthorsRow]
            ],
        )

    async def test_the_channel_carries_the_message_types_of_its_options(
        self,
    ) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Books)
        client = RealtimeClient(URL)

        channel = client.channel("typed", options)
        plain = client.channel("plain")

        assert_type(channel, RealtimeChannel[TableChangesMessage[BooksRow]])
        assert_type(plain, RealtimeChannel)

    def test_a_typed_binding_makes_the_options_differ_from_a_named_one(
        self,
    ) -> None:
        typed = RealtimeChannelOptions().postgres_changes(INSERT, Books)
        named = RealtimeChannelOptions().postgres_changes(
            INSERT, "books", schema="library"
        )

        assert typed.postgres_changes_bindings == named.postgres_changes_bindings
        assert typed != named


class TestMessages:
    async def test_a_change_of_a_typed_binding_reads_typed_columns(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Books)

        (message,) = await received(options, [11], [change([11], record=BOOK)])

        assert isinstance(message, TableChangesMessage)
        assert_type(message, TableChangesMessage[BooksRow])
        change_ = message.payload
        assert (change_.event, change_.schema, change_.table) == (
            INSERT,
            "library",
            "books",
        )
        assert change_.old_record is None
        assert change_.record is not None
        assert change_.record[Books.published_at] == datetime(1965, 8, 1, tzinfo=UTC)
        assert change_.record.to_row() == BooksRow.model_validate(BOOK)

    async def test_a_delete_reads_the_primary_key_of_the_old_record(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(DELETE, Books)

        (message,) = await received(
            options, [11], [change([11], "DELETE", old_record={"id": 1})]
        )

        assert isinstance(message, TableChangesMessage)
        assert message.payload.record is None
        assert message.payload.old_record is not None
        assert message.payload.old_record[Books.id] == 1
        with pytest.raises(KeyError):
            message.payload.old_record[Books.title]

    async def test_a_record_with_a_column_list_reads_its_columns(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(
            INSERT, Books, select=[Books.title]
        )

        (message,) = await received(
            options, [11], [change([11], record={"id": 1, "title": "Dune"})]
        )

        assert isinstance(message, TableChangesMessage)
        record = message.payload.record
        assert record is not None
        assert record[Books.title] == "Dune"
        with pytest.raises(ValidationError):
            record.to_row()

    async def test_a_change_of_a_named_binding_stays_untyped(self) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, Books)
            .postgres_changes(INSERT, "authors")
        )
        author = {"id": 2, "name": "Frank Herbert"}

        typed, named = await received(
            options,
            [11, 22],
            [change([11], record=BOOK), change([22], record=author, table="authors")],
        )

        assert isinstance(typed, TableChangesMessage)
        assert isinstance(named, PostgresChangesMessage)
        assert named.payload.record == author

    async def test_a_change_of_both_bindings_is_typed(self) -> None:
        options = (
            RealtimeChannelOptions()
            .postgres_changes(RealtimePostgresChangesListenEvent.ALL)
            .postgres_changes(INSERT, Books)
        )

        (message,) = await received(options, [11, 22], [change([11, 22], record=BOOK)])

        assert isinstance(message, TableChangesMessage)

    async def test_a_change_of_an_unknown_binding_stays_untyped(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Books)

        (message,) = await received(options, [11], [change([99], record=BOOK)])

        assert isinstance(message, PostgresChangesMessage)

    async def test_a_binding_given_directly_keeps_the_typed_one_in_place(
        self,
    ) -> None:
        named = PostgresChangesBinding(event=INSERT, table="authors")
        options = RealtimeChannelOptions(
            postgres_changes_bindings=[named]
        ).postgres_changes(INSERT, Books)
        author = {"id": 2, "name": "Frank Herbert"}

        first, second = await received(
            options,
            [11, 22],
            [change([11], record=author, table="authors"), change([22], record=BOOK)],
        )

        assert isinstance(first, PostgresChangesMessage)
        assert isinstance(second, TableChangesMessage)

    async def test_dropping_a_typed_binding_drops_its_table(self) -> None:
        typed = (
            RealtimeChannelOptions()
            .postgres_changes(INSERT, Authors)
            .postgres_changes(INSERT, "books", schema="library")
        )
        options = replace(
            typed, postgres_changes_bindings=typed.postgres_changes_bindings[1:]
        )

        (message,) = await received(options, [11], [change([11], record=BOOK)])

        assert isinstance(message, PostgresChangesMessage)

    async def test_a_change_read_while_joining_is_typed(self) -> None:
        options = RealtimeChannelOptions().postgres_changes(INSERT, Books)

        transport = ChangesConnection([11], [change([11], record=BOOK)])

        async with connect_once(URL, transport=transport) as client:
            channel = client.channel("room", options)
            reader = asyncio.create_task(first(channel.messages()))
            await asyncio.sleep(0)
            await channel.subscribe()
            message = await reader
            await channel.unsubscribe()

        assert isinstance(message, TableChangesMessage)


async def first[T](messages: AsyncIterator[T]) -> T:
    return await anext(messages)
