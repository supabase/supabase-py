import inspect
from collections.abc import Callable

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from pydantic import BaseModel
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import AsyncPostgrestClient, SyncPostgrestClient, Table


class ItemRow(BaseModel):
    id: int


class Items(Table[ItemRow]):
    __tablename__ = "items"


HEADERS = {"apikey": "key"}
EXPECTED = [
    (["public"], ["public"], ["key"]),
    (["other"], ["other"], ["key"]),
    (["other"], ["other"], ["key"]),
    (["other"], ["other"], ["key"]),
    (["other"], ["other"], ["key"]),
]


def sent_headers(request: Request) -> tuple[list[str], list[str], list[str]]:
    return (
        request.headers.get_list("Accept-Profile"),
        request.headers.get_list("Content-Profile"),
        request.headers.get_list("apikey"),
    )


def recording_handler(seen: list[Request]) -> Callable[[Request], Response]:
    def handler(request: Request) -> Response:
        seen.append(request)
        return Response(200, json=[])

    return handler


def test_sync_schema_switches_replace_the_profile_headers() -> None:
    seen: list[Request] = []
    client = SyncPostgrestClient(
        "https://example.com",
        http_session=HttpxSession(
            client=Client(transport=MockTransport(recording_handler(seen)))
        ),
        headers=HEADERS,
    )

    other = client.schema("private").schema("other")
    client.from_("items").select("*").execute()
    other.from_("items").select("*").execute()
    other.rpc("hello", {}).execute()
    other.select(Items).execute()
    other.from_("items").insert({"id": 1}).execute()

    assert [sent_headers(request) for request in seen] == EXPECTED


async def test_async_schema_switches_replace_the_profile_headers() -> None:
    seen: list[Request] = []
    async with AsyncClient(transport=MockTransport(recording_handler(seen))) as http:
        client = AsyncPostgrestClient(
            "https://example.com",
            http_session=AsyncHttpxSession(client=http),
            headers=HEADERS,
        )

        other = client.schema("private").schema("other")
        await client.from_("items").select("*").execute()
        await other.from_("items").select("*").execute()
        await other.rpc("hello", {}).execute()
        await other.select(Items).execute()
        await other.from_("items").insert({"id": 1}).execute()

    assert [sent_headers(request) for request in seen] == EXPECTED


@pytest.mark.parametrize("client", [AsyncPostgrestClient, SyncPostgrestClient])
def test_schema_is_keyword_only(client: type) -> None:
    parameter = inspect.signature(client).parameters["schema"]

    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
