"""Check constraints are read in the forms Postgres prints them in, and
nothing else is."""

from __future__ import annotations

import pytest

from supabase_typegen._check_constraints import (
    JsonSchemaAny,
    JsonSchemaArray,
    JsonSchemaEnum,
    JsonSchemaObject,
    JsonSchemaScalar,
    JsonSchemaType,
    check_constraint_json_schema,
    check_constraint_values,
)


def matches(schema: str, column: str) -> str:
    """The definition of a check constraint matching `column` against
    `schema` with pg_jsonschema, as Postgres prints it."""
    escaped = schema.replace("'", "''")
    return f"jsonb_matches_schema('{escaped}'::json, {column})"


def property_types(definition: str) -> dict[str, JsonSchemaType]:
    schema = check_constraint_json_schema(definition, "data")
    assert schema is not None
    return {property.name: property.type for property in schema.properties}


@pytest.mark.parametrize(
    ("definition", "values"),
    [
        pytest.param(
            "status = ANY (ARRAY['draft'::text, 'it''s'::text, 'pub lished'::text])",
            ["draft", "it's", "pub lished"],
            id="in list",
        ),
        pytest.param(
            "status::text = ANY (ARRAY['x'::character varying, "
            "'y'::character varying]::text[])",
            ["x", "y"],
            id="in list of a varchar column",
        ),
        pytest.param(
            "((status)::text = ANY ((ARRAY['x'::character varying, "
            "'y'::character varying])::text[]))",
            ["x", "y"],
            id="in list without pretty printing",
        ),
        pytest.param(
            "status = 'one'::text OR status = 'two OR three'::text",
            ["one", "two OR three"],
            id="comparisons joined by OR",
        ),
        pytest.param(
            "(status = 'one'::text) OR (status = 'two'::text)",
            ["one", "two"],
            id="parenthesized comparisons",
        ),
        pytest.param("status = 'only'::text", ["only"], id="single comparison"),
        pytest.param(
            "status = ANY (ARRAY['a'::text, 'b'::text, 'a'::text])",
            ["a", "b"],
            id="repeated values",
        ),
    ],
)
def test_reads_the_values_of_a_check(definition: str, values: list[str]) -> None:
    assert check_constraint_values(definition, "status") == values


def test_reads_a_quoted_column_name() -> None:
    definition = '"Mixed ""Case""" = ANY (ARRAY[\'p\'::text, \'q\'::text])'

    assert check_constraint_values(definition, 'Mixed "Case"') == ["p", "q"]


@pytest.mark.parametrize(
    "definition",
    [
        "char_length(status) > 2",
        "status = ANY (ARRAY['a'::text]) AND status <> 'b'::text",
        "status IS NULL OR status = 'a'::text",
        "status = 'a'::text OR other = 'b'::text",
        "other = ANY (ARRAY['a'::text, 'b'::text])",
        "status <> ALL (ARRAY['a'::text, 'b'::text])",
        "status = ANY (ARRAY['a'::text, 'b'::text]) NOT VALI",
        "status = ANY (ARRAY[lower('A'::text)])",
        "status = ANY (ARRAY['m'::bpchar, 'n'::bpchar])",
        "status::citext = ANY (ARRAY['a'::citext, 'b'::citext])",
        "status::character varying(1) = 'a'::text",
        "status = 'a'::texts",
        "",
    ],
)
def test_reads_no_values_from_other_checks(definition: str) -> None:
    assert check_constraint_values(definition, "status") is None


def test_reads_the_object_schema_of_jsonb_matches_schema() -> None:
    schema = check_constraint_json_schema(
        matches(
            '{"type": "object", "description": "Prefs", "properties": '
            '{"theme": {"type": "string"}, "it\'s": {"type": "integer"}}, '
            '"required": ["theme"]}',
            "settings",
        ),
        "settings",
    )

    assert schema is not None
    assert schema.description == "Prefs"
    assert [
        (property.name, property.type, property.is_required)
        for property in schema.properties
    ] == [
        ("theme", JsonSchemaScalar(kind="string"), True),
        ("it's", JsonSchemaScalar(kind="integer"), False),
    ]


def test_reads_json_matches_schema_and_a_schema_qualified_function() -> None:
    schema = '{"type": "object", "properties": {"a": {"type": "boolean"}}}'

    assert check_constraint_json_schema(
        f"json_matches_schema('{schema}'::json, data)", "data"
    )
    assert check_constraint_json_schema(
        f"extensions.jsonb_matches_schema('{schema}'::jsonb::json, \"Data\")", "Data"
    )


def test_reads_nested_objects_arrays_and_nullable_types() -> None:
    types = property_types(
        matches(
            """{"type": "object", "properties": {
              "nested": {"type": ["object", "null"], "properties": {
                "count": {"type": "number"}}},
              "tags": {"type": "array", "items": {"type": "string"}},
              "rows": {"type": "array", "items": {"type": "object",
                "properties": {"id": {"type": "integer"}}}},
              "maybe": {"anyOf": [{"type": "string"}, {"type": "null"}]},
              "loose": {"type": "array"}
            }}""",
            "data",
        )
    )

    nested = types["nested"]
    assert isinstance(nested, JsonSchemaObject)
    assert nested.is_nullable
    assert types["tags"] == JsonSchemaArray(items=JsonSchemaScalar(kind="string"))
    rows = types["rows"]
    assert isinstance(rows, JsonSchemaArray)
    assert isinstance(rows.items, JsonSchemaObject)
    assert types["maybe"] == JsonSchemaScalar(kind="string", is_nullable=True)
    assert types["loose"] == JsonSchemaArray(items=JsonSchemaAny())


def test_reads_an_enum_of_strings() -> None:
    types = property_types(
        matches(
            """{"type": "object", "properties": {
              "labels": {"enum": ["a", "b", "a"]},
              "typed": {"type": "string", "enum": ["c"]},
              "nullable": {"type": ["string", "null"], "enum": ["d", null]},
              "not_null": {"type": "string", "enum": ["e", null]},
              "untyped_null": {"enum": ["f", null]},
              "mixed": {"enum": ["g", 1]},
              "only_null": {"enum": [null]}
            }}""",
            "data",
        )
    )

    assert types == {
        "labels": JsonSchemaEnum(values=("a", "b")),
        "typed": JsonSchemaEnum(values=("c",)),
        "nullable": JsonSchemaEnum(values=("d",), is_nullable=True),
        "not_null": JsonSchemaEnum(values=("e",)),
        "untyped_null": JsonSchemaEnum(values=("f",), is_nullable=True),
        "mixed": JsonSchemaAny(),
        "only_null": JsonSchemaAny(),
    }


def test_reads_schemas_it_has_no_type_for_as_any_value() -> None:
    types = property_types(
        matches(
            """{"type": "object", "properties": {
              "reference": {"$ref": "#/definitions/a"},
              "either": {"oneOf": [{"type": "string"}, {"type": "integer"}]},
              "mixed": {"type": ["string", "integer"]},
              "map": {"type": "object"},
              "unknown": {"type": "date"}
            }}""",
            "data",
        )
    )

    assert list(types.values()) == [JsonSchemaAny()] * 5


@pytest.mark.parametrize(
    "definition",
    [
        matches('{"type": "array"}', "data"),
        matches('{"type": "object"}', "data"),
        matches("not json", "data"),
        matches('{"type": "object", "properties": {"a": {}}}', "other"),
        f"{matches('{}', 'data')} AND data ? 'a'::text",
        "data ? 'a'::text",
    ],
)
def test_reads_no_schema_unless_it_is_an_object_with_properties(
    definition: str,
) -> None:
    assert check_constraint_json_schema(definition, "data") is None
