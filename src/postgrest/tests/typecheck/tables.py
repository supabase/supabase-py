"""The table definition, the request value and the executors as the type
checkers see them.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line. The pyrefly check of the package excludes this directory.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Never, NotRequired, TypedDict

from httpx import AsyncClient, Client
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncHttpTableExecutor,
    AsyncPostgrestClient,
    AsyncTableExecutor,
    Column,
    ComputedField,
    HttpTableExecutor,
    NullableColumn,
    SyncPostgrestClient,
    Table,
    TableDefinition,
    TableExecutor,
    TableOperation,
    TableRequest,
    TableResult,
)


class BooksRow:
    pass


class BooksInsert(TypedDict):
    id: NotRequired[int]
    title: str


class BooksUpdate(TypedDict):
    title: NotRequired[str]


class AuthorsRow:
    pass


class Books(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    published_on = NullableColumn[BooksRow, datetime]("published_on")
    full_title = ComputedField[BooksRow, str]("full_title")
    __primary_key__ = (id,)
    __computed_fields__ = (full_title,)
    __schema__ = "public"


class Authors:
    id = Column[AuthorsRow, int]("id")
    full_name = ComputedField[AuthorsRow, str]("full_name")


class View(Table[BooksRow, Never, Never]):
    __tablename__ = "books_view"


class ForeignKey(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    __primary_key__ = (Authors.id,)  # error:


class NullableKey(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    published_on = NullableColumn[BooksRow, datetime]("published_on")
    __primary_key__ = (published_on,)  # error:


class ForeignField(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    __computed_fields__ = (Authors.full_name,)  # error:


class WrongSchema(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    __schema__ = 1  # error:


definition: TableDefinition[BooksRow, BooksInsert, BooksUpdate] = Books.__table__
not_the_insert: TableDefinition[BooksRow, BooksUpdate] = Books.__table__  # error:
view_definition: TableDefinition[BooksRow, Never, Never] = View.__table__
decoded: BooksRow = Books.__table__.decode_row({"id": 1})
not_decoded_as: AuthorsRow = Books.__table__.decode_row({"id": 1})  # error:

inferred = TableDefinition(
    "books", BooksRow, insert_type=BooksInsert, update_type=BooksUpdate
)
inferred_insert: TableDefinition[BooksRow, BooksInsert, BooksUpdate] = inferred
not_inferred_as: TableDefinition[BooksRow, BooksUpdate] = inferred  # error:
wrong_row = TableDefinition[BooksRow]("books", AuthorsRow)  # error:

select = TableRequest(
    table=Books.__table__,
    operation=TableOperation.SELECT,
    columns=(Books.id, Books.full_title),
    filter=Books.id.gt(1) & ~Books.published_on.is_null(),
    orderings=(Books.title.desc(), Books.id),
    on_conflict=(Books.title, Books.published_on),
)
call = TableRequest(
    table=View.__table__, operation=TableOperation.RPC, payload={"query": "x"}
)

sync_client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)

sync_executor: TableExecutor = HttpTableExecutor(sync_client)
async_executor: AsyncTableExecutor = AsyncHttpTableExecutor(async_client)
result: TableResult = sync_executor.execute(select)

not_sync: TableExecutor = AsyncHttpTableExecutor(async_client)  # error:
not_async: AsyncTableExecutor = HttpTableExecutor(sync_client)  # error:
wrong_client = HttpTableExecutor(async_client)  # error:


@dataclass
class Logging:
    inner: TableExecutor

    def execute(self, request: TableRequest) -> TableResult:
        return self.inner.execute(request)


@dataclass
class AsyncLogging:
    inner: AsyncTableExecutor

    async def execute(self, request: TableRequest) -> TableResult:
        return await self.inner.execute(request)


wrapped: TableExecutor = Logging(HttpTableExecutor(sync_client))
wrapped_async: AsyncTableExecutor = AsyncLogging(AsyncHttpTableExecutor(async_client))
