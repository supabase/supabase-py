import json
import math
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import (
    Protocol,
    override,
)

from pydantic import BaseModel
from yarl import URL

from ..types import JSON, JSONParser
from ..types import HTTPRequestMethod as HTTPRequestMethod
from .body import FileContent, RequestContent
from .headers import Headers
from .query import URLQuery
from .retry import RetryPolicy


def validate_request_timeout(timeout: float | None) -> None:
    if timeout is not None and not (math.isfinite(timeout) and timeout > 0):
        raise ValueError(
            f"Request timeout must be a positive number of seconds, not {timeout!r}"
        )


@dataclass
class Request:
    url: URL
    method: HTTPRequestMethod
    headers: Headers
    content: RequestContent | None
    delay: float | None
    timeout: float | None = None
    retry: RetryPolicy | bool | None = None

    def __post_init__(self) -> None:
        validate_request_timeout(self.timeout)


@dataclass
class Response:
    headers: Headers
    content: bytes
    status_code: int
    request: Request

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def is_error(self) -> bool:
        return 400 <= self.status_code <= 599

    def json(self) -> JSON:
        """Decodes the body as JSON.

        Returns:
            The value the body holds.

        Raises:
            json.JSONDecodeError: If the body is not valid JSON.
        """
        value: JSON = json.loads(self.content)
        return value


@dataclass
class StreamedResponse:
    """A response whose body is read as it arrives. `body` can be read once,
    and raises a `SupabaseTransportError` when the transfer fails."""

    headers: Headers
    status_code: int
    request: Request
    body: Iterator[bytes]

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    def read(self) -> Response:
        """Reads the rest of the body into a `Response`."""
        return Response(
            headers=self.headers,
            content=b"".join(self.body),
            status_code=self.status_code,
            request=self.request,
        )


@dataclass
class AsyncStreamedResponse:
    """A response whose body is read as it arrives. `body` can be read once,
    and raises a `SupabaseTransportError` when the transfer fails."""

    headers: Headers
    status_code: int
    request: Request
    body: AsyncIterator[bytes]

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    async def read(self) -> Response:
        """Reads the rest of the body into a `Response`."""
        return Response(
            headers=self.headers,
            content=b"".join([chunk async for chunk in self.body]),
            status_code=self.status_code,
            request=self.request,
        )


class ToRequest(Protocol):
    def finalize(self, base_url: URL, default_headers: Headers) -> Request: ...


@dataclass(frozen=True)
class EmptyRequest:
    path: list[str]
    method: HTTPRequestMethod
    delay: float | None = field(default=None, kw_only=True)
    timeout: float | None = field(default=None, kw_only=True)
    retry: RetryPolicy | bool | None = field(default=None, kw_only=True)
    """Whether the executor retries the request when it fails in a way its
    `RetryRule` retries. None leaves it to the rule, False never retries it,
    and what True and a `RetryPolicy` do depends on the rule: see
    `RetryPolicy.for_request`, `DatabaseRetry` and `StorageRetry`."""
    headers: Headers = field(default_factory=Headers.empty, kw_only=True)
    query: URLQuery = field(default_factory=URLQuery.empty, kw_only=True)

    def __post_init__(self) -> None:
        validate_request_timeout(self.timeout)

    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        return Request(
            method=self.method,
            url=base_url.joinpath(*self.path).with_query(self.query.as_query()),
            headers=default_headers.update(self.headers),
            content=None,
            delay=self.delay,
            timeout=self.timeout,
            retry=self.retry,
        )

    def _headers_with_content_type(
        self, default_headers: Headers, content_type: str
    ) -> Headers:
        headers = default_headers.update(self.headers)
        if "content-type" in self.headers:
            return headers
        return headers.override("Content-Type", content_type)


@dataclass(frozen=True)
class BytesRequest(EmptyRequest):
    """A request that sends `body` as it is. An iterable body is streamed,
    and a `FileContent` whose length is known is sent with a
    `Content-Length`."""

    body: RequestContent

    @override
    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        headers = self._headers_with_content_type(
            default_headers, "application/octet-stream"
        )
        if isinstance(self.body, FileContent) and "content-length" not in headers:
            length = self.body.length
            if length is not None:
                headers = headers.override("Content-Length", str(length))
        return Request(
            method=self.method,
            url=base_url.joinpath(*self.path).with_query(self.query.as_query()),
            headers=headers,
            content=self.body,
            delay=self.delay,
            timeout=self.timeout,
            retry=self.retry,
        )


@dataclass(frozen=True)
class JSONRequest(EmptyRequest):
    body: JSON | BaseModel
    exclude_none: bool = True

    @override
    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        headers = self._headers_with_content_type(default_headers, "application/json")
        if isinstance(self.body, BaseModel):
            content = self.body.__pydantic_serializer__.to_json(
                self.body, exclude_none=self.exclude_none
            )
        else:
            content = JSONParser.dump_json(self.body)
        return Request(
            method=self.method,
            url=base_url.joinpath(*self.path).with_query(self.query.as_query()),
            headers=headers,
            content=content,
            delay=self.delay,
            timeout=self.timeout,
            retry=self.retry,
        )


@dataclass(frozen=True)
class TextRequest(EmptyRequest):
    text: str

    @override
    def finalize(self, base_url: URL, default_headers: Headers) -> Request:
        headers = self._headers_with_content_type(
            default_headers, "text/plain; charset=utf-8"
        )
        return Request(
            method=self.method,
            url=base_url.joinpath(*self.path).with_query(self.query.as_query()),
            headers=headers,
            content=self.text.encode("utf-8"),
            delay=self.delay,
            timeout=self.timeout,
            retry=self.retry,
        )
