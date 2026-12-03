import re
from collections import UserDict, UserList, UserString
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from types import MappingProxyType, TracebackType
from uuid import UUID

import pytest
from pydantic import BaseModel, Field
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import AsyncHttpIO

# Import the class to test
from supabase_utils.http.request import (
    AsyncStreamedResponse,
    HTTPRequestMethod,
    Request,
    Response,
)
from supabase_utils.types import JSON, JSONParser
from yarl import URL

from supabase_functions.client import AsyncFunctionsClient, FunctionsClient
from supabase_functions.errors import FunctionsHttpError, FunctionsRelayError
from supabase_functions.utils import FunctionRegion
from supabase_functions.version import __version__


class MockHttpClient:
    def __init__(
        self, content: bytes, status: int, headers: Headers | None = None
    ) -> None:
        self.content = content
        self.status = status
        self.headers = headers or Headers.empty()

    async def send(self, request: Request) -> Response:
        return Response(
            headers=self.headers,
            status=self.status,
            content=self.content,
            request=request,
        )

    @asynccontextmanager
    async def stream(self, request: Request) -> AsyncGenerator[AsyncStreamedResponse]:
        response = await self.send(request)

        async def body() -> AsyncIterator[bytes]:
            yield response.content

        yield AsyncStreamedResponse(
            headers=response.headers,
            status=response.status,
            request=request,
            body=body(),
        )

    async def __aenter__(self) -> "MockHttpClient":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        pass


def client_returning(
    content: bytes,
    status: int,
    headers: Headers | None = None,
    client_headers: dict[str, str] | None = None,
) -> FunctionsClient[AsyncHttpIO]:
    return FunctionsClient(
        url=URL("https://supabase.com"),
        headers=client_headers or {},
        executor=AsyncHttpIO(session=MockHttpClient(content, status, headers)),
    )


async def test_init_with_valid_params() -> None:
    client = AsyncFunctionsClient(
        url="https://supabase.com",
        headers={},
        http_session=MockHttpClient(b"", 200),
    )
    assert "X-Client-Info" in client.default_headers
    assert re.match(
        rf"^supabase-py/supabase_functions v{re.escape(__version__)}; platform=.+; platform-version=.+; runtime=python; runtime-version=\S+$",
        client.default_headers["X-Client-Info"],
    )


@pytest.mark.parametrize("invalid_url", ["not-a-url", "ftp://invalid.com", ""])
def test_init_with_invalid_url(invalid_url: str) -> None:
    with pytest.raises(Exception, match="url must be a valid HTTP URL string"):
        AsyncFunctionsClient(
            url=invalid_url, headers={}, http_session=MockHttpClient(b"", 200)
        )


async def test_set_auth_valid_token() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    valid_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    assert client.default_headers.get("Authorization") is None
    client.set_auth("")
    assert (
        client.default_headers["Authorization"] == "Bearer "
    )  # just to ensure that authorization field is non-empty beforehand
    client.set_auth(valid_token)
    assert client.default_headers["Authorization"] == f"Bearer {valid_token}"


async def test_invoke_success_json() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    response = await client.invoke("test-function", body={"test": "data"})
    assert response.content == b'{"message": "success"}'
    assert response.json() == {"message": "success"}
    assert response.request.headers["Content-Type"] == "application/json"


async def test_invoke_success_binary() -> None:
    client = client_returning(content=b"binary content", status=200)
    response = await client.invoke("test-function")
    assert response.content == b"binary content"


async def test_invoke_with_region() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    response = await client.invoke("test-function", region=FunctionRegion.UsEast1)
    assert response.request.headers["x-region"] == "us-east-1"
    # Check that the URL contains the forceFunctionRegion query parameter
    assert response.request.url.query["forceFunctionRegion"] == "us-east-1"


async def test_invoke_with_http_error() -> None:
    client = client_returning(content=b'{"error": "Custom error message"}', status=400)
    with pytest.raises(FunctionsHttpError, match="Custom error message") as exc_info:
        await client.invoke("test-function")
    assert exc_info.value.status_code == 400


async def test_invoke_http_error_with_non_json_body() -> None:
    client = client_returning(content=b"not json", status=400)
    with pytest.raises(FunctionsHttpError, match="not json"):
        await client.invoke("test-function")


async def test_invoke_http_error_with_empty_body() -> None:
    client = client_returning(content=b"", status=500)
    with pytest.raises(
        FunctionsHttpError, match="An error occurred while requesting"
    ) as exc_info:
        await client.invoke("test-function")
    assert exc_info.value.status_code == 500


async def test_invoke_with_relay_error() -> None:
    client = client_returning(
        content=b'{"error": "Relay error message"}',
        status=200,
        headers=Headers.from_mapping({"x-relay-error": "true"}),
    )
    with pytest.raises(FunctionsRelayError, match="Relay error message"):
        await client.invoke("test-function")


async def test_invoke_relay_error_on_non_2xx_status() -> None:
    client = client_returning(
        content=b"relay exploded",
        status=546,
        headers=Headers.from_mapping({"X-Relay-Error": "true"}),
    )
    with pytest.raises(FunctionsRelayError, match="relay exploded") as exc_info:
        await client.invoke("test-function")
    assert not isinstance(exc_info.value, FunctionsHttpError)
    assert exc_info.value.status_code == 546


async def test_invoke_invalid_function_name() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    with pytest.raises(
        ValueError, match=r"function_name must be a valid string value\."
    ):
        await client.invoke("")


async def test_invoke_with_string_body() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    response = await client.invoke("test-function", body="string data")
    assert response.request.headers["Content-Type"] == "text/plain; charset=utf-8"


async def test_invoke_with_json_body() -> None:
    client = client_returning(content=b'{"message": "success"}', status=200)
    response = await client.invoke("test-function", body={"key": "value"})
    assert response.request.headers["Content-Type"] == "application/json"


class Task(BaseModel):
    title: str
    due_on: date | None


async def test_invoke_sends_dates_and_uuids_as_strings() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke(
        "test-function",
        body={
            "id": UUID("6f1c2a4e-8d3b-4c5a-9e7f-0a1b2c3d4e5f"),
            "due_on": date(2026, 12, 3),
            "at": datetime(2026, 12, 3, 12, 30, tzinfo=UTC),
        },
    )
    assert response.request.headers["Content-Type"] == "application/json"
    assert response.request.content == (
        b'{"id":"6f1c2a4e-8d3b-4c5a-9e7f-0a1b2c3d4e5f","due_on":"2026-12-03",'
        b'"at":"2026-12-03T12:30:00Z"}'
    )


@pytest.mark.parametrize(
    ("body", "content"),
    [
        (
            Task(title="Ship", due_on=date(2026, 12, 3)),
            b'{"title":"Ship","due_on":"2026-12-03"}',
        ),
        (
            [Task(title="Ship", due_on=None)],
            b'[{"title":"Ship","due_on":null}]',
        ),
    ],
    ids=["model", "list-of-models"],
)
async def test_invoke_sends_models_as_json(
    body: Task | list[Task], content: bytes
) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=body)
    assert response.request.headers["Content-Type"] == "application/json"
    assert response.request.content == content


@pytest.mark.parametrize(
    ("body", "content"),
    [
        (UserDict({"due_on": date(2026, 12, 3)}), b'{"due_on":"2026-12-03"}'),
        (MappingProxyType({"n": range(2)}), b'{"n":[0,1]}'),
        (UserList([UserString("Ship"), memoryview(b"x")]), b'["Ship","x"]'),
    ],
    ids=["user-dict", "mapping-proxy", "user-list"],
)
async def test_invoke_sends_any_mapping_or_sequence_as_json(
    body: Mapping[str, object] | Sequence[object], content: bytes
) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=body)
    assert response.request.headers["Content-Type"] == "application/json"
    assert response.request.content == content


class Note(BaseModel):
    text: str = Field(alias="body")


async def test_invoke_sends_a_model_by_field_name_as_model_dump_json_does() -> None:
    client = client_returning(content=b"{}", status=200)
    note = Note.model_validate({"body": "Hi"})
    response = await client.invoke("test-function", body=note)
    assert response.request.content == note.model_dump_json().encode()
    assert response.request.content == b'{"text":"Hi"}'


async def test_invoke_with_a_value_that_is_not_json_raises() -> None:
    client = client_returning(content=b"{}", status=200)
    with pytest.raises(TypeError, match="does not serialize to JSON"):
        await client.invoke("test-function", body={"value": object()})


async def test_invoke_with_a_circular_body_raises() -> None:
    client = client_returning(content=b"{}", status=200)
    body: dict[str, object] = {}
    body["self"] = body
    with pytest.raises(TypeError, match="does not serialize to JSON"):
        await client.invoke("test-function", body=body)


async def test_invoke_with_memoryview_body_sends_bytes() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=memoryview(b"\x00binary"))
    assert response.request.headers["Content-Type"] == "application/octet-stream"
    assert response.request.content == b"\x00binary"


async def test_invoke_does_not_leak_per_call_headers() -> None:
    client = client_returning(content=b"{}", status=200)
    before = client.default_headers
    first = await client.invoke(
        "test-function",
        body={"key": "value"},
        region=FunctionRegion.UsEast1,
        headers={"x-one-off": "yes"},
    )
    second = await client.invoke("test-function")

    assert first.request.headers["x-one-off"] == "yes"
    assert "x-one-off" not in second.request.headers
    assert "x-region" not in second.request.headers
    assert "Content-Type" not in second.request.headers
    assert client.default_headers is before
    assert "x-one-off" not in client.default_headers
    assert "Content-Type" not in client.default_headers


async def test_invoke_per_call_headers_override_client_headers() -> None:
    client = client_returning(
        content=b"{}",
        status=200,
        client_headers={"authorization": "Bearer valid.jwt.token"},
    )
    response = await client.invoke(
        "test-function", headers={"Authorization": "Bearer override"}
    )
    assert response.request.headers.get_list("Authorization") == ["Bearer override"]
    assert client.default_headers["Authorization"] == "Bearer valid.jwt.token"


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE"])
async def test_invoke_with_method(method: HTTPRequestMethod) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", method=method)
    assert response.request.method == method


async def test_invoke_defaults_to_post() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function")
    assert response.request.method == "POST"


async def test_invoke_with_bytes_body() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=b"\x00binary")
    assert response.request.headers["Content-Type"] == "application/octet-stream"
    assert response.request.content == b"\x00binary"


async def test_invoke_string_body_sent_as_content() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body="string data")
    assert response.request.content == b"string data"


@pytest.mark.parametrize(
    "body", ["<xml/>", {"key": "value"}, b"<xml/>"], ids=["str", "dict", "bytes"]
)
@pytest.mark.parametrize("header_name", ["Content-Type", "content-type"])
async def test_invoke_does_not_overwrite_content_type(
    body: bytes | str | dict[str, JSON], header_name: str
) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke(
        "test-function", body=body, headers={header_name: "application/xml"}
    )
    assert response.request.headers.get_list("Content-Type") == ["application/xml"]


async def test_invoke_does_not_overwrite_client_content_type() -> None:
    client = client_returning(
        content=b"{}",
        status=200,
        client_headers={"Content-Type": "application/xml"},
    )
    response = await client.invoke("test-function", body="<xml/>")
    assert response.request.headers.get_list("Content-Type") == ["application/xml"]


@pytest.mark.parametrize("body", [[1, 2, 3], []], ids=["list", "empty-list"])
async def test_invoke_with_list_body_sends_json(body: list[JSON]) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=body)
    assert response.request.headers["Content-Type"] == "application/json"
    assert response.request.content == JSONParser.dump_json(body)


async def test_invoke_with_bytearray_body() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", body=bytearray(b"x"))
    assert response.request.content == b"x"


async def test_invoke_with_unsupported_body_raises() -> None:
    client = client_returning(content=b"{}", status=200)
    with pytest.raises(TypeError):
        await client.invoke(
            "test-function",
            body=1.5,  # pyrefly: ignore[bad-argument-type]
        )


async def test_invoke_raises_on_300() -> None:
    client = client_returning(content=b"", status=300)
    with pytest.raises(FunctionsHttpError):
        await client.invoke("test-function")


async def test_invoke_accepts_region_not_in_function_region() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", region="mars-north-1")
    assert response.request.headers.get_list("x-region") == ["mars-north-1"]
    assert response.request.url.query["forceFunctionRegion"] == "mars-north-1"


@pytest.mark.parametrize("region", [FunctionRegion.Any, "any"])
async def test_invoke_with_any_region_sends_no_region(
    region: FunctionRegion | str,
) -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke("test-function", region=region)
    assert "x-region" not in response.request.headers
    assert "forceFunctionRegion" not in response.request.url.query


async def test_invoke_accepts_region_as_string() -> None:
    client = client_returning(content=b"{}", status=200)
    response = await client.invoke(
        "test-function", region="us-east-1", headers={"x-region": "eu-west-1"}
    )
    assert response.request.headers.get_list("x-region") == ["us-east-1"]
    assert response.request.url.query["forceFunctionRegion"] == "us-east-1"


@pytest.mark.parametrize("function_name", ["hello?name=bob", "hello?name=bob#top"])
async def test_invoke_keeps_query_string_in_function_name(function_name: str) -> None:
    client = client_returning(content=b"", status=200)
    response = await client.invoke(function_name, region=FunctionRegion.UsEast1)
    assert response.request.url.path == "/hello"
    assert dict(response.request.url.query) == {
        "name": "bob",
        "forceFunctionRegion": "us-east-1",
    }


async def test_invoke_plain_function_name_has_no_query() -> None:
    client = client_returning(content=b"", status=200)
    response = await client.invoke("hello")
    assert response.request.url.path == "/hello"
    assert response.request.url.query_string == ""


@pytest.mark.parametrize("function_name", ["?name=bob", "#top", " ?a=1"])
async def test_invoke_rejects_name_without_path(function_name: str) -> None:
    client = client_returning(content=b"", status=200)
    with pytest.raises(ValueError, match="function_name must be a valid string value"):
        await client.invoke(function_name)


async def test_invoke_query_string_keeps_repeated_and_encoded_values() -> None:
    client = client_returning(content=b"", status=200)
    response = await client.invoke("dir/fn?a=1&a=2&q=a%20b&p=x%2By")
    assert response.request.url.path == "/dir/fn"
    assert sorted(response.request.url.query.items()) == [
        ("a", "1"),
        ("a", "2"),
        ("p", "x+y"),
        ("q", "a b"),
    ]


async def test_invoke_region_replaces_force_function_region_in_function_name() -> None:
    client = client_returning(content=b"", status=200)
    response = await client.invoke(
        "hello?forceFunctionRegion=eu-west-1", region=FunctionRegion.UsEast1
    )
    assert response.request.url.query.getall("forceFunctionRegion") == ["us-east-1"]


async def test_invoke_stream_gives_the_events_of_the_body() -> None:
    client = client_returning(
        content=b"event: token\ndata: Hi\n\ndata: [DONE]\n\n",
        status=200,
        headers=Headers.from_mapping({"Content-Type": "text/event-stream"}),
    )
    async with client.invoke_stream(
        "chat?model=small", body={"prompt": "Hi"}, region=FunctionRegion.UsEast1
    ) as response:
        assert response.status == 200
        assert response.headers.get("content-type") == "text/event-stream"
        events = [event async for event in response.iter_events()]
    assert [(event.event, event.data) for event in events] == [
        ("token", "Hi"),
        ("message", "[DONE]"),
    ]


async def test_invoke_stream_raises_http_error_with_the_body() -> None:
    client = client_returning(content=b'{"error": "Custom error message"}', status=400)
    with pytest.raises(FunctionsHttpError, match="Custom error message") as exc_info:
        async with client.invoke_stream("test-function"):
            pytest.fail("the body of an error was given out")
    assert exc_info.value.status_code == 400


async def test_invoke_stream_raises_relay_error() -> None:
    client = client_returning(
        content=b"relay exploded",
        status=200,
        headers=Headers.from_mapping({"x-relay-error": "true"}),
    )
    with pytest.raises(FunctionsRelayError, match="relay exploded"):
        async with client.invoke_stream("test-function"):
            pytest.fail("the body of an error was given out")
