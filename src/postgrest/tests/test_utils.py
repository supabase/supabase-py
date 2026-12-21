from datetime import UTC, date, datetime, time, timedelta, timezone

import pytest

from postgrest.utils import (
    _sanitize_array_param,
    _sanitize_column,
    _serialize_filter_value,
    sanitize_param,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("param,name", '"param,name"'),
        ("param:name", '"param:name"'),
        ("param(name", '"param(name"'),
        ("param)name", '"param)name"'),
        ("table.column", "table.column"),
        ("table_column", "table_column"),
        ("", '""'),
    ],
)
def test_sanitize_params(value: str, expected: str) -> None:
    assert sanitize_param(value) == expected


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        ("data", "data"),
        ("col,name", '"col,name"'),
        ("data->>key", "data->>key"),
        ("data->key->>nested", "data->key->>nested"),
        ("data->>a,b", 'data->>"a,b"'),
        ("data->>a.b", 'data->>"a.b"'),
        ("data->>a:b", 'data->>"a:b"'),
        ("data->>a(b)", 'data->>"a(b)"'),
        ('data->>a"b', 'data->>"a\\"b"'),
        ("data->>a\\b", 'data->>"a\\\\b"'),
        ("data->>my key", 'data->>"my key"'),
        ("data->>1a", 'data->>"1a"'),
        ("data->items->>0", "data->items->>0"),
        ("data->items->>-1", "data->items->>-1"),
        ('data->>"0"', 'data->>"0"'),
        ("col:name->>key", '"col:name"->>key'),
        ("cities.data->>a,b", 'cities.data->>"a,b"'),
        ('data->>"a->b"', 'data->>"a->b"'),
        ('data->"a->b"->>c', 'data->"a->b"->>c'),
        ('data->>"a"b', 'data->>"\\"a\\"b"'),
        ('data->>"x\\"', 'data->>"\\"x\\\\\\""'),
        ("data->>age::int", "data->>age::int"),
        ("data->>a.b::int", 'data->>"a.b"::int'),
        ("data->>a\nb", 'data->>"a\nb"'),
    ],
)
def test_sanitize_column_quotes_each_json_key(column: str, expected: str) -> None:
    assert _sanitize_column(column) == expected


@pytest.mark.parametrize(
    ("column", "expected"),
    [
        ("limit", '"limit"'),
        ("offset", '"offset"'),
        ("order", '"order"'),
        ("and", '"and"'),
        ("or", '"or"'),
        ("select", '"select"'),
        ("columns", '"columns"'),
        ("on_conflict", '"on_conflict"'),
        ("limit::text", '"limit"::text'),
        ("plans.limit", 'plans."limit"'),
        ("plans.order", 'plans."order"'),
        ("plans.select", "plans.select"),
        ("limits", "limits"),
        ("settings->>limit", "settings->>limit"),
        ("limit->>a", "limit->>a"),
    ],
)
def test_sanitize_column_quotes_names_of_query_parameters(
    column: str, expected: str
) -> None:
    assert _sanitize_column(column) == expected


@pytest.mark.parametrize("column", ["data->>", "data->a->"])
def test_sanitize_column_rejects_an_empty_json_key(column: str) -> None:
    with pytest.raises(ValueError, match="empty key"):
        _sanitize_column(column)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (datetime(2024, 1, 1, 12, tzinfo=UTC), "2024-01-01T12:00:00+00:00"),
        (
            datetime(2024, 1, 1, 12, 30, 15, 500, tzinfo=timezone(timedelta(hours=5))),
            "2024-01-01T12:30:15.000500+05:00",
        ),
        (date(2024, 1, 1), "2024-01-01"),
        (time(12, 30), "12:30:00"),
        (time(12, 30, tzinfo=UTC), "12:30:00+00:00"),
    ],
)
def test_serialize_filter_value_renders_dates_and_times_as_iso_8601(
    value: object, expected: str
) -> None:
    assert _serialize_filter_value(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (datetime(2024, 7, 1, 12), "2024-07-01T12:00:00+00:00"),  # noqa: DTZ001
        (datetime(1, 1, 1, 0, 0, 1), "0001-01-01T00:00:01+00:00"),  # noqa: DTZ001
        (
            datetime(9999, 12, 31, 23, 59, 59),  # noqa: DTZ001
            "9999-12-31T23:59:59+00:00",
        ),
    ],
)
def test_serialize_filter_value_takes_a_naive_datetime_as_utc(
    value: datetime, expected: str
) -> None:
    assert _serialize_filter_value(value) == expected


def test_array_elements_render_datetimes_as_iso_8601() -> None:
    value = datetime(2024, 1, 1, 12, tzinfo=UTC)

    assert _sanitize_array_param([value]) == "{2024-01-01T12:00:00+00:00}"


def test_array_elements_quote_what_the_literal_would_misread() -> None:
    assert _sanitize_array_param(["a,b", None, 'x"y']) == '{"a,b",NULL,"x\\"y"}'
