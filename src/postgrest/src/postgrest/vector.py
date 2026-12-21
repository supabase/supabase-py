from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pydantic_core import core_schema

if TYPE_CHECKING:
    from pydantic import GetCoreSchemaHandler


class Vector(list[float]):
    """The components of a pgvector `vector` or `halfvec`, which PostgREST
    sends as text, `[1,0.5,-2]`.

    A pydantic field or a `TypeAdapter` of this type decodes that text into
    the floats, and takes a list of floats as it is. Dumped to JSON, it is a
    list of numbers, which PostgREST takes for a write and as the operand of
    a filter. The generator types the `vector` and `halfvec` columns of row
    models as `Vector`. A plain `list[float]` is accepted wherever a value is
    written, but a filter sends a list as an array literal, so filter by a
    `Vector`.
    """

    __slots__ = ()

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        components = core_schema.list_schema(
            core_schema.float_schema(allow_inf_nan=False)
        )
        return core_schema.no_info_after_validator_function(
            cls,
            core_schema.no_info_before_validator_function(
                _parsed,
                components,
                json_schema_input_schema=core_schema.union_schema(
                    [core_schema.str_schema(), components]
                ),
            ),
        )


def _parsed(value: object) -> object:
    """`value`, or the list `value` stands for when it is the text of a
    vector, which is a JSON array of numbers."""
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError("a vector is a list of floats or its text") from error
