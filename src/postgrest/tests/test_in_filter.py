import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import AsyncPostgrestClient, SyncPostgrestClient
from postgrest.types import FilterValue


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize(
    ("values", "expected"),
    [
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
        ([True, False], "in.(true,false)"),
        (["", "a"], 'in.("",a)'),
        ([" a", "b ", "\tc", "d"], 'in.(" a","b ","\tc",d)'),
    ],
)
async def test_in_filter_escapes_quoted_values(
    use_async: bool, values: list[FilterValue], expected: str
) -> None:
    def handler(request: Request) -> Response:
        assert request.url.params["name"] == expected
        return Response(200, json=[])

    url = "https://example.com"
    transport = MockTransport(handler)
    if use_async:
        async with AsyncClient(transport=transport) as http:
            client = AsyncPostgrestClient(
                url, http_session=AsyncHttpxSession(client=http)
            )
            await client.from_("products").select("*").in_("name", values).execute()
    else:
        with Client(transport=transport) as sync_http:
            sync_client = SyncPostgrestClient(
                url, http_session=HttpxSession(client=sync_http)
            )
            sync_client.from_("products").select("*").in_("name", values).execute()


def test_in_filter_rejects_none() -> None:
    with Client() as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        with pytest.raises(ValueError, match="is_"):
            client.from_("products").select("*").in_(
                "name",
                [None, "a"],  # pyrefly: ignore[bad-argument-type]
            )
