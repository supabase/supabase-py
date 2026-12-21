from __future__ import annotations

import json
import re
import warnings
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter
from pydantic_core import PydanticSerializationError, to_jsonable_python
from supabase_utils.types import JSONParser

from .infinity import _infinity
from .vector import Vector

if TYPE_CHECKING:
    from supabase_utils.types import JSON
    from yarl import URL

_PYTHON: TypeAdapter[Any] = TypeAdapter(Any)


class _Literal:
    """A value that PostgreSQL reads from its text, `str()` of it, which is
    how it is written and filtered by."""

    __slots__ = ()


def _renamed[T](old_name: str, old: T | None, new_name: str, new: T | None) -> T | None:
    """The value of a parameter given by its new name, or by the name
    `old_name` it had in v2, with a `DeprecationWarning` for the old name.

    Raises `TypeError` when both names are given.
    """
    if old is None:
        return new
    if new is not None:
        raise TypeError(f"pass {new_name} only, not {old_name} as well")
    warnings.warn(
        f"{old_name} is deprecated and will be removed in v4; use {new_name}",
        DeprecationWarning,
        stacklevel=3,
    )
    return old


def _serialize_filter_value(value: Any) -> str:
    """Serialize a filter value into the wire format PostgREST expects.

    ``None`` maps to ``null``, booleans to ``true``/``false``, and dicts/lists
    to compact JSON, instead of the plain ``str()`` result (e.g. ``"None"``).

    A ``datetime`` becomes ISO 8601 with its UTC offset, so the server does
    not read it in the database time zone. A naive ``datetime`` is taken as
    UTC. ``bytes`` become the ``\\x`` hex text PostgreSQL reads for ``bytea``.
    A ``date`` or a ``datetime`` read from ``infinity`` or ``-infinity`` is
    sent as it.
    """
    if value is None:
        return "null"
    infinity = _infinity(value)
    if infinity is not None:
        return infinity
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "\\x" + bytes(value).hex()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            value = value.replace(tzinfo=UTC)
        return value.isoformat()
    return str(value)


def _serialize_json_filter_value(value: Any) -> str:
    """Serialize a filter value as compact JSON, the operand of a filter on
    a JSON path read with `->`, so the string `Ada` is sent as `"Ada"`. A
    `datetime` is sent as `_serialize_filter_value` sends it, and a value
    that is not JSON raises `TypeError`."""
    if isinstance(value, datetime):
        value = _serialize_filter_value(value)
    jsonable = _jsonable(value, "a filter on a JSON path takes a JSON value")
    return json.dumps(jsonable, separators=(",", ":"))


def _postgres_text(value: object) -> object:
    """`value`, dumped to plain Python, with every `bytes` in it as the `\\x`
    hex text PostgreSQL reads for `bytea`, which pydantic would otherwise
    send decoded as UTF-8, every range as its literal, and every `date` or
    `datetime` read from `infinity` or `-infinity` as it."""
    infinity = _infinity(value)
    if infinity is not None:
        return infinity
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "\\x" + bytes(value).hex()
    if isinstance(value, _Literal):
        return str(value)
    if isinstance(value, Mapping):
        mapping: Mapping[object, object] = value
        return {key: _postgres_text(item) for key, item in mapping.items()}
    if isinstance(value, Iterable) and not isinstance(value, str):
        items: Iterable[object] = value
        return [_postgres_text(item) for item in items]
    return value


def _jsonable(value: object, error: str) -> JSON:
    """`value` as plain JSON, serialized the way pydantic serializes it, so a
    `datetime` or a `UUID` becomes its string, with `bytes` as the `\\x` hex
    text PostgreSQL reads for `bytea`, or `TypeError` with `error` when it
    cannot be.

    Pydantic first dumps the value to plain Python, so a model or a
    dataclass becomes a mapping and the `bytes` it holds are reached.
    """
    try:
        plain = _postgres_text(_PYTHON.dump_python(value, mode="python"))
        jsonable = to_jsonable_python(plain)
    except PydanticSerializationError as cause:
        raise TypeError(error) from cause
    return JSONParser.validate_python(jsonable)


def _rows_payload(rows: object, method: str) -> JSON:
    """`rows` as the payload of the write `method`: one JSON object for a
    row, a list of them for an iterable of rows, or `TypeError`."""
    error = (
        f"{method}() takes a row, a mapping of column names to values, or an "
        "iterable of rows"
    )
    payload = _jsonable(rows, error)
    if isinstance(payload, Mapping):
        return payload
    if (
        isinstance(payload, Sequence)
        and not isinstance(payload, str)
        and all(isinstance(row, Mapping) for row in payload)
    ):
        return list(payload)
    raise TypeError(error)


def _row_payload(values: object, method: str) -> JSON:
    """`values` as the payload of the write `method`: one JSON object, or
    `TypeError`."""
    error = f"{method}() takes a mapping of column names to values"
    payload = _jsonable(values, error)
    if isinstance(payload, Mapping):
        return payload
    raise TypeError(error)


def _in_members(values: Iterable[Any]) -> tuple[Any, ...]:
    """`values` as a tuple, rejecting `None`, since PostgREST reads every
    member of an `in` list as a quoted literal, so `null` there is the text
    `'null'` and never matches a `NULL` row."""
    members = tuple(values)
    if any(member is None for member in members):
        raise ValueError(
            "in_() cannot match NULL, use is_() for NULL or combine it with or_()"
        )
    return members


def _quote(text: str) -> str:
    """`text` in double quotes, with the backslashes and double quotes inside
    escaped by a backslash, as every PostgREST and Postgres literal reads a
    quoted value."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def sanitize_param(param: Any) -> str:
    """`param` as a value in a PostgREST list or logic tree, quoted when it
    is empty, so `in.("")` is not read as the empty list `in.()`, or when it
    holds a character that is syntax there."""
    param_str = str(param)
    reserved_chars = ',:()"\\'
    if not param_str or any(char in param_str for char in reserved_chars):
        return _quote(param_str)
    return param_str


def _sanitize_in_member(member: str) -> str:
    """`member` as an element of a PostgREST `in` list. It is quoted like
    `sanitize_param` does, and also when it starts or ends with whitespace,
    since PostgREST trims the leading whitespace of a bare element."""
    if member != member.strip():
        return _quote(member)
    return sanitize_param(member)


_CAST = re.compile(r"::[A-Za-z0-9]+$")
_QUOTED_JSON_KEY = r'"(?:[^"\\]|\\.)*"'
_JSON_PATH_STEP = re.compile(
    rf"(->>?)({_QUOTED_JSON_KEY}(?=->|$)|(?:(?!->).)*)", re.DOTALL
)
_BARE_JSON_KEY = re.compile(
    rf"-?[0-9]+|[A-Za-z_$][A-Za-z0-9_$]*|{_QUOTED_JSON_KEY}", re.DOTALL
)


def _sanitize_json_key(key: str) -> str:
    """A JSON path operand as PostgREST reads it: an integer stays bare as an
    array index, a key that is already double-quoted is kept, and any other
    key that is not a plain identifier is quoted."""
    if not key:
        raise ValueError("a JSON path cannot end with an empty key")
    if _BARE_JSON_KEY.fullmatch(key):
        return key
    return _quote(key)


_RESERVED_EMBEDDABLE_QUERY_PARAMETERS = frozenset(
    {"order", "limit", "offset", "and", "or"}
)
"""The query parameters PostgREST reads as options of the request, also
after an embedded resource, as in `plans.limit`."""

_RESERVED_QUERY_PARAMETERS = (
    frozenset({"select", "columns", "on_conflict"})
    | _RESERVED_EMBEDDABLE_QUERY_PARAMETERS
)
"""The query parameters PostgREST reads as options of the request rather
than as filters or as arguments of a function."""


def _quote_reserved_column(key: str) -> str:
    """`key` with its column name quoted when PostgREST would read the key as
    an option of the request, so `limit` becomes `"limit"` and `plans.order`
    becomes `plans."order"`."""
    path, dot, name = key.rpartition(".")
    if (
        key in _RESERVED_QUERY_PARAMETERS
        or name in _RESERVED_EMBEDDABLE_QUERY_PARAMETERS
    ):
        return f"{path}{dot}{_quote(name)}"
    return key


def _sanitize_column(column: str) -> str:
    """A filter key as PostgREST reads it: the column name quoted when it
    holds a reserved character, and each key of a JSON path such as
    `data->>key` quoted on its own, so `data->>a,b` becomes `data->>"a,b"`
    rather than one column named `data->>a,b`. A trailing cast such as
    `::int` stays outside the quotes. A column named like an option of the
    request, such as `limit` or `plans.order`, is quoted too, since PostgREST
    would read it as that option and drop the filter."""
    cast_match = _CAST.search(column)
    cast = cast_match.group() if cast_match else ""
    column = column.removesuffix(cast)
    path_start = column.find("->")
    if path_start == -1:
        return _quote_reserved_column(sanitize_param(column)) + cast
    sanitized = [sanitize_param(column[:path_start])]
    position = path_start
    while position < len(column):
        step = _JSON_PATH_STEP.match(column, position)
        assert step is not None
        arrow, key = step.groups()
        sanitized.append(arrow + _sanitize_json_key(key))
        position = step.end()
    return "".join(sanitized) + cast


def _sanitize_array_element(element: Any) -> str:
    """Quote a single value for use inside a PostgreSQL array literal ``{...}``.

    PostgreSQL quotes an array element when it is empty, matches ``NULL``
    case-insensitively, or contains a brace, the comma delimiter, a double
    quote, a backslash, or whitespace; embedded double quotes and backslashes
    are backslash-escaped. Without this, a value such as ``"a,b"`` is emitted
    bare and parsed by PostgREST as two separate elements.
    """
    if element is None:
        return "NULL"
    if isinstance(element, (list, tuple)) and not isinstance(element, Vector):
        return _sanitize_array_param(element)
    element_str = _serialize_filter_value(element)
    needs_quoting = (
        element_str == ""
        or element_str.lower() == "null"
        or any(char in element_str for char in '{},"\\')
        or any(char.isspace() for char in element_str)
    )
    if not needs_quoting:
        return element_str
    return _quote(element_str)


def _sanitize_array_param(values: Iterable[Any]) -> str:
    """Render an iterable as a PostgreSQL array literal ``{elem,elem,...}``,
    quoting each element as needed so values containing the comma delimiter (or
    other special characters) survive as single elements."""
    return f"{{{','.join(_sanitize_array_element(value) for value in values)}}}"


def _serialize_operand(value: Any) -> str:
    """A filter operand on a column: a list or a tuple as the array literal
    `{a,b}` that Postgres reads for an array column, anything else, a
    `Vector` included, as `_serialize_filter_value` serializes it."""
    if isinstance(value, (list, tuple)) and not isinstance(value, Vector):
        return _sanitize_array_param(value)
    return _serialize_filter_value(value)


def _reads_json(column: str) -> bool:
    """Whether the filter key `column` ends in a JSON path step read with
    `->`, whose operand PostgREST compares as JSON."""
    path_start = column.find("->")
    if path_start == -1:
        return False
    *_, last = _JSON_PATH_STEP.finditer(column, path_start)
    return last.group(1) == "->"


def _serialize_criteria(column: str, value: Any) -> str:
    """The operand of a string builder filter on `column`: a list or a tuple
    as an array literal, apart from on a JSON path read with `->`, where it
    stays JSON."""
    if _reads_json(column):
        if isinstance(value, tuple):
            value = list(value)
        return _serialize_filter_value(value)
    return _serialize_operand(value)


def _rpc_query_param(value: Any) -> Any:
    """Format an RPC argument sent in the query string, as in GET or HEAD calls."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return value
    return _serialize_filter_value(value)


_FILTER_SYNTAX = re.compile(
    r"^(not\.|(eq|gte?|lte?|neq|i?like|i?match|cs|cd|ov|sl|sr|nx[lr]|adj|"
    r"in|is|isdistinct|(pl|ph|w)?fts)(\([^)]*\))?\.)"
)
"""The start of a query parameter value PostgREST reads as a filter, such as
`eq.x`, or fails to read as an argument, such as `not.x`, since it parses
the `not.` of a negated filter before the operator."""


def _rpc_arguments_fit_query(params: Mapping[str, Any]) -> bool:
    """Whether PostgREST passes every one of `params` to the function when
    they are sent as query parameters.

    It does not when a name is an option of the request, such as `limit`, or
    an embed path, when a value is `None`, which a query parameter can only
    carry as text, when a value is a list, tuple or mapping, whose text
    depends on the type of the parameter, `{1,2}` for an `int[]` and `[1,2]`
    for a `jsonb`, or when a value starts like a filter, such as `eq.x`,
    which it applies to the result instead.
    """
    return all(
        name not in _RESERVED_QUERY_PARAMETERS
        and "." not in name
        and value is not None
        and not isinstance(value, (list, tuple, Mapping))
        and not _FILTER_SYNTAX.match(str(_rpc_query_param(value)))
        for name, value in params.items()
    )


def is_http_url(url: URL) -> bool:
    return url.scheme in {"https", "http"} and bool(url.host)
