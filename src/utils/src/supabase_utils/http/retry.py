from __future__ import annotations

import math
import random
from abc import ABC, abstractmethod
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, ClassVar, Protocol, get_args

from ..types import HTTPRequestMethod
from .body import FileContent
from .errors import SupabaseTransportError

if TYPE_CHECKING:
    from .headers import Headers
    from .request import AsyncStreamedResponse, Request, Response, StreamedResponse

DEFAULT_RETRYABLE_STATUSES: frozenset[int] = frozenset(
    {408, 429, 502, 503, 504, 520, 521, 522, 523, 524, 530}
)
"""The statuses a `RetryPolicy` retries by default: a request timeout, a rate
limit, a gateway error, and the Cloudflare statuses for an edge that could
not reach the project. A 500 is left out, since PostgREST answers a failing
query with it and a retry fails the same way."""

DEFAULT_RETRYABLE_METHODS: frozenset[HTTPRequestMethod] = frozenset({"GET", "HEAD"})
"""The methods a `RetryPolicy` retries by default. GET and HEAD requests are
idempotent for every Supabase service, so a request that may have reached
the service can be sent again."""

_MAX_EXPONENT = 64
_METHODS: frozenset[str] = frozenset(get_args(HTTPRequestMethod))


def _retry_after(headers: Headers) -> float | None:
    """Seconds a `Retry-After` header asks to wait, or None when there is no
    such header or it carries no usable timing.

    The header holds either a number of seconds or an HTTP date. Zero seconds
    and a date that is not in the future are ignored, since waiting nothing
    would make every client that saw the header send again at the same time.
    """
    value = headers.get("Retry-After")
    if value is None:
        return None
    value = value.strip()
    if value.isdecimal():
        seconds = int(value)
        return float(seconds) if seconds > 0 else None
    try:
        date = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=UTC)
    seconds_until = (date - datetime.now(UTC)).total_seconds()
    return seconds_until if seconds_until > 0 else None


@dataclass(frozen=True, kw_only=True)
class RetryPolicy:
    """How the executors retry a request that failed in a way worth repeating.

    A request is retried when its method is in `retryable_methods`, or when
    it was sent with `retry=True` or a policy of its own, and the attempt
    either answered with a status in `retryable_statuses` or failed with a
    `SupabaseTransportError` while `retry_network_errors` is set. The wait
    before a retry is the `Retry-After` the response asked for, up to
    `max_delay`, and otherwise an exponential backoff from `base_delay` with
    jitter. The retries end after `max_retries`, or once the next one would
    start after `timeout`.

    Pass one to the auth or the edge functions client, or to the supabase
    client for both, and `max_retries=0` to not retry at all:

    ```python
    supabase = create_client(
        url,
        key,
        retry=RetryPolicy(max_retries=5),
        functions=FunctionsClientOptions(retry=RetryPolicy(max_retries=0)),
    )
    ```

    The database and storage retry by fixed rules of their own instead, see
    `DatabaseRetry` and `StorageRetry`.
    """

    max_retries: int = 3
    """How many times a request is sent again after its first attempt. 0 sends
    every request exactly once."""

    base_delay: float = 0.5
    """Seconds to wait before the first retry. The wait doubles for every retry
    after it."""

    max_delay: float = 30.0
    """The longest wait between two attempts, in seconds. A response whose
    `Retry-After` asks for a longer wait is not retried, so that a caller is
    not held up for longer than it allowed. Raise it to wait for such a
    response."""

    jitter: float = 0.5
    """The fraction of a backoff wait that is randomized. Each wait is the
    backoff shortened at random by up to this fraction of it, which keeps many
    clients from retrying in lockstep. 0 waits the backoff exactly."""

    retryable_statuses: AbstractSet[int] = DEFAULT_RETRYABLE_STATUSES
    """The response statuses that are retried."""

    retryable_methods: AbstractSet[HTTPRequestMethod] = DEFAULT_RETRYABLE_METHODS
    """The request methods that are retried when the request does not say
    itself whether it is. Add a method only when every request a client sends
    with it is safe to send twice."""

    timeout: float | None = None
    """Seconds after the first attempt was sent past which no retry starts, or
    None to bound the retries only by `max_retries`. A retry whose wait would
    end later is not made, and the time the attempts take counts against it.
    An attempt in flight is never interrupted."""

    retry_network_errors: bool = True
    """Whether a request that failed with a `SupabaseTransportError`, because
    the connection failed or the request timed out, is retried. Such a request
    may have reached the service, which is why only the `retryable_methods`
    are retried. A retried timeout waits the `request_timeout` again."""

    def __post_init__(self) -> None:
        if not (isinstance(self.max_retries, int) and self.max_retries >= 0):
            raise ValueError(
                f"max_retries must be a non-negative integer, not {self.max_retries!r}"
            )
        if not (math.isfinite(self.base_delay) and self.base_delay >= 0):
            raise ValueError(
                "base_delay must be a non-negative number of seconds, "
                f"not {self.base_delay!r}"
            )
        if not (math.isfinite(self.max_delay) and self.max_delay >= self.base_delay):
            raise ValueError(
                f"max_delay must be a number of seconds of at least base_delay, "
                f"not {self.max_delay!r}"
            )
        if self.timeout is not None and not (
            math.isfinite(self.timeout) and self.timeout >= 0
        ):
            raise ValueError(
                "timeout must be a non-negative number of seconds or None, "
                f"not {self.timeout!r}"
            )
        if not 0 <= self.jitter <= 1:
            raise ValueError(f"jitter must be between 0 and 1, not {self.jitter!r}")
        methods = frozenset(method.upper() for method in self.retryable_methods)
        if unknown := methods - _METHODS:
            raise ValueError(
                f"retryable_methods must be HTTP request methods, not {sorted(unknown)}"
            )
        object.__setattr__(
            self, "retryable_statuses", frozenset(self.retryable_statuses)
        )
        object.__setattr__(self, "retryable_methods", methods)

    def _capped(self, retry: int) -> float:
        if retry < 1:
            raise ValueError(f"retry must be a positive integer, not {retry!r}")
        exponent = min(retry - 1, _MAX_EXPONENT)
        return min(self.base_delay * 2.0**exponent, self.max_delay)

    def backoff(self, retry: int) -> float:
        """Seconds to wait before the `retry`-th retry, counted from 1: the
        `base_delay` doubled for every retry before it, capped at `max_delay`
        and shortened at random by up to the `jitter` fraction."""
        return self._capped(retry) * (1 - self.jitter * random.random())

    def _within_timeout(self, wait: float, elapsed: float) -> bool:
        return self.timeout is None or elapsed + wait <= self.timeout

    def wait(self, retries: int, elapsed: float = 0.0) -> float | None:
        """Seconds to wait before the next retry when `retries` retries were
        made before and `elapsed` seconds passed since the first attempt was
        sent, whatever the outcome that asks for it.

        None when `max_retries` is used up, or when the backoff, before its
        jitter, would end after `timeout`.
        """
        if retries >= self.max_retries:
            return None
        if not self._within_timeout(self._capped(retries + 1), elapsed):
            return None
        return self.backoff(retries + 1)

    def delay(
        self,
        outcome: Response
        | StreamedResponse
        | AsyncStreamedResponse
        | SupabaseTransportError,
        retries: int,
        elapsed: float = 0.0,
    ) -> float | None:
        """Seconds to wait before sending a request again after `outcome`, the
        response it got or the transport error that failed it, when `retries`
        retries were made before and `elapsed` seconds passed since the first
        attempt was sent.

        None when the request is not sent again: the retries are used up, the
        next one would start after `timeout`, the outcome is not one this
        policy retries, or the response asks with `Retry-After` for a wait
        longer than `max_delay`.
        """
        if isinstance(outcome, SupabaseTransportError):
            return self.wait(retries, elapsed) if self.retry_network_errors else None
        if outcome.status_code not in self.retryable_statuses:
            return None
        requested = _retry_after(outcome.headers)
        if requested is None:
            return self.wait(retries, elapsed)
        if (
            retries >= self.max_retries
            or requested > self.max_delay
            or not self._within_timeout(requested, elapsed)
        ):
            return None
        return requested

    def for_request(self, request: Request) -> RetryPolicy | None:
        """The policy that retries `request`, or None when it is never retried.

        `request.retry` decides: None leaves it to this policy, which retries
        the request when its method is one of its `retryable_methods`. True
        retries it with this policy whatever its method, False never retries
        it, and a `RetryPolicy` retries it with that policy whatever its
        method.
        """
        if request.retry is None:
            return self if request.method in self.retryable_methods else None
        if request.retry is False:
            return None
        return self if request.retry is True else request.retry


def _is_replayable(request: Request) -> bool:
    """Whether the body of `request` can be sent again, for a retry."""
    content = request.content
    if content is None or isinstance(content, bytes):
        return True
    return isinstance(content, FileContent) and content.replayable


class RetryRule(Protocol):
    """Decides which requests an executor sends again, and how long it waits
    before each retry."""

    @property
    def max_retries(self) -> int:
        """How many times a request is sent again after its first attempt."""
        ...

    def for_request(self, request: Request) -> RetryRule | None:
        """The rule that retries `request`, or None when it is never retried."""
        ...

    def backoff(self, retry: int) -> float:
        """Seconds to wait before the `retry`-th retry, counted from 1."""
        ...

    def delay(
        self,
        outcome: Response
        | StreamedResponse
        | AsyncStreamedResponse
        | SupabaseTransportError,
        retries: int,
        elapsed: float = 0.0,
    ) -> float | None:
        """Seconds to wait before sending a request again after `outcome`,
        when `retries` retries were made before and `elapsed` seconds passed
        since the first attempt was sent, or None when it is not sent
        again."""
        ...


def _retry_rule_for(request: Request, rule: RetryRule) -> RetryRule | None:
    """The rule that retries `request` on an executor with `rule`, or None
    when it is never retried. A request whose body is streamed from an
    iterator is never retried, since its body cannot be sent again."""
    if not _is_replayable(request):
        return None
    return rule.for_request(request)


def validate_retry_switch(enabled: bool) -> None:
    if not isinstance(enabled, bool):
        raise TypeError(f"retry must be True or False, not {enabled!r}")


def validate_max_attempts(max_attempts: int) -> None:
    if not (
        isinstance(max_attempts, int)
        and not isinstance(max_attempts, bool)
        and max_attempts >= 1
    ):
        raise ValueError(
            f"max_attempts must be a positive integer, not {max_attempts!r}"
        )


_READ_METHODS: frozenset[HTTPRequestMethod] = frozenset({"GET", "HEAD"})


class _FixedRetry(ABC):
    """A retry rule that the caller cannot tune, as a service specifies it.

    A retry waits the `Retry-After` of the response, up to `_MAX_DELAY`, and
    otherwise a random duration from 0 to the backoff, which starts at
    `_BASE_DELAY` and doubles for every retry, up to `_MAX_DELAY`.
    """

    _BASE_DELAY: ClassVar[float]
    _MAX_DELAY: ClassVar[float]
    _STATUSES: ClassVar[frozenset[int]]
    _STATUSES_NEEDING_RETRY_AFTER: ClassVar[frozenset[int]] = frozenset()

    @property
    @abstractmethod
    def max_retries(self) -> int: ...

    def backoff(self, retry: int) -> float:
        """Seconds to wait before the `retry`-th retry, counted from 1: a
        random duration from 0 to the base delay doubled for every retry
        before it, capped at the maximum delay."""
        if retry < 1:
            raise ValueError(f"retry must be a positive integer, not {retry!r}")
        exponent = min(retry - 1, _MAX_EXPONENT)
        return random.uniform(0, min(self._BASE_DELAY * 2.0**exponent, self._MAX_DELAY))

    def delay(
        self,
        outcome: Response
        | StreamedResponse
        | AsyncStreamedResponse
        | SupabaseTransportError,
        retries: int,
        elapsed: float = 0.0,
    ) -> float | None:
        """Seconds to wait before sending a request again after `outcome`,
        when `retries` retries were made before, or None when it is not sent
        again. The retries are bounded by their count alone, so `elapsed` is
        not used."""
        if retries >= self.max_retries:
            return None
        if isinstance(outcome, SupabaseTransportError):
            return self.backoff(retries + 1)
        if outcome.status_code not in self._STATUSES:
            return None
        requested = _retry_after(outcome.headers)
        if requested is None:
            if outcome.status_code in self._STATUSES_NEEDING_RETRY_AFTER:
                return None
            return self.backoff(retries + 1)
        return requested if requested <= self._MAX_DELAY else None


@dataclass(frozen=True)
class DatabaseRetry(_FixedRetry):
    """The retry rule of the database: GET and HEAD requests are sent up to
    three more times after a network error or a 503 or 520 response. Every
    other status is the answer of the database.

    `enabled` switches retries on or off for every request of the client, and
    the `retry` of a request overrides it for that request, where only True
    switches them on. A request that is not a GET or HEAD request is never
    retried, since a write could take effect twice.
    """

    enabled: bool = True

    _BASE_DELAY: ClassVar[float] = 1.0
    _MAX_DELAY: ClassVar[float] = 30.0
    _STATUSES: ClassVar[frozenset[int]] = frozenset({503, 520})

    def __post_init__(self) -> None:
        validate_retry_switch(self.enabled)

    @property
    def max_retries(self) -> int:
        return 3

    def for_request(self, request: Request) -> DatabaseRetry | None:
        enabled = self.enabled if request.retry is None else request.retry is True
        return self if enabled and request.method in _READ_METHODS else None


@dataclass(frozen=True)
class StorageRetry(_FixedRetry):
    """The retry rule of storage: a request that only reads is sent again
    after a network error or a response that a later attempt may not repeat.
    A 429 response is retried only when it says with `Retry-After` when to.

    The requests that only read are the GET and HEAD requests, and the ones
    sent with `retry=True`, like the POST that lists the objects of a bucket.
    No other request is sent twice, since it could take effect twice.
    """

    max_attempts: int = 3
    """How many times a request is sent at most, its first attempt included.
    1 sends every request once."""

    _BASE_DELAY: ClassVar[float] = 0.5
    _MAX_DELAY: ClassVar[float] = 20.0
    _STATUSES: ClassVar[frozenset[int]] = frozenset(
        {408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524, 530}
    )
    _STATUSES_NEEDING_RETRY_AFTER: ClassVar[frozenset[int]] = frozenset({429})

    def __post_init__(self) -> None:
        validate_max_attempts(self.max_attempts)

    @property
    def max_retries(self) -> int:
        return self.max_attempts - 1

    def for_request(self, request: Request) -> StorageRetry | None:
        if request.retry is True or (
            request.retry is None and request.method in _READ_METHODS
        ):
            return self
        return None
