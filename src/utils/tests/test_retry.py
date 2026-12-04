from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import pytest
from supabase_utils.http import retry
from supabase_utils.http.errors import (
    SupabaseRequestTimeoutError,
    SupabaseTransportError,
)
from supabase_utils.http.headers import Headers
from supabase_utils.http.request import HTTPRequestMethod, Request, Response
from supabase_utils.http.retry import (
    DEFAULT_RETRYABLE_METHODS,
    DEFAULT_RETRYABLE_STATUSES,
    DatabaseRetry,
    RetryPolicy,
    StorageRetry,
    _retry_after,
    _retry_rule_for,
)
from yarl import URL

NO_JITTER = RetryPolicy(jitter=0)


def make_request(
    method: HTTPRequestMethod = "GET", retry: RetryPolicy | bool | None = None
) -> Request:
    return Request(
        url=URL("https://example.com/items"),
        method=method,
        headers=Headers.empty(),
        content=None,
        delay=None,
        retry=retry,
    )


def make_response(status: int, headers: dict[str, str] | None = None) -> Response:
    return Response(
        headers=Headers.from_mapping(headers or {}),
        content=b"",
        status_code=status,
        request=make_request(),
    )


def http_date(delta: timedelta) -> str:
    return format_datetime(datetime.now(UTC) + delta, usegmt=True)


@pytest.fixture
def upper_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes `random.uniform` return the upper end of its range."""

    def upper_bound(low: float, high: float) -> float:
        return high

    monkeypatch.setattr(retry, "random", SimpleNamespace(uniform=upper_bound))


@pytest.fixture
def random_draw(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The values `random.random()` returns in `backoff`, consumed in order."""
    draws: list[float] = []
    monkeypatch.setattr(retry, "random", SimpleNamespace(random=lambda: draws.pop(0)))
    return draws


def test_defaults() -> None:
    policy = RetryPolicy()
    assert policy.max_retries == 3
    assert policy.base_delay == 0.5
    assert policy.max_delay == 30
    assert policy.jitter == 0.5
    assert policy.retryable_statuses == DEFAULT_RETRYABLE_STATUSES
    assert policy.retryable_methods == DEFAULT_RETRYABLE_METHODS
    assert policy.retry_network_errors is True
    assert policy.timeout is None
    assert 429 in DEFAULT_RETRYABLE_STATUSES
    assert 500 not in DEFAULT_RETRYABLE_STATUSES
    assert set(DEFAULT_RETRYABLE_METHODS) == {"GET", "HEAD"}


def test_sets_are_frozen_and_the_policy_hashable() -> None:
    policy = RetryPolicy(retryable_statuses={503}, retryable_methods={"GET", "POST"})
    assert policy.retryable_statuses == frozenset({503})
    assert isinstance(policy.retryable_statuses, frozenset)
    assert isinstance(policy.retryable_methods, frozenset)
    assert hash(policy) == hash(
        RetryPolicy(retryable_statuses={503}, retryable_methods={"POST", "GET"})
    )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_retries": -1}, "max_retries must be a non-negative integer"),
        ({"max_retries": 2.5}, "max_retries must be a non-negative integer"),
        ({"max_retries": True}, "max_retries must be a non-negative integer"),
        ({"max_retries": float("nan")}, "max_retries must be a non-negative integer"),
        ({"max_retries": float("inf")}, "max_retries must be a non-negative integer"),
        ({"base_delay": -1}, "base_delay must be a non-negative number"),
        ({"base_delay": float("nan")}, "base_delay must be a non-negative number"),
        ({"base_delay": float("inf")}, "base_delay must be a non-negative number"),
        ({"max_delay": 0.1}, "max_delay must be a number of seconds of at least"),
        ({"max_delay": float("nan")}, "max_delay must be a number of seconds"),
        ({"max_delay": float("inf")}, "max_delay must be a number of seconds"),
        ({"jitter": -0.1}, "jitter must be between 0 and 1"),
        ({"jitter": 1.1}, "jitter must be between 0 and 1"),
        ({"jitter": float("nan")}, "jitter must be between 0 and 1"),
        ({"timeout": -1}, "timeout must be a non-negative number"),
        ({"timeout": float("nan")}, "timeout must be a non-negative number"),
        ({"timeout": float("inf")}, "timeout must be a non-negative number"),
    ],
)
def test_invalid_options_are_rejected(kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RetryPolicy(**kwargs)


def test_retryable_methods_are_upper_cased() -> None:
    methods: Any = {"get", "Post"}
    assert RetryPolicy(retryable_methods=methods).retryable_methods == {"GET", "POST"}


def test_unknown_retryable_methods_are_rejected() -> None:
    methods: Any = {"GET", "OPTIONS", "TRACE"}
    with pytest.raises(ValueError, match=r"not \['OPTIONS', 'TRACE'\]"):
        RetryPolicy(retryable_methods=methods)


def test_zero_delays_are_allowed() -> None:
    policy = RetryPolicy(base_delay=0, max_delay=0)
    assert policy.backoff(1) == 0
    assert policy.backoff(5) == 0


@pytest.mark.parametrize(
    ("retry", "seconds"),
    [(1, 0.5), (2, 1), (3, 2), (4, 4), (6, 16), (7, 30), (100, 30), (10_000, 30)],
)
def test_backoff_doubles_from_the_base_delay_up_to_the_cap(
    retry: int, seconds: float
) -> None:
    assert NO_JITTER.backoff(retry) == seconds


def test_backoff_rejects_a_retry_below_one() -> None:
    with pytest.raises(ValueError, match="retry must be a positive integer"):
        NO_JITTER.backoff(0)


def test_backoff_shortens_the_delay_by_up_to_the_jitter_fraction(
    random_draw: list[float],
) -> None:
    random_draw.extend([0.0, 1.0, 0.5])
    policy = RetryPolicy(jitter=0.5)
    assert policy.backoff(1) == 0.5
    assert policy.backoff(1) == 0.25
    assert policy.backoff(1) == 0.375


def test_backoff_jitter_stays_within_the_delay() -> None:
    policy = RetryPolicy(jitter=1)
    delays = [policy.backoff(3) for _ in range(200)]
    assert all(0 <= delay <= 2 for delay in delays)
    assert len(set(delays)) > 1


@pytest.mark.parametrize(
    ("value", "seconds"),
    [("5", 5.0), (" 7 ", 7.0), ("120", 120.0)],
)
def test_retry_after_in_seconds(value: str, seconds: float) -> None:
    assert _retry_after(Headers.from_mapping({"Retry-After": value})) == seconds


def test_retry_after_as_a_date_in_the_future() -> None:
    headers = Headers.from_mapping({"Retry-After": http_date(timedelta(seconds=10))})
    seconds = _retry_after(headers)
    assert seconds is not None
    assert 8 < seconds <= 10


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "-3",
        "+3",
        "1.5",
        "1_0",
        "\u00b2",
        "soon",
        "",
        "Mon, 32 Foo 2026 00:00:00 GMT",
    ],
)
def test_unusable_retry_after_is_ignored(value: str) -> None:
    assert _retry_after(Headers.from_mapping({"Retry-After": value})) is None


def test_retry_after_in_the_past_is_ignored() -> None:
    headers = Headers.from_mapping({"Retry-After": http_date(timedelta(seconds=-10))})
    assert _retry_after(headers) is None


def test_missing_retry_after() -> None:
    assert _retry_after(Headers.empty()) is None


@pytest.mark.parametrize("status", sorted(DEFAULT_RETRYABLE_STATUSES))
def test_delay_backs_off_after_a_retryable_status(status: int) -> None:
    assert NO_JITTER.delay(make_response(status), 0) == 0.5
    assert NO_JITTER.delay(make_response(status), 1) == 1
    assert NO_JITTER.delay(make_response(status), 2) == 2


@pytest.mark.parametrize("status", [200, 204, 400, 401, 404, 409, 500, 501])
def test_delay_is_none_for_other_statuses(status: int) -> None:
    assert NO_JITTER.delay(make_response(status), 0) is None


def test_delay_is_none_once_the_retries_are_used_up() -> None:
    assert NO_JITTER.delay(make_response(503), 3) is None
    assert RetryPolicy(max_retries=0).delay(make_response(503), 0) is None
    assert RetryPolicy(max_retries=1, jitter=0).delay(make_response(503), 0) == 0.5
    assert RetryPolicy(max_retries=1).delay(make_response(503), 1) is None


def test_delay_honors_retry_after_without_jitter(random_draw: list[float]) -> None:
    response = make_response(429, {"Retry-After": "3"})
    assert RetryPolicy().delay(response, 0) == 3
    assert random_draw == []


def test_delay_honors_a_retry_after_date() -> None:
    response = make_response(503, {"Retry-After": http_date(timedelta(seconds=20))})
    seconds = RetryPolicy().delay(response, 0)
    assert seconds is not None
    assert 18 < seconds <= 20


def test_delay_is_none_when_retry_after_exceeds_the_max_delay() -> None:
    assert RetryPolicy().delay(make_response(429, {"Retry-After": "31"}), 0) is None
    assert RetryPolicy().delay(make_response(429, {"Retry-After": "30"}), 0) == 30
    assert (
        RetryPolicy(max_delay=60).delay(make_response(429, {"Retry-After": "31"}), 0)
        == 31
    )


def test_wait_backs_off_whatever_the_outcome() -> None:
    assert NO_JITTER.wait(0) == 0.5
    assert NO_JITTER.wait(2) == 2
    assert NO_JITTER.wait(3) is None


def test_wait_is_none_when_the_backoff_would_end_after_the_timeout() -> None:
    policy = RetryPolicy(jitter=0, timeout=2)
    assert policy.wait(0, elapsed=1.5) == 0.5
    assert policy.wait(0, elapsed=1.6) is None
    assert policy.wait(1, elapsed=1) == 1
    assert policy.wait(2, elapsed=0) == 2
    assert policy.wait(2, elapsed=0.1) is None


def test_the_timeout_is_judged_on_the_backoff_before_its_jitter(
    random_draw: list[float],
) -> None:
    random_draw.append(1.0)
    policy = RetryPolicy(jitter=1, timeout=1)
    assert policy.wait(0, elapsed=0.4) == 0
    assert policy.wait(0, elapsed=0.6) is None


def test_delay_is_none_once_the_timeout_is_reached() -> None:
    policy = RetryPolicy(jitter=0, timeout=10)
    assert policy.delay(make_response(503), 0, elapsed=9) == 0.5
    assert policy.delay(make_response(503), 0, elapsed=10) is None
    assert policy.delay(SupabaseTransportError(make_request()), 0, elapsed=10) is None


def test_delay_is_none_when_retry_after_would_end_after_the_timeout() -> None:
    policy = RetryPolicy(timeout=10)
    response = make_response(429, {"Retry-After": "5"})
    assert policy.delay(response, 0, elapsed=5) == 5
    assert policy.delay(response, 0, elapsed=6) is None


def test_delay_ignores_retry_after_on_a_status_that_is_not_retried() -> None:
    assert RetryPolicy().delay(make_response(400, {"Retry-After": "1"}), 0) is None


def test_delay_backs_off_after_an_unusable_retry_after() -> None:
    assert NO_JITTER.delay(make_response(503, {"Retry-After": "0"}), 0) == 0.5


@pytest.mark.parametrize(
    "error",
    [
        SupabaseTransportError(make_request()),
        SupabaseRequestTimeoutError(make_request()),
    ],
)
def test_delay_backs_off_after_a_network_error(error: SupabaseTransportError) -> None:
    assert NO_JITTER.delay(error, 0) == 0.5
    assert NO_JITTER.delay(error, 2) == 2
    assert NO_JITTER.delay(error, 3) is None


def test_delay_is_none_for_a_network_error_when_those_are_not_retried() -> None:
    policy = RetryPolicy(retry_network_errors=False)
    assert policy.delay(SupabaseTransportError(make_request()), 0) is None
    assert policy.delay(make_response(503), 0) is not None


def test_custom_statuses_replace_the_defaults() -> None:
    policy = RetryPolicy(retryable_statuses={500}, jitter=0)
    assert policy.delay(make_response(500), 0) == 0.5
    assert policy.delay(make_response(503), 0) is None


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_retry_rule_for_retries_idempotent_requests_by_default(
    method: HTTPRequestMethod,
) -> None:
    assert _retry_rule_for(make_request(method), NO_JITTER) is NO_JITTER


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_retry_rule_for_leaves_other_requests_alone_by_default(
    method: HTTPRequestMethod,
) -> None:
    assert _retry_rule_for(make_request(method), NO_JITTER) is None


def test_retry_rule_for_true_retries_the_request_whatever_its_method() -> None:
    assert _retry_rule_for(make_request("POST", retry=True), NO_JITTER) is NO_JITTER


def test_retry_rule_for_false_never_retries_the_request() -> None:
    assert _retry_rule_for(make_request("GET", retry=False), NO_JITTER) is None


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_retry_rule_for_uses_the_policy_of_the_request_whatever_its_method(
    method: HTTPRequestMethod,
) -> None:
    own = RetryPolicy(max_retries=1)
    assert _retry_rule_for(make_request(method, retry=own), NO_JITTER) is own


def test_retry_rule_for_uses_the_methods_of_the_default_policy() -> None:
    uploads = RetryPolicy(retryable_methods={"GET", "HEAD", "PUT"})
    assert _retry_rule_for(make_request("PUT"), uploads) is uploads
    assert _retry_rule_for(make_request("POST"), uploads) is None


def test_retry_rule_for_never_retries_a_body_that_cannot_be_sent_again() -> None:
    request = make_request()
    request.content = iter([b"chunk"])
    assert _retry_rule_for(request, NO_JITTER) is None
    assert _retry_rule_for(request, DatabaseRetry()) is None
    assert _retry_rule_for(request, StorageRetry()) is None


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_database_retries_reads(method: HTTPRequestMethod) -> None:
    rule = DatabaseRetry()
    assert rule.for_request(make_request(method)) is rule
    assert rule.for_request(make_request(method, retry=True)) is rule
    assert rule.for_request(make_request(method, retry=False)) is None


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("retry", [None, True])
def test_database_never_retries_a_write(
    method: HTTPRequestMethod, retry: bool | None
) -> None:
    assert DatabaseRetry().for_request(make_request(method, retry=retry)) is None


def test_database_retry_of_a_request_overrides_the_client() -> None:
    disabled = DatabaseRetry(enabled=False)
    assert disabled.for_request(make_request("GET")) is None
    assert disabled.for_request(make_request("GET", retry=True)) is disabled


def test_database_takes_only_true_on_a_request_as_on() -> None:
    request = make_request("GET", retry=RetryPolicy(max_retries=0))
    assert DatabaseRetry().for_request(request) is None
    assert StorageRetry().for_request(request) is None


@pytest.mark.parametrize("enabled", [None, 1, RetryPolicy()])
def test_database_switch_must_be_a_bool(enabled: Any) -> None:
    with pytest.raises(TypeError, match="retry must be True or False"):
        DatabaseRetry(enabled=enabled)


@pytest.mark.usefixtures("upper_bound")
def test_database_backs_off_with_full_jitter_from_one_second() -> None:
    rule = DatabaseRetry()
    assert rule.max_retries == 3
    assert [rule.delay(make_response(503), retries) for retries in range(4)] == [
        1,
        2,
        4,
        None,
    ]
    assert rule.backoff(10) == 30


def test_database_jitter_draws_from_zero_to_the_backoff() -> None:
    delays = [DatabaseRetry().backoff(3) for _ in range(200)]
    assert all(0 <= delay <= 4 for delay in delays)
    assert len(set(delays)) > 1


@pytest.mark.usefixtures("upper_bound")
@pytest.mark.parametrize("status", [503, 520])
def test_database_retries_its_transient_statuses(status: int) -> None:
    assert DatabaseRetry().delay(make_response(status), 0) == 1


@pytest.mark.parametrize("status", [408, 429, 500, 502, 504, 521, 530])
def test_database_returns_every_other_status(status: int) -> None:
    assert DatabaseRetry().delay(make_response(status, {"Retry-After": "1"}), 0) is None


@pytest.mark.usefixtures("upper_bound")
def test_database_retries_a_network_error() -> None:
    assert DatabaseRetry().delay(SupabaseTransportError(make_request()), 0) == 1


def test_database_honors_retry_after_up_to_thirty_seconds() -> None:
    rule = DatabaseRetry()
    assert rule.delay(make_response(503, {"Retry-After": "30"}), 0) == 30
    assert rule.delay(make_response(503, {"Retry-After": "31"}), 0) is None


@pytest.mark.parametrize("method", ["GET", "HEAD"])
def test_storage_retries_reads(method: HTTPRequestMethod) -> None:
    rule = StorageRetry()
    assert rule.for_request(make_request(method)) is rule
    assert rule.for_request(make_request(method, retry=False)) is None


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_storage_retries_a_write_only_when_the_request_says_it_only_reads(
    method: HTTPRequestMethod,
) -> None:
    rule = StorageRetry()
    assert rule.for_request(make_request(method)) is None
    assert rule.for_request(make_request(method, retry=True)) is rule


@pytest.mark.usefixtures("upper_bound")
def test_storage_backs_off_with_full_jitter_from_half_a_second() -> None:
    rule = StorageRetry()
    assert rule.max_retries == 2
    assert [rule.delay(make_response(503), retries) for retries in range(3)] == [
        0.5,
        1,
        None,
    ]
    assert rule.backoff(10) == 20


@pytest.mark.usefixtures("upper_bound")
def test_storage_retries_exclude_the_first_attempt() -> None:
    assert StorageRetry(max_retries=0).delay(make_response(503), 0) is None
    assert StorageRetry().max_retries == 2


@pytest.mark.parametrize("max_retries", [-1, 2.5, True])
def test_storage_rejects_an_invalid_retry_count(max_retries: Any) -> None:
    with pytest.raises(ValueError, match="max_retries must be a non-negative integer"):
        StorageRetry(max_retries=max_retries)


@pytest.mark.usefixtures("upper_bound")
@pytest.mark.parametrize(
    "status", [408, 500, 502, 503, 504, 520, 521, 522, 523, 524, 530]
)
def test_storage_retries_its_transient_statuses(status: int) -> None:
    assert StorageRetry().delay(make_response(status), 0) == 0.5


@pytest.mark.parametrize("status", [400, 401, 404, 409, 501])
def test_storage_returns_every_other_status(status: int) -> None:
    assert StorageRetry().delay(make_response(status), 0) is None


def test_storage_retries_a_rate_limit_only_after_a_usable_retry_after() -> None:
    rule = StorageRetry()
    assert rule.delay(make_response(429), 0) is None
    assert rule.delay(make_response(429, {"Retry-After": "0"}), 0) is None
    assert rule.delay(make_response(429, {"Retry-After": "3"}), 0) == 3


def test_storage_honors_retry_after_up_to_twenty_seconds() -> None:
    rule = StorageRetry()
    assert rule.delay(make_response(503, {"Retry-After": "20"}), 0) == 20
    assert rule.delay(make_response(503, {"Retry-After": "21"}), 0) is None
