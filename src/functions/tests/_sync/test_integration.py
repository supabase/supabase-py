import time
from collections.abc import Generator

import pytest
from httpx import Client
from supabase_utils.http.adapters.httpx import HttpxSession
from supabase_utils.http.errors import (
    SupabaseRequestTimeoutError,
    SupabaseTransportError,
)
from supabase_utils.http.io import HttpSession
from supabase_utils.http.request import HTTPRequestMethod, Response

from supabase_functions import (
    FunctionRegion,
    FunctionsHTTPError,
    FunctionsRelayError,
    SyncFunctionsClient,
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


def session() -> HttpSession:
    return HttpxSession(client=Client())


@pytest.fixture
def functions() -> Generator[SyncFunctionsClient]:
    with SyncFunctionsClient(
        FUNCTIONS_URL,
        session(),
        headers={"Authorization": f"Bearer {SERVICE_ROLE_KEY}"},
    ) as client:
        yield client


def inspection(response: Response) -> Inspection:
    return INSPECTION.validate_json(response.content)


def test_json_body(functions: SyncFunctionsClient) -> None:
    response = functions.invoke("echo", body={"name": "bob", "tags": [1, 2]})

    assert response.headers.get("Content-Type") == "application/json"
    assert response.json() == {"name": "bob", "tags": [1, 2]}


def test_text_body(functions: SyncFunctionsClient) -> None:
    response = functions.invoke("echo", body="héllo")

    assert (response.headers.get("Content-Type") or "").startswith("text/plain")
    assert response.content.decode() == "héllo"


def test_binary_body(functions: SyncFunctionsClient) -> None:
    response = functions.invoke("echo", body=BINARY)

    assert response.headers.get("Content-Type") == "application/octet-stream"
    assert response.content == BINARY


def test_urlencoded_form_body(functions: SyncFunctionsClient) -> None:
    response = functions.invoke(
        "inspect",
        body="name=bob&city=K%C3%B6ln",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    assert inspection(response)["form"] == {"name": "bob", "city": "Köln"}


def test_multipart_form_body(functions: SyncFunctionsClient) -> None:
    response = functions.invoke(
        "inspect",
        body=MULTIPART_BODY,
        headers={"Content-Type": f"multipart/form-data; boundary={MULTIPART_BOUNDARY}"},
    )

    assert inspection(response)["form"] == {
        "name": "bob",
        "file": {"name": "data.bin", "size": len(BINARY)},
    }


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"])
def test_method(functions: SyncFunctionsClient, method: HTTPRequestMethod) -> None:
    response = functions.invoke("echo", method=method)

    assert response.headers.get("x-method") == method


def test_headers_reach_the_function(functions: SyncFunctionsClient) -> None:
    response = functions.invoke("inspect", headers={"x-custom": "value"})

    headers = inspection(response)["headers"]
    assert headers["x-custom"] == "value"
    assert headers["authorization"] == f"Bearer {SERVICE_ROLE_KEY}"
    assert headers["x-client-info"].startswith("supabase-py/supabase_functions ")


def test_query_string_reaches_the_function(
    functions: SyncFunctionsClient,
) -> None:
    response = functions.invoke("inspect?name=bob&empty=", method="GET")

    assert inspection(response)["query"] == {"name": "bob", "empty": ""}


def test_set_auth(functions: SyncFunctionsClient) -> None:
    functions.set_auth(ANON_KEY)

    response = functions.invoke("inspect")

    assert inspection(response)["headers"]["authorization"] == f"Bearer {ANON_KEY}"


def test_invalid_token(functions: SyncFunctionsClient) -> None:
    functions.set_auth("not-a-jwt")

    with pytest.raises(FunctionsHTTPError) as error:
        functions.invoke("inspect")

    assert error.value.status_code == 401
    assert error.value.response is not None
    body = ERROR_BODY.validate_json(error.value.response.content)
    assert error.value.message == body["message"]


@pytest.mark.parametrize("region", [FunctionRegion.EU_WEST_1, "us-east-1"])
def test_region(functions: SyncFunctionsClient, region: FunctionRegion | str) -> None:
    response = functions.invoke("inspect", region=region)

    seen = inspection(response)
    assert seen["headers"]["x-region"] == region
    assert seen["query"] == {"forceFunctionRegion": region}


def test_any_region(functions: SyncFunctionsClient) -> None:
    response = functions.invoke("inspect", region=FunctionRegion.ANY)

    seen = inspection(response)
    assert "x-region" not in seen["headers"]
    assert seen["query"] == {}


def test_stream_events(functions: SyncFunctionsClient) -> None:
    with functions.invoke_stream("stream?count=3") as response:
        assert response.status_code == 200
        events = list(response.iter_events())

    assert [(event.id, event.data) for event in events] == [
        ("0", "event 0"),
        ("1", "event 1"),
        ("2", "event 2"),
    ]


def test_stream_arrives_in_chunks(functions: SyncFunctionsClient) -> None:
    with functions.invoke_stream("stream?count=2&delay=0.5") as response:
        chunks = [(chunk, time.monotonic()) for chunk in response]

    assert b"".join(chunk for chunk, _ in chunks).count(b"data: ") == 2
    assert chunks[-1][1] - chunks[0][1] >= 0.4


def test_stream_error(functions: SyncFunctionsClient) -> None:
    with (
        pytest.raises(FunctionsHTTPError) as error,
        functions.invoke_stream("status?code=500"),
    ):
        pass

    assert error.value.status_code == 500
    assert error.value.message == "status 500"


def test_http_error(functions: SyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        functions.invoke("status?code=418")

    assert error.value.status_code == 418
    assert error.value.message == "status 418"


def test_http_error_with_text_body(functions: SyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        functions.invoke("status?code=400&text=bad%20input")

    assert error.value.status_code == 400
    assert error.value.message == "bad input"


def test_missing_function(functions: SyncFunctionsClient) -> None:
    with pytest.raises(FunctionsHTTPError) as error:
        functions.invoke("missing")

    assert error.value.status_code == 404
    assert error.value.response is not None
    assert error.value.message == error.value.response.content.decode()


def test_relay_error(functions: SyncFunctionsClient) -> None:
    with pytest.raises(FunctionsRelayError) as error:
        functions.invoke("status?code=502&relay=&text=relay%20failed")

    assert error.value.status_code == 502
    assert error.value.message == "relay failed"


def test_request_timeout(functions: SyncFunctionsClient) -> None:
    with pytest.raises(SupabaseRequestTimeoutError):
        functions.invoke("slow?seconds=2", request_timeout=0.5)


def test_unreachable_runtime() -> None:
    with (
        SyncFunctionsClient(UNREACHABLE_URL, session()) as client,
        pytest.raises(SupabaseTransportError) as error,
    ):
        client.invoke("echo", retry=False)

    assert not isinstance(error.value, SupabaseRequestTimeoutError)
