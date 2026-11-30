from dataclasses import FrozenInstanceError, replace
from typing import Never, TypedDict

import pytest
from supabase_utils.http.retry import RetryPolicy

from postgrest import (
    Column,
    ComputedField,
    CountMethod,
    ExplainOptions,
    RequestOptions,
    ResultShape,
    Table,
    TableDefinition,
    TableOperation,
    TableRequest,
    TableResult,
)


class BookRow:
    pass


class Books(Table[BookRow]):
    __tablename__ = "books"
    id = Column[BookRow, int]("id")
    title = Column[BookRow, str]("title")
    full_title = ComputedField[BookRow, str]("full_title")
    __primary_key__ = (id,)
    __computed_fields__ = (full_title,)


class TestTable:
    def test_a_table_carries_its_name_row_type_and_keys(self) -> None:
        assert Books.__table__.name == "books"
        assert Books.__table__.row_type is BookRow
        assert Books.__table__.primary_key == (Books.id,)
        assert Books.__table__.computed_fields == (Books.full_title,)
        assert Books.__table__.schema is None

    def test_a_table_defaults_to_no_key_and_the_schema_of_the_client(self) -> None:
        table = TableDefinition("books", BookRow)

        assert table.primary_key == ()
        assert table.computed_fields == ()
        assert table.schema is None

    def test_a_table_may_carry_its_schema(self) -> None:
        assert TableDefinition("books", BookRow, schema="library").schema == "library"

    def test_a_table_is_a_value(self) -> None:
        declared_twice = TableDefinition(
            "books",
            BookRow,
            primary_key=(Books.id,),
            computed_fields=(Books.full_title,),
        )

        assert declared_twice == Books.__table__
        assert TableDefinition("books", BookRow) != TableDefinition("authors", BookRow)
        with pytest.raises(FrozenInstanceError):
            Books.__table__.name = "authors"  # pyrefly: ignore[read-only]


class BookInsert(TypedDict):
    title: str


class BookUpdate(TypedDict, total=False):
    title: str


class Settings(Table[BookRow, BookInsert, BookUpdate]):
    __tablename__ = "settings"
    name = Column[BookRow, str]("name")
    schema = Column[BookRow, str]("schema")
    primary_key = Column[BookRow, int]("primary_key")
    __primary_key__ = (primary_key,)
    __schema__ = "config"


class TestTableClass:
    def test_columns_may_share_the_names_of_the_configuration(self) -> None:
        assert (Settings.name.name, Settings.schema.name) == ("name", "schema")
        assert Settings.primary_key.name == "primary_key"
        assert Settings.__table__ == TableDefinition(
            "settings",
            BookRow,
            insert_type=BookInsert,
            update_type=BookUpdate,
            primary_key=(Settings.primary_key,),
            schema="config",
        )

    def test_a_view_and_an_untyped_table_send_writes_as_given(self) -> None:
        class View(Table[BookRow, Never, Never]):
            __tablename__ = "view"

        class Untyped(Table[BookRow]):
            __tablename__ = "untyped"

        assert (View.__table__.insert_type, View.__table__.update_type) == (None, None)
        assert Untyped.__table__.insert_type is None
        assert Untyped.__table__.update_type is None

    def test_a_subclass_inherits_the_types_of_its_table(self) -> None:
        class Archive(Settings):
            __tablename__ = "settings_archive"

        assert Archive.__table__.name == "settings_archive"
        assert Archive.__table__.row_type is BookRow
        assert Archive.__table__.insert_type is BookInsert
        assert Archive.__table__.primary_key == (Settings.primary_key,)

    def test_a_subclass_without_a_name_is_not_a_table(self) -> None:
        class Base(Table[BookRow]):
            pass

        with pytest.raises(AttributeError, match="declares no __tablename__"):
            _ = Base.__table__
        with pytest.raises(AttributeError, match="declares no __tablename__"):
            _ = Table.__table__

    def test_a_table_inherits_the_types_of_a_shared_base(self) -> None:
        class Library(Table[BookRow, BookInsert, BookUpdate]):
            __schema__ = "library"

        class LibraryBooks(Library):
            __tablename__ = "books"

        assert LibraryBooks.__table__.row_type is BookRow
        assert LibraryBooks.__table__.update_type is BookUpdate
        assert LibraryBooks.__table__.schema == "library"

    def test_a_type_given_as_a_string_is_refused(self) -> None:
        with pytest.raises(TypeError, match="as a string"):

            class Forward(Table["BookRow"]):
                __tablename__ = "forward"

    def test_a_table_must_give_its_row_type(self) -> None:
        with pytest.raises(TypeError, match=r"Table\[Row, Insert, Update\]"):

            class Unparameterized(Table):
                __tablename__ = "unparameterized"


class TestTableRequest:
    def test_a_request_defaults_to_every_column_of_every_row(self) -> None:
        request = TableRequest(table=Books.__table__, operation=TableOperation.SELECT)

        assert request.schema is None
        assert request.columns == ()
        assert request.filter is None
        assert request.orderings == ()
        assert request.limit is None
        assert request.offset is None
        assert request.shape is ResultShape.ROWS
        assert request.count is None
        assert request.payload is None
        assert request.read_only is False
        assert request.on_conflict is None
        assert request.ignore_duplicates is False
        assert request.returning is False
        assert request.max_affected is None
        assert request.strip_nulls is False
        assert request.dry_run is False
        assert request.explain is None
        assert request.options == RequestOptions()

    def test_a_changed_copy_leaves_the_request_as_it_was(self) -> None:
        request = TableRequest(
            table=Books.__table__,
            operation=TableOperation.SELECT,
            filter=Books.id.eq(1),
            orderings=(Books.title.desc(),),
        )

        limited = replace(request, limit=5, orderings=())

        assert limited.limit == 5
        assert limited.orderings == ()
        assert limited.filter == Books.id.eq(1)
        assert request.limit is None
        assert request.orderings == (Books.title.desc(),)
        with pytest.raises(FrozenInstanceError):
            request.limit = 5  # pyrefly: ignore[read-only]

    def test_requests_with_the_same_fields_are_equal(self) -> None:
        def request() -> TableRequest:
            return TableRequest(
                table=Books.__table__,
                operation=TableOperation.UPDATE,
                filter=Books.id.eq(1) & ~Books.title.eq("a"),
                payload={"title": "b"},
                count=CountMethod.exact,
                options=RequestOptions(headers={"X-Query": "q"}, timeout=3),
            )

        assert request() == request()
        assert request() != replace(request(), payload={"title": "c"})


class TestRequestOptions:
    def test_the_options_default_to_the_client(self) -> None:
        options = RequestOptions()

        assert options.headers == {}
        assert options.retry is None
        assert options.timeout is None

    def test_a_retry_policy_and_a_timeout_are_kept_as_given(self) -> None:
        policy = RetryPolicy(max_retries=1)
        options = RequestOptions(retry=policy, timeout=2.5)

        assert options.retry is policy
        assert options.timeout == 2.5
        assert RequestOptions(retry=False).retry is False

    @pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
    def test_a_timeout_must_be_a_positive_number_of_seconds(
        self, timeout: float
    ) -> None:
        with pytest.raises(ValueError, match="positive number of seconds"):
            RequestOptions(timeout=timeout)


class TestExplainOptions:
    def test_the_options_default_to_a_plain_text_plan(self) -> None:
        options = ExplainOptions()

        assert options == ExplainOptions(
            analyze=False,
            verbose=False,
            settings=False,
            buffers=False,
            wal=False,
            format="text",
        )


class TestTableResult:
    def test_a_result_defaults_to_no_data_and_no_count(self) -> None:
        assert TableResult() == TableResult(data=None, count=None)

    def test_a_result_holds_the_data_and_the_count(self) -> None:
        result = TableResult([{"id": 1}], 2)

        assert result.data == [{"id": 1}]
        assert result.count == 2
