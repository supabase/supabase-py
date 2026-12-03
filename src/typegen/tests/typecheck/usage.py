"""The generated module of the shared fixture as the type checkers see it,
through every method of the typed queries.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and the
goldens, and asserts that each reports an error on every line marked
`# error:` and on no other line.
"""

from __future__ import annotations

import datetime
import decimal
from typing import Never, assert_type

from httpx import AsyncClient, Client
from postgrest import (
    AsyncPostgrestClient,
    Bytea,
    CountedResponse,
    DerivedExpression,
    FunctionCall,
    PartialRow,
    SyncPostgrestClient,
)
from pydantic import JsonValue
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from tests.goldens.supabase_schema import (
    Authors,
    AuthorsRow,
    AuthorStats,
    AuthorStatsRow,
    BookPrices,
    BookPricesRow,
    Books,
    BooksInsert,
    BooksRow,
    BookSubmissions,
    BookSummaries,
    BooksUpdate,
    BookTitles,
    BookTitlesRow,
    Functions,
    InventoryCondition,
    InventoryStock,
    InventoryStockRow,
    Mood,
    Profiles,
    ProfilesSettings,
    ProfilesSettingsNotifications,
    ProfilesStatus,
)

client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)
assert_type(client.select(Books).execute(), list[BooksRow])
assert_type(
    client.select(Books)
    .where(
        ((Books.mood == Mood.HAPPY) | Books.title.like("%Python%"))
        & ~Books.published_on.is_null()
        & Books.tags.contains(["fiction"])
        & (Books.created_at >= datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC))
    )
    .order(Books.created_at.desc())
    .limit(10)
    .range(0, 9)
    .execute(),
    list[BooksRow],
)
assert_type(client.select(Books).where(Books.id == 1).single().execute(), BooksRow)
assert_type(client.select(Books).single().execute().cover_image, Bytea | None)
client.select(Books).where(Books.cover_image == b"\x89PNG")
assert_type(client.select(Books).single().execute().price, decimal.Decimal | None)
client.select(Books).where(Books.price > decimal.Decimal("9.99"))
client.select(Books).where(Books.price > 9.99)  # error: a numeric takes a Decimal
assert_type(
    BookPrices.discount.avg(), DerivedExpression[BookPricesRow, decimal.Decimal]
)
client.select(BookPrices).where(BookPrices.discount.lt(decimal.Decimal(1)))
assert_type(client.select(BookPrices.discount).execute()[0][0], decimal.Decimal | None)
assert_type(client.select(Books).maybe_single().execute(), BooksRow | None)
assert_type(client.select(Books).count().execute(), CountedResponse[list[BooksRow]])
assert_type(
    client.select(Books).where(Books.in_print.is_true()).count().head().execute(), int
)
client.select(Books).where(Books.id.eq("one"))  # error: an int column
client.select(Books).where(Books.mood.eq("happy"))  # error: a Mood column
client.select(Books).where(Authors.id.eq(1))  # error: a column of another table
client.select(Books).where(Books.title.is_null())  # error: title is NOT NULL

title, title_upper, mood, author = client.select(
    Books.title,
    Books.title_upper,
    Books.mood_or_default,
    Books.authors.select([Authors.name]),
).execute()[0]
assert_type(title, str)
assert_type(title_upper, str | None)
assert_type(mood, Mood | None)
assert_type(author, PartialRow[AuthorsRow] | None)
assert_type(None if author is None else author[Authors.name], str | None)
((recent,),) = client.select(Authors.recent_books.select()).execute()
assert_type(recent, list[PartialRow[BooksRow]])
assert_type(
    client.select(Authors.name, Authors.latest_book.select([Books.title])).execute()[0][
        1
    ],
    PartialRow[BooksRow] | None,
)
client.select(Books.title, Authors.name)  # error: columns of two tables

new_book: BooksInsert = {"title": "Dune", "author_id": 1, "mood": Mood.VERY_HAPPY}
assert_type(client.insert(Books).values(new_book).execute(), None)
assert_type(client.insert(Books).values(new_book).returning().execute(), list[BooksRow])
assert_type(
    client.insert(Books).values(new_book).on_conflict_do_update(Books.id).execute(),
    None,
)
changes: BooksUpdate = {"published_on": datetime.date(2024, 5, 1), "price": None}
client.insert(Books).values({"title": "Dune", "author_id": 1, "created_at": "now"})
client.update(Books).values({"published_on": "now", "updated_at": "now"})
client.update(Books).values({"updated_at": "today"})  # error: only "now"
tags: dict[str, list[str]] = {"tags": ["fiction"]}
client.insert(Books).values({"title": "Dune", "author_id": 1, "metadata": tags})
book = client.select(Books).single().execute()
assert_type(book.metadata, JsonValue | None)
client.update(Books).values({"metadata": book.metadata})
client.update(Books).values({"metadata": {1: "a"}})  # error: JSON keys are str
assert_type(client.update(Books).values(changes).where(Books.id == 1).execute(), None)
assert_type(
    client.delete(Books).where(Books.id == 1).returning().execute(), list[BooksRow]
)
new_books = client.insert(Books)
new_books.values({"title": "Dune"})  # error: author_id is required
new_books.values({"title": "Dune", "author_id": 1, "rating": "5"})  # error: a float
client.update(Books).values({"pages": 1})  # error: no such column

stock = client.insert(InventoryStock)
assert_type(client.select(InventoryStock).execute(), list[InventoryStockRow])
stock.values({"book_id": 1, "copy_id": 1, "condition": InventoryCondition.USED})
stock.values({"book_id": 1, "copy_id": 1, "id": 2})  # error: id is always generated

profile = client.select(Profiles).single().execute()
assert_type(profile.status, ProfilesStatus)
assert_type(profile.settings, ProfilesSettings | None)
assert_type(
    None if profile.settings is None else profile.settings.notifications,
    ProfilesSettingsNotifications | None,
)
assert_type(client.select(Profiles.settings).execute()[0][0], ProfilesSettings | None)
client.select(Profiles).where(Profiles.status == ProfilesStatus.ON_HOLD)
client.select(Profiles).where(Profiles.status.eq("on hold"))  # error: an enum
client.insert(Profiles).values(
    {
        "status": ProfilesStatus.ACTIVE,
        "settings": {
            "theme": "dark",
            "notifications": {"email": True, "digest": None},
            "shortcuts": [{"key": "k", "action": "open"}],
        },
    }
)
client.update(Profiles).values({"settings": profile.settings})
client.update(Profiles).values({"status": "active"})  # error: a ProfilesStatus
client.update(Profiles).values({"settings": {"font_size": 1}})  # error: no theme
client.update(Profiles).values({"settings": {"theme": 1}})  # error: theme is str
client.update(Profiles).values(
    {"settings": {"theme": "dark", "color": "red"}}  # error: no such property
)

assert_type(client.select(AuthorStats).execute(), list[AuthorStatsRow])
client.insert(AuthorStats).values({"author_id": 1})  # error: not insertable
client.update(AuthorStats).values({"author_id": 1})  # error: not updatable
client.delete(AuthorStats).all()  # error: a view that is not deletable
client.update(BookPrices).values({"price": decimal.Decimal("1.50")}).where(
    BookPrices.id == 1
)
client.update(BookPrices).values({"price": 1.5})  # error: a numeric takes a Decimal
client.update(BookPrices).values(
    {"discounted_price": decimal.Decimal(1)}  # error: computed
)
client.insert(BookSubmissions).values({"title": "x", "author_name": "y"})
client.update(BookSubmissions).values({"title": "x"})  # error: insert only
client.insert(BookSummaries).values({"title": "x"})  # error: materialized

search = client.rpc(Functions.search_books(query="dune", mood=Mood.HAPPY))
assert_type(
    search.where(Books.price.lt(decimal.Decimal(10)))
    .order(Books.title)
    .limit(5)
    .execute(),
    list[BooksRow],
)
assert_type(
    client.rpc(Functions.book_titles(read_only=True))
    .where(BookTitles.id.gt(1) & ~BookTitles.author_name.is_null())
    .execute(),
    list[BookTitlesRow],
)
assert_type(client.rpc(Functions.book_titles()).execute(), list[BookTitlesRow])
assert_type(client.rpc(Functions.book_by_id(book_id=1)).execute(), BooksRow | None)
assert_type(client.rpc(Functions.count_books()).execute(), int | None)
assert_type(
    client.rpc(Functions.publication_dates(author_id=1)).execute(),
    list[datetime.date | None] | None,
)
assert_type(client.rpc(Functions.touch_book(book_id=1)).execute(), None)
assert_type(client.rpc(Functions.echo({"hello": ["world"]})).execute(), object)
assert_type(
    Functions.inventory_restock(amount=1, stock_id=2), FunctionCall[Never, int | None]
)
Functions.search_books()  # error: query is required
Functions.search_books(query=1)  # error: query is text
Functions.search_books(query="dune", max_price=decimal.Decimal("9.99"))
Functions.books_of(author_name="x")  # error: the other overload has its own method
Functions.touch_book(book_id=1, read_only=True)  # error: volatile, no read_only
client.rpc(Functions.count_books()).where(Books.id.eq(1))  # error: a value


async def main() -> None:
    assert_type(await async_client.select(Books).execute(), list[BooksRow])
    assert_type(
        await async_client.rpc(Functions.search_books(query="x")).execute(),
        list[BooksRow],
    )
