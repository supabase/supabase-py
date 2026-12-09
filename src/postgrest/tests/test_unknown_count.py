import pytest
from httpx import Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import HttpxSession

from postgrest import PostgrestAPIError, SyncPostgrestClient
from postgrest.request_builder import _content_range_count
from postgrest.types import CountMethod


@pytest.mark.parametrize("content_range", ["*/*", "0-0/*"])
def test_unknown_total_is_no_count(content_range: str) -> None:
    assert _content_range_count(content_range) is None


@pytest.mark.parametrize("count", [CountMethod.PLANNED, CountMethod.ESTIMATED])
def test_a_count_with_an_unknown_total_raises(count: CountMethod) -> None:
    def handler(request: Request) -> Response:
        return Response(201, json=[{"id": 1}], headers={"Content-Range": "*/*"})

    with Client(transport=MockTransport(handler)) as http:
        client = SyncPostgrestClient(
            "https://example.com", http_session=HttpxSession(client=http)
        )
        query = client.from_("items").insert({"id": 1}).select().count(count)
        with pytest.raises(PostgrestAPIError, match="no count"):
            query.execute()
