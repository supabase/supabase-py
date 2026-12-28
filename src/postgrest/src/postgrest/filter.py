from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from functools import lru_cache
from typing import (
    TYPE_CHECKING,
    Any,
    Generic,
    Literal,
    NoReturn,
    assert_never,
    overload,
    override,
)

from typing_extensions import TypeVar, deprecated

from .range import Bound, Multirange, Range
from .types import _TEXT_SEARCH_OPERATORS, FilterOperator, TextSearchType
from .utils import (
    _in_members,
    _quote,
    _quote_reserved_column,
    _sanitize_array_element,
    _sanitize_array_param,
    _sanitize_column,
    _sanitize_in_member,
    _serialize_json_filter_value,
    _serialize_operand,
    sanitize_param,
)

if TYPE_CHECKING:
    from decimal import Decimal

    from pydantic import JsonValue

    from .partial_row import PartialRow

Row = TypeVar("Row", default=Any)
"""The row type of the table a column expression, a filter or an ordering
belongs to."""

Value = TypeVar("Value", default=Any)
"""The Python type of a column expression, which its operators take as their
operand."""

Element = TypeVar("Element")
"""The element type of an array column."""

Target = TypeVar("Target")
"""The Python type a cast produces."""


_ARRAY_OPERATORS = frozenset(
    {
        FilterOperator.LIKE_ALL_OF,
        FilterOperator.LIKE_ANY_OF,
        FilterOperator.ILIKE_ALL_OF,
        FilterOperator.ILIKE_ANY_OF,
        FilterOperator.CONTAINS,
        FilterOperator.CONTAINED_BY,
        FilterOperator.OVERLAPS,
    }
)
"""The operators whose operand is sent as an array literal when it is a
collection of values."""


class Ordering(ABC, Generic[Row]):
    """One sort key of a query: a column expression, optionally with a
    direction and a null placement.

        .order(Books.priority.desc())
        .order(Books.id)  # breaks ties in the first

    A bare column is an ordering with no direction, and `order(Books.id)`
    sends `order=id`; `asc()`, `desc()`, `nulls_first()` and `nulls_last()`
    say more, as in `title.desc.nullslast`. Only what was asked for is sent,
    so the defaults of PostgREST and the database apply to the rest, where the
    string builder's `order()` always sends a direction.

    `Row` is the row type of the table the key belongs to, so an ordering on
    one table cannot be applied to a query on another.
    """

    @property
    @abstractmethod
    def order_key(self) -> str:
        """The key as it appears in the `order` parameter, such as
        `title.desc.nullslast`."""

    @abstractmethod
    def asc(self) -> Ordering[Row]:
        """Sorts smallest first."""

    @abstractmethod
    def desc(self) -> Ordering[Row]:
        """Sorts largest first."""

    @abstractmethod
    def nulls_first(self) -> Ordering[Row]:
        """Places `NULL`s before the other values."""

    @abstractmethod
    def nulls_last(self) -> Ordering[Row]:
        """Places `NULL`s after the other values."""


@dataclass(frozen=True)
class _Ordering(Ordering[Row]):
    """An ordering by an expression with the direction and the null placement
    that were asked for."""

    expression: str
    direction: Literal["asc", "desc"] | None = None
    """`None` sends no direction, so the default of PostgREST applies."""
    nulls: Literal["nullsfirst", "nullslast"] | None = None
    """`None` sends no placement, so the default of the database applies."""

    @property
    def order_key(self) -> str:
        parts = (self.expression, self.direction, self.nulls)
        return ".".join(part for part in parts if part is not None)

    def asc(self) -> Ordering[Row]:
        return replace(self, direction="asc")

    def desc(self) -> Ordering[Row]:
        return replace(self, direction="desc")

    def nulls_first(self) -> Ordering[Row]:
        return replace(self, nulls="nullsfirst")

    def nulls_last(self) -> Ordering[Row]:
        return replace(self, nulls="nullslast")


class Selectable(ABC, Generic[Row]):
    """An entry of a `select()` list: an `Expression` of the table, an
    `Embed` of a related table, or the `EmbeddedCount` of one.

    `Row` is the row type of the table the entry belongs to.
    """

    @property
    @abstractmethod
    def response_key(self) -> str:
        """The key the entry comes back under in a response row."""

    @property
    @abstractmethod
    def _selected_as(self) -> str:
        """The entry as sent in a `select` list."""

    @property
    @abstractmethod
    def _table(self) -> type | None:
        """The class the entry is declared on, normally a `Table` subclass,
        or `None` for one declared outside a class, which belongs to any
        table."""

    @abstractmethod
    def _read(self, row: PartialRow[Row]) -> object:
        """The value of the entry in `row`, typed as the entry reads."""


class Expression(Selectable[Row], ABC, Generic[Row, Value]):
    """A single value of a row that a `select()` list reads: a
    `ColumnExpression`, which filters and orders too, or a
    `DerivedExpression`, a cast or an aggregate, which is select-only.

    `Row` is the row type of the table the expression belongs to, and
    `Value` the Python type of a present value.
    """

    @property
    @abstractmethod
    def expression(self) -> str:
        """The text PostgREST reads for this expression, such as `title`,
        `metadata->>"name"` or `pages.sum()`."""

    @property
    @override
    def response_key(self) -> str:
        """The key the value comes back under in a response row.

        A stored column or a computed field comes back under its name. A
        JSON path, a cast or an aggregate comes back under its whole
        expression, which the `select` list sends as an alias, so it never
        shares a key with what it was derived from or another derivation of
        it. An expression longer than the 63 bytes PostgreSQL keeps of a
        name is shortened to a prefix and a digest of the whole.
        """
        return self.expression

    @property
    @override
    def _selected_as(self) -> str:
        return self.expression

    @override
    def _read(self, row: PartialRow[Row]) -> Value | None:
        value: Value | None = row._value(self)
        return value

    def cast(
        self, sql_type: str, value_type: type[Target]
    ) -> DerivedExpression[Row, Target]:
        """This expression cast to the PostgreSQL type `sql_type`, read from
        a `PartialRow` as `value_type`: `Books.pages.cast("text", str)`
        selects `pages::text`.

        Select-only: PostgREST drops a cast from a filter, so `pages::text=eq.10`
        would compare the uncast column, and rejects one in `order`. Make it
        the last step of a chain, since PostgREST applies the first of two
        casts only and rejects a JSON path on a cast. A type whose name has a
        space is spelled by its alias, `float8` for `double precision`.

        Raises `ValueError` for a cast of a cast, and for a `sql_type`
        PostgREST cannot read as a cast.
        """
        if isinstance(self, DerivedExpression) and self.derivation.startswith("::"):
            raise ValueError(
                f"{self.expression} is a cast already; PostgREST applies the "
                "first of two casts only"
            )
        if not _SQL_TYPE.fullmatch(sql_type):
            raise ValueError(
                f"{sql_type!r} is not a type PostgREST can cast to; use the "
                "alias of a type whose name has a space, such as float8"
            )
        return DerivedExpression(self, f"::{sql_type}", value_type)

    @overload
    def sum(self: Expression[Row, int]) -> DerivedExpression[Row, int]: ...
    @overload
    def sum(self: Expression[Row, float]) -> DerivedExpression[Row, float]: ...
    @overload
    def sum(self: Expression[Row, Decimal]) -> DerivedExpression[Row, Decimal]: ...
    def sum(self) -> DerivedExpression[Row, Any]:
        """The sum of this expression across the group, `pages.sum()`,
        decoded as this expression's type without the constraints of its
        `Field`.

        Select-only: PostgREST has no `HAVING` and rejects an aggregate in
        `order`. Selecting a plain column next to an aggregate groups by it.
        Aggregates need the `db-aggregates-enabled` setting of PostgREST,
        which is off by default and is turned on with
        `alter role authenticator set pgrst.db_aggregates_enabled = 'true'`
        followed by `notify pgrst, 'reload config'`; without it the request
        fails. `sum()`, `avg()`, `min()` and `max()` read as `None` when no
        row matches. Raises `ValueError` for an aggregate of an aggregate,
        which PostgREST rejects.
        """
        return _aggregate(self, ".sum()")

    @overload
    def avg(self: Expression[Row, int]) -> DerivedExpression[Row, float]: ...
    @overload
    def avg(self: Expression[Row, float]) -> DerivedExpression[Row, float]: ...
    @overload
    def avg(self: Expression[Row, Decimal]) -> DerivedExpression[Row, Decimal]: ...
    def avg(self) -> DerivedExpression[Row, Any]:
        """The mean of this expression across the group, `pages.avg()`,
        read as a `Decimal` over a `Decimal` expression and as a `float`
        otherwise. See `sum()` for where an aggregate applies."""
        return _aggregate(self, ".avg()")

    def min(self) -> DerivedExpression[Row, Value]:
        """The smallest value of this expression in the group,
        `pages.min()`, decoded as this expression's type. See `sum()` for
        where an aggregate applies."""
        return _aggregate(self, ".min()")

    def max(self) -> DerivedExpression[Row, Value]:
        """The largest value of this expression in the group, `pages.max()`,
        decoded as this expression's type. See `sum()` for where an
        aggregate applies."""
        return _aggregate(self, ".max()")

    def count(self) -> DerivedExpression[Row, int]:
        """How many values of this expression in the group are not `NULL`,
        `pages.count()`. `DerivedExpression.count_all()` counts rows instead.
        See `sum()` for where an aggregate applies."""
        return _aggregate(self, ".count()", int)


class ColumnExpression(Expression[Row, Value], Ordering[Row], ABC, Generic[Row, Value]):
    """A single value of a row that a filter applies an operator to, or that a
    query orders by: a stored column, a computed field, or a `JsonPath` read
    from one. A cast or an aggregate is a `DerivedExpression` instead, which
    filters and orders nothing.

    `Row` is the row type of the table the expression belongs to, and every
    filter and ordering built from it carries it, so a filter on one table is
    rejected by a query on another. `Value` is the Python type of the
    expression, which every operator takes as its operand, so
    `Books.id.eq("seven")` is a type error. Both default to `Any`, so
    `Column("deleted_at")` works without generated code.

    Python's comparison operators build filters too, as `eq()`, `neq()`,
    `lt()`, `lte()`, `gt()` and `gte()` do:

        .where((Books.price < 10) & (Books.title != "Dune"))

    The operand is typed as for the methods. A type checker types a
    mismatched `==` or `!=`, `Books.id == "seven"`, as Python's own `bool`,
    which `where()` and `&` reject, though at runtime it is a filter. The
    overload that types it is marked `@deprecated`, so a type checker that
    reports deprecations flags the comparison itself.

    `&`, `|` and `~` bind tighter than comparisons, so each comparison
    combined with them needs its parentheses. Comparing an expression with
    another expression, an embed, an ordering or a filter is no filter: it
    tells whether the two are the same, so columns keep working in sets, as
    dictionary keys and in `in` checks, as long as the collection holds no
    plain values, which `==` turns into filters. `NULL` has no operator form:
    `== None` sends `eq.null`, which is no `IS NULL` test, so use
    `is_null()`.

    The operators of one kind of value exist on that kind only: `like()` on a
    `str` expression, `contains()` on a `list`, a `Range`, a `Multirange` or
    a `JsonValue` one, `range_lt()` on a `Range` or a `Multirange` one,
    `json_text()` on a `JsonValue` one.
    They have no operator form. There is no `not_in()` or `is_not_null()`:
    negate the filter with `~` instead.

    A subclass that is a dataclass needs `eq=False`, so the dataclass keeps
    these operators instead of generating its own `__eq__`.
    """

    @property
    @abstractmethod
    def expression(self) -> str:
        """The text PostgREST expects on the left of an operator."""

    @property
    def _encodes_json(self) -> bool:
        """Whether the operands of a filter on this expression are sent as
        JSON, as they are on a JSON path read with `->`."""
        return False

    @property
    def order_key(self) -> str:
        """The expression as it appears in the `order` parameter: on its own,
        it orders with no direction, so `order(Books.title)` sends
        `order=title`."""
        return self.expression

    def asc(self) -> Ordering[Row]:
        """Sorts by this expression, smallest first: `title.asc`."""
        return _Ordering(self.order_key, direction="asc")

    def desc(self) -> Ordering[Row]:
        """Sorts by this expression, largest first: `title.desc`."""
        return _Ordering(self.order_key, direction="desc")

    def nulls_first(self) -> Ordering[Row]:
        """Sorts by this expression with `NULL`s before the other values,
        leaving the direction to PostgREST: `title.nullsfirst`."""
        return _Ordering(self.order_key, nulls="nullsfirst")

    def nulls_last(self) -> Ordering[Row]:
        """Sorts by this expression with `NULL`s after the other values,
        leaving the direction to PostgREST: `title.nullslast`."""
        return _Ordering(self.order_key, nulls="nullslast")

    def __set_name__(self, owner: type, name: str) -> None:
        if "_owner" not in self.__dict__:
            object.__setattr__(self, "_owner", owner)

    @property
    @override
    def _table(self) -> type | None:
        owner: type | None = self.__dict__.get("_owner")
        return owner

    def _compare(
        self, operator: FilterOperator, value: object, *, token: str | None = None
    ) -> Filter[Row]:
        return Filter(_Comparison(self, operator, value, token or operator.value))

    def _identity(self) -> tuple[object, ...]:
        """What two equal expressions share: their type and their fields."""
        if is_dataclass(self):
            return (type(self), *(getattr(self, field.name) for field in fields(self)))
        return (type(self), id(self))

    def __hash__(self) -> int:
        return hash(self._identity())

    @overload
    def __eq__(self, value: _NotAnOperand) -> bool: ...
    @overload
    def __eq__(self, value: Value) -> Filter[Row]: ...
    @overload
    @deprecated(
        "the value is not of the type of the expression, so this is no filter; "
        "compare with a value of that type, or use is_null() for NULL"
    )
    def __eq__(self, value: object) -> bool: ...
    def __eq__(self, value: object) -> Filter[Row] | bool:
        """Only rows where this expression equals `value`, as `eq()`.

        Compared with an expression, an embed, an ordering or a filter, this
        is no filter but whether the two are the same expression.
        """
        if isinstance(value, ColumnExpression):
            return self._identity() == value._identity()
        if isinstance(value, _NOT_AN_OPERAND):
            return False
        return self.eq(value)  # pyrefly: ignore[bad-argument-type]

    @overload
    def __ne__(self, value: _NotAnOperand) -> bool: ...
    @overload
    def __ne__(self, value: Value) -> Filter[Row]: ...
    @overload
    @deprecated(
        "the value is not of the type of the expression, so this is no filter; "
        "compare with a value of that type, or use is_null() for NULL"
    )
    def __ne__(self, value: object) -> bool: ...
    def __ne__(self, value: object) -> Filter[Row] | bool:
        """Only rows where this expression does not equal `value`, as `neq()`.

        Compared with an expression, an embed, an ordering or a filter, this
        is no filter but whether the two are different expressions.
        """
        if isinstance(value, ColumnExpression):
            return self._identity() != value._identity()
        if isinstance(value, _NOT_AN_OPERAND):
            return True
        return self.neq(value)  # pyrefly: ignore[bad-argument-type]

    def __lt__(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is less than `value`, as `lt()`."""
        if isinstance(value, _NOT_AN_OPERAND):
            return NotImplemented
        return self.lt(value)

    def __le__(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is less than or equal to `value`,
        as `lte()`."""
        if isinstance(value, _NOT_AN_OPERAND):
            return NotImplemented
        return self.lte(value)

    def __gt__(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is greater than `value`, as
        `gt()`."""
        if isinstance(value, _NOT_AN_OPERAND):
            return NotImplemented
        return self.gt(value)

    def __ge__(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is greater than or equal to
        `value`, as `gte()`."""
        if isinstance(value, _NOT_AN_OPERAND):
            return NotImplemented
        return self.gte(value)

    def eq(self, value: Value) -> Filter[Row]:
        """Only rows where this expression equals `value`.

        Use `is_null()` to match SQL `NULL`, which no `eq()` does.

        A list, as on an array column, is sent as the array literal `{a,b}`,
        and so by every operator. A whole JSON column compared with a JSON
        array has no typed form, use `raw("eq.[1,2]")`.
        """
        return self._compare(FilterOperator.EQ, value)

    def neq(self, value: Value) -> Filter[Row]:
        """Only rows where this expression does not equal `value`."""
        return self._compare(FilterOperator.NEQ, value)

    def gt(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is greater than `value`."""
        return self._compare(FilterOperator.GT, value)

    def gte(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is greater than or equal to
        `value`."""
        return self._compare(FilterOperator.GTE, value)

    def lt(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is less than `value`."""
        return self._compare(FilterOperator.LT, value)

    def lte(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is less than or equal to `value`."""
        return self._compare(FilterOperator.LTE, value)

    def is_distinct(self, value: Value) -> Filter[Row]:
        """Only rows where this expression is distinct from `value`.

        Unlike `neq()`, a `NULL` row matches any operand.
        """
        return self._compare(FilterOperator.IS_DISTINCT, value)

    def in_(self, values: Iterable[Value]) -> Filter[Row]:
        """Only rows where this expression equals one of `values`.

        An empty `values` matches no rows. `~Books.id.in_([1, 2])` renders
        `id=not.in.(1,2)`. `None` raises a `ValueError`, since PostgREST
        never matches `NULL` in an `in` list. Use `is_(None)` for it.
        """
        return self._compare(FilterOperator.IN, _in_members(_members(values, "in_")))

    def like(self: ColumnExpression[Row, str], pattern: str) -> Filter[Row]:
        """Only rows matching the `LIKE` `pattern`, case-sensitively.

        `%` matches any run of characters and `_` exactly one.
        """
        return self._compare(FilterOperator.LIKE, pattern)

    def ilike(self: ColumnExpression[Row, str], pattern: str) -> Filter[Row]:
        """Only rows matching the `LIKE` `pattern`, case-insensitively."""
        return self._compare(FilterOperator.ILIKE, pattern)

    def match_regex(self: ColumnExpression[Row, str], pattern: str) -> Filter[Row]:
        """Only rows matching the POSIX regular expression `pattern`,
        case-sensitively.

        Not named `match()`, which on the string builder is an equality
        shorthand over several columns.
        """
        return self._compare(FilterOperator.MATCH_REGEX, pattern)

    def imatch_regex(self: ColumnExpression[Row, str], pattern: str) -> Filter[Row]:
        """Only rows matching the POSIX regular expression `pattern`,
        case-insensitively."""
        return self._compare(FilterOperator.IMATCH_REGEX, pattern)

    def like_all_of(
        self: ColumnExpression[Row, str], patterns: Iterable[str]
    ) -> Filter[Row]:
        """Only rows matching every one of `patterns`, case-sensitively.

        An empty `patterns` matches every row, `NULL` rows included, since
        `LIKE ALL` of nothing holds.
        """
        return self._compare(
            FilterOperator.LIKE_ALL_OF, _members(patterns, "like_all_of")
        )

    def like_any_of(
        self: ColumnExpression[Row, str], patterns: Iterable[str]
    ) -> Filter[Row]:
        """Only rows matching at least one of `patterns`, case-sensitively.

        An empty `patterns` matches no rows.
        """
        return self._compare(
            FilterOperator.LIKE_ANY_OF, _members(patterns, "like_any_of")
        )

    def ilike_all_of(
        self: ColumnExpression[Row, str], patterns: Iterable[str]
    ) -> Filter[Row]:
        """Only rows matching every one of `patterns`, case-insensitively.

        An empty `patterns` matches every row, as with `like_all_of()`.
        """
        return self._compare(
            FilterOperator.ILIKE_ALL_OF, _members(patterns, "ilike_all_of")
        )

    def ilike_any_of(
        self: ColumnExpression[Row, str], patterns: Iterable[str]
    ) -> Filter[Row]:
        """Only rows matching at least one of `patterns`, case-insensitively.

        An empty `patterns` matches no rows.
        """
        return self._compare(
            FilterOperator.ILIKE_ANY_OF, _members(patterns, "ilike_any_of")
        )

    @overload
    def contains(
        self: ColumnExpression[Row, list[Element]], values: Iterable[Element | None], /
    ) -> Filter[Row]: ...
    @overload
    def contains(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound] | Bound, /
    ) -> Filter[Row]: ...
    @overload
    def contains(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    @overload
    def contains(
        self: ColumnExpression[Row, JsonValue], value: Mapping[str, Any], /
    ) -> Filter[Row]: ...
    def contains(self, value: object, /) -> Filter[Row]:
        """Only rows whose value contains the operand, which the column type
        decides the shape of.

        An array column contains every element of `values`, sent as the array
        literal `{a,b}`; an empty `values` matches every row whose column is
        not `NULL`. A range column contains every value of `range`, sent as
        `[2,25)`, or the one value given, sent as `2`. A multirange column
        contains every value of `multirange`, sent as `{[2,25)}`, since
        Postgres reads the operand as a multirange. A JSON column contains
        the object `value`, sent as `{"a":1}`; a JSON array or scalar operand
        has no typed form, use `raw("cs.[1,2]")`.
        """
        return self._compare(
            FilterOperator.CONTAINS, _containment_operand(value, "contains")
        )

    @overload
    def contained_by(
        self: ColumnExpression[Row, list[Element]], values: Iterable[Element | None], /
    ) -> Filter[Row]: ...
    @overload
    def contained_by(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def contained_by(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    @overload
    def contained_by(
        self: ColumnExpression[Row, JsonValue], value: Mapping[str, Any], /
    ) -> Filter[Row]: ...
    def contained_by(self, value: object, /) -> Filter[Row]:
        """Only rows whose value is contained by the operand, which the column
        type decides the shape of, as for `contains()`.

        An array column has no element outside `values`, a range or a
        multirange column lies within the operand of its own type, and a JSON
        column is contained by the object `value`.
        """
        return self._compare(
            FilterOperator.CONTAINED_BY, _containment_operand(value, "contained_by")
        )

    @overload
    def overlaps(
        self: ColumnExpression[Row, list[Element]], values: Iterable[Element | None], /
    ) -> Filter[Row]: ...
    @overload
    def overlaps(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def overlaps(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def overlaps(self, value: object, /) -> Filter[Row]:
        """Only rows whose value shares at least one element with `values`,
        on an array column, or at least one value with the operand of its own
        type, on a range or a multirange column."""
        return self._compare(
            FilterOperator.OVERLAPS, _containment_operand(value, "overlaps")
        )

    @overload
    def range_lt(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def range_lt(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def range_lt(self, range: object, /) -> Filter[Row]:
        """Only rows whose range is strictly to the left of `range`."""
        return self._compare(FilterOperator.RANGE_LT, range)

    @overload
    def range_gt(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def range_gt(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def range_gt(self, range: object, /) -> Filter[Row]:
        """Only rows whose range is strictly to the right of `range`."""
        return self._compare(FilterOperator.RANGE_GT, range)

    @overload
    def range_gte(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def range_gte(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def range_gte(self, range: object, /) -> Filter[Row]:
        """Only rows whose range does not extend to the left of `range`."""
        return self._compare(FilterOperator.RANGE_GTE, range)

    @overload
    def range_lte(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def range_lte(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def range_lte(self, range: object, /) -> Filter[Row]:
        """Only rows whose range does not extend to the right of `range`."""
        return self._compare(FilterOperator.RANGE_LTE, range)

    @overload
    def range_adjacent(
        self: ColumnExpression[Row, Range[Bound]], range: Range[Bound], /
    ) -> Filter[Row]: ...
    @overload
    def range_adjacent(
        self: ColumnExpression[Row, Multirange[Bound]],
        multirange: Multirange[Bound],
        /,
    ) -> Filter[Row]: ...
    def range_adjacent(self, range: object, /) -> Filter[Row]:
        """Only rows whose range is adjacent to `range`: the two share no
        value and nothing lies between them."""
        return self._compare(FilterOperator.RANGE_ADJACENT, range)

    def text_search(
        self,
        query: str,
        *,
        type: TextSearchType | None = None,
        config: str | None = None,
    ) -> Filter[Row]:
        """Only rows whose `text` or `tsvector` value matches the full text
        search `query`.

        Args:
            query: The text search query
            type: How PostgreSQL parses `query`. Without it, `query` is
                parsed by `to_tsquery`
            config: The text search configuration to use, such as `english`

        Returns:
            The filter, to pass to `where()`.
        """
        token: str = FilterOperator.TEXT_SEARCH
        if type is not None:
            token = _TEXT_SEARCH_OPERATORS[TextSearchType(type)]
        if config:
            token = f"{token}({config})"
        return self._compare(FilterOperator.TEXT_SEARCH, query, token=token)

    def is_true(self: ColumnExpression[Row, bool]) -> Filter[Row]:
        """Only rows where this boolean expression `IS TRUE`.

        On a nullable column this differs from `eq(True)`: `eq.true` is unknown
        for a `NULL` row, `is.true` is false.
        """
        return self._compare(FilterOperator.IS, True)

    def is_false(self: ColumnExpression[Row, bool]) -> Filter[Row]:
        """Only rows where this boolean expression `IS FALSE`."""
        return self._compare(FilterOperator.IS, False)

    def json_text(
        self: ColumnExpression[Row, JsonValue], key: str
    ) -> JsonPath[Row, str]:
        """The object key `key` of this JSON expression as text, with `->>`:
        `Books.metadata.json_text("name").eq("Ada")` renders
        `metadata->>"name"=eq.Ada`.

        Comparison is textual, so `metadata->>"n"=gt.2` leaves out a row
        where `n` is `10`; use `json_object()` to compare numbers. `key` is
        always sent quoted, so `json_text("0")` reads the key `"0"` and not
        an array element; chain calls to go deeper,
        `json_object("tags").json_text_at(0)`.
        """
        return JsonPath(self, "->>", key)

    def json_text_at(
        self: ColumnExpression[Row, JsonValue], index: int
    ) -> JsonPath[Row, str]:
        """The array element at `index` of this JSON expression as text, with
        `->>`. `index` is zero-based and a negative one counts from the end."""
        return JsonPath(self, "->>", index)

    def json_object(
        self: ColumnExpression[Row, JsonValue], key: str
    ) -> JsonPath[Row, JsonValue]:
        """The object key `key` of this JSON expression as JSON, with `->`.

        The operands of a filter on it are sent as JSON, so
        `json_object("n").gt(2)` compares numbers and includes a row where
        `n` is `10`, and `json_object("name").eq("Ada")` sends `eq."Ada"`.
        `key` is always sent quoted, as for `json_text()`.
        """
        return JsonPath(self, "->", key)

    def json_object_at(
        self: ColumnExpression[Row, JsonValue], index: int
    ) -> JsonPath[Row, JsonValue]:
        """The array element at `index` of this JSON expression as JSON, with
        `->`, see `json_object()` and `json_text_at()`."""
        return JsonPath(self, "->", index)

    def raw(self, operand: str) -> Filter[Row]:
        """Apply an operator this package has no method for, keeping the
        column type-checked.

        `Books.tags.raw("someop.value")` renders `tags=someop.value`. The
        operand is sent as written, so keep the filter out of any subtree
        beneath `|` or `~` unless it is valid inside `or=(…)`.
        """
        return Filter(_Raw(_sanitize_column(self.expression), operand))


@dataclass(frozen=True, eq=False)
class JsonPath(ColumnExpression[Row, Value]):
    """A key or an array element read from a JSON column expression, built by
    `json_text()`, `json_text_at()`, `json_object()` and `json_object_at()`.

    It filters and orders like the column it is read from, and has
    `is_null()` whatever the column's nullability, since the path is `NULL`
    when the key is absent. It comes back under its own expression, see
    `response_key`, and is read from a `PartialRow` as the decoded JSON.
    """

    column: ColumnExpression[Row, Any]
    """The JSON expression the path reads from."""

    operator: Literal["->", "->>"]
    """`->` to read JSON, `->>` to read text."""

    key: str | int
    """The object key, always sent quoted, or the array index."""

    @property
    def expression(self) -> str:
        key = _quote(self.key) if isinstance(self.key, str) else str(self.key)
        return f"{self.column.expression}{self.operator}{key}"

    @property
    @override
    def response_key(self) -> str:
        return _expression_key(self.expression)

    @property
    @override
    def _selected_as(self) -> str:
        return _aliased(self.expression)

    @property
    @override
    def _encodes_json(self) -> bool:
        return self.operator == "->"

    @property
    @override
    def _table(self) -> type | None:
        return self.column._table

    def is_null(self) -> Filter[Row]:
        """Only rows where this path is SQL `NULL`, which it is when the key
        is absent, or JSON `null` when read with `->>`.

        There is no `is_not_null()`; negate instead:
        `~Books.metadata.json_text("name").is_null()`.
        """
        return self._compare(FilterOperator.IS, None)


@dataclass(frozen=True)
class DerivedExpression(Expression[Row, Value]):
    """A cast or an aggregate applied to an expression, or `count_all()`:
    select-only, whatever it was applied to.

    PostgREST drops a cast from a filter, has no `HAVING` for an aggregate,
    and rejects both in `order`, so a derived expression has no operators and
    is no `Ordering`. It comes back under its own expression, see
    `response_key`, and is read from a `PartialRow` as `Value | None`: a cast
    keeps the nullability of what it was applied to, and `sum()`, `avg()`,
    `min()` and `max()` are `NULL` when no row matches.
    """

    source: Expression[Row, Any] | None
    """The expression the derivation applies to, or `None` for
    `count_all()`."""

    derivation: str
    """What is applied to `source`, as PostgREST reads it: `::text`,
    `.sum()`, or `count()` on its own."""

    value_type: type[Value] | None = None
    """The type a present value is decoded into when read from a
    `PartialRow`. `None` decodes `min()` and `max()` as `source`, `sum()` as
    `source` without the constraints of its `Field`, `avg()` as a `Decimal`
    over a `Decimal` and a `float` otherwise, and anything else as the
    decoded JSON."""

    @staticmethod
    def count_all() -> DerivedExpression[Any, int]:
        """The number of rows in the group, `count()`, which belongs to every
        table. See `Expression.sum()` for where an aggregate applies."""
        return DerivedExpression(None, "count()", int)

    @property
    def expression(self) -> str:
        if self.source is None:
            return self.derivation
        return f"{self.source.expression}{self.derivation}"

    @property
    @override
    def _table(self) -> type | None:
        return None if self.source is None else self.source._table

    @property
    @override
    def response_key(self) -> str:
        return _expression_key(self.expression)

    @property
    @override
    def _selected_as(self) -> str:
        return _aliased(self.expression)


def _aggregate(
    source: Expression[Any, Any], function: str, value_type: type | None = None
) -> DerivedExpression[Any, Any]:
    """The aggregate `function` of `source`, rejecting one whose `source`
    is aggregated already."""
    inner: Expression[Any, Any] | None = source
    while isinstance(inner, DerivedExpression):
        if inner.derivation.endswith("()"):
            raise ValueError(
                f"{source.expression} is aggregated already; PostgREST rejects "
                "an aggregate of an aggregate"
            )
        inner = inner.source
    return DerivedExpression(source, function, value_type)


_SQL_TYPE = re.compile(r"[A-Za-z0-9_]+")
"""A type name PostgREST reads after `::`."""

_MAXIMUM_NAME_BYTES = 63
"""The bytes of a name PostgreSQL keeps, `NAMEDATALEN - 1`."""


@lru_cache(maxsize=1024)
def _expression_key(expression: str) -> str:
    """`expression` as a response key: itself, or when it is longer than
    PostgreSQL keeps of a name, a prefix of it followed by a digest of the
    whole, so two long expressions sharing a prefix get different keys. The
    same key as supabase-flutter gives."""
    encoded = expression.encode()
    if len(encoded) <= _MAXIMUM_NAME_BYTES:
        return expression
    suffix = f"~{hashlib.sha256(encoded).hexdigest()[:16]}"
    budget = _MAXIMUM_NAME_BYTES - len(suffix)
    prefix = encoded[:budget].decode(errors="ignore")
    return f"{prefix}{suffix}"


def _aliased(expression: str) -> str:
    """`expression` renamed to its response key in a `select` list."""
    return f"{_quote(_expression_key(expression))}:{expression}"


def _members(values: Iterable[Any], method: str) -> tuple[Any, ...]:
    """`values` as a tuple, rejecting one string where a collection of values
    is expected, since a string is an iterable of its characters."""
    if isinstance(values, (str, bytes)):
        raise TypeError(f"{method}() takes an iterable of values, not one string")
    return tuple(values)


def _containment_operand(value: object, method: str) -> object:
    """The operand of `contains()`, `contained_by()` and `overlaps()`: a
    collection of values becomes a tuple, to be sent as an array literal, a
    mapping a `dict`, to be sent as JSON, and a `Range` or a single value is
    kept as given."""
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, (Range, Multirange)) or not isinstance(value, Iterable):
        return value
    return _members(value, method)


@dataclass(frozen=True)
class _Comparison(Generic[Row]):
    """One operator applied to one column expression."""

    column: ColumnExpression[Row, Any]
    operator: FilterOperator
    value: Any
    """The operand as given, rendered when the request is built."""
    token: str
    """The operator as sent, which for a text search carries the query type
    and the configuration."""


@dataclass(frozen=True)
class _Raw(Generic[Row]):
    """Everything after the `=` as one string, sent as written in every
    position."""

    column: str
    operand: str


@dataclass(frozen=True)
class _EmbedIsNull(_Raw[Row]):
    """The rows without an embedded row, `authors=is.null`, where `column`
    is the key of the embed. PostgREST takes it on a read whose `select` list
    holds the embed only."""


@dataclass(frozen=True)
class _And(Generic[Row]):
    children: tuple[_Node[Row], ...]


@dataclass(frozen=True)
class _Or(Generic[Row]):
    children: tuple[_Node[Row], ...]


@dataclass(frozen=True)
class _Not(Generic[Row]):
    inner: _Negatable[Row]


type _Negatable[Row] = _Comparison[Row] | _Raw[Row] | _And[Row] | _Or[Row]
"""A node `~` wraps. A `_Not` is never one, since `~~x` is `x`."""

type _Node[Row] = _Negatable[Row] | _Not[Row]


@dataclass(frozen=True, kw_only=True)
class Comparison(Generic[Row]):
    """One operator applied to one column expression, negated or not: the
    shape a consumer that cannot apply a whole tree, such as a realtime
    subscription, reads through `Filter.comparison`."""

    column: ColumnExpression[Row, Any]
    """The expression on the left of the operator."""
    operator: FilterOperator
    value: object
    """The operand as it was given: the value of a comparison, a tuple for
    `in_()` and for the array operators, a `Range` for the range operators,
    and `None`, `True` or `False` for an `IS` check."""
    negated: bool
    """Whether the comparison is wrapped in `~`, so it matches the rows the
    operator does not."""


@dataclass(frozen=True)
class Filter(Generic[Row]):
    """A filter on the rows of a table, built from the operators and the
    operator methods of a `ColumnExpression` and composed with `&`, `|` and
    `~`:

        (Books.is_done.eq(False) & (Books.priority > 3)) | (Books.id == 7)

    It is rendered when the request is built, by position: a top-level `&`
    becomes separate query parameters, `|` one `or=(…)`, an `&` nested inside
    a `|` an `and(…)`, a negated leaf inside a group `id.not.eq.2`, and a
    double negation collapses.

    `Row` is the row type of the table the filter belongs to, so a filter on
    one table cannot be combined with, or applied to a query on, another.
    """

    _node: _Node[Row]

    @classmethod
    def raw(cls, column: str, operand: str) -> Filter[Row]:
        """A filter written entirely in PostgREST syntax, for an expression no
        column can name.

        `Filter.raw("cost::text", "eq.10")` renders `cost::text=eq.10`:
        `column` is the query parameter name and `operand` everything after
        the `=`. Nothing here is checked. Prefer `ColumnExpression.raw()`,
        which keeps the column type-checked and takes only the operand.

        The filter is sent as written, so keep it out of any subtree beneath
        `|` or `~` unless it is valid inside `or=(…)`; a `::` in the column
        name, for example, parses at top level only.
        """
        return cls(_Raw(column, operand))

    def __bool__(self) -> NoReturn:
        """A filter has no truth value, so a comparison written as a
        condition, `if Books.id == 1:`, fails instead of always holding.

        Raises:
            TypeError: Always.
        """
        raise TypeError(
            "a filter has no truth value; pass it to where() instead of "
            "testing it, and combine filters with &, | and ~, not and, or "
            "and not"
        )

    def __and__(self, other: Filter[Row]) -> Filter[Row]:
        """Only rows satisfying both this filter and `other`."""
        if not isinstance(other, Filter):
            return NotImplemented
        return Filter(_And((*_and_parts(self._node), *_and_parts(other._node))))

    def __or__(self, other: Filter[Row]) -> Filter[Row]:
        """Only rows satisfying this filter, `other`, or both."""
        if not isinstance(other, Filter):
            return NotImplemented
        return Filter(_Or((*_or_parts(self._node), *_or_parts(other._node))))

    def __invert__(self) -> Filter[Row]:
        """Only rows that do not satisfy this filter. Negating twice gives the
        filter back."""
        match self._node:
            case _Not():
                return Filter(self._node.inner)
            case _:
                return Filter(_Not(self._node))

    @property
    def comparison(self) -> Comparison[Row] | None:
        """The one comparison this filter consists of, negated or not, or
        `None` for a raw or a composed filter."""
        match self._node:
            case _Comparison() as node:
                return Comparison(
                    column=node.column,
                    operator=node.operator,
                    value=node.value,
                    negated=False,
                )
            case _Not(inner=_Comparison() as node):
                return Comparison(
                    column=node.column,
                    operator=node.operator,
                    value=node.value,
                    negated=True,
                )
            case _:
                return None

    def _query_parameters(self) -> list[tuple[str, str]]:
        """The query parameters this filter contributes to a request, as
        `(key, value)` pairs."""
        return _query_parameters(self._node)

    def _realtime_filter(self) -> str:
        """The filter in the grammar of a realtime `postgres_changes`
        binding: `column=operator.value` conditions joined by commas, which
        the server applies as an `AND`, each negated with `not.`.

        Raises `ValueError` for what the grammar cannot express, a `|` and a
        `~` on a group. The server judges the rest, such as the operators
        and the columns, and refuses the subscription when it cannot apply
        them.
        """
        return ",".join(_realtime_conditions(self._node))

    def _embed_references(self) -> frozenset[str]:
        """The keys of the embeds the `is_null()` filters of relations in
        this filter address."""
        return _embed_references(self._node)


def _embed_references(node: _Node[Any]) -> frozenset[str]:
    match node:
        case _EmbedIsNull():
            return frozenset({node.column})
        case _Comparison() | _Raw():
            return frozenset()
        case _And() | _Or():
            return frozenset().union(*map(_embed_references, node.children))
        case _Not():
            return _embed_references(node.inner)
        case _:
            assert_never(node)


def _realtime_conditions(node: _Node[Any]) -> list[str]:
    match node:
        case _And():
            return [
                condition
                for child in node.children
                for condition in _realtime_conditions(child)
            ]
        case _Comparison():
            return [f"{node.column.expression}={node.token}.{_realtime_operand(node)}"]
        case _Raw():
            return [f"{node.column}={node.operand}"]
        case _Or():
            raise ValueError(
                "Realtime filters cannot use |; join the conditions with &, or "
                "subscribe once per branch"
            )
        case _Not(inner=_Comparison() as inner):
            operand = _realtime_operand(inner)
            return [f"{inner.column.expression}=not.{inner.token}.{operand}"]
        case _Not(inner=_Raw() as inner):
            operand = inner.operand
            negated = (
                operand.removeprefix("not.")
                if operand.startswith("not.")
                else f"not.{operand}"
            )
            return [f"{inner.column}={negated}"]
        case _Not():
            raise ValueError(
                "Realtime filters cannot negate a group of conditions; apply ~ "
                "to one condition"
            )
        case _:
            assert_never(node)


type _NotAnOperand = Selectable[Any] | Ordering[Any] | Filter[Any]
"""What a comparison operator never takes as its operand: an expression, an
embed, an ordering or a filter."""

_NOT_AN_OPERAND = (Selectable, Ordering, Filter)


def _and_parts(node: _Node[Row]) -> tuple[_Node[Row], ...]:
    """Absorbs a child `&` so `a & b & c` renders flat rather than nested."""
    return node.children if isinstance(node, _And) else (node,)


def _or_parts(node: _Node[Row]) -> tuple[_Node[Row], ...]:
    """Absorbs a child `|` so `a | b | c` renders `or=(a,b,c)` rather than
    `or=(or(a,b),c)`."""
    return node.children if isinstance(node, _Or) else (node,)


def _key(node: _Comparison[Any]) -> str:
    return _sanitize_column(node.column.expression)


def _operand(node: _Comparison[Any]) -> str:
    """The operand as sent at top level, where PostgREST reads everything
    after the operator as the value. The members of an `in` list are escaped,
    since its parentheses and commas are syntax, and a list or a tuple is sent
    as the array literal `{a,b}`, with its members escaped as that literal
    requires. The operand of a JSON path read with `->` is sent as JSON,
    apart from the `null` of `is_null()` and the collection of an array
    operator."""
    serialize = _serializer(node)
    if node.operator is FilterOperator.IN:
        members = ",".join(
            _sanitize_in_member(serialize(member)) for member in node.value
        )
        return f"({members})"
    if node.operator in _ARRAY_OPERATORS and isinstance(node.value, tuple):
        return _sanitize_array_param(node.value)
    return serialize(node.value)


def _serializer(node: _Comparison[Any]) -> Callable[[Any], str]:
    return (
        _serialize_json_filter_value
        if node.column._encodes_json and node.operator is not FilterOperator.IS
        else _serialize_operand
    )


def _realtime_operand(node: _Comparison[Any]) -> str:
    """The operand as a realtime filter takes it, which the server trims and
    unquotes. A value with surrounding whitespace is quoted, so the trim
    keeps it, and an `in` list becomes a Postgres array literal on the
    server, so its members are quoted as array elements, and when they hold
    a parenthesis, which the server counts to find the end of the list."""
    if node.operator is FilterOperator.IN:
        serialize = _serializer(node)
        members = ",".join(
            _realtime_in_member(serialize(member)) for member in node.value
        )
        return f"({members})"
    operand = _group_operand(node)
    if operand != operand.strip():
        return _quote(operand)
    return operand


def _realtime_in_member(member: str) -> str:
    if any(char in member for char in "()"):
        return _quote(member)
    return _sanitize_array_element(member)


def _group_operand(node: _Comparison[Any]) -> str:
    """The operand as sent inside a group, escaped. The parentheses of an `in`
    list stay literal there; its members are escaped already."""
    operand = _operand(node)
    if node.operator is FilterOperator.IN:
        return operand
    return sanitize_param(operand)


def _query_parameters(node: _Node[Row]) -> list[tuple[str, str]]:
    match node:
        case _Comparison():
            return [(_key(node), f"{node.token}.{_operand(node)}")]
        case _EmbedIsNull():
            return [(_quote_reserved_column(node.column), node.operand)]
        case _Raw():
            return [(node.column, node.operand)]
        case _And():
            return [
                parameter
                for child in node.children
                for parameter in _query_parameters(child)
            ]
        case _Or():
            return [("or", _group_list(node.children))]
        case _Not():
            return _negated_query_parameters(node.inner)
        case _:
            assert_never(node)


def _negated_query_parameters(node: _Negatable[Row]) -> list[tuple[str, str]]:
    match node:
        case _Comparison():
            return [(_key(node), f"not.{node.token}.{_operand(node)}")]
        case _EmbedIsNull():
            return [(_quote_reserved_column(node.column), f"not.{node.operand}")]
        case _Raw():
            return [(node.column, f"not.{node.operand}")]
        case _And():
            return [("not.and", _group_list(node.children))]
        case _Or():
            return [("not.or", _group_list(node.children))]
        case _:
            assert_never(node)


def _group_list(children: tuple[_Node[Row], ...]) -> str:
    return f"({','.join(_group(child) for child in children)})"


def _group(node: _Node[Row]) -> str:
    """A node in the comma-separated form used inside `or=(…)`: an `&` is
    spelled `and(…)`, operands are escaped, and a negated leaf puts `not.`
    after the column (`id.not.eq.2`) while a negated group keeps it in front
    (`not.and(…)`)."""
    match node:
        case _Comparison():
            return f"{_key(node)}.{node.token}.{_group_operand(node)}"
        case _Raw():
            return f"{node.column}.{node.operand}"
        case _And():
            return f"and{_group_list(node.children)}"
        case _Or():
            return f"or{_group_list(node.children)}"
        case _Not():
            return _negated_group(node.inner)
        case _:
            assert_never(node)


def _negated_group(node: _Negatable[Row]) -> str:
    match node:
        case _Comparison():
            return f"{_key(node)}.not.{node.token}.{_group_operand(node)}"
        case _Raw():
            return f"{node.column}.not.{node.operand}"
        case _And() | _Or():
            return f"not.{_group(node)}"
        case _:
            assert_never(node)
