from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from postgrest import NullableColumn, Numeric
from postgrest.utils import _rows_payload, _rpc_query_param

ADAPTER = TypeAdapter(Numeric)


class PricesRow(BaseModel):
    amount: Numeric | None = None
    history: list[Numeric] | None = None


@pytest.mark.parametrize(
    ("sent", "decoded"),
    [
        (12.5, Decimal("12.5")),
        (3, Decimal(3)),
        ("12.50", Decimal("12.50")),
        (Decimal("0.10"), Decimal("0.10")),
    ],
)
def test_decodes_a_number(sent: object, decoded: Decimal) -> None:
    value = ADAPTER.validate_python(sent)

    assert value == decoded
    assert isinstance(value, Numeric)


@pytest.mark.parametrize("sent", ["Infinity", "-Infinity"])
def test_decodes_the_infinities(sent: str) -> None:
    value = ADAPTER.validate_python(sent)

    assert value.is_infinite()
    assert str(value) == sent


def test_decodes_nan() -> None:
    assert ADAPTER.validate_python("NaN").is_nan()


@pytest.mark.parametrize("sent", ["twelve", "", [1]])
def test_rejects_what_is_no_number(sent: object) -> None:
    with pytest.raises(ValidationError):
        ADAPTER.validate_python(sent)


def test_a_model_decodes_and_dumps_the_text() -> None:
    row = PricesRow.model_validate({"amount": "NaN", "history": [1.25, "Infinity"]})

    assert row.model_dump(mode="json") == {
        "amount": "NaN",
        "history": ["1.25", "Infinity"],
    }
    assert row.history == [Decimal("1.25"), Decimal("Infinity")]


def test_writes_and_filters_send_the_exact_text() -> None:
    amount = NullableColumn[PricesRow, Decimal]("amount")

    assert amount.gt(Decimal("0.10"))._query_parameters() == [("amount", "gt.0.10")]
    assert _rpc_query_param(Decimal("12.50")) == "12.50"
    assert _rows_payload({"amount": Decimal("12.50")}, "insert") == {"amount": "12.50"}
