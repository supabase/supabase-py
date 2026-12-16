from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from functools import cached_property
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Never, Self, overload, override

from postgrest import AsyncPostgrestClient, SyncPostgrestClient
from postgrest.typed_builder import _select_builder
from postgrest.utils import _renamed
from realtime import RealtimeClient
from storage3 import AsyncStorageClient, SyncStorageClient
from supabase_auth import (
    AsyncSupabaseAuthAdmin,
    AsyncSupabaseAuthClient,
    AsyncSupportedStorage,
    AuthAPIError,
    AuthChangeEvent,
    AuthRetryableError,
    AuthUnknownError,
    SyncSupabaseAuthAdmin,
    SyncSupabaseAuthClient,
    SyncSupportedStorage,
)
from supabase_functions import AsyncFunctionsClient, SyncFunctionsClient
from supabase_utils._logging import get_logger
from supabase_utils._urls import check_secure_url
from supabase_utils.http.io import (
    AsyncHttpIO,
    AsyncHttpSession,
    HttpSession,
    SyncHttpIO,
    _SharedAsyncHttpSession,
    _SharedHttpSession,
)
from supabase_utils.http.request import validate_request_timeout
from typing_extensions import deprecated
from yarl import URL

from ._access_token import _AccessTokenHttpSession, _AsyncAccessTokenHttpSession
from ._keys import (
    _DEFAULT_HEADERS,
    _find_authorization,
    _is_new_api_key,
    _is_secret_key,
    _validate_access_token,
    _validate_string_argument,
)
from ._tracing import trace_propagator
from .errors import SupabaseClientError
from .types import (
    AuthClientOptions,
    FunctionsClientOptions,
    PostgrestClientOptions,
    RealtimeClientOptions,
    StorageClientOptions,
    TracePropagationOptions,
)

logger = get_logger("client")

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from types import TracebackType

    from postgrest import (
        AsyncTableExecutor,
        FunctionCall,
        Table,
        TableExecutor,
        TypedBuilder,
        TypedFilterBuilder,
        TypedInsertBuilder,
        TypedMutationBuilder,
        TypedUpdateBuilder,
    )
    from postgrest.client import PostgrestClient, _HasTableExecutor
    from postgrest.request_builder import (
        RequestBuilder,
        RPCFilterRequestBuilder,
    )
    from postgrest.typed_builder import _ProjectionOf, _Reads
    from storage3.client import StorageClient
    from supabase_auth.admin_api import SupabaseAuthAdmin
    from supabase_auth.client import SupabaseAuthHttpClient
    from supabase_auth.types import AuthStateChange
    from supabase_functions.client import FunctionsClient
    from supabase_utils.http.retry import RetryPolicy
    from supabase_utils.types import JSON

    from .types import _ServiceClientOptions

__all__ = ["AsyncClient", "Client", "SupabaseClient"]


def _parse_supabase_url(supabase_url: str, *, allow_insecure_http: bool) -> URL:
    _validate_string_argument("supabase_url", supabase_url)
    try:
        url = URL(supabase_url)
        check_secure_url(
            url,
            name="supabase_url",
            secure_schemes=("https",),
            insecure_schemes=("http",),
            allow_insecure_http=allow_insecure_http,
            example="https://your-project.supabase.co",
        )
    except ValueError as error:
        raise ValueError(f"Invalid URL: {error}") from error
    return url if url.path.endswith("/") else url.with_path(url.path + "/")


class SupabaseClient[
    HttpIO: (SyncHttpIO, AsyncHttpIO),
    Storage: (AsyncSupportedStorage, SyncSupportedStorage),
](ABC):
    """Behavior shared by the async and the sync Supabase client."""

    def __init__(
        self,
        supabase_url: str,
        supabase_key: str,
        *,
        headers: Mapping[str, str] | None,
        request_timeout: float | None,
        retry: RetryPolicy | None,
        postgrest: PostgrestClientOptions | None,
        auth: AuthClientOptions[Storage] | None,
        storage: StorageClientOptions | None,
        functions: FunctionsClientOptions | None,
        trace_propagation: TracePropagationOptions | None,
        allow_insecure_http: bool,
        originate_traces: bool,
        uses_access_token: bool,
    ) -> None:
        """Instantiate the client.

        Args:
            supabase_url: The URL to the Supabase instance that should be connected to.
            supabase_key: The API key to the Supabase instance that should be connected to.
                With a secret or `service_role` key, the client keeps sending the
                key after a sign-in instead of the user's access token. Sign users
                in on a separate client created with the publishable key.
            headers: Headers sent with every request, on top of the default ones.
            request_timeout: Seconds a request to the database, auth, storage or edge functions
                may go without progress before it fails with `SupabaseRequestTimeoutError`.
                It limits how long the connection may stall, not the whole request,
                so a large transfer that keeps moving is not cut short. None (the
                default) leaves the timeout to the HTTP client, which is 60
                seconds for the one `create_client` or `create_async_client`
                creates. The `request_timeout` of a service's options overrides it
                for that service.
            retry: How requests to auth or edge functions that failed in a way
                worth repeating are retried. None (the default) uses the default
                `RetryPolicy`, which retries GET and HEAD requests up to three
                times on a rate limit, a gateway error or a network error. The
                `retry` of their options overrides it for that service. The
                database and storage retry by fixed rules of their own, which
                `PostgrestClientOptions.retry` and
                `StorageClientOptions.max_retries` tune.
            postgrest: Options for the database client.
            auth: Options for the auth client.
            storage: Options for the storage client.
            functions: Options for the edge functions client.
            trace_propagation: Send the active OpenTelemetry trace context
                with each request, see `TracePropagationOptions`. None (the
                default) forwards no active trace.
            allow_insecure_http: Accept an `http` URL whose host is not a loopback host, such as
                an emulator, a LAN address or a Docker service name. Without it
                only `https` URLs, and `http` URLs on `localhost`, `127.0.0.0/8`
                or `::1`, are accepted, since `http` sends the API key and the
                session of the user in clear text.
            originate_traces: Whether a request without a `traceparent` gets one
                with a new trace id, flagged as not sampled, so the Supabase
                logs of every request have a trace id. The error of a failed
                request has it as `trace_id`. The realtime WebSocket
                connection carries no trace context.
            uses_access_token: Whether a subclass resolves the `Authorization`
                header of every request with an `access_token` callable,
                which leaves the client without an auth client.

        Raises:
            ValueError: If `uses_access_token` is set together with `auth`
                or an `Authorization` header.
        """
        _validate_string_argument("supabase_url", supabase_url)
        _validate_string_argument("supabase_key", supabase_key)
        _validate_access_token(
            uses_access_token=uses_access_token, auth=auth, headers=headers
        )
        self._uses_access_token = uses_access_token
        self.supabase_url = _parse_supabase_url(
            supabase_url, allow_insecure_http=allow_insecure_http
        )

        validate_request_timeout(request_timeout)
        self.supabase_key = supabase_key
        self._allow_insecure_http = allow_insecure_http
        self._originate_traces = originate_traces
        self._uses_secret_key = _is_secret_key(supabase_key)
        self._warned_about_secret_key_sign_in = False
        self._request_timeout = request_timeout
        self._retry = retry
        self._postgrest_options = postgrest or PostgrestClientOptions()
        self._auth_options: AuthClientOptions[Storage] = auth or AuthClientOptions()
        self._storage_options = storage or StorageClientOptions()
        self._functions_options = functions or FunctionsClientOptions()
        self._trace_propagator = trace_propagator(trace_propagation)

        custom_headers = {
            key: value
            for key, value in (headers or {}).items()
            if key.lower() not in ("apikey", "authorization")
        }
        custom_keys = {key.lower() for key in custom_headers}
        self._headers = {
            **{
                key: value
                for key, value in _DEFAULT_HEADERS.items()
                if key.lower() not in custom_keys
            },
            **custom_headers,
            **self._get_auth_headers(headers or {}),
        }
        authorization = self._headers["Authorization"]
        self._access_token = (
            authorization.removeprefix("Bearer ")
            if authorization.startswith("Bearer ")
            else supabase_key
        )

        self.rest_url = self.supabase_url.joinpath("rest", "v1")
        self.auth_url = self.supabase_url.joinpath("auth", "v1")
        self.storage_url = self.supabase_url.joinpath("storage", "v1", "")
        self.functions_url = self.supabase_url.joinpath("functions", "v1")

    @property
    def headers(self) -> Mapping[str, str]:
        """The headers sent with every request.

        `Authorization` follows the session: it holds the access token of the
        signed in user, or the API key when nobody is signed in. A client
        created with a secret or `service_role` key always sends that key, so
        a sign-in on it does not make its data calls run as the user.

        A client created with `access_token` holds the API key here, and
        replaces it with the token of `access_token` on every request.
        """
        return MappingProxyType(self._headers)

    def with_token(self, access_token: str) -> Self:
        """Return a client that makes its requests as the user of `access_token`.

        Use it on a server to act for the user who sent a request, so row
        level security applies to their JWT. Pass the JWT without the
        `Bearer ` prefix.

        The returned client shares the HTTP session, the headers and the
        options of this client, and does no I/O, so creating one per request
        is cheap. Closing it or its services, or leaving them with `with` or
        `async with`, does not close the shared HTTP session.

        `access_token` is sent as the `Authorization` header and is never
        refreshed or replaced. The returned client has no auth client, so
        using its `auth` raises `SupabaseClientError`. Use the `auth` of this
        client instead, for example `auth.get_claims(access_token)` to verify
        the JWT. Its `auth_admin` still sends the API key, not `access_token`.
        """
        if not access_token:
            raise ValueError("access_token is required")
        return self._without_auth(
            {**self._headers, "Authorization": self._create_auth_header(access_token)}
        )

    @abstractmethod
    def _without_auth(self, headers: Mapping[str, str]) -> Self: ...

    def _no_auth_error(self) -> SupabaseClientError:
        if self._uses_access_token:
            return SupabaseClientError(
                "The client was created with access_token, so it has no auth"
                " client. Sign users in with the third-party auth provider."
            )
        return SupabaseClientError(
            "The client was created with with_token(), so it has no auth"
            " client. Use the auth of the client that with_token() was called on."
        )

    @property
    @abstractmethod
    def auth(self) -> SupabaseAuthHttpClient[HttpIO, Any]: ...

    @property
    @abstractmethod
    def auth_admin(self) -> SupabaseAuthAdmin[HttpIO]: ...

    @property
    @abstractmethod
    def postgrest(self) -> PostgrestClient[HttpIO]: ...

    @property
    @abstractmethod
    def storage(self) -> StorageClient[HttpIO]: ...

    @property
    @abstractmethod
    def functions(self) -> FunctionsClient[HttpIO]: ...

    def table(self, table_name: str) -> RequestBuilder[HttpIO]:
        """Perform a table operation.

        It returns the string builder of the table named `table_name`. Note
        that the supabase client uses the `from` method, but in Python,
        this is a reserved keyword, so we have elected to use the name
        `table`. Alternatively you can use the `.from_()` method.

        The typed queries of a `Table` subclass start from `select`,
        `insert`, `update` and `delete` instead.
        """
        if not isinstance(table_name, str):
            raise TypeError(
                "table() takes the name of a table; query a Table subclass with "
                "select(), insert(), update() or delete()"
            )
        return self.from_(table_name)

    @overload
    def _table_executor(self: SupabaseClient[SyncHttpIO, Any]) -> TableExecutor: ...
    @overload
    def _table_executor(
        self: SupabaseClient[AsyncHttpIO, Any],
    ) -> AsyncTableExecutor: ...
    def _table_executor(
        self: SupabaseClient[Any, Any],
    ) -> TableExecutor | AsyncTableExecutor:
        executor: TableExecutor | AsyncTableExecutor = self.postgrest._table_executor()
        return executor

    # region generated by .github/scripts/generate_select_overloads.py
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row](
        self: _HasTableExecutor[Executor], table: type[Table[Row, Any, Any]], /
    ) -> TypedFilterBuilder[Executor, Row, list[Row]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, Model](
        self: _HasTableExecutor[Executor], model: _ProjectionOf[Row, Model], /
    ) -> TypedFilterBuilder[Executor, Row, list[Model]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, T1](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1]]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, T1, T2](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2]]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, T1, T2, T3](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2, T3]]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, T1, T2, T3, T4](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2, T3, T4]]]: ...
    @overload
    def select[Executor: (TableExecutor, AsyncTableExecutor), Row, T1, T2, T3, T4, T5](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2, T3, T4, T5]]]: ...
    @overload
    def select[
        Executor: (TableExecutor, AsyncTableExecutor),
        Row,
        T1,
        T2,
        T3,
        T4,
        T5,
        T6,
    ](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6]]]: ...
    @overload
    def select[
        Executor: (TableExecutor, AsyncTableExecutor),
        Row,
        T1,
        T2,
        T3,
        T4,
        T5,
        T6,
        T7,
    ](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        /,
    ) -> TypedFilterBuilder[Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7]]]: ...
    @overload
    def select[
        Executor: (TableExecutor, AsyncTableExecutor),
        Row,
        T1,
        T2,
        T3,
        T4,
        T5,
        T6,
        T7,
        T8,
    ](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        /,
    ) -> TypedFilterBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8]]
    ]: ...
    @overload
    def select[
        Executor: (TableExecutor, AsyncTableExecutor),
        Row,
        T1,
        T2,
        T3,
        T4,
        T5,
        T6,
        T7,
        T8,
        T9,
    ](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        entry9: _Reads[Row, T9],
        /,
    ) -> TypedFilterBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8, T9]]
    ]: ...
    @overload
    def select[
        Executor: (TableExecutor, AsyncTableExecutor),
        Row,
        T1,
        T2,
        T3,
        T4,
        T5,
        T6,
        T7,
        T8,
        T9,
        T10,
    ](
        self: _HasTableExecutor[Executor],
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        entry9: _Reads[Row, T9],
        entry10: _Reads[Row, T10],
        /,
    ) -> TypedFilterBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8, T9, T10]]
    ]: ...
    # endregion
    def select(
        self: SupabaseClient[Any, Any], *entries: object
    ) -> TypedFilterBuilder[Any, Any, list[Any]]:
        """Read rows of a table, typed by what is selected:

            books: list[BooksRow] = client.select(Books).where(Books.price < 10).execute()
            cards: list[BookCard] = client.select(BookCard).execute()
            titles: list[tuple[int, str]] = client.select(Books.id, Books.title).execute()

        A `Table` subclass reads every column, a `Projection` the columns
        its fields name, and columns of one table a tuple of their values
        per row. A table that declares `__schema__` is read in that schema,
        without a call to `schema()`. See `PostgrestClient.select`.

        Args:
            *entries: A `Table` subclass, a `Projection` subclass, or the
                entries of one table to read.

        Returns:
            A typed query that takes filters, resolving to the rows.

        Raises:
            TypeError: For entries of different tables or of no table, and
                for a `Projection` that does not match its table.
            ValueError: For two embeds of the same relation.
        """
        return _select_builder(self._table_executor(), entries)

    @overload
    def insert[Row, Insert](
        self: SupabaseClient[SyncHttpIO, Any],
        table: type[Table[Row, Insert, Any]],
        /,
    ) -> TypedInsertBuilder[TableExecutor, Row, Insert]: ...
    @overload
    def insert[Row, Insert](
        self: SupabaseClient[AsyncHttpIO, Any],
        table: type[Table[Row, Insert, Any]],
        /,
    ) -> TypedInsertBuilder[AsyncTableExecutor, Row, Insert]: ...
    def insert(
        self: SupabaseClient[Any, Any], table: type[Table[Any, Any, Any]], /
    ) -> TypedInsertBuilder[Any, Any, Any]:
        """Insert rows into a table, given with `values()`:

            client.insert(Books).values({"title": "Dune"}).execute()

        See `PostgrestClient.insert`.
        """
        builder: TypedInsertBuilder[Any, Any, Any] = self.postgrest.insert(table)
        return builder

    @overload
    def update[Row, Update](
        self: SupabaseClient[SyncHttpIO, Any],
        table: type[Table[Row, Any, Update]],
        /,
    ) -> TypedUpdateBuilder[TableExecutor, Row, Update]: ...
    @overload
    def update[Row, Update](
        self: SupabaseClient[AsyncHttpIO, Any],
        table: type[Table[Row, Any, Update]],
        /,
    ) -> TypedUpdateBuilder[AsyncTableExecutor, Row, Update]: ...
    def update(
        self: SupabaseClient[Any, Any], table: type[Table[Any, Any, Any]], /
    ) -> TypedUpdateBuilder[Any, Any, Any]:
        """Update rows of a table to the values given with `values()`:

            client.update(Books).values({"price": 9}).where(Books.id == 1).execute()

        See `PostgrestClient.update`.
        """
        builder: TypedUpdateBuilder[Any, Any, Any] = self.postgrest.update(table)
        return builder

    @overload
    def delete[Row](
        self: SupabaseClient[Any, Any], table: type[Table[Row, Any, Never]], /
    ) -> None: ...
    @overload
    def delete[Row](
        self: SupabaseClient[SyncHttpIO, Any], table: type[Table[Row, Any, Any]], /
    ) -> TypedMutationBuilder[TableExecutor, Row]: ...
    @overload
    def delete[Row](
        self: SupabaseClient[AsyncHttpIO, Any], table: type[Table[Row, Any, Any]], /
    ) -> TypedMutationBuilder[AsyncTableExecutor, Row]: ...
    def delete(
        self: SupabaseClient[Any, Any], table: type[Table[Any, Any, Any]], /
    ) -> TypedMutationBuilder[Any, Any] | None:
        """Delete the rows of a table chosen with `where()`, or every row
        with `all()`:

            client.delete(Books).where(Books.id == 1).execute()

        See `PostgrestClient.delete`.
        """
        builder: TypedMutationBuilder[Any, Any] | None = self.postgrest.delete(table)
        return builder

    def from_(self, table_name: str) -> RequestBuilder[HttpIO]:
        """Perform a table operation.

        See the `table` method.
        """
        return self.postgrest.from_(table_name)

    @overload
    def rpc[Result](
        self: SupabaseClient[SyncHttpIO, Any], call: FunctionCall[Never, Result], /
    ) -> TypedBuilder[TableExecutor, Result]: ...
    @overload
    def rpc[Result](
        self: SupabaseClient[AsyncHttpIO, Any], call: FunctionCall[Never, Result], /
    ) -> TypedBuilder[AsyncTableExecutor, Result]: ...
    @overload
    def rpc[Row](
        self: SupabaseClient[SyncHttpIO, Any], call: FunctionCall[Row, list[Row]], /
    ) -> TypedFilterBuilder[TableExecutor, Row, list[Row]]: ...
    @overload
    def rpc[Row](
        self: SupabaseClient[AsyncHttpIO, Any], call: FunctionCall[Row, list[Row]], /
    ) -> TypedFilterBuilder[AsyncTableExecutor, Row, list[Row]]: ...
    @overload
    def rpc(
        self,
        name: str,
        /,
        arguments: Mapping[str, JSON] | None = None,
        *,
        read_only: bool = False,
    ) -> RPCFilterRequestBuilder[HttpIO]: ...
    @overload
    @deprecated("params and get are renamed to arguments and read_only")
    def rpc(
        self, name: str, /, *, params: Mapping[str, JSON], get: bool = False
    ) -> RPCFilterRequestBuilder[HttpIO]: ...
    @overload
    @deprecated("get is renamed to read_only")
    def rpc(
        self, name: str, /, arguments: Mapping[str, JSON] | None = None, *, get: bool
    ) -> RPCFilterRequestBuilder[HttpIO]: ...

    def rpc(
        self: SupabaseClient[Any, Any],
        name: str | FunctionCall[Any, Any],
        /,
        arguments: Mapping[str, JSON] | None = None,
        *,
        read_only: bool | None = None,
        params: Mapping[str, JSON] | None = None,
        get: bool | None = None,
    ) -> (
        RPCFilterRequestBuilder[Any]
        | TypedFilterBuilder[Any, Any, Any]
        | TypedBuilder[Any, Any]
    ):
        """Performs a stored procedure call.

        With a `FunctionCall` it returns a typed builder, whose result
        decodes into the types of the call. The rows of a call built with
        `FunctionCall.rows` can be filtered, ordered and paged like the rows
        of a table:

            books = (
                client.rpc(FunctionCall.rows("search_books", BooksRow, arguments={"query": "dune"}))
                .where(Books.pages > 300)
                .execute()
            )

        Args:
            name: The name of the function to call, or a `FunctionCall`,
                which carries its arguments and takes none of the other
                parameters.
            arguments: The named arguments of the call.
            read_only: Call the function with a read-only `GET` request,
                or with a `POST` when an argument cannot be a query
                parameter, such as a list or dict.
            params: Deprecated, use `arguments`.
            get: Deprecated, use `read_only`.

        Returns:
            A filter builder that lets you apply filters on the response of
            the call. For a `FunctionCall`, a TypedFilterBuilder for one built
            with `FunctionCall.rows` and a TypedBuilder for one built with
            `FunctionCall.value`.

        Raises:
            TypeError: If `name` is a `FunctionCall` and `arguments` or
                `read_only` is given, since the call carries its arguments.
        """
        arguments = _renamed("params", params, "arguments", arguments)
        read_only = _renamed("get", get, "read_only", read_only)
        if isinstance(name, str):
            return self.postgrest.rpc(name, arguments, read_only=bool(read_only))
        if arguments is not None or read_only:
            raise TypeError(
                "rpc() of a FunctionCall takes no arguments or read_only; "
                "the call carries them"
            )
        builder: TypedFilterBuilder[Any, Any, Any] | TypedBuilder[Any, Any] = (
            self.postgrest.rpc(name)
        )
        return builder

    def _uses_stored_session(self, headers: Mapping[str, str] | None) -> bool:
        return (
            not self._uses_secret_key
            and not self._uses_access_token
            and (headers is None or _find_authorization(headers) is None)
        )

    def _service_headers(self, headers: Mapping[str, str]) -> dict[str, str]:
        if not self._uses_access_token:
            return dict(headers)
        return {
            key: value
            for key, value in headers.items()
            if key.lower() != "authorization"
        }

    def _timeout_for(self, service_options: _ServiceClientOptions) -> float | None:
        if service_options.request_timeout is not None:
            return service_options.request_timeout
        return self._request_timeout

    def _retry_for(self, retry: RetryPolicy | None) -> RetryPolicy | None:
        return retry if retry is not None else self._retry

    def _create_auth_header(self, token: str) -> str:
        return f"Bearer {token}"

    def _auth_admin_headers(self) -> dict[str, str]:
        return {
            **self._headers,
            "Authorization": self._create_auth_header(self.supabase_key),
        }

    def _get_auth_headers(self, headers: Mapping[str, str]) -> dict[str, str]:
        authorization = _find_authorization(headers) or self._create_auth_header(
            self.supabase_key
        )
        return {
            "apiKey": self.supabase_key,
            "Authorization": authorization,
        }

    def _functions_authorization(self, authorization: str) -> str | None:
        if _is_new_api_key(self.supabase_key) and (
            authorization == self._create_auth_header(self.supabase_key)
        ):
            return None
        return authorization

    def _functions_headers(self) -> dict[str, str]:
        headers = dict(self._headers)
        authorization = self._functions_authorization(headers.pop("Authorization"))
        return (
            headers
            if authorization is None
            else {**headers, "Authorization": authorization}
        )

    def _listen_to_auth_events(self, change: AuthStateChange) -> None:
        if self._uses_secret_key:
            if change.session is not None and not (
                self._warned_about_secret_key_sign_in
            ):
                self._warned_about_secret_key_sign_in = True
                logger.warning(
                    "A user signed in on a client created with a secret or"
                    " service_role key. Its data calls keep using the key and"
                    " bypass row level security. Sign users in on a separate"
                    " client created with the publishable key."
                )
            return
        if change.session is not None:
            self._set_access_token(change.session.access_token)
        elif change.event is not AuthChangeEvent.INITIAL_SESSION:
            self._set_access_token(self.supabase_key)

    def _set_access_token(self, access_token: str) -> None:
        authorization = self._create_auth_header(access_token)
        self._headers["Authorization"] = authorization
        self._access_token = access_token
        self.auth.default_headers = self.auth.default_headers.override(
            "Authorization", authorization
        )
        self.postgrest.default_headers = self.postgrest.default_headers.override(
            "Authorization", authorization
        )
        self.storage.default_headers = self.storage.default_headers.override(
            "Authorization", authorization
        )
        functions_authorization = self._functions_authorization(authorization)
        self.functions.default_headers = (
            self.functions.default_headers.remove("Authorization")
            if functions_authorization is None
            else self.functions.default_headers.override(
                "Authorization", functions_authorization
            )
        )


class AsyncClient(SupabaseClient[AsyncHttpIO, AsyncSupportedStorage]):
    """Async Supabase client."""

    def __init__(
        self,
        supabase_url: str,
        supabase_key: str,
        http_session: AsyncHttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        postgrest: PostgrestClientOptions | None = None,
        auth: AuthClientOptions[AsyncSupportedStorage] | None = None,
        storage: StorageClientOptions | None = None,
        functions: FunctionsClientOptions | None = None,
        realtime: RealtimeClientOptions | None = None,
        trace_propagation: TracePropagationOptions | None = None,
        allow_insecure_http: bool = False,
        originate_traces: bool = True,
        access_token: Callable[[], Awaitable[str | None]] | None = None,
    ) -> None:
        """Instantiate the client.

        See `SupabaseClient` for the arguments not listed here.

        Args:
            supabase_url: The URL of the Supabase project.
            supabase_key: The API key of the Supabase project.
            http_session: Sends the requests and stays open when the client
                is closed.
            headers: Headers sent with every request.
            request_timeout: Seconds a request may go without progress.
            retry: How failed requests are retried.
            postgrest: Options for the database client.
            auth: Options for the auth client.
            storage: Options for the storage client.
            functions: Options for the edge functions client.
            realtime: Options for the realtime client.
            trace_propagation: Send the active OpenTelemetry trace context
                with each request, see `TracePropagationOptions`.
            allow_insecure_http: Accept an `http` URL on a non-loopback host.
            originate_traces: Give a request without a `traceparent` a new
                trace id, so the Supabase logs of every request have one.
            access_token: For a project that uses a third-party auth
                provider, such as Clerk, Firebase Auth, Auth0, AWS Cognito or
                WorkOS. It is awaited before every request to the database,
                storage and edge functions, and whenever realtime needs a
                token, possibly concurrently, and the JWT it returns is sent
                as the `Authorization` header. When it returns None, the API
                key is sent instead. The client has no auth client, so using
                its `auth` raises `SupabaseClientError`.

        Raises:
            ValueError: If `access_token` is given together with `auth` or an
                `Authorization` header.
        """
        self.http_session = http_session
        self._owns_http_session = False
        self._realtime_options = realtime or RealtimeClientOptions()
        self._realtime_auth_tasks: set[asyncio.Task[None]] = set()
        self._access_token_callback = access_token
        super().__init__(
            supabase_url,
            supabase_key,
            headers=headers,
            request_timeout=request_timeout,
            retry=retry,
            postgrest=postgrest,
            auth=auth,
            storage=storage,
            functions=functions,
            trace_propagation=trace_propagation,
            allow_insecure_http=allow_insecure_http,
            originate_traces=originate_traces,
            uses_access_token=access_token is not None,
        )
        self.realtime_url = self.supabase_url.joinpath("realtime", "v1").with_scheme(
            "wss" if self.supabase_url.scheme == "https" else "ws"
        )
        if access_token is not None:
            self._auth: AsyncSupabaseAuthClient | None = None
            return
        auth_client = AsyncSupabaseAuthClient(
            url=str(self.auth_url),
            http_session=_SharedAsyncHttpSession(self.http_session),
            headers=self._headers,
            auto_refresh_token=self._auth_options.auto_refresh_token,
            storage=self._auth_options.session_storage,
            storage_key=self._auth_options.storage_key,
            flow_type=self._auth_options.flow_type,
            append_flow_id_to_redirects=self._auth_options.append_flow_id_to_redirects,
            request_timeout=self._timeout_for(self._auth_options),
            retry=self._retry_for(self._auth_options.retry),
            originate_traces=self._originate_traces,
        )
        auth_client.executor.trace_propagator = self._trace_propagator
        self._auth = auth_client
        auth_client.on_auth_state_change(self._listen_to_auth_events)

    @classmethod
    async def create(
        cls,
        supabase_url: str,
        supabase_key: str,
        http_session: AsyncHttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        postgrest: PostgrestClientOptions | None = None,
        auth: AuthClientOptions[AsyncSupportedStorage] | None = None,
        storage: StorageClientOptions | None = None,
        functions: FunctionsClientOptions | None = None,
        realtime: RealtimeClientOptions | None = None,
        trace_propagation: TracePropagationOptions | None = None,
        allow_insecure_http: bool = False,
        originate_traces: bool = True,
        access_token: Callable[[], Awaitable[str | None]] | None = None,
    ) -> AsyncClient:
        """Create a client that uses the session in the session storage, if any.

        An expiring session is refreshed first. When the auth service rejects
        its refresh token, the session is removed and the client starts
        without one. Any other error, like a failing session storage or an
        unreachable auth service, is raised.
        """
        client = cls(
            supabase_url,
            supabase_key,
            http_session,
            headers=headers,
            request_timeout=request_timeout,
            retry=retry,
            postgrest=postgrest,
            auth=auth,
            storage=storage,
            functions=functions,
            realtime=realtime,
            trace_propagation=trace_propagation,
            allow_insecure_http=allow_insecure_http,
            originate_traces=originate_traces,
            access_token=access_token,
        )
        await client._restore_session(headers)
        return client

    async def _restore_session(self, headers: Mapping[str, str] | None) -> None:
        if not self._uses_stored_session(headers):
            return
        try:
            session = await self.auth.get_session()
        except (AuthRetryableError, AuthUnknownError):
            raise
        except AuthAPIError:
            session = None
        if session:
            self.auth._session_manager.schedule_refresh(session)
            self._set_access_token(session.access_token)

    async def aclose(self) -> None:
        """Stop the auth auto-refresh and close the connections the client opened.

        Those are the realtime connection and the HTTP session the client
        created. A session passed in by the caller is left open. Closing the
        client more than once is safe.
        """
        if self._auth is not None:
            self._auth._session_manager.close()
        for task in self._realtime_auth_tasks:
            task.cancel()
        try:
            if "realtime" in self.__dict__:
                await self.realtime.aclose()
        finally:
            if self._owns_http_session:
                await self.http_session.__aexit__(None, None, None)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    @override
    def _without_auth(self, headers: Mapping[str, str]) -> Self:
        client = type(self)(
            str(self.supabase_url),
            self.supabase_key,
            _SharedAsyncHttpSession(self.http_session),
            headers=headers,
            request_timeout=self._request_timeout,
            retry=self._retry,
            postgrest=self._postgrest_options,
            auth=self._auth_options,
            storage=self._storage_options,
            functions=self._functions_options,
            realtime=self._realtime_options,
            allow_insecure_http=self._allow_insecure_http,
            originate_traces=self._originate_traces,
        )
        client._trace_propagator = self._trace_propagator
        client._auth = None
        return client

    @property
    @override
    def auth(self) -> AsyncSupabaseAuthClient:
        if self._auth is None:
            raise self._no_auth_error()
        return self._auth

    @cached_property
    @override
    def auth_admin(self) -> AsyncSupabaseAuthAdmin:
        """The auth admin client, which manages users and auth settings.

        It sends the API key of this client as the `Authorization` header,
        never the token of a signed in user, an `Authorization` header passed
        to the client or the token of `access_token`, so it needs a secret or
        `service_role` key. Only `sign_out(jwt)` sends the JWT it is given.
        Only use it on a server. It shares the HTTP session and trace
        propagation of this client, and uses the timeout and retries of the
        `auth` options.
        """
        client = AsyncSupabaseAuthAdmin(
            str(self.auth_url),
            _SharedAsyncHttpSession(self.http_session),
            self._auth_admin_headers(),
            request_timeout=self._timeout_for(self._auth_options),
            retry=self._retry_for(self._auth_options.retry),
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    def _service_session(self, fallback: str | None) -> AsyncHttpSession:
        if self._access_token_callback is None:
            return _SharedAsyncHttpSession(self.http_session)
        return _AsyncAccessTokenHttpSession(
            self.http_session, self._access_token_callback, fallback
        )

    @cached_property
    @override
    def postgrest(self) -> AsyncPostgrestClient:
        client = AsyncPostgrestClient(
            str(self.rest_url),
            http_session=self._service_session(self._headers["Authorization"]),
            headers=self._service_headers(self._headers),
            schema=self._postgrest_options.schema,
            request_timeout=self._timeout_for(self._postgrest_options),
            retry=self._postgrest_options.retry,
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    @cached_property
    @override
    def storage(self) -> AsyncStorageClient:
        client = AsyncStorageClient(
            url=str(self.storage_url),
            headers=self._service_headers(self._headers),
            http_session=self._service_session(self._headers["Authorization"]),
            request_timeout=self._timeout_for(self._storage_options),
            max_retries=self._storage_options.max_retries,
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    @cached_property
    @override
    def functions(self) -> AsyncFunctionsClient:
        client = AsyncFunctionsClient(
            url=str(self.functions_url),
            headers=self._service_headers(self._functions_headers()),
            http_session=self._service_session(
                self._functions_authorization(self._headers["Authorization"])
            ),
            request_timeout=self._timeout_for(self._functions_options),
            retry=self._retry_for(self._functions_options.retry),
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    def schema(self, schema: str) -> AsyncPostgrestClient:
        """Select a schema to query or perform an function (rpc) call.

        The schema needs to be on the list of exposed schemas inside Supabase.
        """
        return self.postgrest.schema(schema)

    @override
    def _set_access_token(self, access_token: str) -> None:
        super()._set_access_token(access_token)
        if "realtime" in self.__dict__:
            self._send_realtime_token()

    def _send_realtime_token(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self.realtime.set_auth())
        self._realtime_auth_tasks.add(task)
        task.add_done_callback(self._realtime_auth_done)

    def _realtime_auth_done(self, task: asyncio.Task[None]) -> None:
        self._realtime_auth_tasks.discard(task)
        if not task.cancelled() and (exception := task.exception()) is not None:
            logger.warning(
                "could not send the access token to realtime: %s",
                type(exception).__name__,
            )

    async def _realtime_access_token(self) -> str | None:
        if self._access_token_callback is not None:
            return await self._access_token_callback() or self._access_token
        if self._auth is None or self._uses_secret_key:
            return self._access_token
        session = await self._auth.get_session()
        return self._access_token if session is None else session.access_token

    @cached_property
    def realtime(self) -> RealtimeClient:
        """The realtime client, which sends the access token of the session.

        It reads the token through `auth.get_session()` when it connects,
        joins a channel or sends a heartbeat, so an expiring session is
        refreshed first. Without a session, or on a client created with a
        secret or `service_role` key, it sends the `Authorization` token of
        this client, which is the API key by default. A refresh
        that fails raises from `subscribe()`. A client created with
        `access_token` awaits it instead, and sends the API key when it
        returns None.

        It connects when the first channel subscribes, and disconnects a while
        after its last channel is removed, or when this client is closed. When the
        connection drops, it reconnects and joins its channels again.
        """
        client = RealtimeClient(
            str(self.realtime_url),
            token_callback=self._realtime_access_token,
            heartbeat_interval=self._realtime_options.heartbeat_interval,
            heartbeat_timeout=self._realtime_options.heartbeat_timeout,
            timeout=self._realtime_options.timeout,
            max_queued_messages=self._realtime_options.max_queued_messages,
            allow_insecure_http=self._allow_insecure_http,
            http_session=self.http_session,
            headers=self._headers,
            transport=self._realtime_options.transport,
            disconnect_on_empty_channels_after=self._realtime_options.disconnect_on_empty_channels_after,
            originate_traces=self._originate_traces,
        )
        client.trace_propagator = self._trace_propagator
        return client


class Client(SupabaseClient[SyncHttpIO, SyncSupportedStorage]):
    """Sync Supabase client."""

    def __init__(
        self,
        supabase_url: str,
        supabase_key: str,
        http_session: HttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        postgrest: PostgrestClientOptions | None = None,
        auth: AuthClientOptions[SyncSupportedStorage] | None = None,
        storage: StorageClientOptions | None = None,
        functions: FunctionsClientOptions | None = None,
        trace_propagation: TracePropagationOptions | None = None,
        allow_insecure_http: bool = False,
        originate_traces: bool = True,
        access_token: Callable[[], str | None] | None = None,
    ) -> None:
        """Instantiate the client.

        See `SupabaseClient` for the arguments not listed here.

        Args:
            supabase_url: The URL of the Supabase project.
            supabase_key: The API key of the Supabase project.
            http_session: Sends the requests and stays open when the client
                is closed.
            headers: Headers sent with every request.
            request_timeout: Seconds a request may go without progress.
            retry: How failed requests are retried.
            postgrest: Options for the database client.
            auth: Options for the auth client.
            storage: Options for the storage client.
            functions: Options for the edge functions client.
            trace_propagation: Send the active OpenTelemetry trace context
                with each request, see `TracePropagationOptions`.
            allow_insecure_http: Accept an `http` URL on a non-loopback host.
            originate_traces: Give a request without a `traceparent` a new
                trace id, so the Supabase logs of every request have one.
            access_token: For a project that uses a third-party auth
                provider, such as Clerk, Firebase Auth, Auth0, AWS Cognito or
                WorkOS. It is called before every request to the database,
                storage and edge functions, possibly from several threads at
                once, and the JWT it returns is sent as the `Authorization`
                header. When it returns None, the API key is sent instead.
                The client has no auth client, so using its `auth` raises
                `SupabaseClientError`.

        Raises:
            ValueError: If `access_token` is given together with `auth` or an
                `Authorization` header.
        """
        self.http_session = http_session
        self._owns_http_session = False
        self._access_token_callback = access_token
        super().__init__(
            supabase_url,
            supabase_key,
            headers=headers,
            request_timeout=request_timeout,
            retry=retry,
            postgrest=postgrest,
            auth=auth,
            storage=storage,
            functions=functions,
            trace_propagation=trace_propagation,
            allow_insecure_http=allow_insecure_http,
            originate_traces=originate_traces,
            uses_access_token=access_token is not None,
        )
        if access_token is not None:
            self._auth: SyncSupabaseAuthClient | None = None
            return
        auth_client = SyncSupabaseAuthClient(
            url=str(self.auth_url),
            http_session=_SharedHttpSession(self.http_session),
            headers=self._headers,
            auto_refresh_token=self._auth_options.auto_refresh_token,
            storage=self._auth_options.session_storage,
            storage_key=self._auth_options.storage_key,
            flow_type=self._auth_options.flow_type,
            append_flow_id_to_redirects=self._auth_options.append_flow_id_to_redirects,
            request_timeout=self._timeout_for(self._auth_options),
            retry=self._retry_for(self._auth_options.retry),
            originate_traces=self._originate_traces,
        )
        auth_client.executor.trace_propagator = self._trace_propagator
        self._auth = auth_client
        auth_client.on_auth_state_change(self._listen_to_auth_events)

    @classmethod
    def create(
        cls,
        supabase_url: str,
        supabase_key: str,
        http_session: HttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        postgrest: PostgrestClientOptions | None = None,
        auth: AuthClientOptions[SyncSupportedStorage] | None = None,
        storage: StorageClientOptions | None = None,
        functions: FunctionsClientOptions | None = None,
        trace_propagation: TracePropagationOptions | None = None,
        allow_insecure_http: bool = False,
        originate_traces: bool = True,
        access_token: Callable[[], str | None] | None = None,
    ) -> Client:
        """Create a client that uses the session in the session storage, if any.

        An expiring session is refreshed first. When the auth service rejects
        its refresh token, the session is removed and the client starts
        without one. Any other error, like a failing session storage or an
        unreachable auth service, is raised.
        """
        client = cls(
            supabase_url,
            supabase_key,
            http_session,
            headers=headers,
            request_timeout=request_timeout,
            retry=retry,
            postgrest=postgrest,
            auth=auth,
            storage=storage,
            functions=functions,
            trace_propagation=trace_propagation,
            allow_insecure_http=allow_insecure_http,
            originate_traces=originate_traces,
            access_token=access_token,
        )
        client._restore_session(headers)
        return client

    def _restore_session(self, headers: Mapping[str, str] | None) -> None:
        if not self._uses_stored_session(headers):
            return
        try:
            session = self.auth.get_session()
        except (AuthRetryableError, AuthUnknownError):
            raise
        except AuthAPIError:
            session = None
        if session:
            self.auth._session_manager.schedule_refresh(session)
            self._set_access_token(session.access_token)

    def close(self) -> None:
        """Stop the auth auto-refresh and close the HTTP session the client created.

        A session passed in by the caller is left open. Closing the client
        more than once is safe.
        """
        if self._auth is not None:
            self._auth.stop_auto_refresh()
        if self._owns_http_session:
            self.http_session.__exit__(None, None, None)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @override
    def _without_auth(self, headers: Mapping[str, str]) -> Self:
        client = type(self)(
            str(self.supabase_url),
            self.supabase_key,
            _SharedHttpSession(self.http_session),
            headers=headers,
            request_timeout=self._request_timeout,
            retry=self._retry,
            postgrest=self._postgrest_options,
            auth=self._auth_options,
            storage=self._storage_options,
            functions=self._functions_options,
            allow_insecure_http=self._allow_insecure_http,
            originate_traces=self._originate_traces,
        )
        client._trace_propagator = self._trace_propagator
        client._auth = None
        return client

    @property
    @override
    def auth(self) -> SyncSupabaseAuthClient:
        if self._auth is None:
            raise self._no_auth_error()
        return self._auth

    @cached_property
    @override
    def auth_admin(self) -> SyncSupabaseAuthAdmin:
        """The auth admin client, which manages users and auth settings.

        It sends the API key of this client as the `Authorization` header,
        never the token of a signed in user, an `Authorization` header passed
        to the client or the token of `access_token`, so it needs a secret or
        `service_role` key. Only `sign_out(jwt)` sends the JWT it is given.
        Only use it on a server. It shares the HTTP session and trace
        propagation of this client, and uses the timeout and retries of the
        `auth` options.
        """
        client = SyncSupabaseAuthAdmin(
            str(self.auth_url),
            _SharedHttpSession(self.http_session),
            self._auth_admin_headers(),
            request_timeout=self._timeout_for(self._auth_options),
            retry=self._retry_for(self._auth_options.retry),
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    def _service_session(self, fallback: str | None) -> HttpSession:
        if self._access_token_callback is None:
            return _SharedHttpSession(self.http_session)
        return _AccessTokenHttpSession(
            self.http_session, self._access_token_callback, fallback
        )

    @cached_property
    @override
    def postgrest(self) -> SyncPostgrestClient:
        client = SyncPostgrestClient(
            str(self.rest_url),
            http_session=self._service_session(self._headers["Authorization"]),
            headers=self._service_headers(self._headers),
            schema=self._postgrest_options.schema,
            request_timeout=self._timeout_for(self._postgrest_options),
            retry=self._postgrest_options.retry,
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    @cached_property
    @override
    def storage(self) -> SyncStorageClient:
        client = SyncStorageClient(
            url=str(self.storage_url),
            headers=self._service_headers(self._headers),
            http_session=self._service_session(self._headers["Authorization"]),
            request_timeout=self._timeout_for(self._storage_options),
            max_retries=self._storage_options.max_retries,
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    @cached_property
    @override
    def functions(self) -> SyncFunctionsClient:
        client = SyncFunctionsClient(
            url=str(self.functions_url),
            headers=self._service_headers(self._functions_headers()),
            http_session=self._service_session(
                self._functions_authorization(self._headers["Authorization"])
            ),
            request_timeout=self._timeout_for(self._functions_options),
            retry=self._retry_for(self._functions_options.retry),
            originate_traces=self._originate_traces,
        )
        client.executor.trace_propagator = self._trace_propagator
        return client

    def schema(self, schema: str) -> SyncPostgrestClient:
        """Select a schema to query or perform an function (rpc) call.

        The schema needs to be on the list of exposed schemas inside Supabase.
        """
        return self.postgrest.schema(schema)
