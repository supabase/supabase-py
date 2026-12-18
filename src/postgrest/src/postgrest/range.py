from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import datetime, time
from functools import partial
from types import UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Generic,
    Literal,
    Self,
    Union,
    cast,
    get_args,
    get_origin,
    overload,
    override,
)

from pydantic import ValidationError
from pydantic_core import core_schema
from typing_extensions import TypeVar

from .utils import _Literal, _quote, _serialize_filter_value

if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
    from pydantic.json_schema import JsonSchemaValue

Bound = TypeVar("Bound", default=Any)
"""The Python type of the bounds of a `Range`."""

type RangeBounds = Literal["[)", "(]", "()", "[]"]
"""Which bounds of a `Range` are included: `[` and `]` include theirs, `(`
and `)` exclude theirs."""

_RANGE_BOUNDS: tuple[RangeBounds, ...] = ("[)", "(]", "()", "[]")

_RESERVED_CHARACTERS = '(),[]"\\'
"""Characters a bound is quoted for, since Postgres reads them as range
syntax."""

_INFINITE_BOUNDS = frozenset({"infinity", "+infinity", "-infinity"})
"""The spellings of an infinite bound, which a bound type without an infinite
value, such as `datetime`, reads as unbounded."""


def _literal(value: object, info: core_schema.SerializationInfo) -> object:
    return str(value) if info.mode_is_json() else value


_LITERAL_SERIALIZATION = core_schema.plain_serializer_function_ser_schema(
    _literal, info_arg=True, return_schema=core_schema.any_schema()
)
"""A `Range` or a `Multirange` dumped to JSON as its literal, and kept as it
is otherwise."""

_HOUR_OFFSET = re.compile(r"(\d\d:\d\d(?::\d\d(?:\.\d+)?)?[+-]\d\d)$")
"""A time whose UTC offset Postgres writes as hours alone, `+00`, which
pydantic only reads with its minutes, `+00:00`."""


class Range(_Literal, Generic[Bound]):
    """A PostgreSQL range value: the value of a range column, such as
    `int4range` or `tstzrange`, and the operand of its operators.

    `Range(2, 25)` is `[2,25)`, the lower bound included and the upper
    excluded, which is the form Postgres gives every discrete range. `bounds`
    chooses the other forms, as in psycopg: `Range(2, 25, "[]")` is `[2,25]`.
    A `None` bound is unbounded and never included, so `Range(None, 25)` is
    `(,25)`. `Range.empty()` is the empty range, `empty`.

    `Bound` is the Python type of the bounds: `int` for `int4range` and
    `int8range`, `Decimal` for `numrange`, `date` for `daterange` and
    `datetime` for `tsrange` and `tstzrange`. A column typed `Range[date]`
    takes a `Range[date]` and nothing else as the operand of a range operator.

    `str(Range(2, 25))` is the literal Postgres reads, `[2,25)`. A pydantic
    field or a `TypeAdapter` of `Range[date]` decodes that literal, as
    PostgREST sends it, and dumps the range to it in JSON. An `infinity`
    bound that the bound type cannot hold, as `date` cannot, is unbounded.
    """

    __slots__ = ("_bounds", "_is_empty", "_lower", "_upper")

    _lower: Bound | None
    _upper: Bound | None
    _bounds: RangeBounds
    _is_empty: bool

    def __init__(
        self,
        lower: Bound | None = None,
        upper: Bound | None = None,
        bounds: RangeBounds = "[)",
    ) -> None:
        if bounds not in _RANGE_BOUNDS:
            raise ValueError(
                f"bounds must be one of {', '.join(_RANGE_BOUNDS)}, not {bounds!r}"
            )
        lower_bound = "(" if lower is None else bounds[0]
        upper_bound = ")" if upper is None else bounds[1]
        self._lower = lower
        self._upper = upper
        self._bounds = cast("RangeBounds", lower_bound + upper_bound)
        self._is_empty = False

    @classmethod
    def empty(cls) -> Self:
        """The empty range, `empty`, which contains no value."""
        range = cls()
        range._is_empty = True
        return range

    @property
    def lower(self) -> Bound | None:
        """The lower bound, or `None` for no lower bound."""
        return self._lower

    @property
    def upper(self) -> Bound | None:
        """The upper bound, or `None` for no upper bound."""
        return self._upper

    @property
    def bounds(self) -> RangeBounds:
        """Which bounds are included, `[)` unless given. An unbounded side is
        never included."""
        return self._bounds

    @property
    def is_empty(self) -> bool:
        """Whether this is the empty range, which contains no value."""
        return self._is_empty

    def __str__(self) -> str:
        """The range as Postgres writes it, such as `[2,25)`, `(,25]` or
        `empty`."""
        if self._is_empty:
            return "empty"
        lower, upper = self._bounds
        return f"{lower}{_bound(self._lower)},{_bound(self._upper)}{upper}"

    def __repr__(self) -> str:
        if self._is_empty:
            return "Range.empty()"
        return (
            f"Range(lower={self._lower!r}, upper={self._upper!r}, "
            f"bounds={self._bounds!r})"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Range):
            return NotImplemented
        return self._key() == cast("Range[Any]", other)._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def _key(self) -> tuple[object, ...]:
        return (self._lower, self._upper, self._bounds, self._is_empty)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        bound = _bound_type(source)
        side = core_schema.nullable_schema(handler.generate_schema(bound))
        parts = core_schema.tuple_schema(
            [
                side,
                side,
                core_schema.literal_schema(list(_RANGE_BOUNDS)),
                core_schema.bool_schema(),
            ]
        )
        return core_schema.no_info_after_validator_function(
            cls._from_parts,
            core_schema.no_info_wrap_validator_function(
                partial(_range_parts, times=_holds_times(bound)),
                parts,
                json_schema_input_schema=core_schema.str_schema(),
            ),
            serialization=_LITERAL_SERIALIZATION,
        )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {"type": "string"}

    @classmethod
    def _from_parts(cls, parts: tuple[Any, Any, RangeBounds, bool]) -> Self:
        lower, upper, bounds, is_empty = parts
        return cls.empty() if is_empty else cls(lower, upper, bounds)


class Multirange(_Literal, Sequence[Range[Bound]], Generic[Bound]):
    """A PostgreSQL multirange value, such as the value of an
    `int4multirange` or a `tstzmultirange` column: a sequence of `Range`s of
    the same bound type.

    `Multirange([Range(1, 3), Range(5, 7)])` is `{[1,3),[5,7)}`, and
    `str()` of it is that literal. Postgres sorts the ranges of every
    multirange it reads, merges the ones that overlap or touch and drops the
    empty ones, so a multirange read back can differ from the one written.

    A pydantic field or a `TypeAdapter` of `Multirange[int]` decodes the
    literal, as PostgREST sends it, and dumps the multirange to it in JSON.
    """

    __slots__ = ("_ranges",)

    _ranges: tuple[Range[Bound], ...]

    def __init__(self, ranges: Iterable[Range[Bound]] = ()) -> None:
        self._ranges = tuple(ranges)

    @overload
    def __getitem__(self, index: int) -> Range[Bound]: ...
    @overload
    def __getitem__(self, index: slice) -> Multirange[Bound]: ...
    def __getitem__(self, index: int | slice) -> Range[Bound] | Multirange[Bound]:
        if isinstance(index, slice):
            return Multirange(self._ranges[index])
        return self._ranges[index]

    def __len__(self) -> int:
        return len(self._ranges)

    @override
    def __iter__(self) -> Iterator[Range[Bound]]:
        return iter(self._ranges)

    def __str__(self) -> str:
        """The multirange as Postgres writes it, such as `{[1,3),[5,7)}`."""
        return "{" + ",".join(str(range) for range in self._ranges) + "}"

    def __repr__(self) -> str:
        return f"Multirange({list(self._ranges)!r})"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Multirange):
            return NotImplemented
        return self._ranges == cast("Multirange[Any]", other)._ranges

    def __hash__(self) -> int:
        return hash(self._ranges)

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        generic: Any = Range
        ranges = core_schema.list_schema(
            handler.generate_schema(generic[_bound_type(source)])
        )
        return core_schema.no_info_after_validator_function(
            cls,
            core_schema.no_info_before_validator_function(
                _multirange_members,
                ranges,
                json_schema_input_schema=core_schema.str_schema(),
            ),
            serialization=_LITERAL_SERIALIZATION,
        )

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {"type": "string"}


def _bound(value: object) -> str:
    """A bound rendered as a filter value, quoted when it holds a character
    Postgres reads as range syntax or is empty, which would otherwise mean
    unbounded."""
    if value is None:
        return ""
    text = _serialize_filter_value(value)
    if text and not any(character in text for character in _RESERVED_CHARACTERS):
        return text
    return _quote(text)


def _bound_type(source: object) -> Any:
    """The bound type `source`, such as `Range[date]`, is subscripted with,
    or `Any` when it is not."""
    arguments = get_args(source)
    return arguments[0] if arguments else Any


def _holds_times(bound: object) -> bool:
    """Whether `bound` is, or may be, a `datetime` or a `time`, whose UTC
    offset Postgres may write as hours alone."""
    if get_origin(bound) in (Annotated, Union, UnionType):
        return any(_holds_times(member) for member in get_args(bound))
    return isinstance(bound, type) and issubclass(bound, (datetime, time))


type _Parts = tuple[object, object, str, bool]


def _range_parts(
    value: object,
    validate: Callable[[_Parts], tuple[Any, Any, RangeBounds, bool]],
    *,
    times: bool,
) -> tuple[Any, Any, RangeBounds, bool]:
    """The bounds of `value`, a `Range` or its literal, validated as the
    bound type, with an hours-only UTC offset completed when they are
    `times`. An infinite bound the bound type rejects is unbounded."""
    if isinstance(value, Range):
        range = cast("Range[Any]", value)
        return validate((range.lower, range.upper, range.bounds, range.is_empty))
    if not isinstance(value, str):
        raise ValueError(f"a range is a Range or its text, not {type(value).__name__}")
    lower, upper, bounds, is_empty = _parsed_range(value)
    if times:
        lower, upper = (_with_offset_minutes(bound) for bound in (lower, upper))
    try:
        return validate((lower, upper, bounds, is_empty))
    except ValidationError:
        if not (_is_infinite(lower) or _is_infinite(upper)):
            raise
        return validate(
            (
                None if _is_infinite(lower) else lower,
                None if _is_infinite(upper) else upper,
                bounds,
                is_empty,
            )
        )


def _is_infinite(bound: str | None) -> bool:
    return bound is not None and bound.lower() in _INFINITE_BOUNDS


def _parsed_range(literal: str) -> tuple[str | None, str | None, str, bool]:
    """The lower and upper bound of the range `literal`, as text or `None`
    when unbounded, which of them are included, and whether it is empty."""
    text = literal.strip()
    if text.lower() == "empty":
        return None, None, "()", True
    if len(text) < 3 or text[0] not in "[(" or text[-1] not in "])":
        raise ValueError(f"{literal!r} is not a range literal")
    bounds = _split_bounds(text[1:-1])
    if bounds is None:
        raise ValueError(f"{literal!r} is not a range literal")
    lower, upper = bounds
    return lower, upper, text[0] + text[-1], False


def _with_offset_minutes(bound: str | None) -> str | None:
    return None if bound is None else _HOUR_OFFSET.sub(r"\1:00", bound, count=1)


def _split_bounds(inner: str) -> tuple[str | None, str | None] | None:
    """The two bounds inside a range literal, read the way Postgres reads
    them, or `None` when it is malformed. A backslash escapes the character
    after it, a doubled quote inside a quoted bound is a quote, and an empty
    unquoted bound is unbounded, `None`."""
    bounds: list[str | None] = []
    current: list[str] = []
    quoted = False
    saw_quotes = False
    index = 0
    while index < len(inner):
        character = inner[index]
        following = inner[index + 1 : index + 2]
        if character == "\\" and following:
            current.append(following)
            index += 1
        elif character == '"':
            if quoted and following == '"':
                current.append('"')
                index += 1
            else:
                quoted = not quoted
                saw_quotes = True
        elif quoted:
            current.append(character)
        elif character == ",":
            bounds.append("".join(current) if current or saw_quotes else None)
            current = []
            saw_quotes = False
        elif character in ")]":
            return None
        else:
            current.append(character)
        index += 1
    if quoted:
        return None
    bounds.append("".join(current) if current or saw_quotes else None)
    if len(bounds) != 2:
        return None
    return bounds[0], bounds[1]


def _multirange_members(value: object) -> object:
    """The ranges of `value`, a `Multirange` or its literal, the latter as
    the literals of its ranges."""
    if isinstance(value, Multirange):
        return list(cast("Multirange[Any]", value))
    if not isinstance(value, str):
        raise ValueError(
            f"a multirange is a Multirange or its text, not {type(value).__name__}"
        )
    text = value.strip()
    members = (
        _split_ranges(text[1:-1])
        if len(text) >= 2 and text[0] == "{" and text[-1] == "}"
        else None
    )
    if members is None:
        raise ValueError(f"{value!r} is not a multirange literal")
    return members


def _split_ranges(inner: str) -> list[str] | None:
    """The literals of the ranges inside a multirange literal, which commas
    separate, or `None` when it is malformed. A bracket inside a quoted
    bound does not end its range."""
    ranges: list[str] = []
    index = _skip_whitespace(inner, 0)
    while index < len(inner):
        if ranges:
            if inner[index] != ",":
                return None
            index = _skip_whitespace(inner, index + 1)
        start = index
        if inner[index : index + 5].lower() == "empty":
            index += 5
        elif index < len(inner) and inner[index] in "[(":
            index = _range_end(inner, index + 1)
            if index is None:
                return None
        else:
            return None
        ranges.append(inner[start:index])
        index = _skip_whitespace(inner, index)
    return ranges


def _range_end(inner: str, index: int) -> int | None:
    """The index after the bracket that closes the range whose bounds start
    at `index`, or `None` when it is not closed."""
    quoted = False
    while index < len(inner):
        character = inner[index]
        if character == "\\":
            index += 2
            continue
        if character == '"':
            quoted = not quoted
        elif not quoted and character in ")]":
            return index + 1
        index += 1
    return None


def _skip_whitespace(text: str, index: int) -> int:
    while index < len(text) and text[index].isspace():
        index += 1
    return index
