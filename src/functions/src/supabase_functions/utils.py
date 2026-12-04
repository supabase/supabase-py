from collections.abc import Mapping, Sequence
from enum import StrEnum

from pydantic import BaseModel
from supabase_utils.types import JSON

type InvokeBody = (
    bytes
    | bytearray
    | memoryview
    | str
    | Mapping[str, JSON]
    | Sequence[JSON]
    | BaseModel
)
"""The body of an invocation. A `str` is sent as text and `bytes` as binary
data. A mapping or a sequence of JSON values is sent as JSON, and a pydantic
model as `model_dump_json()` serializes it."""


class FunctionRegion(StrEnum):
    ANY = "any"
    AP_NORTHEAST_1 = "ap-northeast-1"
    AP_NORTHEAST_2 = "ap-northeast-2"
    AP_SOUTH_1 = "ap-south-1"
    AP_SOUTHEAST_1 = "ap-southeast-1"
    AP_SOUTHEAST_2 = "ap-southeast-2"
    CA_CENTRAL_1 = "ca-central-1"
    EU_CENTRAL_1 = "eu-central-1"
    EU_WEST_1 = "eu-west-1"
    EU_WEST_2 = "eu-west-2"
    EU_WEST_3 = "eu-west-3"
    SA_EAST_1 = "sa-east-1"
    US_EAST_1 = "us-east-1"
    US_WEST_1 = "us-west-1"
    US_WEST_2 = "us-west-2"


def is_valid_string_argument(target: str) -> bool:
    return isinstance(target, str) and len(target.strip()) > 0
