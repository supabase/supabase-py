from enum import StrEnum
from typing import Any

import pytest

from supabase_functions.utils import (
    FunctionRegion,
    is_valid_string_argument,
)


def test_function_region_values() -> None:
    assert FunctionRegion.ANY.value == "any"
    assert FunctionRegion.AP_NORTHEAST_1.value == "ap-northeast-1"
    assert FunctionRegion.AP_NORTHEAST_2.value == "ap-northeast-2"
    assert FunctionRegion.AP_SOUTH_1.value == "ap-south-1"
    assert FunctionRegion.AP_SOUTHEAST_1.value == "ap-southeast-1"
    assert FunctionRegion.AP_SOUTHEAST_2.value == "ap-southeast-2"
    assert FunctionRegion.CA_CENTRAL_1.value == "ca-central-1"
    assert FunctionRegion.EU_CENTRAL_1.value == "eu-central-1"
    assert FunctionRegion.EU_WEST_1.value == "eu-west-1"
    assert FunctionRegion.EU_WEST_2.value == "eu-west-2"
    assert FunctionRegion.EU_WEST_3.value == "eu-west-3"
    assert FunctionRegion.SA_EAST_1.value == "sa-east-1"
    assert FunctionRegion.US_EAST_1.value == "us-east-1"
    assert FunctionRegion.US_WEST_1.value == "us-west-1"
    assert FunctionRegion.US_WEST_2.value == "us-west-2"


@pytest.mark.parametrize(
    ("test_input", "expected"),
    [
        ("valid_string", True),
        ("  spaced_string  ", True),
        ("", False),
        ("   ", False),
        (None, False),
        (123, False),
        ([], False),
        ({}, False),
    ],
)
def test_is_valid_string_argument(test_input: Any, expected: bool) -> None:
    assert is_valid_string_argument(test_input) == expected


def test_function_region_is_str_enum() -> None:
    assert isinstance(FunctionRegion.ANY, StrEnum)
