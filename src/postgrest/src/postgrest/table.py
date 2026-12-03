from __future__ import annotations

import types
import typing
from dataclasses import KW_ONLY, dataclass, is_dataclass, replace
from functools import cache
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    ForwardRef,
    Generic,
    Never,
    Self,
    cast,
    get_args,
    get_origin,
)

from pydantic import BaseModel, TypeAdapter
from typing_extensions import TypeVar

from .column_expression import Column, ComputedField
from .filter import ColumnExpression
from .relation import Relation
from .utils import _row_payload

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from supabase_utils.types import JSON

    from .partial_row import PartialRow

Row = TypeVar("Row", default=Any)
"""The row type of the table, the one its columns and filters carry."""

Insert = TypeVar("Insert", default=Any)
"""The type of a row a table takes on an insert or an upsert, normally the
`TypedDict` the generator emits for it."""

Update = TypeVar("Update", default=Any)
"""The type of the columns a table takes on an update, normally the
`TypedDict` the generator emits for it."""


@dataclass(frozen=True)
class TableDefinition(Generic[Row, Insert, Update]):
    """What the client knows of a table, view or materialized view: its
    name, its schema and the Python types its rows are read as and written
    with.

    Built from a `Table` subclass and read through its `__table__`
    attribute, so its methods do not share the namespace of the columns:

        book = Books.__table__.decode_row(change.payload.record)

    `Row` is the type a `select()` of every column decodes into. `Insert` and
    `Update` are the only types the write methods of a typed query accept;
    a view declares `Table[Row, Never, Never]`, which makes them uncallable.
    """

    name: str
    """The name of the table in the database."""

    row_type: type[Row]
    """The type a decoded row is validated into."""

    _: KW_ONLY

    insert_type: type[Insert] | None = None
    """The type an inserted or upserted row is validated against before it
    is sent, normally the `Insert` `TypedDict` the generator emits, or `None`
    to send rows as they are given.

    A validated row is sent by alias, so a column whose name is not a Python
    identifier, declared as `Annotated[str, Field(alias="victory road")]`,
    is written under its name in the database. A key the type does not
    declare is rejected rather than dropped.
    """

    update_type: type[Update] | None = None
    """The type the values of an update are validated against before they
    are sent, normally the `Update` `TypedDict` the generator emits, or
    `None` to send them as they are given, see `insert_type`."""

    primary_key: tuple[Column[Row, Any], ...] = ()
    """The columns that identify a row, in key order.

    Empty for a view or a table without a primary key, where nothing on the
    client can tell two rows apart.
    """

    computed_fields: tuple[ComputedField[Row, Any], ...] = ()
    """The computed fields of the table: functions whose only argument is the
    row type, which PostgREST selects like columns but leaves out of `*`, so
    a `select()` row never carries them."""

    relations: tuple[Relation[Row, Any], ...] = ()
    """The relations of the table to other tables, which a `Projection` can
    embed through a field named after the attribute the relation is
    declared as, or after its `response_key`."""

    schema: str | None = None
    """The schema the table lives in, or `None` to query it in the schema of
    the client.

    A table that carries its schema is queried in it without a `schema()`
    call on the client, so tables from several schemas can be used side by
    side on one client.
    """

    def decode_row(self, record: Mapping[str, Any]) -> Row:
        """`record`, a row as JSON such as the `record` of a realtime
        change, decoded into `Row` the way `select()` decodes a row.

        Raises `pydantic.ValidationError` when the record lacks a column
        `Row` requires, as the record of a change with a column list does.
        """
        return _row_adapter(self.row_type).validate_python(record)

    def decode_partial(self, record: Mapping[str, Any]) -> PartialRow[Row]:
        """`record`, a row as JSON holding some of the columns, read through
        the columns it holds.

        It suits the `old_record` of a realtime change, which holds the
        primary key only unless the table has `REPLICA IDENTITY FULL`, and
        the `record` of a change with a column list. Reading a column the
        record does not hold raises `KeyError`:

            old = Books.__table__.decode_partial(change.payload.old_record)
            book_id: int = old[Books.id]
        """
        from .partial_row import PartialRow

        columns = tuple(Column[Row, Any](name) for name in record)
        return PartialRow(self, columns, dict(record), _only_present=True)


class _TableDescriptor:
    """The `__table__` attribute of `Table`, typed with the type arguments of
    the subclass it is read from."""

    def __get__(
        self, instance: object, owner: type[Table[Row, Insert, Update]]
    ) -> TableDefinition[Row, Insert, Update]:
        raise AttributeError(
            f"{owner.__name__} is not a table: it declares no __tablename__"
        )


class Table(Generic[Row, Insert, Update]):
    """A table, view or materialized view of the database, declared as a
    subclass whose type arguments are the Python types its rows are read as
    and written with, and whose class attributes are its columns.

    Declared once, normally by the generator:

        class Books(Table[BooksRow, BooksInsert, BooksUpdate]):
            __tablename__ = "books"
            id = Column[BooksRow, int]("id")
            title = Column[BooksRow, str]("title")
            author = ToOneRelation[BooksRow, AuthorsRow](
                "authors", AuthorsRow, target_table=lambda: Authors
            )
            __primary_key__ = (id,)
            __relations__ = (author,)
            __schema__ = "public"

        client.select(Books).execute()

    The configuration of the table has dunder names, so a column can be
    named anything, `name`, `schema` and `primary_key` included. It is
    declared after the columns it names, since a class body runs top to
    bottom.

    `Row` is the type a `select()` of every column decodes into. `Insert` and
    `Update` are the only types the write methods of a typed query accept,
    and the types its rows and values are validated against before they are
    sent, see `TableDefinition.insert_type`. A view declares
    `Table[Row, Never, Never]`, which makes them uncallable, and a table
    that leaves them out, `Table[Row]`, sends writes as they are given.

    A subclass without a `__tablename__` is not a table, but can hold what
    several tables share, such as their `__schema__`.
    """

    __tablename__: ClassVar[str]
    """The name of the table in the database."""

    __schema__: ClassVar[str | None] = None
    """The schema the table lives in, or `None` to query it in the schema of
    the client, see `TableDefinition.schema`."""

    __primary_key__: tuple[Column[Row, Any], ...] = ()
    """The columns that identify a row, in key order, see
    `TableDefinition.primary_key`."""

    __computed_fields__: tuple[ComputedField[Row, Any], ...] = ()
    """The computed fields of the table, see
    `TableDefinition.computed_fields`."""

    __relations__: tuple[Relation[Row, Any], ...] = ()
    """The relations of the table to other tables, see
    `TableDefinition.relations`."""

    __table__ = _TableDescriptor()
    """The `TableDefinition` built from the class, which holds its methods,
    such as `decode_row()`."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if "__tablename__" not in cls.__dict__:
            return
        _own_inherited_members(cls)
        row_type, insert_type, update_type = _type_arguments(cls)
        definition = TableDefinition[Any, Any, Any](
            cls.__tablename__,
            row_type,
            insert_type=_write_type(insert_type),
            update_type=_write_type(update_type),
            primary_key=cls.__primary_key__,
            computed_fields=cls.__computed_fields__,
            relations=cls.__relations__,
            schema=cls.__schema__,
        )
        type.__setattr__(cls, "__table__", definition)


class Projection[T: Table[Any, Any, Any]](BaseModel):
    """A pydantic model of the columns of a table a query reads, declared
    with the table as its type argument:

        class AuthorName(BaseModel):
            name: str

        class BookCard(Projection[Books]):
            id: int
            title: str
            author: AuthorName

        cards: list[BookCard] = client.select(BookCard).execute()
        # select=id,title,authors(name)

    Unlike a tuple of columns, a model can be serialized, returned from a
    web framework, or passed on to code that expects it.

    Each field names, by its alias and then by its name, a stored column of
    the table, a computed field, or a relation in `Table.__relations__` by
    the attribute it is declared as or by its `response_key`. A field of a
    model type embeds a to-one relation, and a field of a `list` of a model
    type a to-many one. A nested model is a plain `BaseModel`, mapped
    against the `target_table` of the relation, or the stored columns of
    its `target_type` without one.

    A type checker cannot compare a model with the row type, so the model
    is checked against the table before the first request is built, once
    per table and model. `select()` raises `TypeError` listing every field
    that names nothing on the table, whose type differs from the one the
    row type declares for its column, that cannot be `None` while its
    column can be `NULL`, or that is a single model on a to-many relation
    or a list on a to-one one.
    """

    @classmethod
    def _projected_table(cls) -> type[T]:
        return cast("type[T]", _projection_table(cls))

    @classmethod
    def _projected_model(cls) -> type[Self]:
        return cls


def _own_inherited_members(cls: type[Table[Any, Any, Any]]) -> None:
    """Gives `cls` its own copy of every column and relation it inherits from
    a base that is not a table, so the copy belongs to `cls` and a `select()`
    of it reads the table of `cls`."""
    for base in cls.__mro__[1:]:
        if not issubclass(base, Table) or "__tablename__" in base.__dict__:
            continue
        for name, member in base.__dict__.items():
            if (
                name in cls.__dict__
                or not isinstance(member, (ColumnExpression, Relation))
                or not is_dataclass(member)
            ):
                continue
            copy = replace(member)
            copy.__set_name__(cls, name)
            type.__setattr__(cls, name, copy)


def _projection_table(model: type[Projection[Any]]) -> type[Table[Any, Any, Any]]:
    """The `Table` subclass `model` gives `Projection`.

    Raises `TypeError` for a model that gives `Projection` no table.
    """
    for klass in model.__mro__:
        metadata = getattr(klass, "__pydantic_generic_metadata__", None)
        if metadata is None or metadata["origin"] is not Projection:
            continue
        (table,) = metadata["args"]
        if isinstance(table, type) and issubclass(table, Table):
            return table
    raise TypeError(
        f"{model.__name__} must give its table to Projection, as in "
        f"class {model.__name__}(Projection[Books])"
    )


def _type_arguments(cls: type[Table[Any, Any, Any]]) -> tuple[Any, Any, Any]:
    """The `Row`, `Insert` and `Update` types `cls` or one of its bases
    gives `Table`, as in `class Books(Table[BooksRow, BooksInsert,
    BooksUpdate])`.

    Raises `TypeError` when no class gives them, or gives one as a string,
    which could not be resolved where the rows are decoded.
    """
    for klass in cls.__mro__:
        for base in types.get_original_bases(klass):
            if get_origin(base) is not Table:
                continue
            arguments = get_args(base)
            if any(isinstance(argument, typing.TypeVar) for argument in arguments):
                continue
            if any(isinstance(argument, (str, ForwardRef)) for argument in arguments):
                raise TypeError(
                    f"{cls.__name__} gives Table a type as a string; "
                    "give the type itself, declared before the table"
                )
            row_type, insert_type, update_type = arguments
            return row_type, insert_type, update_type
    raise TypeError(
        f"{cls.__name__} must give its row types to Table, as in "
        f"class {cls.__name__}(Table[Row, Insert, Update])"
    )


def _write_type(written: Any) -> Any:
    """The type a write is validated against, or `None` to send it as it is
    given: for `Any` and for the `Never` of a view."""
    return None if written is Any or written is Never else written


def _row_adapter[Row](row_type: type[Row]) -> TypeAdapter[Row]:
    """The validator that decodes one response row into `row_type`."""
    return _cached_adapter(row_type)


def _rows_adapter[Row](row_type: type[Row]) -> TypeAdapter[list[Row]]:
    """The validator that decodes a list of response rows into `row_type`
    in one pass."""
    return _cached_adapter(list[row_type])


@cache
def _cached_adapter(decoded_type: Any) -> TypeAdapter[Any]:
    """One `TypeAdapter` per type, since building one is costly and every
    query of a table decodes into, or writes through, the same type."""
    return TypeAdapter(decoded_type)


def _insert_payload(
    table: TableDefinition[Any, Any, Any], rows: tuple[object, ...], method: str
) -> JSON:
    """`rows` as the payload of the insert or upsert `method` of `table`: one
    JSON object for one row and a list of them otherwise, validated against
    its `insert_type` and dumped by alias when it has one.

    Raises `ValidationError` for a row that does not validate and
    `TypeError` for a row that is not a mapping of column names to values.
    """
    if table.insert_type is None:
        written: Sequence[object] = rows
    elif len(rows) == 1:
        written = (_written(_row_adapter(table.insert_type), rows[0]),)
    else:
        adapter = _rows_adapter(table.insert_type)
        written = cast("list[object]", _written(adapter, list(rows)))
    payload = [_row_payload(row, method) for row in written]
    return payload[0] if len(payload) == 1 else payload


def _update_payload(table: TableDefinition[Any, Any, Any], values: object) -> JSON:
    """`values` as the payload of an update of `table`: validated against
    its `update_type` and dumped by alias when it has one."""
    if table.update_type is None:
        return _row_payload(values, "update")
    adapter = _row_adapter(table.update_type)
    return _row_payload(_written(adapter, values), "update")


def _written(adapter: TypeAdapter[Any], given: object) -> object:
    """`given` validated by `adapter` and dumped to plain Python by alias,
    ready to be serialized.

    A row is validated by field name and by alias, so both the key of a
    generated `TypedDict` and the column name are accepted. A key the type
    does not declare fails validation, rather than being dropped, and a
    field a model leaves unset stays out, so the column gets its database
    default.
    """
    validated = adapter.validate_python(
        given, by_alias=True, by_name=True, extra="forbid"
    )
    written: object = adapter.dump_python(validated, by_alias=True, exclude_unset=True)
    return written
