from __future__ import annotations

import re
from email.message import Message
from enum import StrEnum
from http import HTTPStatus
from typing import TYPE_CHECKING, Any, override

from pydantic import BaseModel
from supabase_utils.errors import SupabaseError
from supabase_utils.http.errors import SupabaseAPIError

if TYPE_CHECKING:
    from supabase_utils.http.request import Response


class PostgrestErrorCode(StrEnum):
    """Common PostgreSQL `SQLSTATE` and PostgREST `PGRST` error codes, see
    https://www.postgresql.org/docs/current/errcodes-appendix.html and
    https://docs.postgrest.org/en/stable/references/errors.html.

    `PostgrestAPIError.code` is a member when the code is known to this
    version of the SDK, and the plain string the server sent otherwise.
    """

    UNIQUE_VIOLATION = "23505"
    """A row with the same value in a unique column or primary key exists."""
    FOREIGN_KEY_VIOLATION = "23503"
    """The row references a row that does not exist, or is still referenced."""
    NOT_NULL_VIOLATION = "23502"
    """A `NOT NULL` column got `NULL`."""
    CHECK_VIOLATION = "23514"
    """A `CHECK` constraint rejected the row."""
    INVALID_TEXT_REPRESENTATION = "22P02"
    """A value is not valid input for its column type, such as text for a
    `uuid`."""
    INSUFFICIENT_PRIVILEGE = "42501"
    """The role lacks a privilege, or a row level security policy rejected
    the row."""
    UNDEFINED_TABLE = "42P01"
    """The table or view does not exist."""
    UNDEFINED_COLUMN = "42703"
    """The column does not exist."""
    UNDEFINED_FUNCTION = "42883"
    """No function matches the name and argument types."""
    SERIALIZATION_FAILURE = "40001"
    """A serializable transaction could not complete. Retry it."""
    DEADLOCK_DETECTED = "40P01"
    """The transaction was chosen as a deadlock victim. Retry it."""
    QUERY_CANCELED = "57014"
    """The statement was canceled, for example by `statement_timeout`."""
    RAISE_EXCEPTION = "P0001"
    """A PL/pgSQL `RAISE EXCEPTION` without its own `ERRCODE`."""
    NO_DATA_FOUND = "P0002"
    """A PL/pgSQL `SELECT INTO STRICT` found no row, or a function raised it
    to report a missing row."""
    CONNECTION_POOL_TIMEOUT = "PGRST003"
    """The request timed out while it waited for a database connection.
    Retry it."""
    INVALID_QUERY_PARAMETER = "PGRST100"
    """A query string parameter, such as a filter or an order, is not valid."""
    INVALID_REQUEST_BODY = "PGRST102"
    """The request body is not valid, for example empty or malformed JSON."""
    INVALID_RANGE = "PGRST103"
    """The requested range is not valid, for example an offset past the last
    row."""
    NOT_EXACTLY_ONE_ROW = "PGRST116"
    """A request for a single row, such as `single()`, got no row or more
    than one."""
    MAX_AFFECTED_EXCEEDED = "PGRST124"
    """The request would change more rows than `max_affected` allows, so it
    changed none."""
    RELATIONSHIP_NOT_FOUND = "PGRST200"
    """The schema cache has no relationship between the tables of an embed."""
    AMBIGUOUS_EMBEDDING = "PGRST201"
    """More than one relationship matches an embed. The hint names them."""
    FUNCTION_NOT_FOUND = "PGRST202"
    """The schema cache has no function with this name and these arguments."""
    AMBIGUOUS_FUNCTION = "PGRST203"
    """More than one overloaded function matches the call."""
    COLUMN_NOT_FOUND = "PGRST204"
    """The schema cache has no column with this name."""
    TABLE_NOT_FOUND = "PGRST205"
    """The schema cache has no table or view with this name."""
    INVALID_JWT = "PGRST301"
    """The JWT could not be decoded, or it is not valid."""
    ANONYMOUS_ACCESS_DISABLED = "PGRST302"
    """The request has no JWT, and the server allows no anonymous role."""
    INVALID_JWT_CLAIMS = "PGRST303"
    """The JWT claims failed validation, for example because it expired."""


class APIErrorFromJSON(BaseModel):
    """
    A pydantic object to validate an error info object
    from a json string.
    """

    message: str | None = None
    """The error message."""
    code: str | None = None
    """The error code."""
    hint: str | None = None
    """The error hint."""
    details: Any = None
    """The error details."""


class PostgrestError(SupabaseError):
    """Base class of the errors the postgrest client raises."""


class PostgrestAPIError(PostgrestError, SupabaseAPIError):
    """Raised when PostgREST answered a request with an error.

    `message`, `code`, `hint` and `details` are the fields of the error body,
    see https://postgrest.org/en/stable/references/errors.html. `code` is a
    `PostgrestErrorCode` when this version of the SDK knows it, and the plain
    string the server sent otherwise:

    ```python
    from postgrest import PostgrestAPIError, PostgrestErrorCode

    try:
        await client.table("countries").insert({"name": "Chile"}).execute()
    except PostgrestAPIError as error:
        if error.code == PostgrestErrorCode.UNIQUE_VIOLATION:
            print("Chile is already there")
    ```
    """

    _raw_error: dict[str, Any]
    hint: str | None
    """The error hint."""
    details: Any
    """The error details."""

    def __init__(
        self,
        error: dict[str, Any],
        *,
        status_code: int,
        response: Response | None = None,
    ) -> None:
        self._raw_error = error
        self.hint = error.get("hint")
        self.details = error.get("details")
        super().__init__(
            error.get("message") or "Unknown error",
            status_code=status_code,
            code=_parse_error_code(error.get("code")),
            response=response,
        )

    @override
    def __repr__(self) -> str:
        error_text = f"Error {self.code}:" if self.code else ""
        message_text = f"\nMessage: {self.message}" if self.message else ""
        hint_text = f"\nHint: {self.hint}" if self.hint else ""
        details_text = f"\nDetails: {self.details}" if self.details else ""
        complete_error_text = f"{error_text}{message_text}{hint_text}{details_text}"
        return complete_error_text or "Empty error"

    def json(self) -> dict[str, Any]:
        """Convert the error into a dictionary.

        Returns:
            `dict`
        """
        return self._raw_error


def _parse_error_code(value: str | None) -> PostgrestErrorCode | str | None:
    """The `PostgrestErrorCode` for `value`, or `value` itself when this
    version of the SDK does not know the code."""
    if value is None:
        return None
    try:
        return PostgrestErrorCode(value)
    except ValueError:
        return value


def generate_default_error_message(response: Response) -> dict[str, Any]:
    """The fields of a `PostgrestAPIError` for an error response whose body is not
    PostgREST JSON, because there is none, as for a HEAD request, or because
    a proxy answered instead, as with an HTML error page.

    The message is the HTTP status phrase and `details` the decoded body.
    PostgREST puts the error code of a bodiless response in the `Proxy-Status`
    header, so the code comes from there when it is set and is the HTTP
    status otherwise.
    """
    return {
        "message": _status_phrase(response.status_code),
        "code": _proxy_status_error_code(response) or str(response.status_code),
        "hint": None,
        "details": _decode_body(response),
    }


def _decode_body(response: Response) -> str | None:
    """The body of `response` as text, in the charset of its `Content-Type`
    when it names one the Python codecs know, else as UTF-8 with undecodable
    bytes replaced. None when the response has no body."""
    if not response.content:
        return None
    try:
        return response.content.decode(_charset(response))
    except (LookupError, UnicodeDecodeError):
        return response.content.decode("utf-8", errors="replace")


def _charset(response: Response) -> str:
    content_type = Message()
    content_type["Content-Type"] = response.headers.get("Content-Type") or ""
    return content_type.get_content_charset() or "utf-8"


def _status_phrase(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return f"Request failed with status {status}"


def _proxy_status_error_code(response: Response) -> str | None:
    """The `error` parameter of the `PostgREST` member of the `Proxy-Status`
    header, a structured field list (RFC 9209) in which each intermediary
    gets a member, as in `cdn; error=connection_timeout, PostgREST;
    error=PGRST301`. None when PostgREST set no member or no error."""
    proxy_status = response.headers.get("Proxy-Status") or ""
    for member in _split_outside_quotes(proxy_status, ","):
        name, *parameters = _split_outside_quotes(member, ";")
        if _unquote(name).lower() != "postgrest":
            continue
        for parameter in parameters:
            key, _, value = parameter.partition("=")
            if key.strip() == "error":
                return _unquote(value) or None
    return None


def _split_outside_quotes(value: str, separator: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    in_quotes = False
    escaped = False
    for char in value:
        if escaped:
            escaped = False
        elif in_quotes and char == "\\":
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == separator and not in_quotes:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return parts


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return re.sub(r"\\(.)", r"\1", value[1:-1])
    return value
