import re

import pytest
from supabase_utils.http._tracing import (
    TracePropagator,
    is_trace_host,
    new_trace_id,
    originated_traceparent,
    trace_id_of,
    trace_request,
    with_sent_trace,
)
from supabase_utils.http.errors import SupabaseAPIError, SupabaseTransportError
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import AsyncHttpIO, HttpMethod, SyncHttpIO
from supabase_utils.http.request import EmptyRequest, Request, Response
from supabase_utils.http.retry import RetryPolicy
from yarl import URL

from .test_io import AsyncFakeSession, FakeSession, Responder

BASE_URL = URL("https://project.supabase.co/rest/v1")
DEFAULT_HEADERS = Headers.from_mapping({"apikey": "key"})
ORIGINATED = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-00")


def get_items() -> HttpMethod[int]:
    response = yield EmptyRequest(path=["items"], method="GET")
    return response.status_code


def get_items_twice() -> HttpMethod[None]:
    yield EmptyRequest(path=["items"], method="GET")
    yield EmptyRequest(path=["items"], method="GET")


def get_items_with(headers: Headers) -> HttpMethod[int]:
    response = yield EmptyRequest(path=["items"], method="GET", headers=headers)
    return response.status_code


def traceparents(session: Responder) -> list[tuple[str, str]]:
    parts = []
    for request in session.requests:
        match = ORIGINATED.fullmatch(request.headers["traceparent"])
        assert match is not None
        parts.append((match[1], match[2]))
    return parts


def make_request(url: str, headers: Headers | None = None) -> Request:
    return Request(
        url=URL(url),
        method="GET",
        headers=headers or Headers.empty(),
        content=None,
        delay=None,
    )


def test_a_request_gets_an_unsampled_traceparent() -> None:
    session = FakeSession([200])
    SyncHttpIO(session).communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    [(trace_id, parent_id)] = traceparents(session)
    assert trace_id.strip("0")
    assert parent_id.strip("0")
    assert "tracestate" not in session.requests[0].headers
    assert "baggage" not in session.requests[0].headers


async def test_an_async_request_gets_an_unsampled_traceparent() -> None:
    session = AsyncFakeSession([200])
    await AsyncHttpIO(session).communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    assert len(traceparents(session)) == 1


def test_each_request_of_a_call_gets_a_trace_of_its_own() -> None:
    session = FakeSession([200, 200])
    SyncHttpIO(session).communicate(BASE_URL, DEFAULT_HEADERS, get_items_twice())
    first, second = traceparents(session)
    assert first[0] != second[0]


def test_retries_share_the_trace_id_with_a_parent_id_of_their_own(
    sync_sleeps: list[float],
) -> None:
    session = FakeSession([503, 503, 200])
    SyncHttpIO(session).communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    attempts = traceparents(session)
    assert len({trace_id for trace_id, _ in attempts}) == 1
    assert len({parent_id for _, parent_id in attempts}) == 3


async def test_async_retries_share_the_trace_id(async_sleeps: list[float]) -> None:
    session = AsyncFakeSession([SupabaseTransportError, 200])
    await AsyncHttpIO(session).communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    first, second = traceparents(session)
    assert first[0] == second[0]
    assert first[1] != second[1]


def test_streamed_retries_share_the_trace_id(sync_sleeps: list[float]) -> None:
    session = FakeSession([503, 200])
    executor = SyncHttpIO(session)
    with executor.stream(
        BASE_URL, DEFAULT_HEADERS, EmptyRequest(path=["items"], method="GET")
    ) as response:
        assert response.status_code == 200
    first, second = traceparents(session)
    assert first[0] == second[0]
    assert first[1] != second[1]


async def test_received_retries_share_the_trace_id(async_sleeps: list[float]) -> None:
    session = AsyncFakeSession([503, 200])
    await AsyncHttpIO(session).receive(
        BASE_URL,
        DEFAULT_HEADERS,
        EmptyRequest(path=["items"], method="GET"),
        lambda streamed: streamed.body,
    )
    first, second = traceparents(session)
    assert first[0] == second[0]
    assert first[1] != second[1]


@pytest.mark.parametrize("name", ["traceparent", "TraceParent"])
def test_a_traceparent_of_the_request_is_kept(
    name: str, sync_sleeps: list[float]
) -> None:
    traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    session = FakeSession([503, 200])
    SyncHttpIO(session).communicate(
        BASE_URL,
        DEFAULT_HEADERS,
        get_items_with(Headers.from_mapping({name: traceparent})),
    )
    assert [r.headers["traceparent"] for r in session.requests] == [traceparent] * 2


def test_a_traceparent_of_the_default_headers_is_kept() -> None:
    traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    session = FakeSession([200])
    SyncHttpIO(session).communicate(
        BASE_URL,
        DEFAULT_HEADERS.override("traceparent", traceparent),
        get_items(),
    )
    assert session.requests[0].headers["traceparent"] == traceparent


def test_no_trace_is_originated_when_turned_off(sync_sleeps: list[float]) -> None:
    session = FakeSession([503, 200])
    SyncHttpIO(session, originate_traces=False).communicate(
        BASE_URL, DEFAULT_HEADERS, get_items()
    )
    assert all("traceparent" not in r.headers for r in session.requests)


def test_no_trace_is_originated_for_another_host() -> None:
    session = FakeSession([200])
    SyncHttpIO(session).communicate(
        BASE_URL, DEFAULT_HEADERS, get_items_from("https://third-party.example/x")
    )
    assert "traceparent" not in session.requests[0].headers


def get_items_from(url: str) -> HttpMethod[int]:
    response = yield AbsoluteRequest(URL(url))
    return response.status_code


class AbsoluteRequest:
    def __init__(self, url: URL) -> None:
        self.url = url

    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        return make_request(str(self.url), default_headers)


@pytest.mark.parametrize(
    "host",
    [
        "project.supabase.co",
        "other.supabase.co",
        "project.supabase.in",
        "custom.example.com",
        "localhost",
        "127.0.0.1",
        "::1",
    ],
)
def test_trace_hosts(host: str) -> None:
    assert is_trace_host(host, "custom.example.com")


@pytest.mark.parametrize(
    "host", [None, "", "supabase.co.evil.example", "evilsupabase.co", "example.com"]
)
def test_other_hosts_get_no_trace(host: str | None) -> None:
    assert not is_trace_host(host, "custom.example.com")


def test_ids_are_never_all_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    drawn = iter(["0" * 32, "ab" * 16])

    def token_hex(length: int) -> str:
        return next(drawn)

    monkeypatch.setattr("supabase_utils.http._tracing.secrets.token_hex", token_hex)
    assert new_trace_id() == "ab" * 16


def test_originated_traceparent_has_the_trace_id() -> None:
    traceparent = originated_traceparent("ab" * 16)
    assert trace_id_of(Headers.from_mapping({"traceparent": traceparent})) == (
        "ab" * 16
    )


def test_trace_request_returns_the_originated_trace_id() -> None:
    request, trace_id = trace_request(
        make_request("https://project.supabase.co/x"),
        BASE_URL,
        propagator=None,
        originate=True,
    )
    assert trace_id is not None
    assert trace_id_of(request.headers) == trace_id


@pytest.mark.parametrize(
    "traceparent",
    [
        "",
        "garbage",
        "00-00000000000000000000000000000000-b7ad6b7169203331-01",
        "00-0af7651916cd43dd8448eb211c80319c-0000000000000000-01",
        "00-0AF7651916CD43DD8448EB211C80319C-b7ad6b7169203331-01",
        "ff-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
        "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01-extra",
    ],
)
def test_trace_id_of_an_invalid_traceparent(traceparent: str) -> None:
    assert trace_id_of(Headers.from_mapping({"traceparent": traceparent})) is None


def test_trace_id_of_a_later_version_with_more_fields() -> None:
    traceparent = "01-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01-extra"
    assert trace_id_of(Headers.from_mapping({"traceparent": traceparent})) == (
        "0af7651916cd43dd8448eb211c80319c"
    )


def test_api_error_has_the_trace_id_of_its_request() -> None:
    request, trace_id = trace_request(
        make_request("https://project.supabase.co/x"),
        BASE_URL,
        propagator=None,
        originate=True,
    )
    response = Response(
        headers=Headers.empty(), content=b"", status_code=500, request=request
    )
    error = SupabaseAPIError("failed", status_code=500, response=response)
    assert error.trace_id == trace_id


def test_api_error_without_a_response_has_no_trace_id() -> None:
    assert SupabaseAPIError("failed", status_code=400).trace_id is None


def test_transport_error_has_the_trace_id_shared_by_the_attempts(
    sync_sleeps: list[float],
) -> None:
    session = FakeSession([SupabaseTransportError, SupabaseTransportError])
    with pytest.raises(SupabaseTransportError) as caught:
        SyncHttpIO(session, retry=RetryPolicy(max_retries=1)).communicate(
            BASE_URL, DEFAULT_HEADERS, get_items()
        )
    [(trace_id, _), _] = traceparents(session)
    assert caught.value.trace_id == trace_id


def test_transport_error_without_a_traceparent_has_no_trace_id() -> None:
    error = SupabaseTransportError(make_request("https://project.supabase.co/x"))
    assert error.trace_id is None


ACTIVE = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


def active_trace(carrier: dict[str, str]) -> None:
    carrier.update({"traceparent": ACTIVE, "tracestate": "vendor=value"})


def no_active_trace(carrier: dict[str, str]) -> None:
    pass


def test_the_active_trace_is_forwarded_instead_of_originated() -> None:
    session = FakeSession([200])
    executor = SyncHttpIO(session)
    executor.trace_propagator = TracePropagator(inject=active_trace)
    executor.communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    assert session.requests[0].headers["traceparent"] == ACTIVE
    assert session.requests[0].headers["tracestate"] == "vendor=value"


def test_retries_keep_the_parent_id_of_a_forwarded_trace(
    sync_sleeps: list[float],
) -> None:
    session = FakeSession([503, 200])
    executor = SyncHttpIO(session)
    executor.trace_propagator = TracePropagator(inject=active_trace)
    executor.communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    assert [request.headers["traceparent"] for request in session.requests] == [
        ACTIVE,
        ACTIVE,
    ]


async def test_an_async_request_forwards_the_active_trace() -> None:
    session = AsyncFakeSession([200])
    executor = AsyncHttpIO(session)
    executor.trace_propagator = TracePropagator(inject=active_trace)
    await executor.communicate(BASE_URL, DEFAULT_HEADERS, get_items())
    assert session.requests[0].headers["traceparent"] == ACTIVE


def test_a_trace_is_originated_without_an_active_trace() -> None:
    request, trace_id = trace_request(
        make_request("https://project.supabase.co/rest/v1/items"),
        BASE_URL,
        propagator=TracePropagator(inject=no_active_trace),
        originate=True,
    )
    assert trace_id is not None
    assert trace_id_of(request.headers) == trace_id


def test_an_invalid_active_traceparent_suppresses_origination(
    caplog: pytest.LogCaptureFixture,
) -> None:
    propagator = TracePropagator(
        inject=lambda carrier: carrier.update(
            {"traceparent": "00-00000000000000000000000000000000-b7ad6b7169203331-01"}
        )
    )
    for _ in range(2):
        request, trace_id = trace_request(
            make_request("https://project.supabase.co/rest/v1/items"),
            BASE_URL,
            propagator=propagator,
            originate=True,
        )
        assert trace_id is None
        assert "traceparent" not in request.headers
    assert len(caplog.records) == 1


def test_the_active_trace_is_not_forwarded_to_another_host() -> None:
    request, trace_id = trace_request(
        make_request("https://attacker.example/upload"),
        BASE_URL,
        propagator=TracePropagator(inject=active_trace),
        originate=True,
    )
    assert trace_id is None
    assert "traceparent" not in request.headers


@pytest.mark.parametrize("sampled", [True, False])
def test_an_unsampled_active_trace_sends_only_its_traceparent(sampled: bool) -> None:
    traceparent = ACTIVE[:-2] + ("01" if sampled else "00")
    propagator = TracePropagator(
        inject=lambda carrier: carrier.update(
            {"traceparent": traceparent, "tracestate": "v=1", "baggage": "k=v"}
        )
    )
    request, _ = trace_request(
        make_request("https://project.supabase.co/rest/v1/items"),
        BASE_URL,
        propagator=propagator,
        originate=True,
    )
    assert ("tracestate" in request.headers) is sampled
    assert ("baggage" in request.headers) is sampled


def make_traced_request() -> Request:
    return Request(
        url=BASE_URL,
        method="GET",
        headers=Headers.from_mapping(
            {"apikey": "key", "traceparent": f"00-{'a' * 32}-{'b' * 16}-00"}
        ),
        content=None,
        delay=None,
    )


def test_with_sent_trace_keeps_a_request_sent_as_it_is() -> None:
    request = make_traced_request()
    sent = {"apikey": "key", "traceparent": f"00-{'a' * 32}-{'b' * 16}-00"}
    assert with_sent_trace(request, sent) is request


def test_with_sent_trace_takes_the_trace_headers_that_were_sent() -> None:
    sent = {
        "apikey": "other",
        "traceparent": f"00-{'c' * 32}-{'d' * 16}-01",
        "tracestate": "vendor=value",
    }
    request = with_sent_trace(make_traced_request(), sent)
    assert request.headers.get("traceparent") == sent["traceparent"]
    assert request.headers.get("tracestate") == "vendor=value"
    assert request.headers.get("apikey") == "key"
