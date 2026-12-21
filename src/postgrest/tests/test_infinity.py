from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated

import pytest
from pydantic import BaseModel, ValidationError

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


@pytest.mark.parametrize(
    ("value", "sent"),
    [
        (date.max, "infinity"),
        (date.min, "-infinity"),
        (datetime.max, "infinity"),  # noqa: DTZ901
        (datetime.min, "-infinity"),  # noqa: DTZ901
        (datetime.max.replace(tzinfo=UTC), "infinity"),
        (datetime.max.replace(tzinfo=timezone(timedelta(hours=-5))), "infinity"),
        (datetime.min.replace(tzinfo=UTC), "-infinity"),
    ],
)
def test_writes_and_filters_send_the_max_and_min_as_the_infinities(
    value: date, sent: str
) -> None:
    assert _rows_payload({"ends_at": value}, "insert") == {"ends_at": sent}
    assert _serialize_filter_value(value) == sent
