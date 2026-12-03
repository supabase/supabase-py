from collections.abc import Awaitable, Iterator
from dataclasses import FrozenInstanceError, dataclass, field, replace
from datetime import date
from typing import Annotated, Any, NotRequired, TypedDict

import pytest
from httpx import AsyncClient, Client, MockTransport
from httpx import Request as HttpxRequest
from httpx import Response as HttpxResponse
from pydantic import BaseModel, Field, ValidationError
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncHttpTableExecutor,
    AsyncPostgrestClient,
    AsyncTableExecutor,
    Column,
    CountedResponse,
    CountMethod,
    DerivedExpression,
    ExplainOptions,
    HttpTableExecutor,
    PartialRow,
    Projection,
    RequestOptions,
    ResultShape,
    SyncPostgrestClient,
    Table,
    TableDefinition,
    TableExecutor,
    TableOperation,
    TableRequest,
    TableResult,
    TypedBuilder,
    TypedCountedBuilder,
    TypedFilterBuilder,
    TypedInsertBuilder,
    TypedInsertValuesBuilder,
    TypedMutationBuilder,
    TypedTransformBuilder,
    TypedUpdateBuilder,
)
from postgrest.request_builder import RequestBuilder
from tests.recording import (
    REST_URL,
    AsyncRecording,
    AsyncRecordingClient,
    Recording,
    RecordingClient,
)
from tests.typed_schema import (
    Authors,
    Books,
    BooksInsert,
    BooksRow,
    Novels,
)

DUNE = {
    "id": 1,
    "title": "Dune",
    "isbn": None,
    "pages": 412,
    "published_on": "1965-08-01",
    "tags": ["science fiction"],
    "metadata": None,
}
EMMA = {**DUNE, "id": 2, "title": "Emma", "pages": 474}
ROWS = TableResult(data=[DUNE, EMMA], count=7)


def books(result: TableResult = ROWS) -> tuple[RecordingClient, Recording]:
    client = RecordingClient(result)
    return client, client.recording


def untyped_books() -> tuple[
    TypedInsertBuilder[TableExecutor, BooksRow, Any],
    TypedUpdateBuilder[TableExecutor, BooksRow, Any],
]:
    executor = Recording(TableResult())
    table = replace(Books.__table__, insert_type=None, update_type=None)
    return TypedInsertBuilder(table, executor), TypedUpdateBuilder(table, executor)


def request(operation: TableOperation, **fields: Any) -> TableRequest:
    return TableRequest(table=Books.__table__, operation=operation, **fields)


class BookCard(Projection[Books]):
    id: int
    title: str


class AuthorName(Projection[Authors]):
    id: int
    title: str


class Untabled[T: Table[Any, Any, Any]](Projection[T]):
    id: int


class TestClient:
    @pytest.fixture
    def sync_client(self) -> Iterator[SyncPostgrestClient]:
        with Client() as client:
            yield SyncPostgrestClient(
                REST_URL, http_session=HttpxSession(client=client)
            )

    @pytest.fixture
    async def async_client(self) -> AsyncPostgrestClient:
        return AsyncPostgrestClient(
            REST_URL, http_session=AsyncHttpxSession(client=AsyncClient())
        )

    def test_select_runs_over_the_http_executor(
        self, sync_client: SyncPostgrestClient
    ) -> None:
        query = sync_client.select(Books)

        assert isinstance(query, TypedFilterBuilder)
        assert query.request == request(TableOperation.SELECT)
        assert isinstance(query.executor, HttpTableExecutor)
        assert query.executor.client is sync_client

    def test_table_rejects_a_table_subclass(
        self, sync_client: SyncPostgrestClient
    ) -> None:
        table: Any = Books

        with pytest.raises(TypeError, match="select\\(\\), insert\\(\\)"):
            sync_client.table(table)

    def test_writes_run_over_the_http_executor(
        self, sync_client: SyncPostgrestClient
    ) -> None:
        insert = sync_client.insert(Books)
        update = sync_client.update(Books)
        delete = sync_client.delete(Books)

        assert isinstance(insert, TypedInsertBuilder)
        assert insert.table is Books.__table__
        assert isinstance(insert.executor, HttpTableExecutor)
        assert isinstance(update, TypedUpdateBuilder)
        assert update.table is Books.__table__
        assert isinstance(delete, TypedMutationBuilder)
        assert delete.request == request(TableOperation.DELETE, shape=ResultShape.NONE)

    async def test_the_async_client_gives_the_async_executor(
        self, async_client: AsyncPostgrestClient
    ) -> None:
        query = async_client.select(Books)

        assert isinstance(query.executor, AsyncHttpTableExecutor)
        assert query.executor.client is async_client
        assert isinstance(async_client.insert(Books).executor, AsyncHttpTableExecutor)

    def test_builders_of_one_client_compare_by_request(
        self, sync_client: SyncPostgrestClient
    ) -> None:
        query = sync_client.select(Books).where(Books.id == 1)

        assert query == sync_client.select(Books).where(Books.id == 1)
        assert query != sync_client.select(Books)

    def test_a_name_still_gives_the_string_builder(
        self, sync_client: SyncPostgrestClient
    ) -> None:
        assert isinstance(sync_client.table("books"), RequestBuilder)
        assert isinstance(sync_client.table(table="books"), RequestBuilder)


class TestSelect:
    def test_reads_every_column(self) -> None:
        builder, executor = books()

        rows = builder.select(Books).execute()

        assert executor.only_request == request(TableOperation.SELECT)
        assert rows == [BooksRow.model_validate(DUNE), BooksRow.model_validate(EMMA)]
        assert rows[0].published_on == date(1965, 8, 1)

    def test_rows_that_do_not_decode_raise(self) -> None:
        builder, _ = books(TableResult(data=[{"id": "one"}]))

        with pytest.raises(ValidationError):
            builder.select(Books).execute()

    def test_columns_read_a_tuple_per_row(self) -> None:
        builder, executor = books(
            TableResult(
                data=[
                    {"id": 1, "published_on": None},
                    {"id": 2, "published_on": "2020-01-02"},
                ]
            )
        )

        rows = builder.select(Books.id, Books.published_on).execute()

        assert executor.only_request == request(
            TableOperation.SELECT, columns=(Books.id, Books.published_on)
        )
        assert rows == [(1, None), (2, date(2020, 1, 2))]

    def test_columns_read_computed_fields_and_aggregates(self) -> None:
        builder, executor = books(
            TableResult(
                data=[
                    {
                        "title_upper": "DUNE",
                        "next_publication": "2030-01-01",
                        "pages.sum()": 886,
                        "count()": 2,
                    }
                ]
            )
        )

        rows = builder.select(
            Books.title_upper,
            Books.next_publication,
            Books.pages.sum(),
            DerivedExpression.count_all(),
        ).execute()

        assert rows == [("DUNE", date(2030, 1, 1), 886, 2)]
        assert executor.only_request.table is Books.__table__

    def test_columns_read_embeds_as_partial_rows_and_counts_as_ints(self) -> None:
        builder = RecordingClient(
            TableResult(
                data=[
                    {
                        "title": "Dune",
                        "authors": {"name": "Frank"},
                    }
                ]
            )
        )

        rows = builder.select(
            Novels.title, Novels.author.select([Authors.name])
        ).execute()
        ((title, author),) = rows

        assert title == "Dune"
        assert isinstance(author, PartialRow)
        assert author[Authors.name] == "Frank"
        assert builder.recording.only_request.table is Novels.__table__

    def test_columns_read_the_count_of_embedded_rows(self) -> None:
        builder = RecordingClient(
            TableResult(
                data=[{"name": "Frank", "novels": [], "novels(count)": [{"count": 3}]}]
            )
        )

        ((name, novels, count),) = builder.select(
            Authors.name, Authors.novels.select(), Authors.novels.count()
        ).execute()

        assert (name, novels, count) == ("Frank", [], 3)

    def test_single_reads_one_tuple(self) -> None:
        builder, executor = books(TableResult(data={"id": 1, "title": "Dune"}))

        row = (
            builder.select(Books.id, Books.title)
            .where(Books.id == 1)
            .single()
            .execute()
        )

        assert executor.only_request.shape is ResultShape.SINGLE
        assert row == (1, "Dune")

    def test_columns_keep_their_order_and_embeds_stay_distinct(self) -> None:
        builder, executor = books()

        builder.select(Books.title, Books.id).execute()

        assert executor.only_request.columns == (Books.title, Books.id)
        with pytest.raises(ValueError, match="embedded twice"):
            builder.select(Novels.author.select(), Novels.author.select())

    def test_a_projection_reads_its_columns(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 1, "title": "Dune"}]))

        cards = builder.select(BookCard).where(Books.id == 1).execute()

        assert executor.only_request == request(
            TableOperation.SELECT,
            columns=(Books.id, Books.title),
            filter=Books.id == 1,
        )
        assert cards == [BookCard(id=1, title="Dune")]

    def test_a_projection_without_a_table_is_rejected(self) -> None:
        builder, _ = books()
        untabled: Any = Untabled

        with pytest.raises(TypeError, match="must give its table to Projection"):
            builder.select(untabled)

    def test_columns_of_two_tables_are_rejected(self) -> None:
        builder, _ = books()
        title: Any = Novels.title

        with pytest.raises(TypeError, match="reads one table, not Books, Novels"):
            builder.select(Books.id, title)

    def test_columns_of_no_table_are_rejected(self) -> None:
        builder, _ = books()

        with pytest.raises(TypeError, match="needs a column declared on a Table"):
            builder.select(Column("id"), DerivedExpression.count_all())

    def test_columns_of_a_class_that_is_no_table_are_rejected(self) -> None:
        class Loose:
            id = Column[BooksRow, int]("id")

        builder, _ = books()

        with pytest.raises(TypeError, match="needs columns of a Table subclass"):
            builder.select(Loose.id)

    @pytest.mark.parametrize("entry", ["id", BooksRow, 1])
    def test_what_is_no_entry_is_rejected(self, entry: Any) -> None:
        builder, _ = books()

        with pytest.raises(TypeError, match="select\\(\\) takes a Table subclass"):
            builder.select(entry)

    def test_a_projection_next_to_columns_is_rejected(self) -> None:
        builder, _ = books()
        entries: Any = (BookCard, Books.id)

        with pytest.raises(TypeError, match="select\\(\\) takes a Table subclass"):
            builder.select(*entries)

    def test_where_combines_with_and(self) -> None:
        builder, executor = books()

        builder.select(Books).where(Books.id.gt(1)).where(Books.title.eq("x")).execute()

        assert executor.only_request.filter == Books.id.gt(1) & Books.title.eq("x")

    def test_order_appends(self) -> None:
        builder, executor = books()

        builder.select(Books).order(Books.title.desc()).order(Books.id).execute()

        assert executor.only_request.orderings == (Books.title.desc(), Books.id)

    def test_limit_and_range(self) -> None:
        builder, executor = books()

        builder.select(Books).limit(5).execute()
        builder.select(Books).range(10, 19).execute()

        assert executor.requests[0].limit == 5
        assert executor.requests[0].offset is None
        assert executor.requests[1].offset == 10
        assert executor.requests[1].limit == 10

    def test_range_rejects_an_end_before_its_start(self) -> None:
        builder, _ = books()

        with pytest.raises(
            ValueError, match="range\\(\\) needs end \\(1\\) to be at least"
        ):
            builder.select(Books).range(2, 1)

    def test_the_flags_of_a_request(self) -> None:
        builder, executor = books()

        builder.select(Books).strip_nulls().dry_run().max_affected(3).execute()

        assert executor.only_request == request(
            TableOperation.SELECT, strip_nulls=True, dry_run=True, max_affected=3
        )

    def test_the_options_of_a_request(self) -> None:
        builder, executor = books()
        builder.select(Books).retry(True).request_timeout(2.5).execute()
        builder.select(Books).retry(False).execute()

        assert executor.requests[0].options == RequestOptions(retry=True, timeout=2.5)
        assert executor.requests[1].options == RequestOptions(retry=False)

    def test_an_invalid_timeout_is_rejected(self) -> None:
        builder, _ = books()

        with pytest.raises(ValueError, match="timeout"):
            builder.select(Books).request_timeout(-1)


class TestShapes:
    def test_single_decodes_the_one_row(self) -> None:
        builder, executor = books(TableResult(data=DUNE))

        row = builder.select(Books).where(Books.id.eq(1)).single().execute()

        assert executor.only_request.shape is ResultShape.SINGLE
        assert row == BooksRow.model_validate(DUNE)

    def test_maybe_single_decodes_the_row_or_none(self) -> None:
        builder, executor = books(TableResult(data=DUNE))
        assert builder.select(
            Books
        ).maybe_single().execute() == BooksRow.model_validate(DUNE)
        assert executor.only_request.shape is ResultShape.MAYBE_SINGLE

        builder, _ = books(TableResult(data=None))
        assert builder.select(Books).maybe_single().execute() is None

    def test_scalars_resolves_to_the_values(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 1}, {"id": 2}]))

        ids = builder.select(Books.id).scalars().where(Books.id > 0).execute()

        assert executor.only_request == request(
            TableOperation.SELECT, columns=(Books.id,), filter=Books.id > 0
        )
        assert ids == [1, 2]

    def test_scalars_only_changes_the_decoding(self) -> None:
        query = books()[0].select(Books.title).where(Books.id > 0).order(Books.title)

        assert query.scalars().request == query.request

    def test_scalars_composes_with_single_and_count(self) -> None:
        builder, executor = books(TableResult(data={"pages.sum()": 886}, count=1))

        response = (
            builder.select(Books.pages.sum()).scalars().single().count().execute()
        )

        assert executor.only_request.shape is ResultShape.SINGLE
        assert response == CountedResponse(886, 1)

    def test_scalars_after_maybe_single_resolves_to_none(self) -> None:
        builder, _ = books(TableResult(data=None))

        assert builder.select(Books.id).scalars().maybe_single().execute() is None

    def test_scalars_after_returning(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 9}]))

        ids = (
            builder.insert(Books)
            .values({"title": "x"})
            .returning(Books.id)
            .scalars()
            .execute()
        )

        assert executor.only_request.returning is True
        assert ids == [9]

    def test_scalars_reads_an_embed(self) -> None:
        builder = RecordingClient(TableResult(data=[{"novels(count)": [{"count": 3}]}]))

        counts = builder.select(Authors.novels.count()).scalars().execute()

        assert counts == [3]

    def test_scalars_rejects_what_does_not_read_one_entry(self) -> None:
        client, executor = books()
        queries: list[TypedTransformBuilder[TableExecutor, Any, Any]] = [
            client.select(Books),
            client.select(BookCard),
            client.select(Books.id, Books.title),
            client.select(Books.id).single(),
            client.select(Books.id).scalars(),
            client.insert(Books).values({"title": "x"}),
            client.insert(Books).values({"title": "x"}).returning(),
        ]

        for query in queries:
            with pytest.raises(TypeError, match="scalars\\(\\) applies to"):
                query.scalars()
        assert executor.requests == []

    def test_count_adds_the_count_to_the_data(self) -> None:
        builder, executor = books()

        response = builder.select(Books).count().execute()

        assert executor.only_request.count is CountMethod.exact
        assert response == CountedResponse(
            [BooksRow.model_validate(DUNE), BooksRow.model_validate(EMMA)], 7
        )

    def test_count_keeps_the_shape_it_follows(self) -> None:
        builder, executor = books(TableResult(data=DUNE, count=1))

        response = builder.select(Books).single().count(CountMethod.planned).execute()

        assert executor.only_request.count is CountMethod.planned
        assert executor.only_request.shape is ResultShape.SINGLE
        assert response == CountedResponse(BooksRow.model_validate(DUNE), 1)

    def test_head_after_count_resolves_to_the_count(self) -> None:
        builder, executor = books(TableResult(count=3))

        count = (
            builder.select(Books)
            .where(Books.id > 1)
            .count(CountMethod.estimated)
            .head()
            .execute()
        )

        assert executor.only_request == request(
            TableOperation.SELECT,
            count=CountMethod.estimated,
            shape=ResultShape.HEAD,
            filter=Books.id > 1,
        )
        assert count == 3

    def test_a_missing_count_raises(self) -> None:
        builder, _ = books(TableResult(data=[]))

        with pytest.raises(ValueError, match="returned no count"):
            builder.select(Books).count().head().execute()

    def test_head_after_count_rejects_a_write(self) -> None:
        builder, _ = books()

        with pytest.raises(
            ValueError, match="head\\(\\) applies to a select, not to the delete"
        ):
            builder.delete(Books).all().count().head()

    def test_head_resolves_to_nothing(self) -> None:
        builder, executor = books(TableResult())

        assert builder.select(Books).where(Books.id.eq(1)).head().execute() is None
        assert executor.only_request.shape is ResultShape.HEAD

    def test_head_rejects_a_write(self) -> None:
        builder, _ = books()

        with pytest.raises(
            ValueError, match="head\\(\\) applies to a select, not to the insert"
        ):
            builder.insert(Books).values({"title": "x"}).head()

    def test_csv_resolves_to_the_text(self) -> None:
        builder, executor = books(TableResult(data="id,title\n1,Dune\n"))

        text = builder.select(Books).csv().order(Books.id).execute()

        assert executor.only_request.shape is ResultShape.CSV
        assert executor.only_request.orderings == (Books.id,)
        assert text == "id,title\n1,Dune\n"

    def test_a_result_that_is_not_text_raises(self) -> None:
        builder, _ = books(TableResult(data=[]))

        with pytest.raises(ValidationError):
            builder.select(Books).csv().execute()

    def test_explain_resolves_to_the_plan(self) -> None:
        builder, executor = books(TableResult(data="Seq Scan"))
        assert (
            builder.select(Books).explain(analyze=True, wal=True).execute()
            == "Seq Scan"
        )
        assert executor.only_request.shape is ResultShape.EXPLAIN
        assert executor.only_request.explain == ExplainOptions(analyze=True, wal=True)

        builder, executor = books(TableResult(data=[{"Plan": {}}]))
        assert builder.select(Books).explain(format="json").execute() == [{"Plan": {}}]
        assert executor.only_request.explain == ExplainOptions(format="json")

        builder, executor = books(TableResult(data="Insert on books"))
        assert (
            builder.insert(Books).values({"title": "x"}).explain().execute()
            == "Insert on books"
        )
        assert executor.only_request.returning is False

    def test_geojson_resolves_to_the_collection(self) -> None:
        collection = {"type": "FeatureCollection", "features": []}
        builder, executor = books(TableResult(data=collection))

        assert builder.select(Books).geojson().execute() == collection
        assert executor.only_request.shape is ResultShape.GEOJSON


class Cover(BaseModel):
    data: bytes


class Insert(BaseModel):
    title: str
    published_on: date | None = None


class TicketsRow(BaseModel):
    victory_road: Annotated[str, Field(alias="victory road")]


class TicketsInsert(TypedDict):
    victory_road: Annotated[str, Field(alias="victory road")]
    day: NotRequired[date]


class TicketsUpdate(TypedDict, total=False):
    victory_road: Annotated[str, Field(alias="victory road")]


class Tickets(Table[TicketsRow, TicketsInsert, TicketsUpdate]):
    __tablename__ = "tickets"


class TestWrites:
    def test_insert_sends_one_row_silently(self) -> None:
        builder, executor = books(TableResult())

        assert (
            builder.insert(Books)
            .values({"title": "x", "published_on": date(2020, 1, 2)})
            .execute()
            is None
        )

        assert executor.only_request == request(
            TableOperation.INSERT,
            payload={"title": "x", "published_on": "2020-01-02"},
            shape=ResultShape.NONE,
        )

    def test_insert_sends_several_rows_as_a_list(self) -> None:
        builder, executor = books(TableResult())
        more: list[BooksInsert] = [{"title": "z"}]

        builder.insert(Books).values(
            {"title": "x"}, {"title": "y", "pages": 2}
        ).execute()
        builder.insert(Books).values(*more).execute()
        builder.insert(Books).values().execute()

        assert [request.payload for request in executor.requests] == [
            [{"title": "x"}, {"title": "y", "pages": 2}],
            {"title": "z"},
            [],
        ]

    def test_insert_serializes_a_model_as_pydantic_does(self) -> None:
        _, executor = books(TableResult())
        table = TableDefinition[dict[str, Any], Any, Any]("books", dict)
        legacy = TypedInsertBuilder(table, executor)

        legacy.values(Insert(title="x")).execute()
        legacy.values(
            Insert(title="y", published_on=date(2020, 1, 2)), Insert(title="z")
        ).execute()

        assert executor.requests[0].payload == {"title": "x", "published_on": None}
        assert executor.requests[1].payload == [
            {"title": "y", "published_on": "2020-01-02"},
            {"title": "z", "published_on": None},
        ]

    def test_insert_sends_bytes_as_hex_for_bytea(self) -> None:
        _, executor = books(TableResult())
        table = TableDefinition[dict[str, Any], Any, Any]("books", dict)
        legacy = TypedInsertBuilder(table, executor)

        legacy.values({"cover": b"\x00\xff"}).execute()
        legacy.values({"cover": bytearray(b"ab")}, {"cover": None}).execute()
        TypedUpdateBuilder(table, executor).values(
            {"cover": memoryview(b"ab")}
        ).all().execute()
        legacy.values(Cover(data=b"\x00\xff")).execute()

        assert executor.requests[0].payload == {"cover": "\\x00ff"}
        assert executor.requests[1].payload == [{"cover": "\\x6162"}, {"cover": None}]
        assert executor.requests[2].payload == {"cover": "\\x6162"}
        assert executor.requests[3].payload == {"data": "\\x00ff"}

    @pytest.mark.parametrize(
        "rows",
        [("title",), (7,), ([1],), ([{"title": "x"}],), ({"title": "x"}, "y")],
        ids=["text", "number", "list", "list of rows", "second row"],
    )
    def test_insert_rejects_what_is_not_a_row(self, rows: tuple[Any, ...]) -> None:
        insert, _ = untyped_books()

        with pytest.raises(TypeError, match="insert\\(\\) takes a mapping"):
            insert.values(*rows)

    def test_insert_rejects_a_row_it_cannot_serialize(self) -> None:
        insert, _ = untyped_books()

        with pytest.raises(TypeError, match="insert\\(\\) takes a mapping"):
            insert.values(object())

    @pytest.mark.parametrize(
        ("rows", "location"),
        [
            (("title",), ()),
            ((7,), ()),
            (({"pages": 1},), ("title",)),
            (({"title": 1},), ("title",)),
            (({"title": "x", "author": "y"},), ("author",)),
            (({"title": "x"}, {"title": "y", "pages": "many"}), (1, "pages")),
            (({"title": "x"}, {"titel": "y"}), (1, "title")),
            (([{"title": "x"}],), ()),
        ],
        ids=[
            "text",
            "number",
            "missing",
            "wrong type",
            "unknown",
            "second row",
            "second row missing",
            "list of rows",
        ],
    )
    def test_insert_rejects_a_row_the_insert_type_does_not_validate(
        self, rows: tuple[Any, ...], location: tuple[int | str, ...]
    ) -> None:
        builder, executor = books()

        with pytest.raises(ValidationError) as raised:
            builder.insert(Books).values(*rows)

        assert raised.value.errors()[0]["loc"] == location
        assert executor.requests == []

    def test_upsert_rejects_a_row_the_insert_type_does_not_validate(self) -> None:
        builder, _ = books()
        rows: Any = [{"title": "x"}, {"title": 1}]

        with pytest.raises(ValidationError, match="title"):
            builder.insert(Books).values(*rows).on_conflict_do_update()

    def test_insert_keeps_left_out_columns_out_and_sends_none_as_null(self) -> None:
        builder, executor = books(TableResult())

        builder.insert(Books).values(
            {"title": "x", "isbn": None}, {"title": "y"}
        ).execute()

        assert executor.only_request.payload == [
            {"title": "x", "isbn": None},
            {"title": "y"},
        ]

    def test_insert_leaves_the_unset_fields_of_a_model_type_out(self) -> None:
        executor = Recording(TableResult())
        table = TableDefinition("books", BooksRow, insert_type=Insert)
        builder = TypedInsertBuilder(table, executor)
        mapping: Any = {"title": "x"}

        builder.values(mapping).execute()
        builder.values(Insert(title="y", published_on=None)).execute()

        assert [request.payload for request in executor.requests] == [
            {"title": "x"},
            {"title": "y", "published_on": None},
        ]

    def test_writes_send_an_aliased_key_under_its_column_name(self) -> None:
        executor = Recording(TableResult())
        tickets = TypedInsertBuilder(Tickets.__table__, executor)

        tickets.values({"victory_road": "x", "day": date(2020, 1, 2)}).execute()
        by_column_name: Any = {"victory road": "y"}
        tickets.values(by_column_name, {"victory_road": "v"}).execute()
        tickets.values({"victory_road": "z"}).on_conflict_do_update().execute()
        TypedUpdateBuilder(Tickets.__table__, executor).values(
            {"victory_road": "w"}
        ).all().execute()

        assert [request.payload for request in executor.requests] == [
            {"victory road": "x", "day": "2020-01-02"},
            [{"victory road": "y"}, {"victory road": "v"}],
            {"victory road": "z"},
            {"victory road": "w"},
        ]

    def test_insert_returns_the_rows_with_returning(self) -> None:
        builder, executor = books()

        rows = builder.insert(Books).values({"title": "x"}).returning().execute()

        assert executor.only_request == request(
            TableOperation.INSERT, payload={"title": "x"}, returning=True
        )
        assert rows == [BooksRow.model_validate(DUNE), BooksRow.model_validate(EMMA)]

    def test_insert_returns_some_columns_as_tuples(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 9}]))

        rows = (
            builder.insert(Books).values({"title": "x"}).returning(Books.id).execute()
        )

        assert executor.only_request == request(
            TableOperation.INSERT,
            payload={"title": "x"},
            returning=True,
            columns=(Books.id,),
        )
        assert rows == [(9,)]

    def test_insert_returns_one_row_with_returning_and_single(self) -> None:
        builder, executor = books(TableResult(data=DUNE))

        row = (
            builder.insert(Books)
            .values({"title": "x"})
            .returning()
            .single()
            .dry_run()
            .execute()
        )

        assert executor.only_request.shape is ResultShape.SINGLE
        assert executor.only_request.dry_run is True
        assert row == BooksRow.model_validate(DUNE)

    def test_on_conflict_do_update_upserts(self) -> None:
        builder, executor = books(TableResult())

        builder.insert(Books).values({"title": "x"}).on_conflict_do_update().execute()
        builder.insert(Books).values(
            {"title": "x"}, {"title": "y"}
        ).on_conflict_do_update(Books.isbn, Books.title).execute()

        assert executor.requests[0] == request(
            TableOperation.UPSERT, payload={"title": "x"}, shape=ResultShape.NONE
        )
        assert executor.requests[1] == request(
            TableOperation.UPSERT,
            payload=[{"title": "x"}, {"title": "y"}],
            shape=ResultShape.NONE,
            on_conflict=(Books.isbn, Books.title),
        )

    def test_on_conflict_do_nothing_skips_duplicates(self) -> None:
        builder, executor = books(TableResult())

        builder.insert(Books).values({"title": "x"}).on_conflict_do_nothing().execute()
        builder.insert(Books).values({"title": "x"}).on_conflict_do_nothing(
            Books.isbn
        ).execute()

        assert executor.requests[0] == request(
            TableOperation.UPSERT,
            payload={"title": "x"},
            shape=ResultShape.NONE,
            ignore_duplicates=True,
        )
        assert executor.requests[1] == request(
            TableOperation.UPSERT,
            payload={"title": "x"},
            shape=ResultShape.NONE,
            on_conflict=(Books.isbn,),
            ignore_duplicates=True,
        )

    def test_an_upsert_keeps_what_was_set_before_it_and_returns_rows(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 1, "title": "x"}]))
        values = builder.insert(Books).values({"title": "x"})

        assert isinstance(values, TypedInsertValuesBuilder)
        rows = (
            values.dry_run()
            .on_conflict_do_update(Books.id)
            .returning(Books.id, Books.title)
            .execute()
        )

        assert executor.only_request == request(
            TableOperation.UPSERT,
            payload={"title": "x"},
            on_conflict=(Books.id,),
            dry_run=True,
            returning=True,
            columns=(Books.id, Books.title),
        )
        assert rows == [(1, "x")]

    def test_returning_a_projection_decodes_into_it(self) -> None:
        builder, executor = books(TableResult(data=[{"id": 1, "title": "x"}]))

        cards = builder.delete(Books).where(Books.id == 1).returning(BookCard).execute()

        assert executor.only_request == request(
            TableOperation.DELETE,
            filter=Books.id == 1,
            returning=True,
            columns=(Books.id, Books.title),
        )
        assert cards == [BookCard(id=1, title="x")]

    def test_returning_rejects_a_projection_of_another_table(self) -> None:
        builder, _ = books()
        model: Any = AuthorName

        with pytest.raises(TypeError, match="not of Authors"):
            builder.delete(Books).all().returning(model)

    def test_returning_rejects_a_column_of_another_table(self) -> None:
        builder, _ = books()
        column: Any = Authors.id

        with pytest.raises(TypeError, match="not of Authors"):
            builder.delete(Books).all().returning(Books.id, column)

    def test_returning_rejects_what_is_no_entry(self) -> None:
        builder, _ = books()
        entry: Any = BooksRow

        with pytest.raises(TypeError, match="takes a Table subclass"):
            builder.delete(Books).all().returning(entry)

    def test_update_needs_where_or_all(self) -> None:
        builder, executor = books(TableResult())
        mutation = builder.update(Books).values({"title": "x"})

        unfiltered: Any = mutation

        assert isinstance(mutation, TypedMutationBuilder)
        with pytest.raises(TypeError, match=r"needs where\(\) or all\(\)"):
            unfiltered.execute()
        assert mutation.where(Books.id.eq(1)).execute() is None
        assert mutation.all().execute() is None

        assert executor.requests[0] == request(
            TableOperation.UPDATE,
            payload={"title": "x"},
            shape=ResultShape.NONE,
            filter=Books.id.eq(1),
        )
        assert executor.requests[1] == request(
            TableOperation.UPDATE, payload={"title": "x"}, shape=ResultShape.NONE
        )

    @pytest.mark.parametrize("values", [[{"title": "x"}], object()])
    def test_update_rejects_what_is_not_a_row(self, values: Any) -> None:
        _, update = untyped_books()

        with pytest.raises(TypeError, match="update\\(\\) takes a mapping"):
            update.values(values)

    @pytest.mark.parametrize(
        ("values", "location"),
        [
            ([{"title": "x"}], ()),
            ({"title": 1}, ("title",)),
            ({"titel": "x"}, ("titel",)),
        ],
        ids=["list", "wrong type", "unknown"],
    )
    def test_update_rejects_values_the_update_type_does_not_validate(
        self, values: Any, location: tuple[str, ...]
    ) -> None:
        builder, _ = books()

        with pytest.raises(ValidationError) as raised:
            builder.update(Books).values(values)

        assert raised.value.errors()[0]["loc"] == location

    def test_update_sends_none_as_null(self) -> None:
        builder, executor = books(TableResult())

        builder.update(Books).values({"isbn": None}).all().execute()

        assert executor.only_request.payload == {"isbn": None}

    def test_update_returns_the_rows_with_returning(self) -> None:
        builder, executor = books()

        rows = (
            builder.update(Books)
            .values({"title": "x"})
            .where(Books.id.eq(1))
            .max_affected(1)
            .returning()
            .execute()
        )

        assert executor.only_request == request(
            TableOperation.UPDATE,
            payload={"title": "x"},
            filter=Books.id.eq(1),
            max_affected=1,
            returning=True,
        )
        assert len(rows) == 2

    def test_delete_needs_where_or_all(self) -> None:
        builder, executor = books(TableResult())
        unfiltered: Any = builder.delete(Books)

        with pytest.raises(TypeError, match=r"needs where\(\) or all\(\)"):
            unfiltered.execute()
        assert builder.delete(Books).where(Books.id.eq(1)).execute() is None
        assert builder.delete(Books).all().max_affected(10).execute() is None

        assert executor.requests[0] == request(
            TableOperation.DELETE, shape=ResultShape.NONE, filter=Books.id.eq(1)
        )
        assert executor.requests[1] == request(
            TableOperation.DELETE, shape=ResultShape.NONE, max_affected=10
        )

    def test_delete_counts_the_rows_it_affected(self) -> None:
        builder, executor = books(TableResult(count=4))

        response = builder.delete(Books).all().count().execute()

        assert executor.only_request.count is CountMethod.exact
        assert response == CountedResponse(None, 4)


class TestValue:
    def test_every_step_returns_a_new_builder(self) -> None:
        builder, _ = books()
        query = builder.select(Books)

        filtered = query.where(Books.id.eq(1))
        ordered = filtered.order(Books.id)

        assert query.request.filter is None
        assert filtered.request.filter == Books.id.eq(1)
        assert filtered.request.orderings == ()
        assert ordered.request.orderings == (Books.id,)
        assert isinstance(query, TypedFilterBuilder)
        assert isinstance(ordered, TypedFilterBuilder)
        assert isinstance(query.single(), TypedTransformBuilder)
        assert isinstance(query.head(), TypedBuilder)
        assert isinstance(query.count(), TypedCountedBuilder)
        assert isinstance(query.count().head(), TypedBuilder)

    def test_builders_are_immutable(self) -> None:
        builder, _ = books()
        query = builder.select(Books)

        with pytest.raises(FrozenInstanceError):
            query.request = query.request  # pyrefly: ignore[read-only]
        with pytest.raises(FrozenInstanceError):
            builder.insert(Books).table = Books.__table__  # pyrefly: ignore[read-only]

    def test_builders_with_the_same_request_are_equal(self) -> None:
        builder, _ = books()

        assert builder.select(Books).where(Books.id.eq(1)) == builder.select(
            Books
        ).where(Books.id.eq(1))
        assert builder.select(Books) != builder.select(Books).where(Books.id.eq(1))


@dataclass
class Transport:
    content: bytes = b"[]"
    seen: list[HttpxRequest] = field(default_factory=list)

    def handler(self, request: HttpxRequest) -> HttpxResponse:
        self.seen.append(request)
        return HttpxResponse(200, content=self.content)


class TestExecute:
    def test_a_sync_executor_resolves_at_once(self) -> None:
        builder, _ = books()

        assert isinstance(builder.select(Books).execute(), list)

    async def test_an_async_executor_resolves_when_awaited(self) -> None:
        builder = AsyncRecordingClient(ROWS)
        executor = builder.recording

        pending = builder.select(Books).where(Books.id.eq(1)).execute()

        assert isinstance(pending, Awaitable)
        assert await pending == [
            BooksRow.model_validate(DUNE),
            BooksRow.model_validate(EMMA),
        ]
        assert executor.requests == [
            request(TableOperation.SELECT, filter=Books.id.eq(1))
        ]

    def test_the_sync_client_sends_the_rendered_request(self) -> None:
        transport = Transport(
            content=b'[{"id": 1, "title": "Dune", "pages": 1, "tags": []}]'
        )
        client = SyncPostgrestClient(
            REST_URL,
            http_session=HttpxSession(
                client=Client(transport=MockTransport(transport.handler))
            ),
        )

        rows = client.select(Books).where(Books.id.eq(1)).execute()

        (sent,) = transport.seen
        assert sent.url.path == "/rest/v1/books"
        assert sorted(sent.url.params.multi_items()) == [
            ("id", "eq.1"),
            ("select", "*"),
        ]
        assert "features=typed-api" in sent.headers["X-Client-Info"]
        assert rows == [BooksRow(id=1, title="Dune", pages=1, tags=[])]

    async def test_the_async_client_sends_the_rendered_request(self) -> None:
        transport = Transport(
            content=b'{"id": 1, "title": "Dune", "pages": 1, "tags": []}'
        )
        client = AsyncPostgrestClient(
            REST_URL,
            http_session=AsyncHttpxSession(
                client=AsyncClient(transport=MockTransport(transport.handler))
            ),
        )

        row = await client.select(Books).single().execute()

        (sent,) = transport.seen
        assert sent.headers["Accept"] == "application/vnd.pgrst.object+json"
        assert row == BooksRow(id=1, title="Dune", pages=1, tags=[])


async def test_the_executor_protocols_fit_the_fakes() -> None:
    sync_executor: TableExecutor = Recording()
    async_executor: AsyncTableExecutor = AsyncRecording()

    assert isinstance(
        sync_executor.execute(request(TableOperation.SELECT)), TableResult
    )
    pending = async_executor.execute(request(TableOperation.SELECT))
    assert isinstance(pending, Awaitable)
    assert isinstance(await pending, TableResult)
