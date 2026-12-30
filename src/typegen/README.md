# supabase_typegen

Generates typed tables and functions from a Supabase database for the typed API
of `supabase`. Queries then name columns through attributes the type checker
knows, and rows decode into pydantic models.

## What it generates

For each table, view and materialized view, for example `books`:

- `BooksRow`, a pydantic model of a row.
- `BooksInsert` and `BooksUpdate`, the `TypedDict`s that typed `insert()` and
  `update()` accept. A missing key gets the database default and `None` writes
  `NULL`. Generated columns are left out. A `date`, `time` or `timestamp`
  column, or an element of an array of them, also takes `"now"`, which sets it
  to the current time of the database server: `{"updated_at": "now"}`.
- `Books`, a `Table` subclass with a column attribute per column, computed field
  and relationship.

Enums become `StrEnum`s and composite types become pydantic models. A `bytea`
column reads as `supabase.Bytea`, and a pgvector `vector` or `halfvec` column as
`supabase.Vector`, a `list[float]` that is filtered by a `Vector`. A `numeric`
is a `decimal.Decimal`, which also reads and writes `NaN` and the infinities. A
`date` or `timestamp` column reads `infinity` and `-infinity` as values equal to
the `max` and `min` of its type, which are written and filtered by as the
infinities again, and also takes `"infinity"` and `"-infinity"` in `insert()`
and `update()`. A range column, such as `tstzrange`, is a `supabase.Range` of
its bound type, `Range[datetime.datetime]`, and a multirange column a
`supabase.Multirange`. A `json` or `jsonb` value reads as pydantic's
`JsonValue`, of `dict` and `list`, and is written and passed as `supabase.JSON`,
of `Mapping` and `Sequence`, which takes any JSON value, such as a
`dict[str, list[str]]` or a value read from a row. A type that PostgREST sends
as text, such as `tsvector` or `inet`, is a `str`. A `Functions` class has one
static method per database function, which returns the `FunctionCall` that
`client.rpc()` runs.

A check constraint can narrow a column further:

- A `text` or `varchar` column limited to a list of values,
  `CHECK (status IN ('active', 'on hold'))`, becomes a `StrEnum` named after the
  table and column, `ProfilesStatus`.
- A `json` or `jsonb` column matched against a JSON Schema with
  [pg_jsonschema](https://github.com/supabase/pg_jsonschema),
  `CHECK (jsonb_matches_schema('{"type": "object", …}', settings))`, reads as a
  pydantic model of the schema when it describes an object with `properties`,
  `ProfilesSettings`. A nested object gets a model named after its property,
  `ProfilesSettingsNotifications`, or after `Item` in an array. A write takes
  the model, or its `TypedDict`, `ProfilesSettingsDict`, so a `dict` literal
  works: `{"settings": {"theme": "dark"}}`. A property the object leaves out
  reads as `None` unless it is `required`, and is left out of the JSON of the
  model again when its schema does not allow `null`. The model keeps the
  properties the schema does not list, which the `TypedDict` does not take.
  `string`, `integer`, `number`, `boolean`, `array` and `object` become `str`,
  `int`, `int | float`, `bool`, `list` and a nested model, and an `enum` of
  strings a `Literal`. A list of one type and `"null"`, or an `anyOf` or `oneOf`
  of one schema and `{"type": "null"}`, is that type or `None`. Any other
  schema, such as a `$ref`, is a `JsonValue`.

Objects outside the `public` schema get the schema as a prefix:
`inventory.books` becomes `InventoryBooks`. A name that clashes with a keyword
gets a trailing underscore.

## Usage

Add it as a development dependency. The module it writes imports from
`supabase`, `pydantic` and the standard library only, so declare both packages
as dependencies of the project. It requires the `supabase` release of its own
version, so a project resolves both to the same release:

```sh
uv add --dev supabase_typegen
uv add supabase pydantic
```

It reads the `GeneratorMetadata` JSON of
[`@supabase/postgrest-typegen`](https://github.com/supabase/sdk/tree/main/packages/postgrest-typegen)
on standard input and writes a Python module:

```sh
python -m supabase_typegen < generator_metadata.json > supabase_schema.py
```

The Supabase CLI will run it with `supabase gen types --lang python`. Regenerate
and commit the module after every schema change. Never edit it by hand. Its
imports are sorted for a project with a `supabase` directory, where isort counts
`supabase` as first party.

```python skip
from supabase import Client

from .supabase_schema import Books, BooksInsert, Functions


def recent_books(client: Client) -> None:
    books = (
        client.select(Books)
        .where(Books.title.like("%Python%") & ~Books.published_on.is_null())
        .order(Books.created_at.desc())
        .limit(10)
        .execute()
    )
    row: BooksInsert = {"title": "A typed row", "author_id": 2}
    client.insert(Books).values(row).execute()
    matches = client.rpc(Functions.search_books(query="dune")).execute()
```

Enums are closed, so a row with a value the module does not know fails to
decode. Add a value to an enum or a check constraint in a migration of its own.
Regenerate the module against the migrated local database, and deploy every app
that uses it before you run the migration in production.

## Known limitations

- An optional function argument passed as `None` is left out, so the function
  uses its default. Send `NULL` with `client.rpc("name", params)`.
- A field renamed from its column, such as `class_` for `class`, must be built
  from the column name: `Address.model_validate({"class": "first"})`.
- A function that returns `json`, `jsonb`, a record or rows of a relation that
  is not generated returns `object`.
- Ranges and `interval` are `str`, and array elements are assumed not to be
  `NULL`.
- An array is typed one level deep, since Postgres does not record its number of
  dimensions: an `int[][]` column is `list[int]`, and reading `[[1, 2]]` fails
  validation. Read it by table name: `client.table("matrices")`.
- A function result of a `date` or `timestamp` type does not read `infinity` or
  `-infinity`, and an infinite `timestamptz` overflows when converted to another
  time zone. No date or timestamp type reads a BC date, and a `time` does not
  read `24:00:00`, since Python's types cannot hold them.
- A `numeric` read with more than 15 significant digits keeps only the precision
  of a `float`, since the client parses the response JSON into a `float` first.
- Only the oldest check constraint on a column alone is read, and only in the
  forms Postgres prints `IN (…)` and comparisons joined by `OR` as. A `citext`
  or `char(n)` column gets no enum, since it does not compare values exactly. A
  `text` column with a nondeterministic collation does, though its check then
  also accepts values that differ in case or accents, which fail to decode.
- A view column or a function result column keeps the type of its column, `str`
  or `JsonValue`, since it has no check constraint of its own. So does a
  `NOT NULL` column whose JSON Schema allows `null`.
- On a column with a JSON Schema, the JSON filters `json_text()`,
  `json_object()`, `contains()` and `contained_by()` are type errors, though
  they send the right filter, and a model given to `==`, `eq()` or `in_()` is
  not sent as JSON.
