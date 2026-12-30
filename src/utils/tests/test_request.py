import json

import pytest
from pydantic import BaseModel
from supabase_utils.http.headers import Headers
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import (
    BytesRequest,
    EmptyRequest,
    JSONRequest,
    Request,
    Response,
    TextRequest,
)
from yarl import URL

BASE_URL = URL("https://example.com/rest/v1")
DEFAULT_HEADERS = Headers.from_mapping({"apikey": "key", "Accept": "*/*"})


class Item(BaseModel):
    name: str
    description: str | None = None


def make_response(status: int, content: bytes = b"") -> Response:
    request = Request(
        url=BASE_URL,
        method="GET",
        headers=Headers.empty(),
        content=None,
        delay=None,
    )
    return Response(
        headers=Headers.empty(), content=content, status_code=status, request=request
    )


@pytest.mark.parametrize(
    ("status", "is_success", "is_error"),
    [
        (199, False, False),
        (200, True, False),
        (204, True, False),
        (299, True, False),
        (300, False, False),
        (399, False, False),
        (400, False, True),
        (404, False, True),
        (500, False, True),
        (599, False, True),
        (600, False, False),
    ],
)
def test_response_status(status: int, is_success: bool, is_error: bool) -> None:
    response = make_response(status)
    assert response.is_success is is_success
    assert response.is_error is is_error


@pytest.mark.parametrize(
    ("content", "value"),
    [
        (b'{"name": "Ada", "tags": [1, null]}', {"name": "Ada", "tags": [1, None]}),
        (b"[]", []),
        (b'"text"', "text"),
        ('{"name": "Zoë"}'.encode("utf-16"), {"name": "Zoë"}),
    ],
    ids=["object", "array", "string", "utf-16"],
)
def test_response_json_decodes_the_body(content: bytes, value: object) -> None:
    assert make_response(200, content).json() == value


@pytest.mark.parametrize("content", [b"", b"<html></html>"], ids=["empty", "html"])
def test_response_json_raises_for_a_body_that_is_not_json(content: bytes) -> None:
    with pytest.raises(json.JSONDecodeError):
        make_response(200, content).json()


def test_empty_request_finalize() -> None:
    request = EmptyRequest(
        path=["users", "42"],
        method="GET",
        headers=Headers.from_mapping({"Accept": "application/json"}),
        query=URLQuery.from_mapping({"select": "id,name"}),
        delay=1.5,
    ).finalize(BASE_URL, DEFAULT_HEADERS)
    assert request.method == "GET"
    assert str(request.url) == "https://example.com/rest/v1/users/42?select=id,name"
    assert request.headers.get("apikey") == "key"
    assert request.headers.get("accept") == "application/json"
    assert request.content is None
    assert request.delay == 1.5


def test_empty_request_defaults() -> None:
    request = EmptyRequest(path=[], method="HEAD").finalize(BASE_URL, Headers.empty())
    assert request.url == BASE_URL
    assert len(request.headers) == 0
    assert request.delay is None
    assert request.timeout is None


@pytest.mark.parametrize(
    "to_request",
    [
        EmptyRequest(path=[], method="GET", timeout=3),
        BytesRequest(path=[], method="POST", body=b"x", timeout=3),
        JSONRequest(path=[], method="POST", body={}, timeout=3),
        TextRequest(path=[], method="POST", text="x", timeout=3),
    ],
)
def test_finalize_keeps_timeout(to_request: EmptyRequest) -> None:
    assert to_request.finalize(BASE_URL, Headers.empty()).timeout == 3


def test_path_segments_are_encoded() -> None:
    request = EmptyRequest(path=["a b", "c"], method="GET").finalize(
        BASE_URL, Headers.empty()
    )
    assert request.url.raw_path == "/rest/v1/a%20b/c"


def test_bytes_request_sets_content_type() -> None:
    request = BytesRequest(path=["upload"], method="PUT", body=b"\x00\x01").finalize(
        BASE_URL, DEFAULT_HEADERS
    )
    assert request.content == b"\x00\x01"
    assert request.headers.get("content-type") == "application/octet-stream"
    assert request.headers.get("apikey") == "key"


def test_explicit_content_type_is_kept() -> None:
    request = BytesRequest(
        path=["upload"],
        method="PUT",
        body=b"<svg/>",
        headers=Headers.from_mapping({"Content-Type": "image/svg+xml"}),
    ).finalize(BASE_URL, DEFAULT_HEADERS)
    assert request.headers.get_list("content-type") == ["image/svg+xml"]


def test_default_content_type_is_overridden() -> None:
    defaults = DEFAULT_HEADERS.set("Content-Type", "text/html")
    request = JSONRequest(path=[], method="POST", body={"a": 1}).finalize(
        BASE_URL, defaults
    )
    assert request.headers.get_list("content-type") == ["application/json"]


def test_json_request_with_json_body() -> None:
    body = {"name": "x", "tags": ["a", "b"], "count": 1, "nested": {"ok": None}}
    request = JSONRequest(path=["items"], method="POST", body=body).finalize(
        BASE_URL, DEFAULT_HEADERS
    )
    assert isinstance(request.content, bytes)
    assert json.loads(request.content) == body
    assert request.headers.get("content-type") == "application/json"


def test_json_request_with_model_excludes_none() -> None:
    request = JSONRequest(path=["items"], method="POST", body=Item(name="x")).finalize(
        BASE_URL, Headers.empty()
    )
    assert isinstance(request.content, bytes)
    assert json.loads(request.content) == {"name": "x"}


def test_json_request_with_model_keeps_none_when_asked() -> None:
    request = JSONRequest(
        path=["items"], method="PATCH", body=Item(name="x"), exclude_none=False
    ).finalize(BASE_URL, Headers.empty())
    assert isinstance(request.content, bytes)
    assert json.loads(request.content) == {"name": "x", "description": None}


def test_text_request() -> None:
    request = TextRequest(path=["echo"], method="POST", text="héllo").finalize(
        BASE_URL, Headers.empty()
    )
    assert request.content == "héllo".encode()
    assert request.headers.get("content-type") == "text/plain; charset=utf-8"
