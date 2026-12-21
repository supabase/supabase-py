"""The v2 names of the string builder warn and build the request of the
names that replace them. Their builders are typed `Any`, since the type
checkers report the old names, as `typecheck/deprecated.py` shows."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from httpx import Client
from supabase_utils.http.adapters.httpx import HttpxSession
from supabase_utils.http.headers import Headers
from yarl import URL

from postgrest import Range, SyncPostgrestClient
from postgrest.request_builder import PostgrestRequest
from postgrest.types import TextSearchType

type Build = Callable[[Any], Any]


def sent(request: PostgrestRequest) -> tuple[object, ...]:
    finalized = request.finalize(URL("https://example.com"), Headers.empty())
    return (
        finalized.method,
        finalized.url,
        sorted(finalized.headers.iter_items()),
        finalized.content,
    )


@pytest.fixture
def client() -> Iterator[SyncPostgrestClient]:
    with Client() as http:
        yield SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )


@pytest.fixture
def books(client: SyncPostgrestClient) -> Any:
    return client.from_("books").select("*")


ALIASES: list[tuple[str, Build, Build]] = [
    (
        "nullsfirst",
        lambda books: books.order("id", nullsfirst=True),
        lambda books: books.order("id", nulls_first=True),
    ),
    (
        "foreign_table",
        lambda books: books.order("id", foreign_table="authors"),
        lambda books: books.order("id", referenced_table="authors"),
    ),
    ("size", lambda books: books.limit(size=2), lambda books: books.limit(2)),
    (
        "foreign_table",
        lambda books: books.limit(2, foreign_table="authors"),
        lambda books: books.limit(2, referenced_table="authors"),
    ),
    ("size", lambda books: books.offset(size=2), lambda books: books.offset(2)),
    (
        "foreign_table",
        lambda books: books.range(0, 1, "authors"),
        lambda books: books.range(0, 1, referenced_table="authors"),
    ),
    (
        "reference_table",
        lambda books: books.or_("id.eq.1", "authors"),
        lambda books: books.or_("id.eq.1", referenced_table="authors"),
    ),
    (
        "text_search",
        lambda books: books.fts("title", "dune"),
        lambda books: books.text_search("title", "dune"),
    ),
    (
        "text_search",
        lambda books: books.plfts("title", "dune"),
        lambda books: books.text_search("title", "dune", type=TextSearchType.PLAIN),
    ),
    (
        "text_search",
        lambda books: books.phfts("title", "dune"),
        lambda books: books.text_search("title", "dune", type=TextSearchType.PHRASE),
    ),
    (
        "text_search",
        lambda books: books.wfts("title", "dune"),
        lambda books: books.text_search(
            "title", "dune", type=TextSearchType.WEB_SEARCH
        ),
    ),
    (
        "contains",
        lambda books: books.cs("tags", ["a"]),
        lambda books: books.contains("tags", ["a"]),
    ),
    (
        "contained_by",
        lambda books: books.cd("tags", ["a"]),
        lambda books: books.contained_by("tags", ["a"]),
    ),
    (
        "overlaps",
        lambda books: books.ov("tags", ["a"]),
        lambda books: books.overlaps("tags", ["a"]),
    ),
    (
        "range_lt",
        lambda books: books.sl("period", (1, 2)),
        lambda books: books.range_lt("period", Range(1, 2, "()")),
    ),
    (
        "range_gt",
        lambda books: books.sr("period", (1, 2)),
        lambda books: books.range_gt("period", Range(1, 2, "()")),
    ),
    (
        "range_gte",
        lambda books: books.nxl("period", (1, 2)),
        lambda books: books.range_gte("period", Range(1, 2, "()")),
    ),
    (
        "range_lte",
        lambda books: books.nxr("period", (1, 2)),
        lambda books: books.range_lte("period", Range(1, 2, "()")),
    ),
    (
        "range_adjacent",
        lambda books: books.adj("period", (1, 2)),
        lambda books: books.range_adjacent("period", Range(1, 2, "()")),
    ),
    (
        "range_lt",
        lambda books: books.sl("period", "1", "2"),
        lambda books: books.range_lt("period", Range(1, 2, "()")),
    ),
    (
        "range_adjacent",
        lambda books: books.adj("period", "1", "2"),
        lambda books: books.range_adjacent("period", Range(1, 2, "()")),
    ),
    (
        "range_gt",
        lambda books: books.sr("period", [1, 5]),
        lambda books: books.range_gt("period", Range(1, 5, "()")),
    ),
    (
        "range_gt",
        lambda books: books.sr("period", "[1,5)"),
        lambda books: books.range_gt("period", Range(1, 5)),
    ),
]


@pytest.mark.parametrize(("name", "old", "new"), ALIASES)
def test_an_old_name_warns_and_builds_the_new_request(
    books: Any, name: str, old: Build, new: Build
) -> None:
    with pytest.warns(DeprecationWarning, match=name) as warnings:
        builder = old(books)

    assert sent(builder.request) == sent(new(books).request)
    assert warnings[0].filename == __file__


def test_an_old_and_a_new_name_together_raise(books: Any) -> None:
    with pytest.raises(TypeError, match="nulls_first"):
        books.order("id", nullsfirst=True, nulls_first=False)


def test_limit_without_a_count_raises(books: Any) -> None:
    with pytest.raises(TypeError, match="count"):
        books.limit()


RPC_ALIASES: list[tuple[str, Build]] = [
    ("params", lambda client: client.rpc("add", params={"a": 1})),
    ("get", lambda client: client.rpc("add", {"a": 1}, get=True)),
]


@pytest.mark.parametrize(("name", "old"), RPC_ALIASES)
def test_rpc_old_names_warn_and_build_the_new_request(
    client: Any, name: str, old: Build
) -> None:
    with pytest.warns(DeprecationWarning, match=name) as warnings:
        builder = old(client)

    new = client.rpc("add", {"a": 1}, read_only=name == "get")
    assert sent(builder.request) == sent(new.request)
    assert warnings[0].filename == __file__


def test_cs_and_cd_send_any_iterable_as_an_array(books: Any) -> None:
    with pytest.warns(DeprecationWarning, match="contains"):
        contains = books.cs("tags", {"draft": 1})
    with pytest.warns(DeprecationWarning, match="contained_by"):
        contained_by = books.cd("tags", ("a", "b"))

    assert contains.request.query["tags"] == "cs.{draft}"
    assert contained_by.request.query["tags"] == "cd.{a,b}"
