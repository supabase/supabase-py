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
    it is its text, which PostgreSQL reads back exactly.

    It is the class a value is decoded into where a type is passed as a
    value: the generated computed fields and function calls of type
    `numeric`, and `sum()` and `avg()` over a `Decimal`. Generated models
    declare a `numeric` as `Annotated[Decimal, AllowInfNan()]` instead,
    which reads the same values and takes a plain `Decimal`.
    """

    __slots__ = ()

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_after_validator_function(
            cls, core_schema.decimal_schema(allow_inf_nan=True)
        )
