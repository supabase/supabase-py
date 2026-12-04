from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

FilterValue = str | int | float | bool

type RequestBody = Mapping[str, object] | Sequence[Mapping[str, object]]
"""The body of an insert or an upsert: one row, a mapping of column names to
values, or a list of rows.

A type checker sees a TypedDict, such as the `Insert` and `Update` types
`supabase gen types --lang python` generates, as `Mapping[str, object]`,
which `JSON` does not cover. The values are serialized the way pydantic
serializes them, so a `datetime` or a `UUID` is sent as its string, and
`bytes` as the `\\x` hex text PostgreSQL reads for `bytea`.
"""


class CountMethod(StrEnum):
    EXACT = "exact"
    PLANNED = "planned"
    ESTIMATED = "estimated"


@dataclass(frozen=True)
class CountedResponse[T]:
    """The result of a query that asked for the row count next to its data,
    see the `count()` of a query builder."""

    data: T
    """What the query resolves to without the count."""

    count: int
    """The number of rows the query matches, which `limit()` and `range()`
    do not reduce."""


class Mutation(StrEnum):
    """A write that needs a filter to name the rows it affects."""

    UPDATE = "update"
    DELETE = "delete"


class FilterOperator(StrEnum):
    """A PostgREST filter operator, whose value is the token it is sent as.

    `TEXT_SEARCH` is sent prefixed by the query type and suffixed by the text
    search configuration when either is given, as in `wfts(english)`.
    """

    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IS_DISTINCT = "isdistinct"
    IS = "is"
    IN = "in"
    LIKE = "like"
    ILIKE = "ilike"
    MATCH_REGEX = "match"
    IMATCH_REGEX = "imatch"
    LIKE_ALL_OF = "like(all)"
    LIKE_ANY_OF = "like(any)"
    ILIKE_ALL_OF = "ilike(all)"
    ILIKE_ANY_OF = "ilike(any)"
    CONTAINS = "cs"
    CONTAINED_BY = "cd"
    OVERLAPS = "ov"
    RANGE_LT = "sl"
    RANGE_GT = "sr"
    RANGE_GTE = "nxl"
    RANGE_LTE = "nxr"
    RANGE_ADJACENT = "adj"
    TEXT_SEARCH = "fts"


class ResultShape(StrEnum):
    """The form a `TableRequest` asks its result back in."""

    ROWS = "rows"
    """Every matching row."""

    SINGLE = "single"
    """Exactly one row; anything else is an error."""

    MAYBE_SINGLE = "maybe_single"
    """At most one row, or nothing."""

    NONE = "none"
    """No rows; the request runs for its effect only."""

    HEAD = "head"
    """No rows and no body, a `HEAD` request."""

    CSV = "csv"
    """The rows rendered as csv text."""

    GEOJSON = "geojson"
    """The rows as one GeoJSON object."""

    EXPLAIN = "explain"
    """The query plan instead of the rows."""

    VALUE = "value"
    """The response body of a function call as decoded, whatever its shape."""


class TextSearchType(StrEnum):
    """How `text_search()` parses its query into a `tsquery`."""

    PLAIN = "plain"
    PHRASE = "phrase"
    WEB_SEARCH = "web_search"


_TEXT_SEARCH_OPERATORS = {
    TextSearchType.PLAIN: "plfts",
    TextSearchType.PHRASE: "phfts",
    TextSearchType.WEB_SEARCH: "wfts",
}
