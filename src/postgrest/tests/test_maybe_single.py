import json
from dataclasses import dataclass, field

import pytest
from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.types import JSON

from postgrest import (
    AsyncPostgrestClient,
    CountedResponse,
    PostgrestAPIError,
    RPCResponse,
    SyncPostgrestClient,
)
from postgrest.request_builder import SingleAPIResponse

OBJECT = "application/vnd.pgrst.object+json"
NO_ROW = {
    "code": "PGRST116",
    "message": "Cannot coerce the result to a single JSON object",
    "details": "The result contains 0 rows",
    "hint": None,
}


@dataclass
class Transport:
    """Answers every request with the status, body and headers it is given,
    and keeps what it was sent."""

    status: int = 200
    body: JSON = None
    headers: dict[str, str] = field(default_factory=dict)
    seen: list[Request] = field(default_factory=list)

    def handler(self, request: Request) -> Response:
        self.seen.append(request)
        content = b"" if self.body is None else json.dumps(self.body).encode()
        return Response(self.status, content=content, headers=self.headers)

    @property
    def accept(self) -> str | None:
        (request,) = self.seen
        accept: str | None = request.headers.get("Accept")
        return accept


def sync_client(transport: Transport) -> SyncPostgrestClient:
    http = Client(transport=MockTransport(transport.handler))
    return SyncPostgrestClient(
        "https://example.com", http_session=HttpxSession(client=http)
    )


class TestRead:
    @pytest.mark.parametrize(
        ("body", "content_range"),
        [([], "*/*"), ([], "*/0"), ([], None), (None, None)],
        ids=["no range", "no range with count", "no header", "no body"],
    )
    def test_no_row_is_none(self, body: JSON, content_range: str | None) -> None:
        headers = {"Content-Range": content_range} if content_range else {}
        transport = Transport(body=body, headers=headers)

        result = sync_client(transport).from_("t").select("*").maybe_single().execute()

        assert result is None
        assert transport.accept != OBJECT

    def test_one_row(self) -> None:
        transport = Transport(body=[{"id": 1}], headers={"Content-Range": "0-0/1"})

        result = sync_client(transport).from_("t").select("*").maybe_single().execute()

        assert result == SingleAPIResponse(data={"id": 1})

    @pytest.mark.parametrize(
        "content_range", ["3-4/*", None], ids=["range", "no header"]
    )
    def test_more_than_one_row_raises_pgrst116(self, content_range: str | None) -> None:
        headers = {"Content-Range": content_range} if content_range else {}
        transport = Transport(body=[{"id": 1}, {"id": 2}], headers=headers)

        with pytest.raises(PostgrestAPIError) as error:
            sync_client(transport).from_("t").select("*").maybe_single().execute()

        assert error.value.code == "PGRST116"
        assert error.value.status_code == 406
        assert error.value.details == "The result contains 2 rows"

    def test_keeps_stripped_nulls(self) -> None:
        transport = Transport(body=[])

        (
            sync_client(transport)
            .from_("t")
            .select("*")
            .strip_nulls()
            .maybe_single()
            .execute()
        )

        assert transport.accept == "application/vnd.pgrst.array+json;nulls=stripped"


class TestRpc:
    def test_an_array_counted_as_one_row_is_the_row(self) -> None:
        transport = Transport(body=[1, 2], headers={"Content-Range": "0-0/*"})

        result = sync_client(transport).rpc("numbers", {}).maybe_single().execute()

        assert result == RPCResponse(data=[1, 2])

    def test_a_scalar_is_the_row(self) -> None:
        transport = Transport(body=5)

        result = sync_client(transport).rpc("five", {}).maybe_single().execute()

        assert result == RPCResponse(data=5)

    def test_a_set_of_one_row_is_the_row(self) -> None:
        transport = Transport(body=[{"id": 1}], headers={"Content-Range": "0-0/*"})

        result = sync_client(transport).rpc("rows", {}).maybe_single().execute()

        assert result == RPCResponse(data={"id": 1})

    def test_a_writing_function_is_counted_on_the_client(self) -> None:
        transport = Transport(body=[{"id": 1}, {"id": 2}])

        with pytest.raises(PostgrestAPIError) as error:
            sync_client(transport).rpc("rows", {}).maybe_single().execute()

        assert error.value.code == "PGRST116"
        assert transport.accept != OBJECT


class TestWrite:
    def test_asks_for_an_object(self) -> None:
        transport = Transport(status=201, body={"id": 1})

        result = (
            sync_client(transport)
            .from_("t")
            .insert({})
            .select()
            .maybe_single()
            .execute()
        )

        assert result == SingleAPIResponse(data={"id": 1})
        assert transport.accept == OBJECT

    def test_keeps_stripped_nulls(self) -> None:
        transport = Transport(body={"id": 1})

        (
            sync_client(transport)
            .from_("t")
            .update({"a": 1})
            .eq("id", 1)
            .select()
            .strip_nulls()
            .maybe_single()
            .execute()
        )

        assert transport.accept == f"{OBJECT};nulls=stripped"

    def test_no_affected_row_is_none(self) -> None:
        transport = Transport(status=406, body=NO_ROW)

        result = (
            sync_client(transport)
            .from_("t")
            .delete()
            .eq("id", 1)
            .select()
            .maybe_single()
            .execute()
        )

        assert result is None
        assert transport.accept == OBJECT

    def test_no_affected_row_counts_zero(self) -> None:
        transport = Transport(status=406, body=NO_ROW)

        result = (
            sync_client(transport)
            .from_("t")
            .update({"a": 1})
            .eq("id", 1)
            .select()
            .maybe_single()
            .count()
            .execute()
        )

        assert result == CountedResponse(None, 0)

    def test_an_empty_body_is_none(self) -> None:
        transport = Transport(status=204)

        result = (
            sync_client(transport)
            .from_("t")
            .update({"a": 1})
            .eq("id", 1)
            .select()
            .maybe_single()
            .execute()
        )

        assert result is None

    @pytest.mark.parametrize(
        "details", ["The result contains 2 rows", "The result contains 10 rows"]
    )
    def test_more_than_one_affected_row_raises_the_server_error(
        self, details: str
    ) -> None:
        transport = Transport(status=406, body={**NO_ROW, "details": details})

        with pytest.raises(PostgrestAPIError) as error:
            sync_client(transport).from_("t").update(
                {"a": 1}
            ).all().select().maybe_single().execute()

        assert error.value.code == "PGRST116"
        assert error.value.details == details

    def test_another_406_raises(self) -> None:
        transport = Transport(
            status=406, body={**NO_ROW, "code": "PGRST107", "details": "0 rows"}
        )

        with pytest.raises(PostgrestAPIError) as error:
            sync_client(transport).from_("t").insert(
                {}
            ).select().maybe_single().execute()

        assert error.value.code == "PGRST107"


async def test_async_write_with_no_affected_row_is_none() -> None:
    transport = Transport(status=406, body=NO_ROW)
    http = AsyncClient(transport=MockTransport(transport.handler))
    client = AsyncPostgrestClient(
        "https://example.com", http_session=AsyncHttpxSession(client=http)
    )

    result = (
        await client.from_("t").delete().eq("id", 1).select().maybe_single().execute()
    )

    assert result is None
    assert transport.accept == OBJECT
