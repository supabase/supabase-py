from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

import pytest
from pydantic import AllowInfNan, BaseModel, TypeAdapter, ValidationError

from postgrest import Multirange, Range


class Mood(StrEnum):
    VERY_HAPPY = "very happy"


def test_the_lower_bound_is_included_and_the_upper_excluded_unless_given() -> None:
    assert str(Range(2, 25)) == "[2,25)"
    assert str(Range(2, 25, "[]")) == "[2,25]"
    assert str(Range(2, 25, "()")) == "(2,25)"
    assert str(Range(2, 25, "(]")) == "(2,25]"


def test_a_none_bound_is_unbounded_and_excluded() -> None:
    assert str(Range(None, 25)) == "(,25)"
    assert str(Range(2, None, "[]")) == "[2,)"
    assert str(Range()) == "(,)"
    assert str(Range(2)) == "[2,)"
    assert Range(None, 25, "[]") == Range(None, 25, "(]")
    assert Range(None, 25).bounds == "()"


def test_the_empty_range_is_empty() -> None:
    assert str(Range.empty()) == "empty"
    assert Range.empty().is_empty
    assert not Range().is_empty
    assert Range.empty() == Range[int].empty()
    assert Range.empty() != Range()
    assert repr(Range.empty()) == "Range.empty()"


def test_bounds_render_as_filter_values() -> None:
    assert str(Range(date(2024, 1, 1), date(2024, 2, 1))) == "[2024-01-01,2024-02-01)"
    assert (
        str(
            Range(
                datetime(2024, 1, 1, tzinfo=UTC),
                datetime(2024, 2, 1, 12, 30, tzinfo=UTC),
            )
        )
        == "[2024-01-01T00:00:00+00:00,2024-02-01T12:30:00+00:00)"
    )
    assert str(Range(Decimal("1.5"), Decimal("2.25"))) == "[1.5,2.25)"
    assert str(Range(1.5, 2.0)) == "[1.5,2.0)"
    assert str(Range(Mood.VERY_HAPPY, None)) == "[very happy,)"


def test_a_bound_with_range_syntax_in_it_is_quoted() -> None:
    assert str(Range("a,b", "c")) == '["a,b",c)'
    assert str(Range("(a", "b]")) == '["(a","b]")'
    assert str(Range("[a", "b)")) == '["[a","b)")'
    assert str(Range('a"b', "c\\d")) == '["a\\"b","c\\\\d")'


def test_an_empty_string_bound_is_quoted_so_it_is_not_unbounded() -> None:
    assert str(Range("", "z")) == '["",z)'


def test_other_bounds_forms_are_rejected() -> None:
    with pytest.raises(
        ValueError, match=r"bounds must be one of \[\), \(\], \(\), \[\]"
    ):
        Range(1, 2, "[>")  # pyrefly: ignore[bad-argument-type]


def test_a_range_is_a_value() -> None:
    assert Range(1, 2) == Range(1, 2)
    assert Range(1, 2) == Range(1, 2, "[)")
    assert Range(1, 2) != Range(1, 2, "[]")
    assert Range(1, 2) != Range(1, 3)
    assert hash(Range(1, 2)) == hash(Range(1, 2))
    assert {Range(1, 2): "scheduled"}[Range(1, 2)] == "scheduled"


def test_a_range_is_frozen() -> None:
    with pytest.raises(AttributeError):
        Range(1, 2).lower = 3  # pyrefly: ignore[read-only]


def test_a_range_has_a_readable_repr() -> None:
    assert repr(Range(1, 2)) == "Range(lower=1, upper=2, bounds='[)')"


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("[2,25)", Range(2, 25)),
        ("(2,25]", Range(2, 25, "(]")),
        ("(,25)", Range(None, 25)),
        ("[2,)", Range(2, None)),
        ("(,)", Range()),
        ("empty", Range.empty()),
        (" EMPTY ", Range.empty()),
    ],
)
def test_a_range_decodes_from_its_literal(literal: str, expected: Range[int]) -> None:
    assert TypeAdapter(Range[int]).validate_python(literal) == expected


def test_timestamp_bounds_decode_with_any_utc_offset() -> None:
    adapter = TypeAdapter(Range[datetime])

    decoded = adapter.validate_python(
        '["2024-01-01 00:00:00+00","2024-01-02 12:30:00.5+05:30")'
    )

    assert decoded == Range(
        datetime(2024, 1, 1, tzinfo=UTC),
        datetime(2024, 1, 2, 7, 0, 0, 500000, tzinfo=UTC),
    )


def test_bounds_decode_as_their_type() -> None:
    assert TypeAdapter(Range[date]).validate_python("[2024-01-01,2024-02-01)") == (
        Range(date(2024, 1, 1), date(2024, 2, 1))
    )
    assert TypeAdapter(Range[Decimal]).validate_python("[1.5,2.25)") == Range(
        Decimal("1.5"), Decimal("2.25")
    )


def test_an_infinite_bound_the_type_cannot_hold_is_unbounded() -> None:
    adapter = TypeAdapter(Range[date])

    assert adapter.validate_python("[2024-01-01,infinity)") == Range(
        date(2024, 1, 1), None
    )
    assert adapter.validate_python("(-infinity,2024-01-01]") == Range(
        None, date(2024, 1, 1), "(]"
    )


def test_an_infinite_bound_the_type_holds_is_kept() -> None:
    assert TypeAdapter(Range[float]).validate_python("[1,infinity)") == Range(
        1.0, float("inf")
    )


def test_quoted_bounds_decode_unescaped() -> None:
    adapter = TypeAdapter(Range[str])

    assert adapter.validate_python('["a,b",c)') == Range("a,b", "c")
    assert adapter.validate_python('["a\\"b","c""d")') == Range('a"b', 'c"d')
    assert adapter.validate_python('["",z)') == Range("", "z")


@pytest.mark.parametrize(
    "value",
    [
        Range("1", "2"),
        Range("a,b", 'c"d', "[]"),
        Range("", "z"),
        Range(None, "2"),
        Range[str].empty(),
    ],
)
def test_a_range_round_trips_through_its_literal(value: Range[str]) -> None:
    assert TypeAdapter(Range[str]).validate_python(str(value)) == value


@pytest.mark.parametrize("literal", ["[1,2", "1,2)", "[1,2,3)", "[1)", '["1,2)', 7])
def test_a_malformed_range_is_rejected(literal: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(Range[int]).validate_python(literal)


def test_a_range_takes_a_range_and_validates_its_bounds() -> None:
    adapter = TypeAdapter(Range[int])

    assert adapter.validate_python(Range(1, 2)) == Range(1, 2)
    with pytest.raises(ValidationError):
        adapter.validate_python(Range("one", 2))


def test_a_range_dumps_to_its_literal_in_json_only() -> None:
    adapter = TypeAdapter(Range[int])

    assert adapter.dump_json(Range(1, 2)) == b'"[1,2)"'
    assert adapter.dump_python(Range(1, 2)) == Range(1, 2)
    assert adapter.dump_python(Range(1, 2), mode="json") == "[1,2)"


def test_a_multirange_is_a_sequence_of_ranges() -> None:
    multirange = Multirange([Range(1, 3), Range(5, 7)])

    assert str(multirange) == "{[1,3),[5,7)}"
    assert str(Multirange()) == "{}"
    assert len(multirange) == 2
    assert multirange[1] == Range(5, 7)
    assert multirange[:1] == Multirange([Range(1, 3)])
    assert list(multirange) == [Range(1, 3), Range(5, 7)]
    assert multirange == Multirange((Range(1, 3), Range(5, 7)))
    assert hash(multirange) == hash(Multirange([Range(1, 3), Range(5, 7)]))
    assert repr(Multirange([Range(1, 3)])) == (
        "Multirange([Range(lower=1, upper=3, bounds='[)')])"
    )


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ("{}", Multirange[int]()),
        ("{[1,3)}", Multirange([Range(1, 3)])),
        ("{[1,3), [5,7)}", Multirange([Range(1, 3), Range(5, 7)])),
        ("{(,3),empty}", Multirange([Range(None, 3), Range[int].empty()])),
    ],
)
def test_a_multirange_decodes_from_its_literal(
    literal: str, expected: Multirange[int]
) -> None:
    assert TypeAdapter(Multirange[int]).validate_python(literal) == expected


def test_a_bracket_in_a_quoted_bound_does_not_end_its_range() -> None:
    decoded = TypeAdapter(Multirange[str]).validate_python('{["a)",b),[c,d]}')

    assert decoded == Multirange([Range("a)", "b"), Range("c", "d", "[]")])


@pytest.mark.parametrize("literal", ["[1,3)", "{[1,3)", "{[1,3) [5,7)}", "{x}", 7])
def test_a_malformed_multirange_is_rejected(literal: object) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(Multirange[int]).validate_python(literal)


def test_a_multirange_dumps_to_its_literal_in_json_only() -> None:
    adapter = TypeAdapter(Multirange[int])
    multirange = Multirange([Range(1, 3)])

    assert adapter.dump_json(multirange) == b'"{[1,3)}"'
    assert adapter.dump_python(multirange) == multirange


def test_a_model_field_reads_and_writes_ranges() -> None:
    class Booking(BaseModel):
        during: Range[date]
        free: Multirange[int] | None = None

    booking = Booking.model_validate(
        {"during": "[2024-01-01,2024-01-08)", "free": "{[1,3)}"}
    )

    assert booking.during == Range(date(2024, 1, 1), date(2024, 1, 8))
    assert booking.free == Multirange([Range(1, 3)])
    assert booking.model_dump(mode="json") == {
        "during": "[2024-01-01,2024-01-08)",
        "free": "{[1,3)}",
    }


def test_a_union_with_a_time_bound_gets_its_offset_completed() -> None:
    adapter = TypeAdapter(Range[time | datetime])

    assert adapter.validate_python("[10:00+05,11:00+05)") == Range(
        time(10, tzinfo=timezone(timedelta(hours=5))),
        time(11, tzinfo=timezone(timedelta(hours=5))),
    )


def test_only_a_time_bound_gets_its_offset_completed() -> None:
    assert TypeAdapter(Range[str]).validate_python('["10:00+05",z)') == Range(
        "10:00+05", "z"
    )
    assert TypeAdapter(Range[str | time]).validate_python("[10:00+05,z)") == Range(
        "10:00+05", "z"
    )


def test_an_infinite_numeric_bound_is_kept_where_the_type_allows_it() -> None:
    adapter = TypeAdapter(Range[Annotated[Decimal, AllowInfNan()]])

    decoded = adapter.validate_python("[1,infinity)")

    assert decoded == Range(Decimal(1), Decimal("Infinity"))
    assert str(decoded) == "[1,Infinity)"


def test_the_json_schema_of_a_dump_is_a_string() -> None:
    assert TypeAdapter(Range[int]).json_schema(mode="serialization") == {
        "type": "string"
    }
    assert TypeAdapter(Multirange[int]).json_schema(mode="serialization") == {
        "type": "string"
    }
