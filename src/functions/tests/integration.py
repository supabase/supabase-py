from typing import TypedDict

from pydantic import TypeAdapter
from supabase_utils.types import JSON

FUNCTIONS_URL = "http://127.0.0.1:23321/functions/v1"
SERVICE_ROLE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImV4cCI6MTk4MzgxMjk5Nn0.EGIM96RAZx35lJzdJsyH-qQwv8Hdp7fsn3W0YpN81IU"
ANON_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6ImFub24iLCJleHAiOjE5ODM4MTI5OTZ9.CRXP1A7WOeoJeXxjNni43kdQwgnWNReilDMblYTn_I0"
UNREACHABLE_URL = "http://127.0.0.1:1/functions/v1"

BINARY = bytes(range(256))
MULTIPART_BOUNDARY = "supabase-py-boundary"
MULTIPART_BODY = (
    (
        f"--{MULTIPART_BOUNDARY}\r\n"
        'Content-Disposition: form-data; name="name"\r\n\r\n'
        "bob\r\n"
        f"--{MULTIPART_BOUNDARY}\r\n"
        'Content-Disposition: form-data; name="file"; filename="data.bin"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    + BINARY
    + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode()
)


class Inspection(TypedDict):
    """What the `inspect` test function saw of the request."""

    method: str
    headers: dict[str, str]
    query: dict[str, str]
    form: dict[str, JSON] | None


INSPECTION: TypeAdapter[Inspection] = TypeAdapter(Inspection)


class ErrorBody(TypedDict):
    """The JSON body of an error the edge runtime answers with itself."""

    message: str


ERROR_BODY: TypeAdapter[ErrorBody] = TypeAdapter(ErrorBody)
