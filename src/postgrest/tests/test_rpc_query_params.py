from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.types import JSON

from postgrest import (
    AsyncPostgrestClient,
    PostgrestAPIError,
    RPCResponse,
    SyncPostgrestClient,
    TextAPIResponse,
)
from postgrest.types import CountMethod


@pytest.mark.parametrize("head", [False, True])
def test_rpc_query_params_send_lists_as_array_literals(head: bool) -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        params: Any = {"ids": [1, 2, 3], "name": "x"}
        rpc = client.rpc("sum_ids", params, read_only=True)
        builder = rpc.head() if head else rpc

        assert builder.request.query.get_list("ids") == ["{1,2,3}"]
        assert builder.request.query["name"] == "x"


def test_rpc_query_params_escape_array_elements() -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        builder = client.rpc("fn", {"tags": ["a,b", None, 'x"y']}, read_only=True)

        assert builder.request.query.get_list("tags") == ['{"a,b",NULL,"x\\"y"}']


@pytest.mark.parametrize("head", [False, True])
def test_rpc_query_params_quote_array_elements(head: bool) -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        params: Any = {"tags": ["a,b", "c d", "", 'say "hi"', "x}", "null", None]}
        rpc = client.rpc("tag_fn", params, read_only=True)
        builder = rpc.head() if head else rpc

        assert builder.request.query.get_list("tags") == [
            '{"a,b","c d","","say \\"hi\\"","x}","null",NULL}'
        ]


@pytest.mark.parametrize("head", [False, True])
def test_rpc_get_and_head_retry_on_503(head: bool) -> None:
    attempts: list[str | None] = []

    def handler(request: Request) -> Response:
        attempts.append(request.headers.get("X-Retry-Count"))
        if len(attempts) == 1:
            return Response(503, json={"message": "unavailable"})
        return Response(200, json=[], headers={"Content-Range": "0-0/1"})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with patch("supabase_utils.http.io.time.sleep"):
            if head:
                client.rpc("fn", {}).count(CountMethod.EXACT).head().execute()
            else:
                client.rpc("fn", {}, read_only=True).execute()

    assert attempts == [None, "1"]


def test_rpc_maybe_single_wraps_invalid_json_in_api_error() -> None:
    def handler(request: Request) -> Response:
        return Response(502, content=b"<html>bad gateway</html>")

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with pytest.raises(PostgrestAPIError):
            client.rpc("fn", {}).maybe_single().execute()


def test_rpc_maybe_single_reads_an_object_response_as_the_row() -> None:
    def handler(request: Request) -> Response:
        return Response(200, json={"id": 1})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        response = client.rpc("fn", {}).maybe_single().execute()

    assert response is not None
    assert response.data == {"id": 1}


def test_rpc_query_params_serialize_scalars_like_postgrest_expects() -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        builder = client.rpc(
            "fn", {"flag": True, "off": False, "obj": {"a": 1}}, read_only=True
        )

        assert builder.request.query["flag"] == "true"
        assert builder.request.query["off"] == "false"
        assert builder.request.query["obj"] == '{"a":1}'


def test_rpc_retry_can_be_disabled() -> None:
    attempts: list[Request] = []

    def handler(request: Request) -> Response:
        attempts.append(request)
        return Response(503, json={"message": "unavailable"})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with pytest.raises(PostgrestAPIError):
            client.rpc("fn", {}, read_only=True).retry(False).execute()

    assert len(attempts) == 1


def upper_bound(low: float, high: float) -> float:
    return high


def test_retry_backoff_and_state_do_not_leak_between_executions() -> None:
    retry_counts: list[str | None] = []

    def handler(request: Request) -> Response:
        retry_counts.append(request.headers.get("X-Retry-Count"))
        return Response(503, json={"message": "unavailable"})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com",
            http_session=HttpxSession(client=http),
        )
        builder = client.rpc("fn", {}, read_only=True)
        with (
            patch("supabase_utils.http.io.time.sleep") as sleep,
            patch("supabase_utils.http.retry.random.uniform", upper_bound),
        ):
            for _ in range(2):
                with pytest.raises(PostgrestAPIError):
                    builder.execute()

    assert retry_counts == [None, "1", "2", "3"] * 2
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2, 4] * 2


def test_head_select_with_empty_body_returns_count() -> None:
    def handler(request: Request) -> Response:
        return Response(200, content=b"", headers={"Content-Range": "*/42"})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        count = (
            client.from_("users").select("*").count(CountMethod.EXACT).head().execute()
        )

    assert count == 42


def test_rpc_query_params_send_datetimes_as_iso_8601() -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        at = datetime(2024, 1, 1, 12, tzinfo=UTC)
        params: Any = {"at": at, "ats": [at]}
        builder = client.rpc("fn", params, read_only=True)

        assert builder.request.query["at"] == "2024-01-01T12:00:00+00:00"
        assert builder.request.query.get_list("ats") == ["{2024-01-01T12:00:00+00:00}"]


RPC_RESULTS = pytest.mark.parametrize(
    ("content", "data"),
    [
        (b"1", 1),
        (b'"text"', "text"),
        (b"true", True),
        (b"null", None),
        (b'{"id": 1}', {"id": 1}),
        (b'[{"id": 1}]', [{"id": 1}]),
        (b"[1, 2]", [1, 2]),
        (b"", None),
    ],
    ids=[
        "number",
        "string",
        "boolean",
        "null",
        "object",
        "rows",
        "array-of-scalars",
        "empty",
    ],
)


@RPC_RESULTS
def test_rpc_returns_the_decoded_body_as_data(content: bytes, data: JSON) -> None:
    def handler(request: Request) -> Response:
        return Response(200, content=content)

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        result = client.rpc("fn", {}).execute()

    assert result == RPCResponse(data=data)


@RPC_RESULTS
async def test_async_rpc_returns_the_decoded_body_as_data(
    content: bytes, data: JSON
) -> None:
    def handler(request: Request) -> Response:
        return Response(200, content=content)

    async with AsyncClient(transport=MockTransport(handler)) as http:
        client = AsyncPostgrestClient(
            "https://example.com", http_session=AsyncHttpxSession(client=http)
        )
        result = await client.rpc("fn", {}).execute()

    assert result == RPCResponse(data=data)


def test_rpc_wraps_a_successful_response_that_is_not_json_in_api_error() -> None:
    def handler(request: Request) -> Response:
        return Response(200, content=b"<html>not json</html>")

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with pytest.raises(PostgrestAPIError):
            client.rpc("fn", {}).execute()


def test_rpc_csv_returns_the_text() -> None:
    def handler(request: Request) -> Response:
        assert request.headers["Accept"] == "text/csv"
        return Response(200, content=b"id,name\n1,a\n")

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        result = client.rpc("fn", {}).csv().execute()

    assert result == TextAPIResponse(data="id,name\n1,a\n")


@pytest.mark.parametrize("params", [{"limit": 1}, {"name": None}, {"name": "eq.x"}])
def test_rpc_get_posts_params_postgrest_would_misread(params: dict[str, JSON]) -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        builder = client.rpc("fn", params, read_only=True)

        assert builder.request.method == "POST"
        assert builder.request.body == params
        assert not builder.request.query


@pytest.mark.parametrize("params", [{"limit": 1}, {"name": None}, {"name": "eq.x"}])
def test_rpc_head_rejects_params_postgrest_would_misread(
    params: dict[str, JSON],
) -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with pytest.raises(ValueError, match="head"):
            client.rpc("fn", params).count(CountMethod.EXACT).head()


def test_head_keeps_an_argument_and_a_filter_of_the_same_name() -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        builder = (
            client.rpc("find_items", {"status": "open"})
            .eq("status", "active")
            .count(CountMethod.EXACT)
            .head()
        )

        assert builder.request.query.get_list("status") == ["eq.active", "open"]
