import time
from collections.abc import AsyncGenerator, Callable

import pytest
from aiohttp import ClientSession
from httpx import AsyncClient
from supabase_utils.http.adapters.aiohttp import AsyncAiohttpSession
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.http.errors import (
    SupabaseRequestTimeoutError,
    SupabaseTransportError,
)
from supabase_utils.http.io import AsyncHttpSession
from supabase_utils.http.request import HTTPRequestMethod, Response

from supabase_functions import (
    AsyncFunctionsClient,
    FunctionRegion,
    FunctionsHTTPError,
    FunctionsRelayError,
)

from ..integration import (
    ANON_KEY,
    BINARY,
    ERROR_BODY,
    FUNCTIONS_URL,
    INSPECTION,
    MULTIPART_BODY,
    MULTIPART_BOUNDARY,
    SERVICE_ROLE_KEY,
    UNREACHABLE_URL,
    Inspection,
)


def httpx() -> AsyncHttpxSession:
    return AsyncHttpxSession(client=AsyncClient())


def aiohttp() -> AsyncAiohttpSession:
    return AsyncAiohttpSession(client=ClientSession())


@pytest.fixture(params=[httpx, aiohttp])
def session(
    request: pytest.FixtureRequest,
) -> Callable[[], AsyncHttpSession]:
    factory: Callable[[], AsyncHttpSession] = request.param
    return factory


@pytest.fixture
async def functions(
    session: Callable[[], AsyncHttpSession],
) -> AsyncGenerator[AsyncFunctionsClient]:
    async with AsyncFunctionsClient(
        FUNCTIONS_URL,
        session(),
        headers={"Authorization": f"Bearer {SERVICE_ROLE_KEY}"},
    ) as client:
        yield client


def inspection(response: Response) -> Inspection:
    return INSPECTION.validate_json(response.content)


async def test_json_body(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke("echo", body={"name": "bob", "tags": [1, 2]})

    assert response.headers.get("Content-Type") == "application/json"
    assert response.json() == {"name": "bob", "tags": [1, 2]}


async def test_text_body(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke("echo", body="héllo")

    assert (response.headers.get("Content-Type") or "").startswith("text/plain")
    assert response.content.decode() == "héllo"


async def test_binary_body(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke("echo", body=BINARY)

    assert response.headers.get("Content-Type") == "application/octet-stream"
    assert response.content == BINARY


async def test_urlencoded_form_body(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke(
        "inspect",
        body="name=bob&city=K%C3%B6ln",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    assert inspection(response)["form"] == {"name": "bob", "city": "Köln"}


async def test_multipart_form_body(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke(
        "inspect",
        body=MULTIPART_BODY,
        headers={"Content-Type": f"multipart/form-data; boundary={MULTIPART_BOUNDARY}"},
    )

    assert inspection(response)["form"] == {
        "name": "bob",
        "file": {"name": "data.bin", "size": len(BINARY)},
    }


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"])
async def test_method(
    functions: AsyncFunctionsClient, method: HTTPRequestMethod
) -> None:
    response = await functions.invoke("echo", method=method)

    assert response.headers.get("x-method") == method


async def test_headers_reach_the_function(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke("inspect", headers={"x-custom": "value"})

    headers = inspection(response)["headers"]
    assert headers["x-custom"] == "value"
    assert headers["authorization"] == f"Bearer {SERVICE_ROLE_KEY}"
    assert headers["x-client-info"].startswith("supabase-py/supabase_functions ")


async def test_query_string_reaches_the_function(
    functions: AsyncFunctionsClient,
) -> None:
    response = await functions.invoke("inspect?name=bob&empty=", method="GET")

    assert inspection(response)["query"] == {"name": "bob", "empty": ""}


async def test_set_auth(functions: AsyncFunctionsClient) -> None:
    functions.set_auth(ANON_KEY)

    response = await functions.invoke("inspect")

    assert inspection(response)["headers"]["authorization"] == f"Bearer {ANON_KEY}"


async def test_invalid_token(functions: AsyncFunctionsClient) -> None:
    functions.set_auth("not-a-jwt")

    with pytest.raises(FunctionsHTTPError) as error:
        await functions.invoke("inspect")

    assert error.value.status_code == 401
    assert error.value.response is not None
    body = ERROR_BODY.validate_json(error.value.response.content)
    assert error.value.message == body["message"]


@pytest.mark.parametrize("region", [FunctionRegion.EU_WEST_1, "us-east-1"])
async def test_region(
    functions: AsyncFunctionsClient, region: FunctionRegion | str
) -> None:
    response = await functions.invoke("inspect", region=region)

    seen = inspection(response)
    assert seen["headers"]["x-region"] == region
    assert seen["query"] == {"forceFunctionRegion": region}


async def test_any_region(functions: AsyncFunctionsClient) -> None:
    response = await functions.invoke("inspect", region=FunctionRegion.ANY)

    seen = inspection(response)
    assert "x-region" not in seen["headers"]
    assert seen["query"] == {}


async def test_stream_events(functions: AsyncFunctionsClient) -> None:
    async with functions.invoke_stream("stream?count=3") as response:
        assert response.status_code == 200
        events = [event async for event in response.iter_events()]

    assert [(event.id, event.data) for event in events] == [
        ("0", "event 0"),
        ("1", "event 1"),
        ("2", "event 2"),
    ]


async def test_stream_arrives_in_chunks(functions: AsyncFunctionsClient) -> None:
    async with functions.invoke_stream("stream?count=2&delay=0.5") as response:
        chunks = [(chunk, time.monotonic()) async for chunk in response]

    assert b"".join(chunk for chunk, _ in chunks).count(b"data: ") == 2
    assert chunks[-1][1] - chunks[0][1] >= 0.4


async def test_stream_error(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        async with functions.invoke_stream("status?code=500"):
            pass

    assert error.value.status_code == 500
    assert error.value.message == "status 500"


async def test_http_error(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        await functions.invoke("status?code=418")

    assert error.value.status_code == 418
    assert error.value.message == "status 418"


async def test_http_error_with_text_body(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        await functions.invoke("status?code=400&text=bad%20input")

    assert error.value.status_code == 400
    assert error.value.message == "bad input"


async def test_missing_function(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        await functions.invoke("missing")

    assert error.value.status_code == 404
    assert error.value.response is not None
    assert error.value.message == error.value.response.content.decode()


async def test_relay_error(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(FunctionsRelayError) as error:
        await functions.invoke("status?code=502&relay=&text=relay%20failed")

    assert error.value.status_code == 502
    assert error.value.message == "relay failed"


async def test_request_timeout(functions: AsyncFunctionsClient) -> None:
    with pytest.raises(SupabaseRequestTimeoutError):
        await functions.invoke("slow?seconds=2", request_timeout=0.5)


async def test_unreachable_runtime(session: Callable[[], AsyncHttpSession]) -> None:
    async with AsyncFunctionsClient(UNREACHABLE_URL, session()) as client:
        with pytest.raises(SupabaseTransportError) as error:
            await client.invoke("echo", retry=False)

    assert not isinstance(error.value, SupabaseRequestTimeoutError)
