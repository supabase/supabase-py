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
    Any = "any"
    ApNortheast1 = "ap-northeast-1"
    ApNortheast2 = "ap-northeast-2"
    ApSouth1 = "ap-south-1"
    ApSoutheast1 = "ap-southeast-1"
    ApSoutheast2 = "ap-southeast-2"
    CaCentral1 = "ca-central-1"
    EuCentral1 = "eu-central-1"
    EuWest1 = "eu-west-1"
    EuWest2 = "eu-west-2"
    EuWest3 = "eu-west-3"
    SaEast1 = "sa-east-1"
    UsEast1 = "us-east-1"
    UsWest1 = "us-west-1"
    UsWest2 = "us-west-2"


def is_valid_string_argument(target: str) -> bool:
    return isinstance(target, str) and len(target.strip()) > 0
