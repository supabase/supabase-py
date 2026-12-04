from typing import TYPE_CHECKING, Any, TypedDict, assert_type

import httpx
import pytest
from httpx import AsyncClient as AsyncHttpxClient
from httpx import Client as SyncHttpxClient
from postgrest import (
    TypedBuilder,
    TypedFilterBuilder,
    TypedInsertBuilder,
    TypedMutationBuilder,
    TypedUpdateBuilder,
)
from pydantic import BaseModel

from supabase import (
    AsyncTableExecutor,
    Column,
    FunctionCall,
    PostgrestClientOptions,
    Projection,
    Table,
    TableExecutor,
)
from supabase.httpx import create_async_client, create_client

if TYPE_CHECKING:
    from collections.abc import Callable

URL = "https://example.supabase.co"
KEY = "header.payload.signature"
DUNE = {"id": 1, "title": "Dune"}


class BooksRow(BaseModel):
    id: int
    title: str


class BooksInsert(TypedDict):
    title: str


class BooksUpdate(TypedDict, total=False):
    title: str


class Books(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")


class BookTitle(Projection[Books]):
    title: str


class LibraryBooks(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    __schema__ = "library"


SEARCH_BOOKS = FunctionCall.rows("search_books", BooksRow, arguments={"q": "dune"})
COUNT_BOOKS = FunctionCall.value("count_books", int)


def transport(
    requests: list[httpx.Request], answer: object = (DUNE,)
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=answer)

    return httpx.MockTransport(handler)


def test_sync_select_queries_a_typed_table() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        builder = client.select(Books)
        assert_type(
            builder, TypedFilterBuilder[TableExecutor, BooksRow, list[BooksRow]]
        )
        books = builder.where(Books.id == 1).execute()
    assert_type(books, list[BooksRow])
    assert books == [BooksRow(id=1, title="Dune")]
    (request,) = requests
    assert request.method == "GET"
    assert request.url.path == "/rest/v1/books"
    assert request.url.params["id"] == "eq.1"
    assert request.headers["apikey"] == KEY


async def test_async_select_queries_a_typed_table() -> None:
    requests: list[httpx.Request] = []
    async with (
        AsyncHttpxClient(transport=transport(requests)) as http_client,
        await create_async_client(URL, KEY, http_session=http_client) as client,
    ):
        builder = client.select(Books)
        assert_type(
            builder, TypedFilterBuilder[AsyncTableExecutor, BooksRow, list[BooksRow]]
        )
        books = await builder.where(Books.id == 1).execute()
    assert_type(books, list[BooksRow])
    assert books == [BooksRow(id=1, title="Dune")]
    (request,) = requests
    assert request.url.path == "/rest/v1/books"
    assert request.url.params["id"] == "eq.1"


def test_select_of_columns_reads_tuples() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        rows = client.select(Books.id, Books.title).execute()
    assert_type(rows, list[tuple[int, str]])
    assert rows == [(1, "Dune")]
    (request,) = requests
    assert request.url.params["select"] == "id,title"


async def test_select_of_a_projection_decodes_into_it() -> None:
    requests: list[httpx.Request] = []
    async with (
        AsyncHttpxClient(transport=transport(requests)) as http_client,
        await create_async_client(URL, KEY, http_session=http_client) as client,
    ):
        titles = await client.select(BookTitle).execute()
    assert_type(titles, list[BookTitle])
    assert titles == [BookTitle(title="Dune")]
    (request,) = requests
    assert request.url.params["select"] == "title"


def test_sync_writes_take_the_types_of_the_table() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        insert = client.insert(Books)
        assert_type(insert, TypedInsertBuilder[TableExecutor, BooksRow, BooksInsert])
        update = client.update(Books)
        assert_type(update, TypedUpdateBuilder[TableExecutor, BooksRow, BooksUpdate])
        delete = client.delete(Books)
        assert_type(delete, TypedMutationBuilder[TableExecutor, BooksRow])
        inserted = insert.values({"title": "Dune"}).returning().execute()
        update.values({"title": "Emma"}).where(Books.id == 1).execute()
        delete.where(Books.id == 1).execute()
    assert inserted == [BooksRow(id=1, title="Dune")]
    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", "/rest/v1/books"),
        ("PATCH", "/rest/v1/books"),
        ("DELETE", "/rest/v1/books"),
    ]
    assert requests[0].read() == b'{"title":"Dune"}'
    assert requests[1].read() == b'{"title":"Emma"}'


async def test_async_writes_take_the_types_of_the_table() -> None:
    requests: list[httpx.Request] = []
    async with (
        AsyncHttpxClient(transport=transport(requests)) as http_client,
        await create_async_client(URL, KEY, http_session=http_client) as client,
    ):
        insert = client.insert(Books)
        assert_type(
            insert, TypedInsertBuilder[AsyncTableExecutor, BooksRow, BooksInsert]
        )
        assert_type(
            client.update(Books),
            TypedUpdateBuilder[AsyncTableExecutor, BooksRow, BooksUpdate],
        )
        assert_type(
            client.delete(Books), TypedMutationBuilder[AsyncTableExecutor, BooksRow]
        )
        await insert.values({"title": "Dune"}).on_conflict_do_nothing().execute()
    (request,) = requests
    assert request.method == "POST"
    assert "resolution=ignore-duplicates" in request.headers["Prefer"]


def test_select_of_a_table_with_a_schema_queries_that_schema() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        client.select(LibraryBooks).execute()
    (request,) = requests
    assert request.headers["Accept-Profile"] == "library"


def test_select_of_a_table_with_a_schema_overrides_the_schema_of_the_client() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(
            URL,
            KEY,
            http_session=http_client,
            postgrest=PostgrestClientOptions(schema="private"),
        )
        client.select(Books).execute()
        client.select(LibraryBooks).execute()
        client.schema("private").select(LibraryBooks).execute()
    assert [request.headers["Accept-Profile"] for request in requests] == [
        "private",
        "library",
        "library",
    ]


def test_table_of_a_name_returns_the_string_builder() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        response = client.table("books").select("*").execute()
    assert response.data == [DUNE]


def test_sync_rpc_calls_a_typed_function() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        builder = client.rpc(SEARCH_BOOKS)
        assert_type(
            builder, TypedFilterBuilder[TableExecutor, BooksRow, list[BooksRow]]
        )
        books = builder.where(Books.id.eq(1)).execute()
    assert_type(books, list[BooksRow])
    assert books == [BooksRow(id=1, title="Dune")]
    (request,) = requests
    assert request.method == "POST"
    assert request.url.path == "/rest/v1/rpc/search_books"
    assert request.url.params["id"] == "eq.1"
    assert request.read() == b'{"q":"dune"}'


async def test_async_rpc_calls_a_typed_function() -> None:
    requests: list[httpx.Request] = []
    async with (
        AsyncHttpxClient(transport=transport(requests, 3)) as http_client,
        await create_async_client(URL, KEY, http_session=http_client) as client,
    ):
        builder = client.rpc(COUNT_BOOKS)
        assert_type(builder, TypedBuilder[AsyncTableExecutor, int | None])
        count = await builder.execute()
    assert_type(count, int | None)
    assert count == 3
    (request,) = requests
    assert request.url.path == "/rest/v1/rpc/count_books"


def test_sync_rpc_calls_a_function_with_a_value() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=transport(requests, 3)) as http_client:
        client = create_client(URL, KEY, http_session=http_client)
        builder = client.rpc(COUNT_BOOKS)
        assert_type(builder, TypedBuilder[TableExecutor, int | None])
        count = builder.execute()
    assert_type(count, int | None)
    assert count == 3


async def test_async_rpc_calls_a_function_with_rows() -> None:
    requests: list[httpx.Request] = []
    async with (
        AsyncHttpxClient(transport=transport(requests)) as http_client,
        await create_async_client(URL, KEY, http_session=http_client) as client,
    ):
        builder = client.rpc(SEARCH_BOOKS)
        assert_type(
            builder, TypedFilterBuilder[AsyncTableExecutor, BooksRow, list[BooksRow]]
        )
        books = await builder.where(Books.id.eq(1)).execute()
    assert_type(books, list[BooksRow])
    assert books == [BooksRow(id=1, title="Dune")]
    (request,) = requests
    assert request.url.path == "/rest/v1/rpc/search_books"


@pytest.mark.parametrize(
    "options",
    [{"params": {"q": "dune"}}, {"head": True}, {"count": "exact"}, {"get": True}],
)
def test_rpc_of_a_function_call_rejects_the_options_of_a_name(
    options: dict[str, Any],
) -> None:
    with create_client(URL, KEY) as client:
        rpc: Callable[..., object] = client.rpc
        with pytest.raises(TypeError, match="takes no params"):
            rpc(SEARCH_BOOKS, **options)
