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
column reads as `supabase.Bytea`. A `numeric` is a `decimal.Decimal`, which also
reads and writes `NaN` and the infinities. A `json` or `jsonb` value reads as
pydantic's `JsonValue`, of `dict` and `list`, and is written and passed as
`supabase.JSON`, of `Mapping` and `Sequence`, which takes any JSON value, such
as a `dict[str, list[str]]` or a value read from a row. A type that PostgREST
sends as text, such as `tsvector` or `inet`, is a `str`. A `Functions` class has
one static method per database function, which returns the `FunctionCall` that
`client.rpc()` runs.

An enum also gets a `Value` alias, `MoodValue` for `Mood`, of the enum or one of
its values as a string. Inserts, updates, filters and function arguments take
it, so `{"mood": "happy"}` and `Books.mood == "happy"` type check like
`Mood.HAPPY`. Rows read the enum. An array of enums is written and passed as a
`Sequence[MoodValue]`, and filtered by a `list[Mood]`, so `==` takes a list read
from a row.

Objects outside the `public` schema get the schema as a prefix:
`inventory.books` becomes `InventoryBooks`. A name that clashes with a keyword
gets a trailing underscore.

## Usage

Add it as a development dependency. The module it writes imports from
`supabase`, `pydantic` and the standard library only, so declare both packages
as dependencies of the project:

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

## Known limitations

- An optional function argument passed as `None` is left out, so the function
  uses its default. Send `NULL` with `client.rpc("name", params)`.
- A field renamed from its column, such as `class_` for `class`, must be built
  from the column name: `Address.model_validate({"class": "first"})`.
- A composite type is a model that rows read too, so an enum attribute of it
  takes the enum. Build it from a string with
  `Geo.model_validate({"level": "low"})`.
- A function that returns `json`, `jsonb`, a record or rows of a relation that
  is not generated returns `object`.
- Ranges and `interval` are `str`, and array elements are assumed not to be
  `NULL`.
- A column selected on its own is typed as its filters take it, so
  `client.select(Books.mood)` reads a `MoodValue`, though the value is a `Mood`
  at run time, and a `bytea` column reads `bytes` rather than `Bytea`.
- A `numeric` read with more than 15 significant digits keeps only the precision
  of a `float`, since the client parses the response JSON into a `float` first.
