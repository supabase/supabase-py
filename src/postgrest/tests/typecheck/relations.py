"""Embedded relations and their scopes as the type checkers see them.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line. The pyrefly check of the package excludes this directory.
"""

from __future__ import annotations

from datetime import date
from typing import Any, assert_type

from httpx import AsyncClient, Client
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncPostgrestClient,
    AsyncTableExecutor,
    Column,
    Embed,
    EmbeddedCount,
    EmbeddedScope,
    Filter,
    NullableColumn,
    PartialRow,
    Relation,
    SyncPostgrestClient,
    Table,
    ToManyEmbed,
    ToManyRelation,
    ToOneEmbed,
    ToOneRelation,
    TypedFilterBuilder,
)


class AuthorsRow:
    pass


class BooksRow:
    pass


class ReviewsRow:
    pass


class Authors(Table[AuthorsRow, Any, Any]):
    __tablename__ = "authors"
    id = Column[AuthorsRow, int]("id")
    name = Column[AuthorsRow, str]("name")
    books = ToManyRelation[AuthorsRow, BooksRow]("books", BooksRow)


class Books(Table[BooksRow, Any, Any]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    published_on = NullableColumn[BooksRow, date]("published_on")
    author = ToOneRelation[BooksRow, AuthorsRow](
        "authors", AuthorsRow, constraint="books_author_id_fkey"
    )
    reviews = ToManyRelation[BooksRow, ReviewsRow]("reviews", ReviewsRow)


class Reviews:
    rating = Column[ReviewsRow, int]("rating")


sync_client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)
assert_type(Books.author.select([Authors.name]), ToOneEmbed[BooksRow, AuthorsRow])
assert_type(Authors.books.select(), ToManyEmbed[AuthorsRow, BooksRow])
assert_type(
    Relation[BooksRow, AuthorsRow]("authors", AuthorsRow).select(),
    Embed[BooksRow, AuthorsRow],
)
assert_type(Authors.books.count(), EmbeddedCount[AuthorsRow])
assert_type(Books.author.is_null(), Filter[BooksRow])
Books.author.select([Books.title])  # error:
Books.author.count()  # error:

rows = sync_client.select(
    Books.title,
    Books.author.select([Authors.name]),
    Books.reviews.select(),
    Books.reviews.count(),
).execute()
title, author, reviews, review_count = rows[0]
assert_type(title, str)
assert_type(author, PartialRow[AuthorsRow] | None)
assert_type(reviews, list[PartialRow[ReviewsRow]])
assert_type(review_count, int)
if author is not None:
    assert_type(author[Authors.name], str)
    author[Books.title]  # error:
sync_client.select(Books.title, Authors.books.select())  # error:
assert_type(
    sync_client.update(Books)
    .values({"title": "x"})
    .where(Books.id == 1)
    .returning(Books.author.select())
    .execute(),
    list[tuple[PartialRow[AuthorsRow] | None]],
)

nested = async_client.select(
    Authors.books.select([Books.title, Books.author.select([Authors.id])])
)
scoped: TypedFilterBuilder[
    AsyncTableExecutor, AuthorsRow, list[tuple[list[PartialRow[BooksRow]]]]
]
scoped = nested.embedded(
    Authors.books,
    lambda scope: scope.where(Books.title.eq("Dune"))
    .order(Books.published_on.desc())
    .range(0, 9)
    .requiring(Books.author, lambda inner: inner.where(Authors.id.gt(1)))
    .embedded(Books.reviews, lambda inner: inner.limit(3)),
)
nested.requiring(Authors.books)
nested.embedded(Authors.books, lambda scope: scope.where(Authors.id.eq(1)))  # error:
nested.embedded(Books.author, lambda scope: scope)  # error:
nested.requiring(Authors.books, lambda scope: scope.order(Authors.name))  # error:
sync_client.select(Books).where(Books.author.is_null() | Books.title.eq("Dune"))
sync_client.select(Books).where(Authors.books.is_null())  # error:

scope = EmbeddedScope(Authors.books)
assert_type(scope, EmbeddedScope[BooksRow])
assert_type(scope.where(Books.id.eq(1)).limit(1), EmbeddedScope[BooksRow])
scope.embedded(Authors.books, lambda inner: inner)  # error:
