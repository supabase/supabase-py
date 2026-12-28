import asyncio
from collections.abc import AsyncIterator

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from supabase_utils.http.adapters.aiohttp import AsyncAiohttpSession
from supabase_utils.http.body import RequestContent
from supabase_utils.http.errors import (
    SupabaseRequestTimeoutError,
    SupabaseTransportError,
)
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import AsyncHttpIO, HttpMethod
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import EmptyRequest, JSONRequest, Request, Response
from supabase_utils.http.retry import RetryPolicy
from yarl import URL


async def echo(request: web.Request) -> web.Response:
    return web.Response(
        status=201,
        body=await request.read(),
        headers={
            "X-Method": request.method,
            "X-Query": request.query_string,
            "X-Apikey": request.headers.get("apikey", ""),
            "X-Content-Type": request.headers.get("Content-Type", ""),
            "X-Accept": repr(request.headers.getall("Accept", [])),
        },
    )


async def not_found(request: web.Request) -> web.Response:
    return web.Response(status=404, text="missing")


async def repeated(request: web.Request) -> web.Response:
    response = web.Response()
    response.headers.add("Link", "<a>")
    response.headers.add("Link", "<b>")
    return response


async def slow(request: web.Request) -> web.Response:
    await asyncio.sleep(1)
    return web.Response()


@pytest.fixture
async def server() -> AsyncIterator[TestServer]:
    app = web.Application()
    app.router.add_route("*", "/api/items", echo)
    app.router.add_route("*", "/api/missing", not_found)
    app.router.add_route("*", "/api/slow", slow)
    app.router.add_route("*", "/api/repeated", repeated)
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


def base_url(server: TestServer) -> URL:
    return server.make_url("/api")


def create_item() -> HttpMethod[Response]:
    return (
        yield JSONRequest(
            path=["items"],
            method="POST",
            body={"name": "x"},
            query=URLQuery.from_mapping({"select": "id"}),
        )
    )


def get_missing() -> HttpMethod[Response]:
    return (yield EmptyRequest(path=["missing"], method="GET"))


async def test_round_trip(server: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.from_mapping({"apikey": "key"}), create_item()
        )
    assert session.client.closed
    assert response.status_code == 201
    assert response.content == b'{"name":"x"}'
    assert response.headers.get("x-method") == "POST"
    assert response.headers.get("x-query") == "select=id"
    assert response.headers.get("x-apikey") == "key"
    assert response.headers.get("x-content-type") == "application/json"
    assert str(response.request.url) == str(base_url(server) / "items") + "?select=id"


async def test_error_status_is_returned(server: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.empty(), get_missing()
        )
    assert response.status_code == 404
    assert response.is_error
    assert response.content == b"missing"
    assert response.headers.get("content-type") == "text/plain; charset=utf-8"


def get_items_with_repeated_accept() -> HttpMethod[Response]:
    headers = Headers.empty().set("Accept", "a").set("Accept", "b")
    return (yield EmptyRequest(path=["items"], method="GET", headers=headers))


async def test_repeated_request_headers_are_joined(server: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.empty(), get_items_with_repeated_accept()
        )
    assert response.headers.get("x-accept") == "['a, b']"


def get_repeated() -> HttpMethod[Response]:
    return (yield EmptyRequest(path=["repeated"], method="GET"))


async def test_repeated_response_headers_are_kept(server: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.empty(), get_repeated()
        )
        async with AsyncHttpIO(session).stream(
            base_url(server),
            Headers.empty(),
            EmptyRequest(path=["repeated"], method="GET"),
        ) as streamed:
            streamed_links = streamed.headers.get_list("Link")
    assert response.headers.get_list("Link") == ["<a>", "<b>"]
    assert response.headers.get("Link") == "<a>, <b>"
    assert streamed_links == ["<a>", "<b>"]


async def test_sends_an_empty_request_header(server: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server),
            Headers.from_mapping({"apikey": ""}),
            create_item(),
        )
    assert response.status_code == 201


async def record_credentials(request: web.Request) -> web.Response:
    return web.Response(
        headers={
            "X-Apikey": request.headers.get("apikey", ""),
            "X-Authorization": request.headers.get("Authorization", ""),
            "X-Traceparent": request.headers.get("traceparent", ""),
        },
    )


@pytest.fixture
async def other_origin() -> AsyncIterator[TestServer]:
    app = web.Application()
    app.router.add_route("*", "/final", record_credentials)
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


@pytest.fixture
async def redirect_server(other_origin: TestServer) -> AsyncIterator[TestServer]:
    async def cross_origin(request: web.Request) -> web.Response:
        raise web.HTTPFound(other_origin.make_url("/final"))

    async def same_origin(request: web.Request) -> web.Response:
        raise web.HTTPFound("/final")

    async def other_host(request: web.Request) -> web.Response:
        raise web.HTTPFound(other_origin.make_url("/final").with_host("localhost"))

    app = web.Application()
    app.router.add_route("*", "/cross-origin", cross_origin)
    app.router.add_route("*", "/same-origin", same_origin)
    app.router.add_route("*", "/other-host", other_host)
    app.router.add_route("*", "/final", record_credentials)
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-00"


def credential_request(server: TestServer, path: str) -> Request:
    return Request(
        url=server.make_url(path),
        method="GET",
        headers=Headers.from_mapping(
            {
                "apikey": "service-role-key",
                "Authorization": "Bearer jwt",
                "traceparent": TRACEPARENT,
            }
        ),
        content=None,
        delay=None,
    )


@pytest.mark.parametrize("path", ["/cross-origin", "/other-host"])
async def test_returns_cross_origin_redirect(
    redirect_server: TestServer, other_origin: TestServer, path: str
) -> None:
    seen: list[URL] = []

    async def record(
        request: aiohttp.ClientRequest, handler: aiohttp.ClientHandlerType
    ) -> aiohttp.ClientResponse:
        seen.append(request.url)
        return await handler(request)

    client = aiohttp.ClientSession(middlewares=(record,))
    async with AsyncAiohttpSession(client) as session:
        response = await session.send(credential_request(redirect_server, path))
    assert response.status_code == 302
    assert [url.path for url in seen] == [path]


async def test_streams_cross_origin_redirect(redirect_server: TestServer) -> None:
    async with (
        AsyncAiohttpSession(aiohttp.ClientSession()) as session,
        session.stream(
            credential_request(redirect_server, "/cross-origin")
        ) as response,
    ):
        assert response.status_code == 302


async def test_keeps_credentials_on_same_origin_redirect(
    redirect_server: TestServer,
) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await session.send(
            credential_request(redirect_server, "/same-origin")
        )
    assert response.status_code == 200
    assert response.headers.get("x-apikey") == "service-role-key"
    assert response.headers.get("x-authorization") == "Bearer jwt"
    assert response.headers.get("x-traceparent") == TRACEPARENT


@pytest.fixture
async def same_origin_redirects() -> AsyncIterator[TestServer]:
    async def redirect(request: web.Request) -> web.Response:
        status = int(request.match_info["status"])
        return web.Response(status=status, headers={"Location": "/echo"})

    async def loop(request: web.Request) -> web.Response:
        raise web.HTTPFound("/loop")

    async def slow_hop(request: web.Request) -> web.Response:
        await asyncio.sleep(0.2)
        raise web.HTTPFound("/slow-hop")

    async def slow_body(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse()
        await response.prepare(request)
        await asyncio.sleep(0.3)
        await response.write(b"late")
        return response

    async def slow_redirect(request: web.Request) -> web.Response:
        await asyncio.sleep(0.3)
        raise web.HTTPFound("/slow-body")

    app = web.Application()
    app.router.add_route("*", "/slow-hop", slow_hop)
    app.router.add_route("*", "/slow-body", slow_body)
    app.router.add_route("*", "/redirect/302-slow-body", slow_redirect)
    app.router.add_route("*", "/redirect/{status}", redirect)
    app.router.add_route("*", "/loop", loop)
    app.router.add_route("*", "/echo", echo)
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


def post_request(server: TestServer, path: str, content: RequestContent) -> Request:
    return Request(
        url=server.make_url(path),
        method="POST",
        headers=Headers.from_mapping({"Content-Type": "text/plain"}),
        content=content,
        delay=None,
    )


@pytest.mark.parametrize(
    ("status", "method", "body"),
    [(301, "GET", b""), (302, "GET", b""), (303, "GET", b""), (307, "POST", b"hi")],
)
async def test_follows_same_origin_redirect(
    same_origin_redirects: TestServer, status: int, method: str, body: bytes
) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await session.send(
            post_request(same_origin_redirects, f"/redirect/{status}", b"hi")
        )
    assert response.status_code == 201
    assert response.headers.get("x-method") == method
    assert response.content == body


async def test_returns_redirect_that_resends_a_one_shot_body(
    same_origin_redirects: TestServer,
) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        yield b"hi"

    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        response = await session.send(
            post_request(same_origin_redirects, "/redirect/308", chunks())
        )
    assert response.status_code == 308


async def test_raises_on_redirect_loop(same_origin_redirects: TestServer) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        with pytest.raises(SupabaseTransportError) as error:
            await session.send(credential_request(same_origin_redirects, "/loop"))
    assert isinstance(error.value.__cause__, aiohttp.TooManyRedirects)


async def test_total_timeout_covers_every_redirect(
    same_origin_redirects: TestServer,
) -> None:
    client = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=0.5))
    async with AsyncAiohttpSession(client) as session:
        with pytest.raises(SupabaseRequestTimeoutError):
            await session.send(credential_request(same_origin_redirects, "/slow-hop"))


async def test_disabled_total_timeout_is_no_limit(server: TestServer) -> None:
    client = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=0))
    async with AsyncAiohttpSession(client) as session:
        response = await session.send(
            Request(
                url=server.make_url("/api/items"),
                method="GET",
                headers=Headers.empty(),
                content=None,
                delay=None,
            )
        )
    assert response.status_code == 201


async def test_total_timeout_covers_the_body_after_a_redirect(
    same_origin_redirects: TestServer,
) -> None:
    client = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=0.5))
    async with AsyncAiohttpSession(client) as session:
        with pytest.raises(SupabaseRequestTimeoutError):
            await session.send(
                credential_request(same_origin_redirects, "/redirect/302-slow-body")
            )


async def test_keeps_session_middlewares(redirect_server: TestServer) -> None:
    seen: list[URL] = []

    async def record(
        request: aiohttp.ClientRequest, handler: aiohttp.ClientHandlerType
    ) -> aiohttp.ClientResponse:
        seen.append(request.url)
        return await handler(request)

    client = aiohttp.ClientSession(middlewares=(record,))
    async with AsyncAiohttpSession(client) as session:
        await session.send(credential_request(redirect_server, "/same-origin"))
    assert [url.path for url in seen] == ["/same-origin", "/final"]


def get_slow(timeout: float | None) -> HttpMethod[Response]:
    return (yield EmptyRequest(path=["slow"], method="GET", timeout=timeout))


async def test_request_timeout_raises_request_timeout_error(
    server: TestServer,
) -> None:
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        with pytest.raises(SupabaseRequestTimeoutError) as error:
            await AsyncHttpIO(session).communicate(
                base_url(server), Headers.empty(), get_slow(0.05)
            )
    assert isinstance(error.value.__cause__, TimeoutError)
    assert error.value.request.timeout == 0.05


async def test_session_timeout_raises_request_timeout_error(
    server: TestServer,
) -> None:
    client = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=0.05))
    async with AsyncAiohttpSession(client) as session:
        with pytest.raises(SupabaseRequestTimeoutError):
            await AsyncHttpIO(session).communicate(
                base_url(server), Headers.empty(), get_slow(None)
            )


async def test_error_status_is_returned_on_a_session_that_raises(
    server: TestServer,
) -> None:
    client = aiohttp.ClientSession(raise_for_status=True)
    async with AsyncAiohttpSession(client) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.empty(), get_missing()
        )
    assert response.status_code == 404
    assert response.content == b"missing"


async def test_connection_failure_raises_transport_error(server: TestServer) -> None:
    unreachable = server.make_url("/api").with_port(1)
    async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
        with pytest.raises(SupabaseTransportError) as error:
            await AsyncHttpIO(session).communicate(
                unreachable, Headers.empty(), get_missing()
            )
    assert not isinstance(error.value, SupabaseRequestTimeoutError)
    assert isinstance(error.value.__cause__, aiohttp.ClientConnectorError)
    assert str(error.value) == f"GET {unreachable}/missing failed"
    assert error.value.request.method == "GET"


async def test_request_timeout_overrides_session_read_timeout(
    server: TestServer,
) -> None:
    client = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(sock_read=0.05))
    async with AsyncAiohttpSession(client) as session:
        response = await AsyncHttpIO(session, request_timeout=5).communicate(
            base_url(server), Headers.empty(), get_slow(None)
        )
    assert response.status_code == 200


async def test_request_timeout_keeps_session_total() -> None:
    client = aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30, ceil_threshold=2)
    )
    async with AsyncAiohttpSession(client) as session:
        assert session._timeout(None, 30) == client.timeout
        assert session._timeout(4, 30) == aiohttp.ClientTimeout(
            total=30, connect=4, sock_connect=4, sock_read=4, ceil_threshold=2
        )


@pytest.mark.parametrize("owns_client", [True, False])
async def test_session_closes_the_client_it_owns(owns_client: bool) -> None:
    client = aiohttp.ClientSession()
    async with AsyncAiohttpSession(client=client, owns_client=owns_client):
        pass
    assert client.closed is owns_client
    await client.close()


INSTRUMENTED_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
INSTRUMENTED_TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
NO_RETRY = RetryPolicy(max_retries=0)


def instrumented_session() -> aiohttp.ClientSession:
    """A session with a stand-in for OpenTelemetry's aiohttp instrumentation,
    which replaces the `traceparent` in a trace config hook."""

    async def on_request_start(
        session: aiohttp.ClientSession,
        context: object,
        params: aiohttp.TraceRequestStartParams,
    ) -> None:
        params.headers["traceparent"] = INSTRUMENTED_TRACEPARENT

    trace_config = aiohttp.TraceConfig()
    trace_config.on_request_start.append(on_request_start)
    return aiohttp.ClientSession(trace_configs=[trace_config])


def get_items() -> HttpMethod[Response]:
    return (yield EmptyRequest(path=["items"], method="GET"))


async def test_reports_the_traceparent_it_sent(server: TestServer) -> None:
    async with AsyncAiohttpSession(instrumented_session()) as session:
        response = await AsyncHttpIO(session).communicate(
            base_url(server), Headers.empty(), get_items()
        )
    assert response.request.headers.get("traceparent") == INSTRUMENTED_TRACEPARENT


async def test_stream_reports_the_traceparent_it_sent(server: TestServer) -> None:
    request = Request(
        url=server.make_url("/api/items"),
        method="GET",
        headers=Headers.empty(),
        content=None,
        delay=None,
    )
    async with (
        AsyncAiohttpSession(instrumented_session()) as session,
        session.stream(request) as response,
    ):
        assert response.request.headers.get("traceparent") == INSTRUMENTED_TRACEPARENT


async def test_transport_error_has_the_trace_id_it_sent(server: TestServer) -> None:
    unreachable = server.make_url("/api").with_port(1)
    async with AsyncAiohttpSession(instrumented_session()) as session:
        with pytest.raises(SupabaseTransportError) as error:
            await AsyncHttpIO(session, retry=NO_RETRY).communicate(
                unreachable, Headers.empty(), get_items()
            )
    assert error.value.trace_id == INSTRUMENTED_TRACE_ID
