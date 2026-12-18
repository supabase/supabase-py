from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from postgrest import NullableColumn, Vector
from postgrest.request_builder import pre_rpc

ADAPTER = TypeAdapter(Vector)


class DocumentsRow(BaseModel):
    embedding: Vector | None = None


@pytest.mark.parametrize(
    ("text", "decoded"),
    [
        ("[1,0,0]", [1.0, 0.0, 0.0]),
        ("[0.5,-2e-05,3.25]", [0.5, -2e-05, 3.25]),
        ("[]", []),
    ],
)
def test_decodes_the_text_form(text: str, decoded: list[float]) -> None:
    value = ADAPTER.validate_python(text)

    assert value == decoded
    assert isinstance(value, Vector)


def test_takes_a_list_of_floats_as_it_is() -> None:
    value = ADAPTER.validate_python([1, 0.5])

    assert value == [1.0, 0.5]
    assert isinstance(value, Vector)


@pytest.mark.parametrize(
    "value", ["[1,", "[NaN]", "{1:0.5,3:1}/5", '"[1]"', "[[1]]", 5, [float("inf")]]
)
def test_rejects_values_that_are_no_vector(value: object) -> None:
    with pytest.raises(ValidationError):
        ADAPTER.validate_python(value)


def test_a_model_decodes_and_dumps_a_list_of_floats() -> None:
    row = DocumentsRow.model_validate_json('{"embedding": "[1,0.5]"}')

    assert row.embedding == [1.0, 0.5]
    assert row.model_dump() == {"embedding": [1.0, 0.5]}
    assert row.model_dump_json() == '{"embedding":[1.0,0.5]}'


def test_filters_send_the_text_form() -> None:
    embedding = NullableColumn[DocumentsRow, list[float]]("embedding")

    assert embedding.eq(Vector([1.0, 0.5]))._query_parameters() == [
        ("embedding", "eq.[1.0,0.5]")
    ]


def test_a_function_call_posts_a_vector_as_a_list() -> None:
    arguments: Any = {"query": Vector([1.0, 0.5])}
    request = pre_rpc("match_documents", arguments, get=True)

    assert request.method == "POST"
    assert request.body == {"query": [1.0, 0.5]}


def test_a_model_has_a_json_schema() -> None:
    validation = DocumentsRow.model_json_schema()
    serialization = DocumentsRow.model_json_schema(mode="serialization")
    components = {"type": "array", "items": {"type": "number"}}

    assert validation["properties"]["embedding"]["anyOf"][:2] == [
        {"type": "string"},
        components,
    ]
    assert serialization["properties"]["embedding"]["anyOf"][0] == components
