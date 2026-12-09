from __future__ import annotations

from typing import TYPE_CHECKING

from ..errors import SupabaseError
from ._tracing import trace_id_of

if TYPE_CHECKING:
    from .request import Request, Response


class SupabaseAPIError(SupabaseError):
    """Raised when a Supabase service answered a request with an error.

    Catch it to handle a failure any service reported:

    ```python
    try:
        client.table("countries").select("*").execute()
    except SupabaseAPIError as error:
        print(error.status_code, error.message)
    ```
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str | None = None,
        response: Response | None = None,
    ) -> None:
        super().__init__(message, code=code)
        self.status_code = status_code
        """HTTP status code of the response that caused the error."""
        self.response = response
        """The response that caused the error. Its `content` is the body as
        the service sent it, and its `headers` carry the `sb-request-id` to
        quote when asking for support. None when the error was built without
        a response, as a client-side check does."""

    @property
    def trace_id(self) -> str | None:
        """The trace id of the `traceparent` the request was sent with, to
        find the request in the Supabase logs. The SDK originates one when
        the request carries none of its own. None without a response, or
        when the request was sent without a `traceparent`. An HTTP client
        instrumentation that replaces the `traceparent` on the wire, such as
        OpenTelemetry's, sends a trace id other than this one."""
        if self.response is None:
            return None
        return trace_id_of(self.response.request.headers)


class SupabaseTransportError(SupabaseError):
    """Raised when a request to a Supabase service failed before a response
    could be read, because the connection failed, the request timed out, or
    the HTTP client gave up, as on a redirect loop.

    The exception of the HTTP client is chained as `__cause__`. Its text is
    not copied into the message, since it can quote the URL of the request
    with the token of a signed URL. The request may still have reached the
    service, so the outcome of an operation that is not idempotent is unknown.

    ```python
    try:
        client.table("countries").select("*").execute()
    except SupabaseTransportError as error:
        print(f"No response: {error.__cause__!r}")
    ```
    """

    def __init__(self, request: Request, reason: str = "failed") -> None:
        self.request = request
        """The request that was sent."""
        super().__init__(f"{request.method} {request.url.with_query(None)} {reason}")

    @property
    def trace_id(self) -> str | None:
        """The trace id of the `traceparent` the request was sent with, to
        find the request in the Supabase logs. The SDK originates one when
        the request carries none of its own. None when the request was sent
        without a `traceparent`. An HTTP client
        instrumentation that replaces the `traceparent` on the wire, such as
        OpenTelemetry's, sends a trace id other than this one."""
        return trace_id_of(self.request.headers)


class SupabaseRequestTimeoutError(SupabaseTransportError, TimeoutError):
    """Raised when a request to a Supabase service times out."""

    def __init__(self, request: Request) -> None:
        super().__init__(request, "timed out")
