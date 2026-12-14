from typing import Any

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response

from postgrest import AsyncPostgrestClient, SyncPostgrestClient


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize(
    "values, expected",
    [
        ([], "in.()"),
        ([""], 'in.("")'),
        (["one", "", "two"], 'in.(one,"",two)'),
        (
            ['ACME, "Pro"', r"C:\Reports,2026"],
            r'in.("ACME, \"Pro\"","C:\\Reports,2026")',
        ),
        (['"Pro"'], r'in.("\"Pro\"")'),
        ([r"folder\report"], r'in.("folder\\report")'),
        ([r"folder\"report"], r'in.("folder\\\"report")'),
        (
            ["normal", "a,b", "a:b", "a(b)", "table.column"],
            'in.(normal,"a,b","a:b","a(b)",table.column)',
        ),
        (
            [None, True, False, "a,b", 1, 1.5],
            'in.(null,true,false,"a,b",1,1.5)',
        ),
    ],
)
async def test_in_filter_escapes_quoted_values(
    use_async: bool, values: list[Any], expected: str
) -> None:
    def handler(request: Request) -> Response:
        assert request.url.params["name"] == expected
        return Response(200, json=[])

    url = "https://example.com"
    transport = MockTransport(handler)
    if use_async:
        async with AsyncClient(transport=transport) as http:
            client = AsyncPostgrestClient(url, http_client=http)
            await client.from_("products").select("*").in_("name", values).execute()
    else:
        with Client(transport=transport) as sync_http:
            sync_client = SyncPostgrestClient(url, http_client=sync_http)
            sync_client.from_("products").select("*").in_("name", values).execute()


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
@pytest.mark.parametrize("values, expected", [([], "not.in.()"), ([""], 'not.in.("")')])
async def test_not_in_filter_keeps_empty_values(
    use_async: bool, method: str, values: list[Any], expected: str
) -> None:
    def handler(request: Request) -> Response:
        assert request.method == method
        assert request.url.params["label"] == expected
        return Response(200, json=[])

    url = "https://example.com"
    transport = MockTransport(handler)
    if use_async:
        async with AsyncClient(transport=transport) as http:
            table = AsyncPostgrestClient(url, http_client=http).from_("products")
            if method == "GET":
                query = table.select("*")
            elif method == "PATCH":
                query = table.update({"label": "x"})
            else:
                query = table.delete()
            await query.not_.in_("label", values).execute()
    else:
        with Client(transport=transport) as sync_http:
            sync_table = SyncPostgrestClient(url, http_client=sync_http).from_(
                "products"
            )
            if method == "GET":
                sync_query = sync_table.select("*")
            elif method == "PATCH":
                sync_query = sync_table.update({"label": "x"})
            else:
                sync_query = sync_table.delete()
            sync_query.not_.in_("label", values).execute()


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize(
    "negate, expected",
    [
        (False, 'in.(" a","b ",c)'),
        (True, 'not.in.(" a","b ",c)'),
    ],
    ids=["in_", "not_.in_"],
)
async def test_in_filter_quotes_values_with_edge_whitespace(
    use_async: bool, negate: bool, expected: str
) -> None:
    """Test in_ quotes an element with edge whitespace, which PostgREST trims when bare."""

    def handler(request: Request) -> Response:
        assert request.method == "DELETE"
        assert request.url.params["label"] == expected
        return Response(200, json=[])

    url = "https://example.com"
    values = [" a", "b ", "c"]
    transport = MockTransport(handler)
    if use_async:
        async with AsyncClient(transport=transport) as http:
            builder = AsyncPostgrestClient(url, http_client=http).from_("t").delete()
            await (builder.not_ if negate else builder).in_("label", values).execute()
    else:
        with Client(transport=transport) as sync_http:
            sync_builder = (
                SyncPostgrestClient(url, http_client=sync_http).from_("t").delete()
            )
            (sync_builder.not_ if negate else sync_builder).in_(
                "label", values
            ).execute()
