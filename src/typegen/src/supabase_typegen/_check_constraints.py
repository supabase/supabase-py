"""What the check constraint of a column says about its values: the list of
values a text column is limited to, and the JSON Schema pg_jsonschema
matches a `json` or `jsonb` column against."""

from __future__ import annotations

import dataclasses
import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal

if TYPE_CHECKING:
    from pydantic import JsonValue

type JsonSchemaType = (
    JsonSchemaObject
    | JsonSchemaArray
    | JsonSchemaScalar
    | JsonSchemaEnum
    | JsonSchemaAny
)
"""A type in a JSON Schema that the generated module reads and writes."""


@dataclass(frozen=True, eq=False, kw_only=True)
class JsonSchemaObject:
    """A JSON object with the listed `properties`.

    It compares by identity, so each object of a schema gets classes of its
    own, even when two have the same shape.
    """

    properties: tuple[JsonSchemaProperty, ...]
    """The properties, in document order. Never empty."""
    is_nullable: bool = False
    description: str | None = None


@dataclass(frozen=True)
class JsonSchemaProperty:
    """A property of a `JsonSchemaObject`."""

    name: str
    type: JsonSchemaType
    is_required: bool
    """Whether the object lists it under `required`."""


@dataclass(frozen=True, kw_only=True)
class JsonSchemaArray:
    """A JSON array whose elements are `items`."""

    items: JsonSchemaType
    is_nullable: bool = False
    description: str | None = None


@dataclass(frozen=True, kw_only=True)
class JsonSchemaScalar:
    """A JSON string, number or boolean."""

    kind: Literal["string", "integer", "number", "boolean"]
    is_nullable: bool = False
    description: str | None = None


@dataclass(frozen=True, kw_only=True)
class JsonSchemaEnum:
    """A string out of the `enum` of the schema."""

    values: tuple[str, ...]
    """The strings, in document order. Never empty."""
    is_nullable: bool = False
    description: str | None = None


@dataclass(frozen=True, kw_only=True)
class JsonSchemaAny:
    """A value whose schema has no generated type, such as a `oneOf` or a
    `$ref`, read as the decoded JSON."""

    description: str | None = None

    @property
    def is_nullable(self) -> bool:
        return True


def check_constraint_values(definition: str, column: str) -> list[str] | None:
    """The values a check constraint limits the text column `column` to, in
    constraint order, or `None` when `definition` does anything else.

    `definition` is the constraint as the metadata carries it,
    `pg_get_constraintdef` without the `CHECK (…)` around it. Postgres prints
    `status IN ('a', 'b')` as `status = ANY (ARRAY['a'::text, 'b'::text])`,
    and the comparisons of `status = 'a' OR status = 'b'` one by one. Both
    are read, with any casts and parentheses.
    """
    tokens = _tokens(definition)
    if not tokens:
        return None
    remaining = iter(tokens)

    def is_column(token: _Token | None) -> bool:
        return isinstance(token, _Identifier | _Word) and token.value == column

    def is_word(token: _Token | None, word: str) -> bool:
        return isinstance(token, _Word) and token.value.upper() == word

    if not is_column(next(remaining, None)) or next(remaining, None) != _EQUALS:
        return None
    values: list[str] = []
    first = next(remaining, None)
    if is_word(first, "ANY"):
        if not is_word(next(remaining, None), "ARRAY"):
            return None
        if next(remaining, None) != _OPEN_BRACKET:
            return None
        while True:
            literal = next(remaining, None)
            if not isinstance(literal, _Literal):
                return None
            values.append(literal.value)
            separator = next(remaining, None)
            if separator == _CLOSE_BRACKET:
                break
            if separator != _COMMA:
                return None
        if next(remaining, None) is not None:
            return None
    else:
        literal = first
        while True:
            if not isinstance(literal, _Literal):
                return None
            values.append(literal.value)
            separator = next(remaining, None)
            if separator is None:
                break
            if (
                not is_word(separator, "OR")
                or not is_column(next(remaining, None))
                or next(remaining, None) != _EQUALS
            ):
                return None
            literal = next(remaining, None)
    return list(dict.fromkeys(values))


_JSON_SCHEMA_CHECK: Final = re.compile(
    r"""\(*(?:(?:"(?:[^"]|"")+"|[A-Za-z_][\w$]*)\.)?jsonb?_matches_schema"""
    r"""\('((?:[^']|'')*)'(?:::[A-Za-z_][\w$]*)*, """
    r"""(?:"((?:[^"]|"")+)"|([A-Za-z_][\w$]*))\)\)*""",
    re.ASCII,
)


def check_constraint_json_schema(
    definition: str, column: str
) -> JsonSchemaObject | None:
    """The JSON Schema a pg_jsonschema check constraint matches the column
    `column` against, `jsonb_matches_schema('{…}', column)` or
    `json_matches_schema`, when it describes an object with properties, or
    `None` for any other `definition` or schema."""
    match = _JSON_SCHEMA_CHECK.fullmatch(definition.strip())
    if match is None:
        return None
    schema_text, quoted, plain = match.groups()
    checked = plain if quoted is None else quoted.replace('""', '"')
    if checked != column:
        return None
    try:
        schema: JsonValue = json.loads(schema_text.replace("''", "'"))
    except ValueError:
        return None
    schema_type = _schema_type(schema)
    return schema_type if isinstance(schema_type, JsonSchemaObject) else None


_UNSUPPORTED_KEYWORDS: Final = frozenset(
    {
        "$ref",
        "allOf",
        "not",
        "if",
        "then",
        "else",
        "patternProperties",
        "dependentSchemas",
        "prefixItems",
    }
)


def _schema_type(schema: JsonValue) -> JsonSchemaType:
    if not isinstance(schema, dict):
        return JsonSchemaAny()
    description = schema.get("description")
    if not isinstance(description, str):
        description = None
    if not _UNSUPPORTED_KEYWORDS.isdisjoint(schema):
        return JsonSchemaAny(description=description)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            alternative = _nullable_alternative(schema[keyword], description)
            return alternative or JsonSchemaAny(description=description)

    match schema.get("type"):
        case str() as name:
            types, is_nullable, has_type = {name}, False, True
        case list() as names if all(isinstance(name, str) for name in names):
            types = set(names) - {"null"}
            is_nullable, has_type = "null" in names, True
        case None:
            types, is_nullable, has_type = set[str](), False, False
        case _:
            return JsonSchemaAny(description=description)

    enum = _string_enum(schema.get("enum"))
    if enum is not None and (types == {"string"} or not has_type):
        values, holds_null = enum
        return JsonSchemaEnum(
            values=values,
            is_nullable=holds_null and (is_nullable or not has_type),
            description=description,
        )
    if len(types) != 1:
        return JsonSchemaAny(description=description)
    match types.pop():
        case "string" | "integer" | "number" | "boolean" as kind:
            return JsonSchemaScalar(
                kind=kind, is_nullable=is_nullable, description=description
            )
        case "array":
            items = schema.get("items")
            if items is not None and not isinstance(items, dict):
                return JsonSchemaAny(description=description)
            return JsonSchemaArray(
                items=JsonSchemaAny() if items is None else _schema_type(items),
                is_nullable=is_nullable,
                description=description,
            )
        case "object":
            return _object_type(schema, is_nullable, description)
        case _:
            return JsonSchemaAny(description=description)


def _string_enum(enum: JsonValue) -> tuple[tuple[str, ...], bool] | None:
    """The strings of the `enum` of a schema, and whether it also holds
    `null`, or `None` when it holds anything else or no string."""
    if not isinstance(enum, list):
        return None
    if not all(value is None or isinstance(value, str) for value in enum):
        return None
    values = tuple(dict.fromkeys(value for value in enum if isinstance(value, str)))
    return (values, None in enum) if values else None


def _nullable_alternative(
    alternatives: JsonValue, outer_description: str | None
) -> JsonSchemaType | None:
    """The schema of `anyOf: [{…}, {"type": "null"}]`, the nullable spelling of
    a single schema, or `None` for any other list of alternatives."""
    if not isinstance(alternatives, list) or len(alternatives) != 2:
        return None
    others = [
        alternative for alternative in alternatives if alternative != {"type": "null"}
    ]
    if len(others) != 1:
        return None
    schema_type = _schema_type(others[0])
    description = schema_type.description or outer_description
    if isinstance(schema_type, JsonSchemaAny):
        return JsonSchemaAny(description=description)
    return dataclasses.replace(schema_type, is_nullable=True, description=description)


def _object_type(
    schema: dict[str, JsonValue], is_nullable: bool, description: str | None
) -> JsonSchemaType:
    properties = schema.get("properties")
    if not isinstance(properties, dict) or not properties:
        return JsonSchemaAny(description=description)
    required = schema.get("required")
    required_names = (
        {name for name in required if isinstance(name, str)}
        if isinstance(required, list)
        else set[str]()
    )
    return JsonSchemaObject(
        properties=tuple(
            JsonSchemaProperty(
                name, _schema_type(value), is_required=name in required_names
            )
            for name, value in properties.items()
        ),
        is_nullable=is_nullable,
        description=description,
    )


@dataclass(frozen=True)
class _Word:
    value: str


@dataclass(frozen=True)
class _Identifier:
    value: str


@dataclass(frozen=True)
class _Literal:
    value: str


@dataclass(frozen=True)
class _Punctuation:
    character: str


type _Token = _Word | _Identifier | _Literal | _Punctuation

_EQUALS: Final = _Punctuation("=")
_COMMA: Final = _Punctuation(",")
_OPEN_BRACKET: Final = _Punctuation("[")
_CLOSE_BRACKET: Final = _Punctuation("]")
_PUNCTUATION: Final = {
    token.character: token for token in (_EQUALS, _COMMA, _OPEN_BRACKET, _CLOSE_BRACKET)
}

_WHITESPACE: Final = re.compile(r"\s+")
_WORD: Final = re.compile(r"[A-Za-z_][\w$]*", re.ASCII)
_QUOTED_IDENTIFIER: Final = re.compile(r'"((?:[^"]|"")+)"')
_STRING_LITERAL: Final = re.compile(r"'((?:[^']|'')*)'")

_CAST_TYPE: Final = re.compile(
    r"(?:text|character varying)(?:\[\])*(?![\w$(])", re.ASCII
)
"""A cast to `text` or `character varying`, or an array of either, which
compare strings exactly. Any other cast, such as to `citext`, `bpchar` or a
type with a length, can change which values the constraint allows."""


def _tokens(definition: str) -> list[_Token] | None:
    """The tokens of `definition` without its parentheses and exact string
    casts, which do not change which values it allows, or `None` when it has
    a token or cast the readable forms never have."""
    tokens: list[_Token] = []
    position = 0
    while position < len(definition):
        if match := _WHITESPACE.match(definition, position):
            position = match.end()
        elif definition.startswith("::", position):
            match = _CAST_TYPE.match(definition, position + 2)
            if match is None:
                return None
            position = match.end()
        elif definition[position] in "()":
            position += 1
        elif match := _STRING_LITERAL.match(definition, position):
            tokens.append(_Literal(match[1].replace("''", "'")))
            position = match.end()
        elif match := _QUOTED_IDENTIFIER.match(definition, position):
            tokens.append(_Identifier(match[1].replace('""', '"')))
            position = match.end()
        elif match := _WORD.match(definition, position):
            tokens.append(_Word(match[0]))
            position = match.end()
        elif (token := _PUNCTUATION.get(definition[position])) is not None:
            tokens.append(token)
            position += 1
        else:
            return None
    return tokens
