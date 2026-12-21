from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    NamedTuple,
    Self,
    assert_never,
    overload,
    override,
)

from pydantic import ValidationError
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import (
    EmptyRequest,
    HTTPRequestMethod,
    JSONRequest,
    Request,
    Response,
    validate_request_timeout,
)
from supabase_utils.http.retry import validate_retry_switch
from supabase_utils.types import JSON
from typing_extensions import deprecated
from yarl import URL

from ._parsing import InvalidResponseBodyError, parse_json, parse_object, parse_rows
from .exceptions import (
    APIErrorFromJSON,
    PostgrestAPIError,
    PostgrestErrorCode,
    _decode_body,
    generate_default_error_message,
)
from .types import (
    _TEXT_SEARCH_OPERATORS,
    CountedResponse,
    CountMethod,
    FilterOperator,
    FilterValue,
    Mutation,
    RequestBody,
    ResultShape,
    TextSearchType,
)
from .utils import (
    _in_members,
    _jsonable,
    _quote,
    _renamed,
    _row_payload,
    _rows_payload,
    _rpc_arguments_fit_query,
    _rpc_query_param,
    _sanitize_array_param,
    _sanitize_column,
    _sanitize_in_member,
    _serialize_filter_value,
    sanitize_param,
)

if TYPE_CHECKING:
    from .range import Multirange, Range


class QueryArgs(NamedTuple):
    method: HTTPRequestMethod
    params: URLQuery
    headers: Headers
    json: JSON


def _unique_columns(json: list[JSON]) -> str:
    unique_keys = dict.fromkeys(
        key for row in json if isinstance(row, Mapping) for key in row
    )
    return ",".join(_quote(key) for key in unique_keys)


def _cleaned_columns(columns: tuple[str, ...]) -> str:
    quoted = False
    cleaned = []

    for column in columns:
        clean_column = ""
        escaped = False
        for char in column:
            if char.isspace() and not quoted:
                continue
            if escaped:
                escaped = False
            elif char == "\\" and quoted:
                escaped = True
            elif char == '"':
                quoted = not quoted
            clean_column += char
        cleaned.append(clean_column)

    return ",".join(cleaned)


def pre_select(
    *columns: str,
    count: CountMethod | None = None,
    head: bool | None = None,
) -> QueryArgs:
    method: HTTPRequestMethod = "HEAD" if head else "GET"
    cleaned_columns = _cleaned_columns(columns or ("*",))
    params = URLQuery.from_mapping({"select": cleaned_columns})

    headers = (
        Headers.from_mapping({"Prefer": f"count={count}"}) if count else Headers.empty()
    )
    return QueryArgs(method, params, headers, {})


def _return_preference(returning: bool) -> str:
    return f"return={'representation' if returning else 'minimal'}"


def pre_insert(
    json: JSON,
    *,
    count: CountMethod | None,
    returning: bool,
    upsert: bool,
    default_to_null: bool = True,
) -> QueryArgs:
    prefer_headers = Headers.from_mapping({"Prefer": _return_preference(returning)})
    if count:
        prefer_headers = prefer_headers.set("Prefer", f"count={count}")
    if upsert:
        prefer_headers = prefer_headers.set("Prefer", "resolution=merge-duplicates")
    if not default_to_null:
        prefer_headers = prefer_headers.set("Prefer", "missing=default")
    query_params: dict[str, str] = {}
    if isinstance(json, list) and (columns := _unique_columns(json)):
        query_params["columns"] = columns
    return QueryArgs("POST", URLQuery.from_mapping(query_params), prefer_headers, json)


def pre_upsert(
    json: JSON,
    *,
    count: CountMethod | None,
    returning: bool,
    ignore_duplicates: bool,
    on_conflict: str = "",
    default_to_null: bool = True,
) -> QueryArgs:
    query_params: dict[str, str] = {}
    prefer_headers = Headers.from_mapping({"Prefer": _return_preference(returning)})
    if count:
        prefer_headers = prefer_headers.set("Prefer", f"count={count}")
    resolution = "ignore" if ignore_duplicates else "merge"
    prefer_headers = prefer_headers.set("Prefer", f"resolution={resolution}-duplicates")
    if not default_to_null:
        prefer_headers = prefer_headers.set("Prefer", "missing=default")
    if on_conflict:
        query_params["on_conflict"] = on_conflict
    if isinstance(json, list) and (columns := _unique_columns(json)):
        query_params["columns"] = columns
    return QueryArgs("POST", URLQuery.from_mapping(query_params), prefer_headers, json)


def pre_update(
    json: JSON,
    *,
    count: CountMethod | None,
    returning: bool,
) -> QueryArgs:
    prefer_headers = Headers.from_mapping({"Prefer": _return_preference(returning)})
    if count:
        prefer_headers = prefer_headers.set("Prefer", f"count={count}")
    return QueryArgs("PATCH", URLQuery.empty(), prefer_headers, json)


def pre_delete(
    *,
    count: CountMethod | None,
    returning: bool,
) -> QueryArgs:
    prefer_headers = Headers.from_mapping({"Prefer": _return_preference(returning)})
    if count:
        prefer_headers = prefer_headers.set("Prefer", f"count={count}")
    return QueryArgs("DELETE", URLQuery.empty(), prefer_headers, {})


def _content_range_count(content_range_header: str) -> int | None:
    content_range = content_range_header.split("/")
    if len(content_range) < 2 or content_range[1] == "*":
        return None
    return int(content_range[1])


def _asked_for_count(prefer_header: str) -> bool:
    pattern = f"count=({'|'.join([cm.value for cm in CountMethod])})"
    return bool(re.search(pattern, prefer_header))


def _response_count(response: Response) -> int | None:
    """The total in the `Content-Range` header of `response`, when its
    request asked for a count."""
    prefer_header: str | None = response.request.headers.get("prefer")
    if not prefer_header or not _asked_for_count(prefer_header):
        return None
    content_range_header: str | None = response.headers.get("content-range")
    if content_range_header is None:
        return None
    return _content_range_count(content_range_header)


@dataclass
class APIResponse:
    """The response of a query that returns rows."""

    data: list[dict[str, JSON]]
    """The rows returned by the query."""

    @staticmethod
    def from_http_request_response(response: Response) -> APIResponse:
        """The rows in the body of `response`.

        Args:
            response: The response of PostgREST.

        Returns:
            The response, with no rows when the body is empty.
        """
        if not response.content:
            return APIResponse(data=[])
        return APIResponse(data=parse_rows(response.content))


@dataclass
class RPCResponse:
    """The response of a function call."""

    data: JSON
    """The value the function returned: a list of rows for a set returning
    function, an object for a function returning a single row, a scalar for a
    function returning a base type, and `None` when the response has no
    body. `csv()` returns a `TextAPIResponse` instead."""

    @staticmethod
    def from_http_request_response(response: Response) -> RPCResponse:
        """The value in the body of `response`.

        Args:
            response: The response of PostgREST.

        Returns:
            The response, with `None` as its data when the body is empty.
        """
        return RPCResponse(data=_rpc_data(response))


def _rpc_data(response: Response) -> JSON:
    return parse_json(response.content) if response.content else None


@dataclass
class SingleAPIResponse:
    """The response of a query that returns one row."""

    data: dict[str, JSON]
    """The row returned by the query."""

    @staticmethod
    def from_http_request_response(
        response: Response,
    ) -> SingleAPIResponse:
        """The row in the body of `response`.

        Args:
            response: The response of PostgREST.

        Returns:
            The response.
        """
        return SingleAPIResponse(data=parse_object(response.content))


@dataclass
class TextAPIResponse:
    """The response of a query that asks for text instead of JSON, such as
    `csv()`."""

    data: str
    """The body of the response, decoded as UTF-8."""

    @staticmethod
    def from_http_request_response(response: Response) -> TextAPIResponse:
        """The body of `response` as text.

        Args:
            response: The response of PostgREST.

        Returns:
            The response.
        """
        return TextAPIResponse(data=response.content.decode("utf-8"))


def _filters_embedded_resource(key: str) -> bool:
    """Whether a filter key such as ``cities.name`` targets an embedded resource.

    PostgREST applies such a filter to the embedded rows only, so it does not
    narrow the rows an update or delete of the table affects. A quoted key is a
    single column name, whatever it contains.
    """
    column_name = key.split("->", 1)[0]
    return not column_name.startswith('"') and "." in column_name


_SHAPES_WITHOUT_STRIP_NULLS = {
    ResultShape.CSV: "csv()",
    ResultShape.GEOJSON: "geojson()",
    ResultShape.EXPLAIN: "explain()",
}


_ACCEPT_SHAPES = frozenset(
    {
        ResultShape.SINGLE,
        ResultShape.CSV,
        ResultShape.GEOJSON,
        ResultShape.EXPLAIN,
    }
)
"""The shapes that have an `Accept` header of their own."""


@dataclass(frozen=True)
class PostgrestRequest(JSONRequest):
    strip_nulls: bool = False
    shape: ResultShape = ResultShape.ROWS
    """The shape of the response, which `finalize()` renders as the `Accept`
    header. `single()`, `csv()` and `explain()` set it."""
    plan_format: Literal["text", "json"] = "text"
    """The format of the plan `explain()` asks for."""
    plan_options: tuple[str, ...] = ()
    """The PostgreSQL `EXPLAIN` options `explain()` asks for, such as
    `analyze`."""
    dry_run: bool = False
    """Whether the request asks PostgREST to roll its transaction back, which
    `dry_run()` sets along with `Prefer: tx=rollback`."""
    filter_required_by: Mutation | None = None
    """The write that refuses to send until a filter on the table names the
    rows it affects.

    `update()` and `delete()` set it, so that a forgotten filter does not
    write every row in the table. A filter on the table clears it, and so
    does `all()`. A filter on an embedded resource does not, since PostgREST
    applies it to the embedded rows only.
    """

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.strip_nulls and self.shape in _SHAPES_WITHOUT_STRIP_NULLS:
            method = _SHAPES_WITHOUT_STRIP_NULLS[self.shape]
            raise ValueError(f"strip_nulls() cannot be used with {method}")

    def _accept(self) -> str | None:
        match self.shape:
            case (
                ResultShape.ROWS
                | ResultShape.MAYBE_SINGLE
                | ResultShape.NONE
                | ResultShape.HEAD
                | ResultShape.VALUE
            ):
                if self.strip_nulls:
                    return "application/vnd.pgrst.array+json;nulls=stripped"
                return None
            case ResultShape.SINGLE:
                if self.strip_nulls:
                    return "application/vnd.pgrst.object+json;nulls=stripped"
                return "application/vnd.pgrst.object+json"
            case ResultShape.CSV:
                return "text/csv"
            case ResultShape.GEOJSON:
                return "application/geo+json"
            case ResultShape.EXPLAIN:
                options = "|".join(self.plan_options)
                return (
                    f"application/vnd.pgrst.plan+{self.plan_format}; options={options}"
                )
            case _:
                assert_never(self.shape)

    @override
    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        if self.filter_required_by is not None:
            operation = f"{self.filter_required_by}()"
            raise ValueError(
                f"{operation} has no filter that says which rows it affects. Add "
                f"one, such as eq(), or call all() right after {operation} to run "
                "it without a filter on purpose."
            )
        if self.method in ("GET", "HEAD", "DELETE"):
            request = EmptyRequest.finalize(self, base_url, default_headers)
        else:
            request = super().finalize(base_url, default_headers)
        accept = self._accept()
        if accept is None:
            return request
        if self.strip_nulls and self.shape not in _ACCEPT_SHAPES:
            requested = request.headers.get("Accept")
            if requested not in (None, "application/json"):
                raise ValueError(
                    f"strip_nulls() cannot be used with Accept: {requested}"
                )
        request.headers = request.headers.override("Accept", accept)
        return request


def pre_rpc(
    func: str,
    params: Mapping[str, JSON],
    *,
    head: bool = False,
    count: CountMethod | None = None,
    get: bool = False,
) -> PostgrestRequest:
    """The request of a call of the function `func` with the arguments
    `params`, see `PostgrestClient.rpc`.

    A `GET` or `HEAD` request has no body, so `get` and `head` send the
    arguments as query parameters.
    When PostgREST would read an argument as something else, see
    `_rpc_arguments_fit_query`, `get` sends a `POST` instead, which is
    neither read-only nor retried, and `head`, which has no such fallback,
    raises `ValueError`.
    """
    fits_query = _rpc_arguments_fit_query(params)
    if head and not fits_query:
        raise ValueError(
            "head sends the arguments as query parameters, where PostgREST "
            "would read some of them as options or filters, a None as text, "
            "or a list or dict as text whose form depends on the parameter type"
        )
    method: HTTPRequestMethod = (
        "HEAD" if head else "GET" if get and fits_query else "POST"
    )
    headers = (
        Headers.from_mapping({"Prefer": f"count={count}"}) if count else Headers.empty()
    )
    json: JSON = {}
    http_params = URLQuery.empty()
    if method in ("HEAD", "GET"):
        http_params = URLQuery.from_mapping(
            {k: _rpc_query_param(v) for k, v in params.items()}
        )
    else:
        json = _jsonable(dict(params), "rpc() takes a mapping of JSON arguments")
    return PostgrestRequest(
        path=["rpc", func],
        method=method,
        headers=headers,
        query=http_params,
        body=json,
    )


def _select_returned(request: PostgrestRequest, *columns: str) -> PostgrestRequest:
    """`request` asking the rows it affects back, with `columns` as its
    `select` list: `Prefer: return=representation` replaces any other
    `return=` preference, and the list is cleaned as `pre_select` does."""
    _, params, _, _ = pre_select(*columns, count=None)
    query = request.query.set("select", params["select"])
    if prefer_headers := request.headers.get_list("Prefer"):
        prefer_headers = [h for h in prefer_headers if not h.startswith("return=")]
        prefer_headers.append("return=representation")
        headers = request.headers.override("Prefer", ",".join(prefer_headers))
    else:
        headers = request.headers.set("Prefer", "return=representation")
    return replace(request, query=query, headers=headers)


def _max_affected(request: PostgrestRequest, value: int) -> PostgrestRequest:
    """`request` allowing at most `value` affected rows, which PostgREST
    enforces with `Prefer: handling=strict`."""
    preferences = [
        preference.strip()
        for header in request.headers.get_list("Prefer") or []
        for preference in header.split(",")
        if preference.strip()
        and not preference.strip().startswith(("handling=", "max-affected="))
    ]
    preferences += ["handling=strict", f"max-affected={value}"]
    headers = request.headers.remove("Prefer")
    for preference in preferences:
        headers = headers.set("Prefer", preference)
    return replace(request, headers=headers)


def _preferring(headers: Headers, preferences: str) -> Headers:
    """`headers` with the comma-separated `preferences` added to `Prefer`,
    each replacing the preference of the same name, so that a second
    `return=` or `count=` does not contradict the first."""
    given = [preference.strip() for preference in preferences.split(",")]
    given = [preference for preference in given if preference]
    names = {_preference_name(preference) for preference in given}
    kept = [
        preference.strip()
        for value in headers.get_list("Prefer") or []
        for preference in value.split(",")
        if preference.strip() and _preference_name(preference) not in names
    ]
    headers = headers.remove("Prefer")
    for preference in (*kept, *given):
        headers = headers.set("Prefer", preference)
    return headers


def _preference_name(preference: str) -> str:
    return preference.partition("=")[0].strip().lower()


def _dry_run(request: PostgrestRequest) -> PostgrestRequest:
    """`request` asking PostgREST to roll its transaction back."""
    headers = _preferring(request.headers, "tx=rollback")
    return replace(request, headers=headers, dry_run=True)


def _explain(
    request: PostgrestRequest,
    *,
    analyze: bool,
    verbose: bool,
    settings: bool,
    buffers: bool,
    wal: bool,
    format: Literal["text", "json"],
) -> PostgrestRequest:
    """`request` asking for its query plan instead of its rows, with the
    PostgreSQL `EXPLAIN` options that are enabled."""
    flags = {
        "analyze": analyze,
        "verbose": verbose,
        "settings": settings,
        "buffers": buffers,
        "wal": wal,
    }
    return replace(
        request,
        shape=ResultShape.EXPLAIN,
        plan_format=format,
        plan_options=tuple(option for option, enabled in flags.items() if enabled),
    )


def _multiple_rows_error(rows: int) -> PostgrestAPIError:
    """The error of a `maybe_single()` read that returned `rows` rows, more
    than one, shaped like the one PostgREST answers a `single()` with, so
    that one check handles both."""
    return PostgrestAPIError(
        {
            "message": "Cannot coerce the result to a single JSON object",
            "code": PostgrestErrorCode.NOT_EXACTLY_ONE_ROW,
            "hint": None,
            "details": f"The result contains {rows} rows",
        },
        status_code=406,
    )


_NO_ROWS = re.compile(r"\b0 rows\b")


def _writes_to_relation(request: PostgrestRequest) -> bool:
    """Whether `request` inserts, upserts, updates or deletes rows of a
    table or view, rather than reading them or calling a function."""
    calls_function = bool(request.path) and request.path[0] == "rpc"
    return request.method in ("POST", "PATCH", "PUT", "DELETE") and not calls_function


def _maybe_single(request: PostgrestRequest) -> PostgrestRequest:
    """`request` read as at most one row.

    A write asks for a JSON object, so that PostgREST rolls back a write of
    more than one row instead of committing it. A read keeps its `Accept`
    header, so that PostgREST answers no row with a success.
    """
    if _writes_to_relation(request):
        return replace(request, shape=ResultShape.SINGLE)
    return request


def _affected_no_row(response: Response) -> bool:
    """Whether `response` is the 406 `PGRST116` PostgREST answers a write
    that asked for a JSON object and affected no row with."""
    if response.status_code != 406:
        return False
    error = _api_error(response)
    return (
        error.code == PostgrestErrorCode.NOT_EXACTLY_ONE_ROW
        and isinstance(error.details, str)
        and _NO_ROWS.search(error.details) is not None
    )


def _maybe_single_row(response: Response, *, relation: bool) -> JSON:
    """The one row of the successful `response` to a `maybe_single()` read
    of a `relation`, or of a function, or `None` when it has none.

    The rows are counted by the `Content-Range` header, which counts a
    function returning an array as one row. Raises `PostgrestAPIError` for more than
    one row, and `InvalidResponseBodyError` for a body that is not JSON, or
    for a `relation` not an array of objects.
    """
    body: JSON = None
    if response.content:
        body = (
            parse_rows(response.content) if relation else parse_json(response.content)
        )
    rows = _content_range_rows(response)
    if rows is None:
        rows = len(body) if isinstance(body, list) else int(body is not None)
    if rows == 0:
        return None
    if rows > 1:
        raise _multiple_rows_error(rows)
    if isinstance(body, list) and len(body) == 1:
        return body[0]
    return body


def _content_range_rows(response: Response) -> int | None:
    """The number of rows the `Content-Range` header of `response` spans,
    `0` for `*`, or `None` without a range in either form."""
    content_range = response.headers.get("content-range")
    if content_range is None:
        return None
    span = content_range.partition("/")[0].strip()
    if span == "*":
        return 0
    first, separator, last = span.partition("-")
    if not (separator and first.isdigit() and last.isdigit()):
        return None
    return int(last) - int(first) + 1


def _range_operand(
    range: tuple[FilterValue, FilterValue] | str, max: str | None
) -> str:
    """The operand of a deprecated range filter: the tuple of v2 and the `min`
    and `max` of the 3.0 alphas with both bounds excluded, as they were sent,
    and a range literal as it is."""
    if isinstance(range, tuple):
        lower, upper = range
        return f"({lower},{upper})"
    return range if max is None else f"({range},{max})"


@dataclass(frozen=True, kw_only=True)
class BaseFilterRequestBuilder:
    request: PostgrestRequest
    negate_next: bool = False

    @property
    def not_(self: Self) -> Self:
        """A copy of this query that negates the filter applied next."""
        return replace(self, negate_next=True)

    def filter(
        self: Self, column: str, operator: FilterOperator | str, criteria: Any
    ) -> Self:
        """Apply filters on a query.

        Args:
            column: The name of the column to apply a filter on, or a JSON
                path such as `data->>key`, where an integer is an array index
                and a key in double quotes, such as `data->>"0"`, is a text key
            operator: The operator to use while filtering. A `FilterOperator` member,
                or a string for an operator it does not list, such as `match`
            criteria: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        if self.negate_next:
            operator = f"not.{operator}"
        key = _sanitize_column(column)
        val = f"{operator}.{_serialize_filter_value(criteria)}"
        request = replace(
            self.request,
            query=self.request.query.set(key, val),
            filter_required_by=self.request.filter_required_by
            if _filters_embedded_resource(key)
            else None,
        )
        return replace(self, negate_next=False, request=request)

    def eq(self: Self, column: str, value: Any) -> Self:
        """An 'equal to' filter.

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.EQ, value)

    def neq(self: Self, column: str, value: Any) -> Self:
        """A 'not equal to' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.NEQ, value)

    def gt(self: Self, column: str, value: Any) -> Self:
        """A 'greater than' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.GT, value)

    def gte(self: Self, column: str, value: Any) -> Self:
        """A 'greater than or equal to' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.GTE, value)

    def lt(self: Self, column: str, value: Any) -> Self:
        """A 'less than' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.LT, value)

    def lte(self: Self, column: str, value: Any) -> Self:
        """A 'less than or equal to' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.LTE, value)

    def is_distinct(self: Self, column: str, value: Any) -> Self:
        """An 'IS DISTINCT FROM' filter. Unlike `neq()`, it treats `NULL`
        as a value, so a row whose column is `NULL` matches any non-null
        `value`. PostgREST reads a `null` operand as text, so `None` is sent
        as the `is` filter it means, `not.is.null`.

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        if value is None:
            negated = replace(self, negate_next=not self.negate_next)
            return negated.filter(column, FilterOperator.IS, None)
        return self.filter(column, FilterOperator.IS_DISTINCT, value)

    def is_(self: Self, column: str, value: Any) -> Self:
        """An 'is' filter

        Args:
            column: The name of the column to apply a filter on
            value: The value to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.IS, value)

    def like(self: Self, column: str, pattern: str) -> Self:
        """A 'LIKE' filter, to use for pattern matching.

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.LIKE, pattern)

    def like_all_of(self: Self, column: str, pattern: str) -> Self:
        """A 'LIKE' filter, to use for pattern matching.

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """

        return self.filter(column, FilterOperator.LIKE_ALL_OF, f"{{{pattern}}}")

    def like_any_of(self: Self, column: str, pattern: str) -> Self:
        """A 'LIKE' filter, to use for pattern matching.

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """

        return self.filter(column, FilterOperator.LIKE_ANY_OF, f"{{{pattern}}}")

    def ilike_all_of(self: Self, column: str, pattern: str) -> Self:
        """A 'ILIKE' filter, to use for pattern matching (case insensitive).

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """

        return self.filter(column, FilterOperator.ILIKE_ALL_OF, f"{{{pattern}}}")

    def ilike_any_of(self: Self, column: str, pattern: str) -> Self:
        """A 'ILIKE' filter, to use for pattern matching (case insensitive).

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """

        return self.filter(column, FilterOperator.ILIKE_ANY_OF, f"{{{pattern}}}")

    def ilike(self: Self, column: str, pattern: str) -> Self:
        """An 'ILIKE' filter, to use for pattern matching (case insensitive).

        Args:
            column: The name of the column to apply a filter on
            pattern: The pattern to filter by

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.ILIKE, pattern)

    @overload
    def or_(
        self: Self, filters: str, *, referenced_table: str | None = None
    ) -> Self: ...
    @overload
    @deprecated("reference_table is renamed to referenced_table, a keyword argument")
    def or_(self: Self, filters: str, reference_table: str) -> Self: ...
    def or_(
        self: Self,
        filters: str,
        reference_table: str | None = None,
        *,
        referenced_table: str | None = None,
    ) -> Self:
        """An 'or' filter

        Args:
            filters: The filters to use, following PostgREST syntax
            reference_table: Deprecated, use `referenced_table`
            referenced_table: The embedded table to filter, instead of the
                table of the query

        Returns:
            A copy of this query with the filter added.
        """
        referenced_table = _renamed(
            "reference_table", reference_table, "referenced_table", referenced_table
        )
        op = "not.or" if self.negate_next else "or"
        key = f"{sanitize_param(referenced_table)}.{op}" if referenced_table else op
        request = replace(
            self.request,
            query=self.request.query.set(key, f"({filters})"),
            filter_required_by=self.request.filter_required_by
            if referenced_table is not None
            else None,
        )
        return replace(self, negate_next=False, request=request)

    def text_search(
        self: Self,
        column: str,
        query: str,
        *,
        type: TextSearchType | None = None,
        config: str | None = None,
    ) -> Self:
        """A full text search filter.

        Args:
            column: The name of the column to search
            query: The text search query
            type: How PostgreSQL parses `query`. Without it, `query` is
                parsed by `to_tsquery`
            config: The text search configuration to use, such as `english`

        Returns:
            A copy of this query with the filter added.
        """
        operator: str = FilterOperator.TEXT_SEARCH
        if type is not None:
            operator = _TEXT_SEARCH_OPERATORS[TextSearchType(type)]
        if config:
            operator = f"{operator}({config})"
        return self.filter(column, operator, query)

    def in_(self: Self, column: str, values: Iterable[FilterValue]) -> Self:
        stringified_values = ",".join(
            _sanitize_in_member(_serialize_filter_value(value))
            for value in _in_members(values)
        )
        return self.filter(column, FilterOperator.IN, f"({stringified_values})")

    def contains(
        self: Self, column: str, value: Iterable[FilterValue] | str | dict[str, JSON]
    ) -> Self:
        if isinstance(value, str):
            return self.filter(column, FilterOperator.CONTAINS, value)
        if not isinstance(value, dict) and isinstance(value, Iterable):
            return self.filter(
                column, FilterOperator.CONTAINS, _sanitize_array_param(value)
            )

        return self.filter(column, FilterOperator.CONTAINS, json.dumps(value))

    def contained_by(
        self: Self, column: str, value: Iterable[FilterValue] | str | dict[str, JSON]
    ) -> Self:
        if isinstance(value, str):
            return self.filter(column, FilterOperator.CONTAINED_BY, value)
        if not isinstance(value, dict) and isinstance(value, Iterable):
            return self.filter(
                column, FilterOperator.CONTAINED_BY, _sanitize_array_param(value)
            )
        return self.filter(column, FilterOperator.CONTAINED_BY, json.dumps(value))

    def overlaps(
        self: Self, column: str, value: Iterable[FilterValue] | str | dict[str, JSON]
    ) -> Self:
        if isinstance(value, str):
            return self.filter(column, FilterOperator.OVERLAPS, value)
        if not isinstance(value, dict) and isinstance(value, Iterable):
            return self.filter(
                column, FilterOperator.OVERLAPS, _sanitize_array_param(value)
            )
        return self.filter(column, FilterOperator.OVERLAPS, json.dumps(value))

    def range_gt(
        self: Self, column: str, range: Range[Any] | Multirange[Any] | str
    ) -> Self:
        """Only rows whose range is strictly to the right of `range`.

        Args:
            column: The name of the range or multirange column to filter on
            range: The range to compare with, such as `Range(1, 5)`, or its
                literal, such as `[1,5)`

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.RANGE_GT, range)

    def range_gte(
        self: Self, column: str, range: Range[Any] | Multirange[Any] | str
    ) -> Self:
        """Only rows whose range does not extend to the left of `range`.

        Args:
            column: The name of the range or multirange column to filter on
            range: The range to compare with, such as `Range(1, 5)`, or its
                literal, such as `[1,5)`

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.RANGE_GTE, range)

    def range_lt(
        self: Self, column: str, range: Range[Any] | Multirange[Any] | str
    ) -> Self:
        """Only rows whose range is strictly to the left of `range`.

        Args:
            column: The name of the range or multirange column to filter on
            range: The range to compare with, such as `Range(1, 5)`, or its
                literal, such as `[1,5)`

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.RANGE_LT, range)

    def range_lte(
        self: Self, column: str, range: Range[Any] | Multirange[Any] | str
    ) -> Self:
        """Only rows whose range does not extend to the right of `range`.

        Args:
            column: The name of the range or multirange column to filter on
            range: The range to compare with, such as `Range(1, 5)`, or its
                literal, such as `[1,5)`

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.RANGE_LTE, range)

    def range_adjacent(
        self: Self, column: str, range: Range[Any] | Multirange[Any] | str
    ) -> Self:
        """Only rows whose range is adjacent to `range`: the two share no
        value and nothing lies between them.

        Args:
            column: The name of the range or multirange column to filter on
            range: The range to compare with, such as `Range(1, 5)`, or its
                literal, such as `[1,5)`

        Returns:
            A copy of this query with the filter added.
        """
        return self.filter(column, FilterOperator.RANGE_ADJACENT, range)

    @deprecated("Use text_search() instead")
    def fts(self: Self, column: str, query: str) -> Self:
        return self.text_search(column, query)

    @deprecated("Use text_search(type=TextSearchType.PLAIN) instead")
    def plfts(self: Self, column: str, query: str) -> Self:
        return self.text_search(column, query, type=TextSearchType.PLAIN)

    @deprecated("Use text_search(type=TextSearchType.PHRASE) instead")
    def phfts(self: Self, column: str, query: str) -> Self:
        return self.text_search(column, query, type=TextSearchType.PHRASE)

    @deprecated("Use text_search(type=TextSearchType.WEB_SEARCH) instead")
    def wfts(self: Self, column: str, query: str) -> Self:
        return self.text_search(column, query, type=TextSearchType.WEB_SEARCH)

    @deprecated("Use contains() instead")
    def cs(self: Self, column: str, values: Iterable[FilterValue]) -> Self:
        return self.filter(
            column, FilterOperator.CONTAINS, _sanitize_array_param(values)
        )

    @deprecated("Use contained_by() instead")
    def cd(self: Self, column: str, values: Iterable[FilterValue]) -> Self:
        return self.filter(
            column, FilterOperator.CONTAINED_BY, _sanitize_array_param(values)
        )

    @deprecated("Use overlaps() instead")
    def ov(
        self: Self, column: str, value: Iterable[FilterValue] | str | dict[str, JSON]
    ) -> Self:
        return self.overlaps(column, value)

    @deprecated("Use range_lt() instead")
    def sl(
        self: Self,
        column: str,
        range: tuple[FilterValue, FilterValue] | str,
        max: str | None = None,
    ) -> Self:
        return self.filter(column, FilterOperator.RANGE_LT, _range_operand(range, max))

    @deprecated("Use range_gt() instead")
    def sr(
        self: Self,
        column: str,
        range: tuple[FilterValue, FilterValue] | str,
        max: str | None = None,
    ) -> Self:
        return self.filter(column, FilterOperator.RANGE_GT, _range_operand(range, max))

    @deprecated("Use range_gte() instead")
    def nxl(
        self: Self,
        column: str,
        range: tuple[FilterValue, FilterValue] | str,
        max: str | None = None,
    ) -> Self:
        return self.filter(column, FilterOperator.RANGE_GTE, _range_operand(range, max))

    @deprecated("Use range_lte() instead")
    def nxr(
        self: Self,
        column: str,
        range: tuple[FilterValue, FilterValue] | str,
        max: str | None = None,
    ) -> Self:
        return self.filter(column, FilterOperator.RANGE_LTE, _range_operand(range, max))

    @deprecated("Use range_adjacent() instead")
    def adj(
        self: Self,
        column: str,
        range: tuple[FilterValue, FilterValue] | str,
        max: str | None = None,
    ) -> Self:
        return self.filter(
            column, FilterOperator.RANGE_ADJACENT, _range_operand(range, max)
        )

    def match(self: Self, query: dict[str, str | int]) -> Self:
        updated_query = self

        if not query:
            raise ValueError(
                "query dictionary should contain at least one key-value pair"
            )

        for key, value in query.items():
            updated_query = updated_query.eq(key, value)

        return updated_query

    def max_affected(self: Self, value: int) -> Self:
        """Set the maximum number of rows that can be affected by the query.

        Only available in PostgREST v13+ and only works with PATCH and DELETE methods.

        Args:
            value: The maximum number of rows that can be affected

        Returns:
            A copy of this query with the maximum set.
        """
        return replace(self, request=_max_affected(self.request, value))


@dataclass(frozen=True, kw_only=True)
class BaseSelectRequestBuilder(BaseFilterRequestBuilder):
    @overload
    def order(
        self: Self,
        column: str,
        *,
        desc: bool = False,
        nulls_first: bool | None = None,
        referenced_table: str | None = None,
    ) -> Self: ...
    @overload
    @deprecated(
        "nullsfirst and foreign_table are renamed to nulls_first and referenced_table"
    )
    def order(
        self: Self,
        column: str,
        *,
        desc: bool = False,
        nullsfirst: bool | None = None,
        foreign_table: str | None = None,
    ) -> Self: ...
    def order(
        self: Self,
        column: str,
        *,
        desc: bool = False,
        nulls_first: bool | None = None,
        referenced_table: str | None = None,
        nullsfirst: bool | None = None,
        foreign_table: str | None = None,
    ) -> Self:
        """Sort the returned rows in some specific order.

        Chained calls add tie breakers: each column sorts the rows that the
        earlier columns leave tied.

        Args:
            column: The column to order by
            desc: Whether the rows should be ordered in descending order or not.
            nulls_first: Whether nulls come first, or last when `False`.
                Without it, the default of PostgreSQL applies.
            referenced_table: The embedded table whose rows are ordered,
                instead of the table of the query
            nullsfirst: Deprecated, use `nulls_first`
            foreign_table: Deprecated, use `referenced_table`

        Returns:
            A copy of this query sorted by `column`.
        """
        nulls_first = _renamed("nullsfirst", nullsfirst, "nulls_first", nulls_first)
        referenced_table = _renamed(
            "foreign_table", foreign_table, "referenced_table", referenced_table
        )
        key = f"{referenced_table}.order" if referenced_table else "order"
        order = f"{column}.{'desc' if desc else 'asc'}"
        nulls = (
            f".{'nullsfirst' if nulls_first else 'nullslast'}"
            if nulls_first is not None
            else ""
        )
        ordering = f"{order}{nulls}"
        if previous := self.request.query.get(key):
            ordering = f"{previous},{ordering}"
        query = self.request.query.override(key, ordering)
        return replace(self, request=replace(self.request, query=query))

    def strip_nulls(self: Self) -> Self:
        """Strip null values from the response data.

        Only available in PostgREST v11.2+. It cannot be combined with
        `csv()`, `geojson()` or `explain()`, and raises `ValueError` when it
        is.
        """
        return replace(self, request=replace(self.request, strip_nulls=True))

    @overload
    def limit(
        self: Self, count: int, *, referenced_table: str | None = None
    ) -> Self: ...
    @overload
    @deprecated("size and foreign_table are renamed to count and referenced_table")
    def limit(self: Self, *, size: int, foreign_table: str | None = None) -> Self: ...
    @overload
    @deprecated("foreign_table is renamed to referenced_table")
    def limit(self: Self, count: int, *, foreign_table: str) -> Self: ...
    def limit(
        self: Self,
        count: int | None = None,
        *,
        referenced_table: str | None = None,
        size: int | None = None,
        foreign_table: str | None = None,
    ) -> Self:
        """Limit the number of rows returned by a query.

        Args:
            count: The number of rows to be returned
            referenced_table: The embedded table whose rows are limited,
                instead of the table of the query
            size: Deprecated, use `count`
            foreign_table: Deprecated, use `referenced_table`

        Returns:
            A copy of this query with the limit set.

        Raises:
            TypeError: If no number of rows is given.
        """
        count = _renamed("size", size, "count", count)
        if count is None:
            raise TypeError("limit() is missing the number of rows, count")
        referenced_table = _renamed(
            "foreign_table", foreign_table, "referenced_table", referenced_table
        )
        query = self.request.query.set(
            f"{referenced_table}.limit" if referenced_table else "limit", count
        )
        return replace(self, request=replace(self.request, query=query))

    @overload
    def offset(
        self: Self, count: int, *, referenced_table: str | None = None
    ) -> Self: ...
    @overload
    @deprecated("size is renamed to count")
    def offset(self: Self, *, size: int) -> Self: ...
    def offset(
        self: Self,
        count: int | None = None,
        *,
        referenced_table: str | None = None,
        size: int | None = None,
    ) -> Self:
        """Skip the first rows of the result.

        Args:
            count: The number of rows to skip
            referenced_table: The embedded table whose rows are skipped,
                instead of the table of the query
            size: Deprecated, use `count`

        Returns:
            A copy of this query with the offset set.

        Raises:
            TypeError: If no number of rows is given.
        """
        count = _renamed("size", size, "count", count)
        if count is None:
            raise TypeError("offset() is missing the number of rows, count")
        query = self.request.query.set(
            f"{referenced_table}.offset" if referenced_table else "offset", count
        )
        return replace(self, request=replace(self.request, query=query))

    @overload
    def range(
        self: Self, start: int, end: int, *, referenced_table: str | None = None
    ) -> Self: ...
    @overload
    @deprecated("foreign_table is renamed to referenced_table, a keyword argument")
    def range(self: Self, start: int, end: int, foreign_table: str) -> Self: ...
    def range(
        self: Self,
        start: int,
        end: int,
        foreign_table: str | None = None,
        *,
        referenced_table: str | None = None,
    ) -> Self:
        """Limit the result to the rows from `start` to `end`, both included
        and counted from zero.

        Args:
            start: The index of the first row
            end: The index of the last row
            foreign_table: Deprecated, use `referenced_table`
            referenced_table: The embedded table whose rows are limited,
                instead of the table of the query

        Returns:
            A copy of this query with the range set.
        """
        referenced_table = _renamed(
            "foreign_table", foreign_table, "referenced_table", referenced_table
        )
        return self.offset(start, referenced_table=referenced_table).limit(
            end - start + 1, referenced_table=referenced_table
        )


@dataclass(frozen=True, kw_only=True)
class BaseRPCRequestBuilder(BaseSelectRequestBuilder):
    def select(
        self,
        *columns: str,
    ) -> Self:
        """Run a SELECT query.

        Args:
            *columns: The names of the columns to fetch.

        Returns:
            `BaseSelectRequestBuilder`
        """
        _method, params, _headers, _json = pre_select(*columns, count=None)
        request = replace(
            self.request,
            query=self.request.query.merge(params),
            headers=self.request.headers.set("Prefer", "return=representation"),
        )
        return replace(self, request=request)


@dataclass(frozen=True, kw_only=True)
class BaseRequestClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    executor: HttpIO
    base_url: URL
    default_headers: Headers
    request: PostgrestRequest

    def retry(self, enabled: bool) -> Self:
        """Switch retries on or off for this query, overriding the `retry` of
        the client. Only a GET or HEAD request is ever retried, since a write
        could take effect twice."""
        validate_retry_switch(enabled)
        return replace(self, request=replace(self.request, retry=enabled))

    def dry_run(self) -> Self:
        """Run the request and roll its transaction back, so that nothing is
        persisted while the response is what it would have been:

            response = (
                client.table("countries")
                .insert({"name": "Atlantis"})
                .dry_run()
                .execute()
            )

        PostgREST rolls back only when its `db-tx-end` setting allows the
        override; `execute()` raises `PostgrestAPIError` when the response shows that
        it committed instead.
        """
        return replace(self, request=_dry_run(self.request))

    def request_timeout(self, seconds: float) -> Self:
        """Fail with `SupabaseRequestTimeoutError` once a request of this query goes
        `seconds` without progress, overriding the timeout of the client."""
        validate_request_timeout(seconds)
        return replace(self, request=replace(self.request, timeout=seconds))


def _api_error(response: Response) -> PostgrestAPIError:
    """The `PostgrestAPIError` of an error response. A body that is not a PostgREST
    error, as a proxy or a gateway sends, is described by its status and
    kept in `details`: PostgREST always names its errors in `message`."""
    try:
        json_obj = APIErrorFromJSON.model_validate_json(response.content)
    except ValidationError:
        json_obj = None
    if json_obj is None or not json_obj.message:
        error = generate_default_error_message(response)
    else:
        error = dict(json_obj)
    return PostgrestAPIError(error, status_code=response.status_code, response=response)


def _rolled_back(response: Response) -> bool:
    applied = response.headers.get("Preference-Applied") or ""
    return "tx=rollback" in {preference.strip() for preference in applied.split(",")}


def _committed_dry_run_error(response: Response) -> PostgrestAPIError:
    return PostgrestAPIError(
        {
            "message": "The dry run was committed: PostgREST applied no tx=rollback",
            "code": str(response.status_code),
            "hint": "A rollback needs db-tx-end = commit-allow-override on the server",
            "details": response.headers.get("Preference-Applied"),
        },
        status_code=response.status_code,
        response=response,
    )


def _raise_for_failure(response: Response, *, dry_run: bool) -> None:
    """Raise `PostgrestAPIError` for an answer that is not a success, or that
    committed a dry run: PostgREST accepts `tx=rollback` whatever its
    `db-tx-end` setting, and lists it in `Preference-Applied` only when it
    rolled back."""
    if not response.is_success:
        raise _api_error(response)
    if dry_run and not _rolled_back(response):
        raise _committed_dry_run_error(response)


def _invalid_response_error(response: Response) -> PostgrestAPIError:
    """The error of a success response whose body is not in the shape the
    query asked for, with the body in `details`."""
    return PostgrestAPIError(
        {
            "message": "The response body is not the JSON the query asked for",
            "code": str(response.status_code),
            "hint": None,
            "details": _decode_body(response),
        },
        status_code=response.status_code,
        response=response,
    )


def _counted(request: PostgrestRequest, method: CountMethod) -> PostgrestRequest:
    """`request` asking PostgREST to count the rows it matches with
    `method`."""
    return replace(
        request, headers=_preferring(request.headers, f"count={CountMethod(method)}")
    )


def _head(request: PostgrestRequest) -> PostgrestRequest:
    """`request` sent as a `HEAD` request, which carries no body back.

    The arguments of a function call move to the query parameters. Raises
    `ValueError` for a write, which a `HEAD` request cannot perform, and for
    arguments PostgREST would read as something else as query parameters,
    see `_rpc_arguments_fit_query`.
    """
    if request.method in ("GET", "HEAD"):
        return replace(request, method="HEAD")
    calls_function = bool(request.path) and request.path[0] == "rpc"
    if not calls_function:
        raise ValueError(f"head() applies to a select, not to a {request.method}")
    arguments = request.body if isinstance(request.body, dict) else {}
    if not _rpc_arguments_fit_query(arguments):
        raise ValueError(
            "head() sends the arguments as query parameters, where PostgREST "
            "would read some of them as options or filters, a None as text, "
            "or a list or dict as text whose form depends on the parameter type"
        )
    query = request.query
    for name, value in arguments.items():
        query = query.set(name, _rpc_query_param(value))
    return replace(request, method="HEAD", query=query, body={})


def _required_count(response: Response) -> int:
    """The count in `response`, whose request asked for one."""
    count = _response_count(response)
    if count is None:
        raise PostgrestAPIError(
            {
                "message": "The response has no count, which the query asked for",
                "code": str(response.status_code),
                "hint": None,
                "details": response.headers.get("content-range"),
            },
            status_code=response.status_code,
            response=response,
        )
    return count


@dataclass(frozen=True, kw_only=True)
class CountableRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO), Data](
    BaseRequestClient[HttpIO], ABC
):
    """A query that can ask for the number of rows it matches next to its
    data, with `count()`."""

    @abstractmethod
    def _data(self, request: PostgrestRequest, response: Response) -> Data:
        """The data of `response` to `request`, after raising `PostgrestAPIError` for a
        failure."""

    def count(
        self, method: CountMethod = CountMethod.EXACT
    ) -> CountedRequestBuilder[HttpIO, Data]:
        """Ask for the number of rows the query matches next to its data.

        `limit()` and `range()` do not reduce the count. Follow it with
        `head()` to count without reading rows.

        Args:
            method: How PostgREST counts the rows.

        Returns:
            The query, resolving to a `CountedResponse`.

        Examples:
            Read a page of rows and the total:

            ```python
            response = await client.from_("books").select("*").range(0, 9).count().execute()
            total: int = response.count
            ```
        """
        return CountedRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_counted(self.request, method),
            decode=self._data,
        )


@dataclass(frozen=True, kw_only=True)
class CountedRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO), Data](
    BaseRequestClient[HttpIO]
):
    """A query that resolves to its data and the number of rows it matches,
    see `CountableRequestBuilder.count`."""

    decode: Callable[[PostgrestRequest, Response], Data]
    """Reads the data of a response."""

    def head(self) -> CountRequestBuilder[HttpIO]:
        """Send a `HEAD` request, which carries no rows back, and resolve to
        the count alone.

        Returns:
            This query as a `HEAD` request, resolving to the count.

        Raises:
            ValueError: After an insert, upsert, update or delete, which a
                `HEAD` request cannot perform, or for a function call with an
                argument PostgREST would read as something else as a query
                parameter: one named like an option such as `limit`, a
                `None`, a list or dict, or a value that starts like a filter.

        Examples:
            Count rows without reading them:

            ```python
            total = await client.from_("books").select("*").count().head().execute()
            ```
        """
        return CountRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_head(self.request),
        )

    @handle_http_io
    def execute(self) -> HttpMethod[CountedResponse[Data]]:
        """Execute the query.

        Returns:
            The data of the query and the number of rows it matches.

        Raises:
            PostgrestAPIError: If the API raised an error, or answered without a
                count.
        """
        response = yield self.request
        data = self.decode(self.request, response)
        count = 0 if _affected_no_row(response) else _required_count(response)
        return CountedResponse(data, count)


@dataclass(frozen=True, kw_only=True)
class CountRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](BaseRequestClient[HttpIO]):
    """A `HEAD` request that resolves to the number of rows it matches, see
    `CountedRequestBuilder.head`."""

    @handle_http_io
    def execute(self) -> HttpMethod[int]:
        """Execute the query.

        Returns:
            The number of rows the query matches.

        Raises:
            PostgrestAPIError: If the API raised an error, or answered without a
                count.
        """
        response = yield self.request
        _raise_for_failure(response, dry_run=self.request.dry_run)
        return _required_count(response)


@dataclass(frozen=True, kw_only=True)
class HeadRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](BaseRequestClient[HttpIO]):
    """A `HEAD` request, which carries no rows back. See `count()` to count
    rows without reading them."""

    @handle_http_io
    def execute(self) -> HttpMethod[None]:
        """Execute the query.

        Returns:
            `None`, since the request carries no rows back.

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        _raise_for_failure(response, dry_run=self.request.dry_run)


@dataclass(frozen=True, kw_only=True)
class QueryRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, list[dict[str, JSON]]]
):
    def select(self, *columns: str) -> Self:
        """Choose the columns of the returned rows.

        Args:
            *columns: The names of the columns to return.

        Returns:
            A copy of this query returning `columns`.
        """
        return replace(self, request=_select_returned(self.request, *columns))

    def single(self) -> SingleRequestBuilder[HttpIO]:
        """Specify that the query will only return a single row in response.

        Caution:
            The API will raise an error if the query returned more than one row.
        """
        return SingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.SINGLE),
        )

    def maybe_single(self) -> MaybeSingleRequestBuilder[HttpIO]:
        """Retrieves at most one row from the result, or `None` when there is none.

        A write that affects more than one row is rolled back by PostgREST.

        Caution:
            Executing raises `PostgrestAPIError` with code `PGRST116` when the result
            holds more than one row.
        """
        return MaybeSingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_maybe_single(self.request),
        )

    def csv(self) -> TextRequestBuilder[HttpIO]:
        """Specify that the query must retrieve data as a single CSV string."""
        return TextRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.CSV),
        )

    def geojson(self) -> SingleRequestBuilder[HttpIO]:
        """Specify that the query must retrieve the rows as one GeoJSON
        `FeatureCollection`, which needs the PostGIS extension.

        The response is a `SingleAPIResponse` whose `data` is the
        `FeatureCollection`.
        """
        return SingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.GEOJSON),
        )

    @overload
    def explain(self) -> ExplainRequestBuilder[HttpIO]: ...

    @overload
    def explain(
        self,
        *,
        analyze: bool,
        verbose: bool,
        settings: bool,
        buffers: bool,
        wal: bool,
        format: Literal["text"],
    ) -> ExplainRequestBuilder[HttpIO]: ...

    @overload
    def explain(
        self,
        *,
        analyze: bool,
        verbose: bool,
        settings: bool,
        buffers: bool,
        wal: bool,
        format: Literal["json"],
    ) -> QueryRequestBuilder[HttpIO]: ...

    def explain(
        self,
        *,
        analyze: bool = False,
        verbose: bool = False,
        settings: bool = False,
        buffers: bool = False,
        wal: bool = False,
        format: Literal["text", "json"] = "text",
    ) -> ExplainRequestBuilder[HttpIO] | QueryRequestBuilder[HttpIO]:
        request = _explain(
            self.request,
            analyze=analyze,
            verbose=verbose,
            settings=settings,
            buffers=buffers,
            wal=wal,
            format=format,
        )
        if format == "text":
            return ExplainRequestBuilder(
                executor=self.executor,
                base_url=self.base_url,
                default_headers=self.default_headers,
                request=request,
            )
        return QueryRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=request,
        )

    @override
    def _data(
        self, request: PostgrestRequest, response: Response
    ) -> list[dict[str, JSON]]:
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            return APIResponse.from_http_request_response(response).data
        except InvalidResponseBodyError as e:
            raise _invalid_response_error(response) from e

    @handle_http_io
    def execute(self) -> HttpMethod[APIResponse]:
        """Execute the query.

        Tip:
            This is the last method called, after the query is built.

        Returns:
            `APIResponse`

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        return APIResponse(data=self._data(self.request, response))


@dataclass(frozen=True, kw_only=True)
class SingleRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, dict[str, JSON]]
):
    @override
    def _data(self, request: PostgrestRequest, response: Response) -> dict[str, JSON]:
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            return SingleAPIResponse.from_http_request_response(response).data
        except InvalidResponseBodyError as e:
            raise _invalid_response_error(response) from e

    @handle_http_io
    def execute(self) -> HttpMethod[SingleAPIResponse]:
        """Execute the query.

        Tip:
            This is the last method called, after the query is built.

        Returns:
            `SingleAPIResponse`

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        return SingleAPIResponse(data=self._data(self.request, response))


@dataclass(frozen=True, kw_only=True)
class TextRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, str]
):
    @override
    def _data(self, request: PostgrestRequest, response: Response) -> str:
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            return TextAPIResponse.from_http_request_response(response).data
        except UnicodeDecodeError as e:
            raise _invalid_response_error(response) from e

    @handle_http_io
    def execute(self) -> HttpMethod[TextAPIResponse]:
        """Execute the query.

        Tip:
            This is the last method called, after the query is built.

        Returns:
            `TextAPIResponse`

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        return TextAPIResponse(data=self._data(self.request, response))


@dataclass(frozen=True, kw_only=True)
class ExplainRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    BaseRequestClient[HttpIO]
):
    @handle_http_io
    def execute(self) -> HttpMethod[str]:
        r = yield self.request
        _raise_for_failure(r, dry_run=self.request.dry_run)
        return r.content.decode("utf-8")


@dataclass(frozen=True, kw_only=True)
class MaybeSingleRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, dict[str, JSON] | None]
):
    @override
    def _data(
        self, request: PostgrestRequest, response: Response
    ) -> dict[str, JSON] | None:
        write = _writes_to_relation(request)
        if write and _affected_no_row(response):
            return None
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            if write:
                row = parse_object(response.content) if response.content else None
            else:
                row = _maybe_single_row(response, relation=True)
        except InvalidResponseBodyError as e:
            raise _invalid_response_error(response) from e
        if row is None:
            return None
        if not isinstance(row, dict):
            raise _invalid_response_error(response)
        return row

    @handle_http_io
    def execute(self) -> HttpMethod[SingleAPIResponse | None]:
        """Execute the query.

        Returns:
            The `SingleAPIResponse` of the row, or `None` when there is none.

        Raises:
            PostgrestAPIError: If the API raised an error, or the result holds more
                than one row.
        """
        response = yield self.request
        row = self._data(self.request, response)
        return None if row is None else SingleAPIResponse(data=row)


@dataclass(frozen=True, kw_only=True)
class RPCMaybeSingleRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, JSON]
):
    @override
    def _data(self, request: PostgrestRequest, response: Response) -> JSON:
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            return _maybe_single_row(response, relation=False)
        except InvalidResponseBodyError as e:
            raise _invalid_response_error(response) from e

    @handle_http_io
    def execute(self) -> HttpMethod[RPCResponse | None]:
        """Execute the function call.

        Returns:
            The `RPCResponse` of the row, or `None` when there is none.

        Raises:
            PostgrestAPIError: If the API raised an error, or the result holds more
                than one row.
        """
        response = yield self.request
        row = self._data(self.request, response)
        return None if row is None else RPCResponse(data=row)


@dataclass(frozen=True, kw_only=True)
class RPCFilterRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, JSON], BaseRPCRequestBuilder
):
    def csv(self) -> TextRequestBuilder[HttpIO]:
        """Specify that the query must retrieve data as a single CSV string."""
        return TextRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.CSV),
        )

    def geojson(self) -> SingleRequestBuilder[HttpIO]:
        """Specify that the query must retrieve the rows as one GeoJSON
        `FeatureCollection`, which needs the PostGIS extension.

        The response is a `SingleAPIResponse` whose `data` is the
        `FeatureCollection`.
        """
        return SingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.GEOJSON),
        )

    def single(self) -> SingleRequestBuilder[HttpIO]:
        """Specify that the query will only return a single row in response.

        Caution:
            The API will raise an error if the query returned more than one row.
        """
        return SingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=replace(self.request, shape=ResultShape.SINGLE),
        )

    def maybe_single(self) -> RPCMaybeSingleRequestBuilder[HttpIO]:
        """Retrieves at most one row from the result, or `None` when there is none.

        The rows are counted by the `Content-Range` header, so a function
        that returns an array is one row, whose value is the array. An array
        of one element cannot be told apart from a set of one row, so it
        resolves to that element.

        Caution:
            Executing raises `PostgrestAPIError` with code `PGRST116` when the result
            holds more than one row.
        """
        return RPCMaybeSingleRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=self.request,
        )

    def head(self) -> HeadRequestBuilder[HttpIO]:
        """Send the call as a `HEAD` request, which carries no result back,
        with its arguments as query parameters. See `count()` to count rows
        without reading them.

        Returns:
            This call as a `HEAD` request.

        Raises:
            ValueError: If PostgREST would read an argument as something
                else as a query parameter: one named like an option such as
                `limit`, a `None`, a list or dict, or a value that starts like
                a filter.
        """
        return HeadRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_head(self.request),
        )

    @override
    def _data(self, request: PostgrestRequest, response: Response) -> JSON:
        _raise_for_failure(response, dry_run=request.dry_run)
        try:
            return _rpc_data(response)
        except InvalidResponseBodyError as e:
            raise _invalid_response_error(response) from e

    @handle_http_io
    def execute(self) -> HttpMethod[RPCResponse]:
        """Execute the query.

        Tip:
            This is the last method called, after the query is built.

        Returns:
            `RPCResponse`

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        return RPCResponse(data=self._data(self.request, response))


@dataclass(frozen=True, kw_only=True)
class SelectRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    QueryRequestBuilder[HttpIO], BaseSelectRequestBuilder
):
    def head(self) -> HeadRequestBuilder[HttpIO]:
        """Send a `HEAD` request, which carries no rows back. See `count()`
        to count rows without reading them.

        Returns:
            This query as a `HEAD` request.
        """
        return HeadRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_head(self.request),
        )


def _all(request: PostgrestRequest) -> PostgrestRequest:
    return replace(request, filter_required_by=None)


@dataclass(frozen=True, kw_only=True)
class ReturningMutationRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    QueryRequestBuilder[HttpIO], BaseSelectRequestBuilder
):
    """The query of an `update()` or a `delete()` that returns the rows it
    affects, see `MutationRequestBuilder.select`.

    It refuses to send until a filter, or `all()`, names the rows it affects.
    """

    def all(self) -> Self:
        """Run the request without a filter on purpose, see
        `MutationRequestBuilder.all`."""
        return replace(self, request=_all(self.request))


@dataclass(frozen=True, kw_only=True)
class MutationRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, None], BaseSelectRequestBuilder
):
    """The query of an `update()` or a `delete()`, which returns no rows
    until `select()` asks for them.

    It refuses to send until a filter, or `all()`, names the rows it affects.
    """

    def all(self) -> Self:
        """Run the request without a filter on purpose.

        An `update()` or `delete()` without a filter raises `ValueError`
        instead of being sent, since without a limit it affects every row in
        the table. `all()` states that this is intended. It adds nothing to
        the request, and a filter applied before or after it still applies.
        """
        return replace(self, request=_all(self.request))

    def select(self, *columns: str) -> ReturningMutationRequestBuilder[HttpIO]:
        """Return the rows the write affects, which it does not by default.

        Args:
            *columns: The names of the columns to return, all of them when
                none is given.

        Returns:
            The query, resolving to the affected rows.
        """
        return ReturningMutationRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_select_returned(self.request, *columns),
            negate_next=self.negate_next,
        )

    @override
    def _data(self, request: PostgrestRequest, response: Response) -> None:
        _raise_for_failure(response, dry_run=request.dry_run)

    @handle_http_io
    def execute(self) -> HttpMethod[None]:
        """Execute the query.

        Returns:
            `None`, since the request carries no rows back.

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        self._data(self.request, response)


@dataclass(frozen=True, kw_only=True)
class WriteRequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)](
    CountableRequestBuilder[HttpIO, None]
):
    """The query of an `insert()` or an `upsert()`, which returns no rows
    until `select()` asks for them."""

    def select(self, *columns: str) -> QueryRequestBuilder[HttpIO]:
        """Return the rows the write affects, which it does not by default.

        Args:
            *columns: The names of the columns to return, all of them when
                none is given.

        Returns:
            The query, resolving to the affected rows. PostgREST ignores
            filters, ordering and limits on an insert, so only the shape of
            the returned rows can be changed, with `select`, `single`,
            `maybe_single`, `csv` and `explain`.
        """
        return QueryRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=_select_returned(self.request, *columns),
        )

    @override
    def _data(self, request: PostgrestRequest, response: Response) -> None:
        _raise_for_failure(response, dry_run=request.dry_run)

    @handle_http_io
    def execute(self) -> HttpMethod[None]:
        """Execute the query.

        Returns:
            `None`, since the request carries no rows back.

        Raises:
            PostgrestAPIError: If the API raised an error.
        """
        response = yield self.request
        self._data(self.request, response)


@dataclass(frozen=True, kw_only=True)
class RequestBuilder[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    executor: HttpIO
    base_url: URL
    default_headers: Headers

    def select(self, *columns: str) -> SelectRequestBuilder[HttpIO]:
        """Run a SELECT query.

        Args:
            *columns: The names of the columns to fetch.

        Returns:
            `SelectRequestBuilder`
        """
        method, params, headers, json = pre_select(*columns)
        request = PostgrestRequest(
            path=[],
            query=params,
            method=method,
            headers=headers,
            body=json,
        )
        return SelectRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=request,
        )

    def insert(
        self,
        json: RequestBody,
        *,
        upsert: bool = False,
        default_to_null: bool = True,
    ) -> WriteRequestBuilder[HttpIO]:
        """Run an INSERT query, which returns no rows until `select()` asks
        for them.

        Args:
            json: The row to insert, a mapping of column names to values, or
                a list of rows. The `Insert` TypedDicts that `supabase gen
                types --lang python` generates can be given as they are: a
                `datetime` or a `UUID` is sent as its string and `bytes` as
                the `\\x` hex text PostgreSQL reads for `bytea`. Raises
                `TypeError` for a value that is neither a row nor a list of
                rows, or that does not serialize.
            upsert: Whether the query should be an upsert.
            default_to_null: Make missing fields default to `null`.
                Otherwise, use the default value for the column.
                Only applies for bulk inserts.

        Returns:
            `WriteRequestBuilder`
        """
        method, params, headers, body = pre_insert(
            _rows_payload(json, "insert"),
            count=None,
            returning=False,
            upsert=upsert,
            default_to_null=default_to_null,
        )
        return WriteRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=PostgrestRequest(
                path=[], query=params, method=method, headers=headers, body=body
            ),
        )

    def upsert(
        self,
        json: RequestBody,
        *,
        ignore_duplicates: bool = False,
        on_conflict: str = "",
        default_to_null: bool = True,
    ) -> WriteRequestBuilder[HttpIO]:
        """Run an upsert (INSERT ... ON CONFLICT DO UPDATE) query, which
        returns no rows until `select()` asks for them.

        Args:
            json: The row to insert, a mapping of column names to values, or
                a list of rows, serialized as `insert()` does.
            ignore_duplicates: Whether duplicate rows should be ignored.
            on_conflict: Specified columns to be made to work with UNIQUE constraint.
            default_to_null: Make missing fields default to `null`. Otherwise, use the
                default value for the column. This only applies when inserting new rows,
                not when merging with existing rows under `ignore_duplicates=False`.
                This also only applies when doing bulk upserts.

        Returns:
            `WriteRequestBuilder`
        """
        method, params, headers, body = pre_upsert(
            _rows_payload(json, "upsert"),
            count=None,
            returning=False,
            ignore_duplicates=ignore_duplicates,
            on_conflict=on_conflict,
            default_to_null=default_to_null,
        )
        return WriteRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=PostgrestRequest(
                path=[], query=params, method=method, headers=headers, body=body
            ),
        )

    def update(self, json: Mapping[str, object]) -> MutationRequestBuilder[HttpIO]:
        """Run an UPDATE query, which returns no rows until `select()` asks
        for them.

        Args:
            json: The updated fields, a mapping of column names to values,
                serialized as `insert()` does.

        Returns:
            `MutationRequestBuilder`. Executing it without a filter
            raises `ValueError` before anything is sent, since it would
            update every row in the table. Call `all()` to do so on purpose.
        """
        method, params, headers, body = pre_update(
            _row_payload(json, "update"), count=None, returning=False
        )
        return MutationRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=PostgrestRequest(
                path=[],
                query=params,
                method=method,
                headers=headers,
                body=body,
                filter_required_by=Mutation.UPDATE,
            ),
        )

    def delete(self) -> MutationRequestBuilder[HttpIO]:
        """Run a DELETE query, which returns no rows until `select()` asks
        for them.

        Returns:
            `MutationRequestBuilder`. Executing it without a filter
            raises `ValueError` before anything is sent, since it would
            delete every row in the table. Call `all()` to do so on purpose.
        """
        method, params, headers, body = pre_delete(count=None, returning=False)
        return MutationRequestBuilder(
            executor=self.executor,
            base_url=self.base_url,
            default_headers=self.default_headers,
            request=PostgrestRequest(
                path=[],
                query=params,
                method=method,
                headers=headers,
                body=body,
                filter_required_by=Mutation.DELETE,
            ),
        )
