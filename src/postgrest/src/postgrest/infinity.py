from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from datetime import tzinfo as TimeZone
from typing import TYPE_CHECKING, Any, override

from pydantic_core import core_schema

if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler


class _InfiniteDate(date):
    """`infinity` read as `date.max`, or `-infinity` as `date.min`, which
    the client sends as the infinity it was read from, while a plain
    `date.max` stays the date it is. A date computed from it, which `date`
    keeps the class of, is sent as a date unless it is still the `max` or
    `min`."""

    __slots__ = ()

    @override
    def isoformat(self) -> str:
        return _infinity(self) or super().isoformat()

    @override
    def __str__(self) -> str:
        return self.isoformat()


class _InfiniteDatetime(datetime):
    """`infinity` read as `datetime.max`, or `-infinity` as `datetime.min`,
    which the client sends as the infinity it was read from, while a plain
    `datetime.max` stays the timestamp it is. A timestamp computed from it,
    which `datetime` keeps the class of, is sent as a timestamp unless it is
    still the `max` or `min`."""

    __slots__ = ()

    @override
    def isoformat(self, sep: str = "T", timespec: str = "auto") -> str:
        return _infinity(self) or super().isoformat(sep, timespec)

    @override
    def __str__(self) -> str:
        return self.isoformat()


def _infinity(value: object) -> str | None:
    """`infinity` or `-infinity` for a value read from it that is still the
    `max` or `min` of its type, and `None` for any other value."""
    if isinstance(value, _InfiniteDatetime):
        moment = (value.date(), value.time())
        if moment == (date.max, time.max):
            return "infinity"
        if moment == (date.min, time.min):
            return "-infinity"
    elif isinstance(value, _InfiniteDate):
        if value == date.max:
            return "infinity"
        if value == date.min:
            return "-infinity"
    return None


@dataclass(frozen=True)
class AllowInfinity:
    """Lets a pydantic `date` or `datetime` field take the PostgreSQL values
    `infinity` and `-infinity`, which PostgREST sends as strings and a plain
    field rejects, as in `Annotated[datetime, AllowInfinity()]`.

    `infinity` decodes to a value equal to the `max` of the field type and
    `-infinity` to one equal to its `min`, given the time zone `tzinfo` for a
    `datetime`, as asyncpg reads them, also when the value comes from another
    such field. Such a value is sent as the infinity
    it was read from wherever it is written, filtered by or dumped to JSON,
    while a `date.max` that was not read from one is sent as the date it is.

    The generator declares the `date`, `timestamp` and `timestamptz` columns
    of row models with it, a `timestamptz` with `tzinfo=datetime.UTC`.
    """

    tzinfo: TimeZone | None = None
    """The time zone of the `datetime` that an infinity decodes to: `UTC`
    for a `timestamptz`, and none for a `timestamp`."""

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        if not (isinstance(source, type) and issubclass(source, date)):
            raise TypeError(
                f"AllowInfinity applies to a date or a datetime, not {source!r}"
            )
        infinities: dict[str, date]
        if issubclass(source, datetime):
            infinities = {
                "infinity": _InfiniteDatetime.combine(date.max, time.max, self.tzinfo),
                "-infinity": _InfiniteDatetime.combine(date.min, time.min, self.tzinfo),
            }
        else:
            infinities = {
                "infinity": _InfiniteDate.fromordinal(date.max.toordinal()),
                "-infinity": _InfiniteDate.fromordinal(date.min.toordinal()),
            }

        def validated(
            value: object, validator: core_schema.ValidatorFunctionWrapHandler
        ) -> object:
            infinity = _infinity(value)
            if infinity is None and isinstance(value, str):
                infinity = value
            if infinity in infinities:
                return infinities[infinity]
            return validator(value)

        schema = handler(source)
        return core_schema.no_info_wrap_validator_function(
            validated,
            schema,
            serialization=core_schema.wrap_serializer_function_ser_schema(
                _dumped, info_arg=True, schema=schema
            ),
        )


def _dumped(
    value: object,
    serializer: core_schema.SerializerFunctionWrapHandler,
    info: core_schema.SerializationInfo,
) -> object:
    if info.mode_is_json():
        infinity = _infinity(value)
        if infinity is not None:
            return infinity
    return serializer(value)
