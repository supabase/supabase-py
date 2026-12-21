from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from datetime import tzinfo as TimeZone
from typing import TYPE_CHECKING, Any

from pydantic_core import core_schema

if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler


@dataclass(frozen=True)
class AllowInfinity:
    """Lets a pydantic `date` or `datetime` field take the PostgreSQL values
    `infinity` and `-infinity`, which PostgREST sends as strings and a plain
    field rejects, as in `Annotated[datetime, AllowInfinity()]`.

    `infinity` decodes to the `max` of the field type and `-infinity` to its
    `min`, given the time zone `tzinfo` for a `datetime`, as asyncpg reads
    them. Dumped to JSON, `max` and `min` are `infinity` and `-infinity`
    again, and the client sends them so wherever a value is written or
    filtered by.

    The generator declares the `date`, `timestamp` and `timestamptz` columns
    of row models with it, a `timestamptz` with `tzinfo=datetime.UTC`.
    """

    tzinfo: TimeZone | None = None
    """The time zone of the `datetime` that an infinity decodes to: `UTC`
    for a `timestamptz`, and none for a `timestamp`."""

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        if isinstance(source, type) and issubclass(source, datetime):
            infinities: dict[str, date] = {
                "infinity": datetime.max.replace(tzinfo=self.tzinfo),
                "-infinity": datetime.min.replace(tzinfo=self.tzinfo),
            }
        else:
            infinities = {"infinity": date.max, "-infinity": date.min}

        def finite(value: object) -> object:
            if isinstance(value, str):
                return infinities.get(value, value)
            return value

        schema = handler(source)
        return core_schema.no_info_before_validator_function(
            finite,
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


def _infinity(value: object) -> str | None:
    """`infinity` for the `max` of a `date` or a `datetime`, in any time
    zone, `-infinity` for its `min`, and `None` for any other value."""
    if isinstance(value, datetime):
        utc = value.replace(tzinfo=UTC)
        if utc == datetime.max.replace(tzinfo=UTC):
            return "infinity"
        if utc == datetime.min.replace(tzinfo=UTC):
            return "-infinity"
        return None
    if isinstance(value, date):
        if value == date.max:
            return "infinity"
        if value == date.min:
            return "-infinity"
    return None
