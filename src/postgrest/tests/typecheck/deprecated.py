"""The v2 names of the string builder, which still work but are deprecated
until v4.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line, so that each old name is reported as deprecated while the new names
are not. The pyrefly check of the package excludes this directory.
"""

# mypy: enable-error-code="deprecated"
# pyright: reportDeprecated=error

from __future__ import annotations

from typing import assert_type

from supabase_utils.http.io import SyncHttpIO

from postgrest import (
    RPCFilterRequestBuilder,
    SelectRequestBuilder,
    SyncPostgrestClient,
)


def renamed_parameters(client: SyncPostgrestClient) -> None:
    books = client.from_("books").select("*")
    books.order("id", nulls_first=True, referenced_table="authors")
    books.limit(1, referenced_table="authors")
    books.offset(1, referenced_table="authors")
    books.range(0, 1, referenced_table="authors")
    books.or_("id.eq.1", referenced_table="authors")
    books.order("id", nullsfirst=True)  # error: nullsfirst
    books.order("id", foreign_table="authors")  # error: foreign_table
    books.limit(size=1)  # error: size
    books.limit(1, foreign_table="authors")  # error: foreign_table
    books.offset(size=1)  # error: size
    books.range(0, 1, "authors")  # error: positional foreign_table
    books.range(0, 1, foreign_table="authors")  # error: foreign_table
    books.or_("id.eq.1", "authors")  # error: positional reference_table
    books.or_("id.eq.1", reference_table="authors")  # error: reference_table
    assert_type(books.limit(size=1), SelectRequestBuilder[SyncHttpIO])  # error: size


def abbreviated_filters(client: SyncPostgrestClient) -> None:
    books = client.from_("books").select("*")
    books.fts("title", "dune")  # error: text_search()
    books.plfts("title", "dune")  # error: text_search()
    books.phfts("title", "dune")  # error: text_search()
    books.wfts("title", "dune")  # error: text_search()
    books.cs("tags", ["a"])  # error: contains()
    books.cd("tags", ["a"])  # error: contained_by()
    books.ov("tags", ["a"])  # error: overlaps()
    books.sl("period", (1, 2))  # error: range_lt()
    books.sr("period", (1, 2))  # error: range_gt()
    books.nxl("period", (1, 2))  # error: range_gte()
    books.nxr("period", (1, 2))  # error: range_lte()
    books.adj("period", (1, 2))  # error: range_adjacent()


def rpc(client: SyncPostgrestClient) -> None:
    client.rpc("add", {"a": 1}, read_only=True)
    client.rpc("add", {"a": 1})
    client.rpc("add", params={"a": 1})  # error: params
    client.rpc("add", {"a": 1}, get=True)  # error: get
    client.rpc("add", params={"a": 1}, get=True)  # error: params and get
    assert_type(
        client.rpc("add", {"a": 1}, get=True),  # error: get
        RPCFilterRequestBuilder[SyncHttpIO],
    )
