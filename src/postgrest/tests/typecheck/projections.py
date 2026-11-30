"""Projection models as the type checkers see them.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line. The pyrefly check of the package excludes this directory.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any, assert_type

from httpx import AsyncClient, Client
from pydantic import BaseModel
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncPostgrestClient,
    Column,
    Projection,
    SyncPostgrestClient,
    Table,
    ToOneRelation,
)


class BooksRow:
    pass


class AuthorsRow:
    pass


class Authors(Table[AuthorsRow, Any, Any]):
    __tablename__ = "authors"
    name = Column[AuthorsRow, str]("name")


class Books(Table[BooksRow, Any, Any]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    author = ToOneRelation[BooksRow, AuthorsRow](
        "authors", AuthorsRow, target_table=lambda: Authors
    )
    __relations__ = (author,)


class AuthorName(BaseModel):
    name: str


class BookCard(Projection[Books]):
    id: int
    title: str
    author: AuthorName


class AuthorCard(Projection[Authors]):
    name: str


class Untabled(BaseModel):
    id: int


class NotAModel:
    pass


sync_client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)
assert_type(sync_client.select(BookCard).execute(), list[BookCard])
assert_type(sync_client.select(BookCard).single().execute(), BookCard)
assert_type(sync_client.select(BookCard).maybe_single().execute(), BookCard | None)
assert_type(
    sync_client.select(BookCard).where(Books.id == 1).order(Books.title).execute(),
    list[BookCard],
)
assert_type(
    sync_client.insert(Books)
    .values({"title": "Dune"})
    .returning(BookCard)
    .single()
    .execute(),
    BookCard,
)
assert_type(
    async_client.select(BookCard).execute(),
    Awaitable[list[BookCard]],
)
assert_type(sync_client.select(BookCard).count().head().execute(), int)
for card in sync_client.select(BookCard).execute():
    assert_type(card.author.name, str)

sync_client.select(BookCard).scalars()  # error:
sync_client.select(NotAModel)  # error:
sync_client.select(Untabled)  # error:
sync_client.select(BookCard, Books.id)  # error:
sync_client.select(BookCard).where(Authors.name.eq("Frank"))  # error:
sync_client.insert(Books).values({"title": "Dune"}).returning(AuthorCard)  # error:
