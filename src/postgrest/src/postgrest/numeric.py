from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from pydantic_core import core_schema

if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler


class Numeric(Decimal):
    """The value of a PostgreSQL `numeric` as a `Decimal`, which holds a
    value such as `0.1` exactly, where a `float` rounds it.

    A pydantic field or a `TypeAdapter` of this type decodes a number, and
    the strings `NaN`, `Infinity` and `-Infinity`, which PostgREST sends for
    the special values and a plain `Decimal` field rejects. Dumped to JSON,
    it is its text, which PostgreSQL reads back exactly. The generator types
    the `numeric` columns of row models as `Numeric`. A plain `Decimal` is
    accepted wherever a value is written or filtered by.
    """

    __slots__ = ()

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_after_validator_function(
            cls, core_schema.decimal_schema(allow_inf_nan=True)
        )
