from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from postgrest import AllowInfinity
from postgrest.utils import _rows_payload, _serialize_filter_value


class EventsRow(BaseModel):
    on: Annotated[date, AllowInfinity()] | None = None
    at: Annotated[datetime, AllowInfinity()] | None = None
    ends_at: Annotated[datetime, AllowInfinity(tzinfo=UTC)] | None = None
    holidays: list[Annotated[date, AllowInfinity()]] | None = None


def test_decodes_infinity_as_the_max_of_the_type() -> None:
    row = EventsRow.model_validate(
        {"on": "infinity", "at": "infinity", "ends_at": "infinity"}
    )

    assert row.on == date.max
    assert row.at == datetime.max  # noqa: DTZ901
    assert row.ends_at == datetime.max.replace(tzinfo=UTC)


def test_decodes_minus_infinity_as_the_min_of_the_type() -> None:
    row = EventsRow.model_validate(
        {"on": "-infinity", "at": "-infinity", "ends_at": "-infinity"}
    )

    assert row.on == date.min
    assert row.at == datetime.min  # noqa: DTZ901
    assert row.ends_at == datetime.min.replace(tzinfo=UTC)


def test_an_infinite_timestamptz_compares_with_an_aware_datetime() -> None:
    row = EventsRow.model_validate({"ends_at": "infinity"})

    assert row.ends_at is not None
    assert row.ends_at > datetime.now(UTC)


def test_decodes_finite_values_and_array_elements() -> None:
    row = EventsRow.model_validate(
        {
            "on": "2024-03-15",
            "ends_at": "2024-03-15T12:00:00+00:00",
            "holidays": ["2024-12-25", "infinity"],
        }
    )

    assert row.on == date(2024, 3, 15)
    assert row.ends_at == datetime(2024, 3, 15, 12, tzinfo=UTC)
    assert row.holidays == [date(2024, 12, 25), date.max]


@pytest.mark.parametrize("sent", ["Infinity", "forever", "0044-03-15 BC"])
def test_rejects_other_strings(sent: str) -> None:
    with pytest.raises(ValidationError):
        EventsRow.model_validate({"on": sent})


def test_dumps_the_max_and_min_as_the_infinities_in_json() -> None:
    row = EventsRow.model_validate(
        {
            "on": "infinity",
            "at": "-infinity",
            "ends_at": "infinity",
            "holidays": ["-infinity"],
        }
    )

    assert row.model_dump(mode="json") == {
        "on": "infinity",
        "at": "-infinity",
        "ends_at": "infinity",
        "holidays": ["-infinity"],
    }
    assert row.model_dump()["on"] == date.max


def test_dumps_finite_values_as_iso_8601() -> None:
    row = EventsRow(on=date(2024, 3, 15))

    assert row.model_dump(mode="json")["on"] == "2024-03-15"


def test_writes_and_filters_send_a_value_read_from_an_infinity_as_it() -> None:
    row = EventsRow.model_validate(
        {"on": "infinity", "at": "-infinity", "ends_at": "infinity"}
    )

    assert _rows_payload(row, "insert") == {
        "on": "infinity",
        "at": "-infinity",
        "ends_at": "infinity",
        "holidays": None,
    }
    assert _rows_payload({"ends_at": row.ends_at}, "insert") == {"ends_at": "infinity"}
    assert _serialize_filter_value(row.on) == "infinity"
    assert _serialize_filter_value(row.at) == "-infinity"
    assert _serialize_filter_value(row.ends_at) == "infinity"


def test_a_value_read_from_an_infinity_is_passed_as_it() -> None:
    row = EventsRow.model_validate({"on": "infinity", "ends_at": "-infinity"})

    assert row.on is not None
    assert row.ends_at is not None
    assert row.on.isoformat() == "infinity"
    assert row.ends_at.isoformat() == "-infinity"


@pytest.mark.parametrize(
    ("value", "written", "filtered"),
    [
        (date.max, "9999-12-31", "9999-12-31"),
        (date.min, "0001-01-01", "0001-01-01"),
        (
            datetime.max.replace(tzinfo=UTC),
            "9999-12-31T23:59:59.999999Z",
            "9999-12-31T23:59:59.999999+00:00",
        ),
        (
            datetime.min.replace(tzinfo=UTC),
            "0001-01-01T00:00:00Z",
            "0001-01-01T00:00:00+00:00",
        ),
    ],
)
def test_a_max_or_min_not_read_from_an_infinity_is_sent_as_it_is(
    value: date, written: str, filtered: str
) -> None:
    assert _rows_payload({"ends_at": value}, "insert") == {"ends_at": written}
    assert _serialize_filter_value(value) == filtered


def test_a_max_not_read_from_an_infinity_dumps_as_a_date() -> None:
    assert EventsRow(on=date.max).model_dump(mode="json")["on"] == "9999-12-31"


def test_a_value_read_from_an_infinity_validates_again() -> None:
    row = EventsRow.model_validate({"on": "infinity"})

    assert EventsRow(on=row.on).model_dump(mode="json")["on"] == "infinity"


def test_a_value_computed_from_an_infinity_is_sent_as_a_date() -> None:
    row = EventsRow.model_validate({"on": "infinity", "ends_at": "infinity"})

    assert row.on is not None
    assert row.ends_at is not None
    earlier = row.on - timedelta(days=1)
    before = row.ends_at.replace(microsecond=0)
    assert _serialize_filter_value(earlier) == "9999-12-30"
    assert _serialize_filter_value(before) == "9999-12-31T23:59:59+00:00"
    assert _rows_payload({"on": earlier}, "insert") == {"on": "9999-12-30"}


def test_a_value_read_from_an_infinity_takes_the_type_of_its_new_field() -> None:
    read = EventsRow.model_validate({"on": "infinity", "at": "-infinity"})

    row = EventsRow.model_validate({"at": read.on, "ends_at": read.at, "on": read.at})

    assert type(row.at) is not date
    assert isinstance(row.at, datetime)
    assert row.at == datetime.max  # noqa: DTZ901
    assert row.ends_at is not None
    assert row.ends_at.tzinfo is UTC
    assert row.ends_at == datetime.min.replace(tzinfo=UTC)
    assert not isinstance(row.on, datetime)
    assert row.on == date.min


def test_rejects_a_type_that_is_no_date() -> None:
    with pytest.raises(TypeError, match="date or a datetime"):
        TypeAdapter(Annotated[int, AllowInfinity()])
