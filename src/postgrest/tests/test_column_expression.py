from dataclasses import FrozenInstanceError
from datetime import datetime
from typing import Any

import pytest
from pydantic import JsonValue

from postgrest import (
    Column,
    ColumnExpression,
    ComputedField,
    DerivedExpression,
    NullableColumn,
    Table,
)


class TodoRow:
    pass


class Todos:
    id = Column[TodoRow, int]("id")
    due = NullableColumn[TodoRow, datetime]("due")
    full_name = ComputedField[TodoRow, str]("full_name")


def test_a_column_renders_its_name_as_the_expression() -> None:
    assert Todos.id.name == "id"
    assert Todos.id.expression == "id"
    assert Todos.due.expression == "due"
    assert Todos.full_name.name == "full_name"
    assert Todos.full_name.expression == "full_name"


def test_a_column_is_a_value() -> None:
    assert Todos.id == Column("id")
    assert Todos.id == Column[TodoRow, int]("id")
    assert Todos.id != Column("other")
    assert Column("id") != NullableColumn("id")
    assert Column("id") != ComputedField("id")
    assert hash(Todos.id) == hash(Column("id"))
    assert {Todos.id: "selected"}[Column("id")] == "selected"


def test_a_column_knows_the_class_it_is_declared_on() -> None:
    assert Todos.id._table is Todos
    assert Todos.due._table is Todos
    assert Todos.full_name._table is Todos
    assert Column("id")._table is None


def test_what_is_derived_from_a_column_knows_its_class() -> None:
    assert Todos.id.sum()._table is Todos
    assert Todos.id.cast("text", str)._table is Todos
    assert Column[TodoRow, JsonValue]("data").json_text("key")._table is None
    assert DerivedExpression.count_all()._table is None


def test_the_declaring_class_leaves_equality_and_hashing_alone() -> None:
    class Other:
        id = Column[TodoRow, int]("id")

    assert Other.id._table is Other
    assert Other.id == Todos.id
    assert hash(Other.id) == hash(Todos.id)
    assert repr(Other.id) == repr(Column("id"))


def test_a_column_keeps_the_first_class_that_declares_it() -> None:
    class First:
        id = Column[TodoRow, int]("id")

    class Second:
        id = First.id

    assert Second.id._table is First


def test_a_table_owns_the_columns_it_inherits_from_a_base() -> None:
    class Audited(Table[Any, Any, Any]):
        created_at = Column[Any, datetime]("created_at")

    class Notes(Audited, Table[TodoRow, Any, Any]):
        __tablename__ = "notes"
        id = Column[TodoRow, int]("id")

    assert Notes.created_at._table is Notes
    assert Audited.created_at._table is Audited
    assert Notes.created_at == Audited.created_at


def test_a_column_is_frozen() -> None:
    with pytest.raises(FrozenInstanceError):
        Todos.id.name = "other"  # pyrefly: ignore[read-only]


def test_a_column_has_a_readable_repr() -> None:
    assert repr(Todos.id) == "Column(name='id')"
    assert repr(Todos.due) == "NullableColumn(name='due')"
    assert repr(Todos.full_name) == "ComputedField(name='full_name', value_type=None)"


def test_a_nullable_column_is_not_a_column() -> None:
    assert not isinstance(Todos.due, Column)
    assert isinstance(Todos.due, ColumnExpression)
    assert not isinstance(Todos.id, NullableColumn)


def test_a_computed_field_is_not_a_column() -> None:
    assert not isinstance(Todos.full_name, Column)
    assert isinstance(Todos.full_name, ColumnExpression)


def test_only_a_nullable_column_and_a_computed_field_test_for_null() -> None:
    assert not hasattr(Todos.id, "is_null")
    assert Todos.due.is_null().comparison is not None
    assert Todos.full_name.is_null().comparison is not None


def test_an_ad_hoc_column_needs_no_type_arguments() -> None:
    assert Column("deleted_at") == Column("deleted_at")
    assert NullableColumn("deleted_at").is_null().comparison is not None


def test_a_column_expression_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        ColumnExpression()  # pyrefly: ignore[bad-instantiation]
