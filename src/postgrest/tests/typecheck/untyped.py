"""The string builder as the type checkers see them.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line. The pyrefly check of the package excludes this directory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, assert_type

from supabase_utils.types import JSON

from postgrest import APIResponse, CountedResponse, SingleAPIResponse
from postgrest.types import CountMethod

if TYPE_CHECKING:
    from postgrest import SyncPostgrestClient


def writes(client: SyncPostgrestClient) -> None:
    books = client.from_("books")
    assert_type(books.insert({"title": "x"}).execute(), None)
    assert_type(books.upsert({"title": "x"}).execute(), None)
    assert_type(books.update({"title": "x"}).eq("id", 1).execute(), None)
    assert_type(books.delete().eq("id", 1).execute(), None)
    assert_type(books.insert({"title": "x"}).select().execute(), APIResponse)
    assert_type(
        books.update({"title": "x"}).eq("id", 1).select("id").single().execute(),
        SingleAPIResponse,
    )
    assert_type(books.delete().eq("id", 1).count().execute(), CountedResponse[None])


def counts(client: SyncPostgrestClient) -> None:
    books = client.from_("books").select("*")
    counted = books.count(CountMethod.PLANNED).execute()
    assert_type(counted, CountedResponse[list[dict[str, JSON]]])
    assert_type(counted.count, int)
    assert_type(books.count().head().execute(), int)
    assert_type(books.head().execute(), None)
    assert_type(client.rpc("fn").count().head().execute(), int)
    assert_type(client.rpc("fn").head().execute(), None)


def rejected(client: SyncPostgrestClient) -> None:
    books = client.from_("books")
    _ = books.insert({"title": "x"}).execute().data  # error: no rows without select()
    books.insert({"title": "x"}).single()  # error: select() comes first
    books.update({"title": "x"}).eq("id", 1).csv()  # error: select() comes first
    books.insert({"title": "x"}).head()  # error: a write is not a HEAD request
    books.select("*").count().single()  # error: count() comes last
    books.select("*", count=CountMethod.EXACT)  # error: count() is a method
    books.select("*").head().count()  # error: count() comes before head()
    books.insert({"title": "x"}, returning="representation")  # error: select()
