"""The typed queries as the type checkers see them.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line. The pyrefly check of the package excludes this directory.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Never, NotRequired, TypedDict, assert_type
from uuid import UUID

from httpx import AsyncClient, Client
from pydantic import JsonValue
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.io import AsyncHttpIO, SyncHttpIO
from supabase_utils.types import JSON

from postgrest import (
    AsyncPostgrestClient,
    AsyncTableExecutor,
    Column,
    ComputedField,
    CountedResponse,
    CountMethod,
    DerivedExpression,
    JsonPath,
    NullableColumn,
    PartialRow,
    SyncPostgrestClient,
    Table,
    TableExecutor,
    TypedFilterBuilder,
    TypedInsertBuilder,
    TypedUpdateBuilder,
)
from postgrest.request_builder import RequestBuilder


class BooksRow:
    pass


class BooksInsert(TypedDict):
    id: NotRequired[int]
    title: str
    published_on: NotRequired[date | None]


class BooksUpdate(TypedDict, total=False):
    title: str
    published_on: date | None


class AuthorsRow:
    pass


class Books(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    published_on = NullableColumn[BooksRow, date]("published_on")
    rating = Column[BooksRow, float]("rating")
    metadata = NullableColumn[BooksRow, JsonValue]("metadata")
    full_title = ComputedField[BooksRow, str]("full_title")
    next_publication = ComputedField[BooksRow, date]("next_publication", date)
    __primary_key__ = (id,)
    __computed_fields__ = (full_title, next_publication)


class Authors:
    id = Column[AuthorsRow, int]("id")
    name = Column[AuthorsRow, str]("name")


class BookTitlesRow:
    pass


class BookTitles(Table[BookTitlesRow, Never, Never]):
    __tablename__ = "book_titles"
    id = Column[BookTitlesRow, int]("id")
    title = Column[BookTitlesRow, str]("title")


sync_client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)

assert_type(
    sync_client.select(Books),
    TypedFilterBuilder[TableExecutor, BooksRow, list[BooksRow]],
)
assert_type(
    sync_client.insert(Books), TypedInsertBuilder[TableExecutor, BooksRow, BooksInsert]
)
assert_type(
    sync_client.update(Books), TypedUpdateBuilder[TableExecutor, BooksRow, BooksUpdate]
)
assert_type(sync_client.table("books"), RequestBuilder[SyncHttpIO])
assert_type(async_client.table("books"), RequestBuilder[AsyncHttpIO])
sync_client.table(Books)  # error:

assert_type(sync_client.select(Books).execute(), list[BooksRow])
assert_type(
    sync_client.select(Books)
    .where((Books.id > 1) & ~Books.published_on.is_null())
    .where(Books.full_title == "x")
    .order(Books.title.desc().nulls_last())
    .order(Books.id)
    .limit(10)
    .range(0, 9)
    .strip_nulls()
    .dry_run()
    .max_affected(10)
    .retry(False)
    .request_timeout(3)
    .execute(),
    list[BooksRow],
)
sync_client.select(Books).where(Authors.id.eq(1))  # error:
sync_client.select(Books).order(Authors.name)  # error:
sync_client.select(Books).where(Books.id.eq("one"))  # error:

assert_type(sync_client.select(Books).single().execute(), BooksRow)
assert_type(sync_client.select(Books).maybe_single().execute(), BooksRow | None)
assert_type(
    sync_client.select(Books).count().execute(), CountedResponse[list[BooksRow]]
)
assert_type(sync_client.select(Books).count(CountMethod.PLANNED).execute().count, int)
assert_type(sync_client.select(Books).single().count().execute().data, BooksRow)
assert_type(sync_client.select(Books).count().head().execute(), int)
assert_type(
    sync_client.select(Books)
    .where(Books.id > 1)
    .count(CountMethod.ESTIMATED)
    .head()
    .execute(),
    int,
)
assert_type(sync_client.select(Books).head().execute(), None)
assert_type(sync_client.select(Books).csv().execute(), str)
assert_type(sync_client.select(Books).csv().order(Books.id).execute(), str)
assert_type(sync_client.select(Books).explain().execute(), str)
assert_type(
    sync_client.select(Books).explain(analyze=True, format="text").execute(), str
)
assert_type(sync_client.select(Books).explain(format="json").execute(), JSON)
assert_type(sync_client.select(Books).geojson().execute(), dict[str, JSON])
sync_client.select(Books).csv().where(Books.id.eq(1))  # error:
sync_client.select(Books).single().single()  # error:
sync_client.select(Books).count().order(Books.id)  # error:
sync_client.select(Books).count().head().head()  # error:

assert_type(sync_client.select(Books.id).execute(), list[tuple[int]])
selected = sync_client.select(Books.id, Books.title, Books.published_on).execute()
assert_type(selected, list[tuple[int, str, date | None]])
assert_type(
    sync_client.select(Books.full_title, Books.next_publication).execute(),
    list[tuple[str | None, date | None]],
)
assert_type(
    sync_client.select(Books.id, Books.title).where(Books.id > 1).single().execute(),
    tuple[int, str],
)
assert_type(sync_client.select(Books.id, Column("legacy")).execute()[0][1], Any)
for book_id, title in sync_client.select(Books.id, Books.title).execute():
    assert_type(book_id, int)
    assert_type(title, str)
assert_type(
    sync_client.select(
        Books.id,
        Books.title,
        Books.published_on,
        Books.rating,
        Books.metadata,
        Books.full_title,
        Books.next_publication,
        Books.id,
        Books.title,
        Books.rating,
    ).execute()[0],
    tuple[
        int,
        str,
        date | None,
        float,
        JsonValue,
        str | None,
        date | None,
        int,
        str,
        float,
    ],
)
ComputedField[BooksRow, date]("next_publication", str)  # error:
sync_client.select(Books.id, Authors.name)  # error:
sync_client.select(Books.id).where(Authors.id.eq(1))  # error:
sync_client.select(BooksRow)  # error:

partial = Books.__table__.decode_partial({"id": 1})
assert_type(partial, PartialRow[BooksRow])
assert_type(partial[Books.id], int)
assert_type(partial[Books.published_on], date | None)
assert_type(partial[Books.full_title], str | None)
assert_type(partial[Column("legacy")], Any)
assert_type(partial.to_row(), BooksRow)
partial[Authors.id]  # error:

name = Books.metadata.json_text("name")
awards = Books.metadata.json_object("awards")
assert_type(name, JsonPath[BooksRow, str])
assert_type(awards, JsonPath[BooksRow, JsonValue])
assert_type(awards.json_text_at(0), JsonPath[BooksRow, str])
assert_type(awards.json_object_at(0), JsonPath[BooksRow, JsonValue])
sync_client.select(Books).where(name.eq("Ada") & awards.json_object_at(0).eq("Hugo"))
sync_client.select(Books).where(~name.is_null()).order(name.desc())
sync_client.select(Books).where(name.eq(1))  # error:
name.json_text("deeper")  # error:
Books.title.json_text("name")  # error:

assert_type(Books.id.cast("text", str), DerivedExpression[BooksRow, str])
assert_type(Books.id.sum(), DerivedExpression[BooksRow, int])
assert_type(Books.rating.sum(), DerivedExpression[BooksRow, float])
assert_type(Books.id.avg(), DerivedExpression[BooksRow, float])
assert_type(Books.published_on.min(), DerivedExpression[BooksRow, date])
assert_type(Books.title.max(), DerivedExpression[BooksRow, str])
assert_type(Books.title.count(), DerivedExpression[BooksRow, int])
assert_type(Books.id.sum().cast("text", str), DerivedExpression[BooksRow, str])
assert_type(DerivedExpression.count_all(), DerivedExpression[Any, int])
Books.title.sum()  # error:
Books.published_on.avg()  # error:
Books.id.sum().eq(1)  # error:
Books.id.cast("text", str).eq("1")  # error:
sync_client.select(Books).order(Books.id.sum())  # error:
sync_client.select(Books).order(Books.id.cast("text", str))  # error:

assert_type(
    sync_client.select(
        Books.title,
        name,
        Books.id.sum(),
        Books.id.cast("text", str),
        DerivedExpression.count_all(),
    ).execute(),
    list[tuple[str, str | None, int | None, str | None, int | None]],
)
assert_type(sync_client.select(Books.id.count()).single().execute(), tuple[int | None])
sync_client.select(Books.id.sum(), Authors.id.sum())  # error:

assert_type(
    sync_client.select(Books.id).scalars(),
    TypedFilterBuilder[TableExecutor, BooksRow, list[int]],
)
assert_type(sync_client.select(Books.id).scalars().execute(), list[int])
assert_type(
    sync_client.select(Books.published_on).scalars().execute(), list[date | None]
)
assert_type(
    sync_client.select(Books.rating.sum()).scalars().single().execute(), float | None
)
assert_type(sync_client.select(Books.id).scalars().maybe_single().execute(), int | None)
assert_type(
    sync_client.select(Books.title)
    .scalars()
    .where(Books.id > 1)
    .order(Books.title)
    .limit(10)
    .execute(),
    list[str],
)
assert_type(
    sync_client.select(Books.id).where(Books.id > 1).scalars().execute(), list[int]
)
assert_type(
    sync_client.select(Books.id).scalars().count().execute(),
    CountedResponse[list[int]],
)
assert_type(
    sync_client.insert(Books)
    .values({"title": "x"})
    .returning(Books.id)
    .scalars()
    .execute(),
    list[int],
)
assert_type(
    sync_client.delete(Books).all().returning(Books.id).scalars().single().execute(),
    int,
)
sync_client.select(Books.id, Books.title).scalars()  # error:
sync_client.select(Books).scalars()  # error:
sync_client.select(Books.id).single().scalars()  # error:
sync_client.select(Books.id).scalars().scalars()  # error:
sync_client.insert(Books).values({"title": "x"}).scalars()  # error:
sync_client.insert(Books).values({"title": "x"}).returning().scalars()  # error:

assert_type(sync_client.insert(Books).values({"title": "x"}).execute(), None)
assert_type(
    sync_client.insert(Books).values({"title": "x"}, {"title": "y", "id": 2}).execute(),
    None,
)
assert_type(
    sync_client.insert(Books).values({"title": "x"}).returning().execute(),
    list[BooksRow],
)
assert_type(
    sync_client.insert(Books).values({"title": "x"}).returning().single().execute(),
    BooksRow,
)
assert_type(
    sync_client.insert(Books).values({"title": "x"}).returning(Books.id).execute(),
    list[tuple[int]],
)
assert_type(
    sync_client.insert(Books).values({"title": "x"}).count().execute(),
    CountedResponse[None],
)
sync_client.insert(Books).values({"title": 1})  # error:
sync_client.insert(Books).values({"name": "x"})  # error:
sync_client.insert(Books).values()  # error:
sync_client.insert(Books).execute()  # error:
sync_client.insert(Books).values({"title": "x"}).single()  # error:
sync_client.insert(Books).values({"title": "x"}).where(Books.id.eq(1))  # error:
sync_client.insert(Books).values({"title": "x"}).csv()  # error:
sync_client.insert(Books).values({"title": "x"}).geojson()  # error:
sync_client.insert(Books).values({"title": "x"}).returning(Authors.id)  # error:
sync_client.select(Books).single().csv()  # error:

assert_type(
    sync_client.insert(Books)
    .values({"title": "x"})
    .on_conflict_do_update(Books.title, Books.published_on)
    .execute(),
    None,
)
assert_type(
    sync_client.insert(Books)
    .values({"title": "x"})
    .on_conflict_do_nothing()
    .returning(Books.id, Books.title)
    .execute(),
    list[tuple[int, str]],
)
pending = sync_client.insert(Books).values({"title": "x"})
pending.on_conflict_do_update(Authors.id)  # error:
pending.on_conflict_do_update(Books.full_title)  # error:
pending.on_conflict_do_update().on_conflict_do_nothing()  # error:

assert_type(
    sync_client.update(Books).values({"title": "x"}).where(Books.id == 1).execute(),
    None,
)
assert_type(
    sync_client.update(Books).values({"title": "x"}).all().returning().execute(),
    list[BooksRow],
)
assert_type(
    sync_client.update(Books)
    .values({"title": "x"})
    .where(Books.id == 1)
    .max_affected(1)
    .execute(),
    None,
)
sync_client.update(Books).values({"title": 1})  # error:
sync_client.update(Books).values({"title": "x"}).execute()  # error:
sync_client.update(Books).values({"title": "x"}).where(Authors.id.eq(1))  # error:
sync_client.update(Books).where(Books.id == 1)  # error:

assert_type(sync_client.delete(Books).where(Books.id == 1).execute(), None)
assert_type(sync_client.delete(Books).all().returning().execute(), list[BooksRow])
sync_client.delete(Books).execute()  # error:

assert_type(sync_client.select(BookTitles).execute(), list[BookTitlesRow])
sync_client.insert(BookTitles).values({"title": "x"})  # error:
sync_client.insert(BookTitles).values()  # error:
sync_client.update(BookTitles).values({"title": "x"})  # error:
sync_client.delete(BookTitles).all()  # error:
sync_client.delete(BookTitles).where(BookTitles.id.eq(1))  # error:

legacy = sync_client.table("books")
insert_row: BooksInsert = {"title": "x", "published_on": date(2024, 5, 1)}
update_row: BooksUpdate = {"title": "y"}
legacy.insert(insert_row)
legacy.insert([insert_row, {"title": "y"}])
legacy.insert((insert_row, {"title": "y"}))
legacy.insert({"title": "x"})
legacy.insert({"id": UUID(int=1), "cover": b"ab"})
legacy.upsert(insert_row)
legacy.upsert([insert_row, {"title": "y"}])
legacy.update(update_row)
legacy.update({"id": UUID(int=1), "cover": b"ab"})
legacy.insert(date(2024, 5, 1))  # error:
legacy.insert("x")  # error:
legacy.insert([1, 2])  # error:
legacy.update(UUID(int=1))  # error:
legacy.update([update_row])  # error:


async def main() -> None:
    assert_type(
        async_client.select(Books),
        TypedFilterBuilder[AsyncTableExecutor, BooksRow, list[BooksRow]],
    )
    assert_type(
        async_client.insert(Books),
        TypedInsertBuilder[AsyncTableExecutor, BooksRow, BooksInsert],
    )
    assert_type(await async_client.select(Books).execute(), list[BooksRow])
    assert_type(await async_client.select(Books).single().execute(), BooksRow)
    assert_type(await async_client.select(Books).count().head().execute(), int)
    assert_type(await async_client.insert(Books).values({"title": "x"}).execute(), None)
    assert_type(
        await async_client.update(Books)
        .values({"title": "x"})
        .where(Books.id == 1)
        .execute(),
        None,
    )
    assert_type(await async_client.delete(Books).where(Books.id == 1).execute(), None)
    assert_type(
        await async_client.select(Books.id, Books.title).execute(),
        list[tuple[int, str]],
    )
    assert_type(await async_client.select(Books.id).scalars().execute(), list[int])
    await sync_client.select(Books).execute()  # error:
