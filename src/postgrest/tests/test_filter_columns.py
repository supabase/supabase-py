import pytest
from httpx import AsyncClient, Client, MockTransport, QueryParams, Request, Response

from postgrest import AsyncPostgrestClient, SyncPostgrestClient


@pytest.mark.parametrize(
    "column",
    ["limit", "offset", "order", "and", "or", "select", "columns", "on_conflict"],
)
def test_update_quotes_reserved_filter_columns(column: str) -> None:
    def handler(request: Request) -> Response:
        assert request.url.params == QueryParams({f'"{column}"': "eq.100"})
        return Response(200, json=[])

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient("https://example.com", http_client=http)
        client.table("plans").update({"archived": True}).eq(column, 100).execute()


async def test_filter_columns_stay_distinct_from_query_options() -> None:
    def handler(request: Request) -> Response:
        assert request.url.params == QueryParams(
            {
                "select": "id,plans(id)",
                '"limit"': "eq.100",
                "limit": "5",
                'plans."order"': "eq.1",
                "plans.order": "id.asc",
                "plans.select": "eq.true",
                "settings->>limit": "eq.10",
                "name": "in.(limit,order)",
            }
        )
        return Response(200, json=[])

    async with AsyncClient(transport=MockTransport(handler)) as http:
        client = AsyncPostgrestClient("https://example.com", http_client=http)
        await (
            client.table("accounts")
            .select("id,plans(id)")
            .eq("limit", 100)
            .limit(5)
            .eq("plans.order", 1)
            .order("id", foreign_table="plans")
            .eq("plans.select", True)
            .eq("settings->>limit", 10)
            .in_("name", ["limit", "order"])
            .execute()
        )
