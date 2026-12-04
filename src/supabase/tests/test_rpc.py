from typing import Any, assert_type

import pytest
from postgrest.request_builder import (
    CountedRequestBuilder,
    CountRequestBuilder,
    RPCFilterRequestBuilder,
)
from postgrest.types import CountMethod
from supabase_utils.http.io import AsyncHttpIO, SyncHttpIO
from supabase_utils.types import JSON

from supabase.httpx import create_async_client, create_client

URL = "https://example.supabase.co"
KEY = "publishable-key"


def test_sync_rpc_call_shapes() -> None:
    with create_client(URL, KEY) as client:
        no_params = client.rpc("fn")
        assert_type(no_params, RPCFilterRequestBuilder[SyncHttpIO])
        assert no_params.request.method == "POST"
        assert no_params.request.body == {}

        positional_params = client.rpc("fn", {"a": 1})
        assert_type(positional_params, RPCFilterRequestBuilder[SyncHttpIO])
        assert positional_params.request.method == "POST"
        assert positional_params.request.body == {"a": 1}

        read_only = client.rpc("fn", arguments={"a": 1}, read_only=True)
        assert_type(read_only, RPCFilterRequestBuilder[SyncHttpIO])
        assert read_only.request.method == "GET"

        counted = client.rpc("fn").count(CountMethod.EXACT)
        assert_type(counted, CountedRequestBuilder[SyncHttpIO, JSON])
        assert counted.request.headers.get("Prefer") == "count=exact"

        head = client.rpc("fn").count(CountMethod.EXACT).head()
        assert_type(head, CountRequestBuilder[SyncHttpIO])
        assert head.request.method == "HEAD"


async def test_async_rpc_call_shapes() -> None:
    async with await create_async_client(URL, KEY) as client:
        no_params = client.rpc("fn")
        assert_type(no_params, RPCFilterRequestBuilder[AsyncHttpIO])
        assert no_params.request.method == "POST"
        assert no_params.request.body == {}

        positional_params = client.rpc("fn", {"a": 1})
        assert_type(positional_params, RPCFilterRequestBuilder[AsyncHttpIO])
        assert positional_params.request.method == "POST"
        assert positional_params.request.body == {"a": 1}

        read_only = client.rpc("fn", arguments={"a": 1}, read_only=True)
        assert_type(read_only, RPCFilterRequestBuilder[AsyncHttpIO])
        assert read_only.request.method == "GET"

        counted = client.rpc("fn").count(CountMethod.EXACT)
        assert_type(counted, CountedRequestBuilder[AsyncHttpIO, JSON])
        assert counted.request.headers.get("Prefer") == "count=exact"

        head = client.rpc("fn").count(CountMethod.EXACT).head()
        assert_type(head, CountRequestBuilder[AsyncHttpIO])
        assert head.request.method == "HEAD"


def test_rpc_v2_names_warn_and_still_work() -> None:
    with create_client(URL, KEY) as client:
        deprecated: Any = client
        with pytest.warns(DeprecationWarning, match="params") as warnings:
            builder = deprecated.rpc("fn", params={"a": 1}, get=True)

        assert builder.request.method == "GET"
        assert builder.request.query["a"] == "1"
        assert {warning.filename for warning in warnings} == {__file__}
