from __future__ import annotations

import asyncio
import contextlib
import weakref
from collections.abc import Buffer, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Generic, Never, Self, cast, overload
from urllib.parse import quote

import websockets
from postgrest import Column, Filter, NullableColumn, Table, TableDefinition
from pydantic import ValidationError
from supabase_utils._logging import get_logger
from supabase_utils.http._tracing import trace_request
from supabase_utils.http.request import Request
from supabase_utils.types import JSONParser
from typing_extensions import TypeVar

from ._redact import RedactingLoggerAdapter, describe
from .exceptions import (
    RealtimeAPIError,
    RealtimeAuthorizationError,
    RealtimeChannelClosedError,
    RealtimeChannelNotJoinedError,
    RealtimeError,
    RealtimeNotConnectedError,
    RealtimePushRejectedError,
    RealtimeTimeoutError,
    _is_fatal,
    _join_error,
)
from .message import (
    SERVER_MESSAGE_EVENTS,
    BroadcastEvent,
    BroadcastEventMessage,
    BroadcastMessage,
    ChannelCloseMessage,
    ChannelErrorMessage,
    ErrorReplyMessage,
    Message,
    PostgresChangesMessage,
    PresenceDiffMessage,
    PresenceStateMessage,
    ReplyMessage,
    ServerMessageAdapter,
    SuccessReplyMessage,
    SystemMessage,
    TableChangesMessage,
    _table_changes,
)
from .presence import PresenceEvent, RealtimePresence
from .types import (
    BroadcastPersistence,
    ChannelEvents,
    ChannelStates,
    PostgresChangesBinding,
    RealtimeChannelBroadcastConfig,
    RealtimeChannelConfig,
    RealtimeChannelOptionsPayload,
    RealtimeChannelPostgresChangesOptions,
    RealtimeChannelPresenceConfig,
    RealtimePostgresChangesListenEvent,
    RealtimePresenceState,
    ReplayOption,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator, Mapping

    from supabase_utils.http.request import Response
    from supabase_utils.types import JSON
    from yarl import URL

    from .client import RealtimeClient
    from .message import PostgresRowChange

logger = RedactingLoggerAdapter(get_logger("realtime.channel"))

_REJOIN_DELAYS = (1.0, 2.0, 5.0, 10.0)


def _rejoin_delay(attempt: int) -> float:
    return _REJOIN_DELAYS[min(attempt, len(_REJOIN_DELAYS)) - 1]


_SERVER_POSTGRES_CHANGES_WAIT_TIMEOUT = 15.0
_POSTGRES_CHANGES_WAIT_GRACE = 10.0

Change = TypeVar("Change", covariant=True, default=Never)
"""The `TableChangesMessage` types of the bindings given a `Table` subclass,
which `RealtimeChannel.messages()` yields besides the `ChannelMessage` types."""


@dataclass(frozen=True)
class RealtimeChannelOptions(Generic[Change]):
    """The configuration a channel joins with.

    Each binding given a `Table` subclass adds the `TableChangesMessage` of
    its row type to the type parameter, so the messages of the channel are
    typed by the tables it listens to.
    """

    broadcast_ack: bool = False
    broadcast_self: bool = False
    broadcast_replay_since: int | None = None
    broadcast_replay_limit: int | None = None
    broadcast_replication_ready: bool = False
    presence_key: str = ""
    presence_enabled: bool = False
    """Turn presence on even when the channel has no presence listener."""
    is_private: bool = False
    token: str | None = None
    postgres_changes_bindings: Sequence[PostgresChangesBinding] = ()
    postgres_changes_wait: bool = False
    postgres_changes_wait_timeout: float | None = None
    _postgres_changes_tables: tuple[
        tuple[PostgresChangesBinding, TableDefinition[Any, Any, Any]], ...
    ] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "postgres_changes_bindings", tuple(self.postgres_changes_bindings)
        )

    def broadcast(
        self,
        ack: bool = False,
        listen_self: bool = False,
        replay_since: int | None = None,
        replay_limit: int | None = None,
        replication_ready: bool = False,
    ) -> Self:
        """
        Configure broadcast for the channel.

        Args:
            ack: When True, the server acknowledges each broadcast, and
                `send_broadcast()` waits for its reply and returns it.
            listen_self: When True, the channel also receives the broadcasts it sends.
            replay_since: When the channel joins, the server replays the messages it
                stored since this Unix timestamp in milliseconds. Only a private
                channel can replay.
            replay_limit: How many messages to replay at most, counting back from the
                most recent. It applies only with ``replay_since``.
            replication_ready: When True, the server emits a ``system`` message once
                the Postgres replication connection backing the channel is ready to stream
                changes. Its payload ``status`` is ``"ok"`` on success or ``"error"`` if the
                connection is not ready in time.

        Returns:
            A copy of these options with the broadcast settings.
        """
        return replace(
            self,
            broadcast_ack=ack,
            broadcast_self=listen_self,
            broadcast_replay_since=replay_since,
            broadcast_replay_limit=replay_limit,
            broadcast_replication_ready=replication_ready,
        )

    def presence(self, key: str = "", enabled: bool = False) -> Self:
        """
        Configure presence for the channel.

        Args:
            key: The key this connection's presence goes under. The server
                picks a new one on each join when it is empty.
            enabled: Turn presence on even when the channel has no
                listener from `RealtimeChannel.presence_events()` at subscribe,
                for an app that only reads `RealtimeChannel.presence_state()`.

        Returns:
            A copy of these options with the presence settings.
        """
        return replace(self, presence_key=key, presence_enabled=enabled)

    def private(self, private: bool = True) -> Self:
        """
        Set whether the channel is private. Only users the realtime policies
        of the project allow may join a private channel.

        Args:
            private: Whether the channel is private. Pass `False` to make it
                public again.

        Returns:
            A copy of these options with the privacy setting.
        """
        return replace(self, is_private=private)

    @overload
    def postgres_changes(
        self,
        event: RealtimePostgresChangesListenEvent,
        table: str | None = None,
        schema: str = "public",
        filter: str | None = None,
        id: int | None = None,
        select: Sequence[str] | None = None,
    ) -> RealtimeChannelOptions[Change]: ...

    @overload
    def postgres_changes[Row](
        self,
        event: RealtimePostgresChangesListenEvent,
        table: type[Table[Row, Any, Any]],
        schema: str | None = None,
        filter: Filter[Row] | str | None = None,
        id: int | None = None,
        select: Sequence[Column[Row, Any] | NullableColumn[Row, Any]]
        | Sequence[str]
        | None = None,
    ) -> RealtimeChannelOptions[Change | TableChangesMessage[Row]]: ...

    def postgres_changes(
        self,
        event: RealtimePostgresChangesListenEvent,
        table: type[Table[Any, Any, Any]] | str | None = None,
        schema: str | None = None,
        filter: Filter[Any] | str | None = None,
        id: int | None = None,
        select: Sequence[Column[Any, Any] | NullableColumn[Any, Any]]
        | Sequence[str]
        | None = None,
    ) -> RealtimeChannelOptions[Any]:
        """
        Listen for Postgres database changes.

        Args:
            event: The change event to listen for (``INSERT``, ``UPDATE``, ``DELETE`` or ``*``)
            table: The table to monitor, by name or as a ``Table`` subclass.
                Defaults to all tables. A change that matches a binding given a
                ``Table`` subclass is yielded as a `TableChangesMessage`, whose
                records read typed values through the columns of the table
            schema: The database schema to monitor. Defaults to the schema of
                a ``Table`` subclass, and to ``public``
            filter: Optional filter, evaluated server-side, as a typed
                ``Filter`` of the table or as a string in the form
                ``column=operator.value`` (e.g. ``"id=eq.1"`` or ``"title=like.%foo%"``).
                Supported operators: ``eq``, ``neq``, ``lt``, ``lte``, ``gt``, ``gte``,
                ``in`` (``"status=in.(active,pending)"``), ``like``, ``ilike``, ``is``
                (``"deleted_at=is.null"``), ``match``, ``imatch`` (POSIX regex),
                ``isdistinct`` (NULL-safe inequality). Any operator can be negated with
                the ``not.`` prefix (e.g. ``"status=not.in.(draft,archived)"``). Combine
                multiple conditions with commas to apply them as an ``AND``
                (e.g. ``"amount=gt.100,status=in.(open,pending)"``).
                A typed filter joins its ``&`` conditions with commas and sends ``~``
                on one condition as ``not.``; it raises ``ValueError`` for a ``|`` and
                for a ``~`` on a group, which the filter string cannot express:

                ```python
                (Messages.room_id == 200) & ~Messages.status.in_(["draft"])
                ```
            id: Not sent to the server, which gives each binding its own id in its reply
                to the join.
            select: Optional list of columns to receive instead of the full row.
                Reduces payload size (helpful for large ``bytea``/``jsonb`` columns). The
                listed columns must be selectable by the subscribing role. With a ``Table``
                subclass the primary key is always included, so a change can be told
                apart from the others.

        Returns:
            A copy of these options with the listener added.

        Raises:
            TypeError: When ``table`` is a class that is not a ``Table`` subclass.
        """
        names = None if select is None else _column_names(select)
        definition = None
        if isinstance(table, type):
            if not issubclass(table, Table):
                raise TypeError(f"{table.__name__} is not a Table subclass")
            definition = table.__table__
            if schema is None:
                schema = definition.schema
            if names is not None:
                names += [
                    column.name
                    for column in definition.primary_key
                    if column.name not in names
                ]
            table = definition.name
        if isinstance(filter, Filter):
            filter = filter._realtime_filter()
        binding = PostgresChangesBinding(
            event=event,
            table=table,
            schema="public" if schema is None else schema,
            filter=filter,
            select=names,
            id=id,
        )
        tables = self._postgres_changes_tables
        if definition is not None:
            tables = (*tables, (binding, definition))
        return replace(
            self,
            postgres_changes_bindings=(*self.postgres_changes_bindings, binding),
            _postgres_changes_tables=tables,
        )

    def wait_for_postgres_changes(self, timeout: float | None = None) -> Self:
        """
        Join the channel only once the server streams its Postgres changes.

        Without it, `RealtimeChannel.subscribe()` returns as soon as the
        server joins the channel, which can be before it streams the changes
        of the ``postgres_changes`` bindings, so a change made right after
        subscribing can be missed. With it, the server replies to every join
        of the channel, including the joins after a reconnect, only once it
        streams them, or rejects the join with its reason, which
        ``subscribe()`` raises as a `RealtimeChannelJoinError`, such as
        ``PostgresChangesSubscribeTimeout`` when the wait ran out.

        The client waits for the reply at least ``timeout`` plus 10 seconds,
        or 25 seconds without a ``timeout``, which covers the backoff the
        server takes before it rejects a join, so the rejection arrives before
        the client gives up. It has no effect on a channel without
        ``postgres_changes`` bindings, and needs Realtime v2.143.2 or later.

        Args:
            timeout: Seconds the server waits for the subscription. None
                leaves it to the server, which waits 15 seconds by default and
                lowers a longer wait to its own maximum.

        Returns:
            A copy of these options that waits for the Postgres changes.
        """
        return replace(
            self, postgres_changes_wait=True, postgres_changes_wait_timeout=timeout
        )

    def _join_timeout(self, timeout: float) -> float:
        if not self.postgres_changes_wait or not self.postgres_changes_bindings:
            return timeout
        wait = self.postgres_changes_wait_timeout
        if wait is None:
            wait = _SERVER_POSTGRES_CHANGES_WAIT_TIMEOUT
        return max(timeout, wait + _POSTGRES_CHANGES_WAIT_GRACE)

    def to_payload(self) -> RealtimeChannelOptionsPayload:
        replay = (
            ReplayOption(
                since=self.broadcast_replay_since,
                limit=self.broadcast_replay_limit,
            )
            if self.broadcast_replay_since is not None
            else None
        )
        wait_timeout = self.postgres_changes_wait_timeout
        postgres_changes_options = (
            RealtimeChannelPostgresChangesOptions(
                wait=True,
                timeout=None if wait_timeout is None else round(wait_timeout * 1000),
            )
            if self.postgres_changes_wait
            else None
        )
        return RealtimeChannelOptionsPayload(
            access_token=self.token,
            config=RealtimeChannelConfig(
                private=self.is_private,
                broadcast=RealtimeChannelBroadcastConfig(
                    ack=self.broadcast_ack,
                    self=self.broadcast_self,
                    replay=replay,
                    replication_ready=self.broadcast_replication_ready or None,
                ),
                presence=RealtimeChannelPresenceConfig(
                    key=self.presence_key,
                    enabled=self.presence_enabled,
                ),
                postgres_changes=list(self.postgres_changes_bindings),
                postgres_changes_options=postgres_changes_options,
            ),
        )


def _column_names(
    select: Sequence[Column[Any, Any] | NullableColumn[Any, Any]] | Sequence[str],
) -> list[str]:
    return [column if isinstance(column, str) else column.name for column in select]


@dataclass(frozen=True)
class ChannelStateChange:
    """
    Yielded by `RealtimeChannel.messages()` when the connection of a joined
    channel drops, with the state `ERRORED` and the error that dropped it, or
    when `RealtimeClient.aclose()` closes it, with the state `ERRORED` and no
    error, and when the client joined the channel again, after a dropped
    connection or a `ChannelErrorMessage` on a joined channel, with the state
    `JOINED`.
    """

    state: ChannelStates
    error: Exception | None = None


@dataclass(frozen=True)
class _ChannelFailed:
    error: Exception


QueuedMessage = Message | ChannelStateChange | _ChannelFailed

QueuedPresenceEvent = PresenceEvent | _ChannelFailed


@dataclass
class _MessageListener:
    queue: asyncio.Queue[QueuedMessage] | None = None


def _validate[T](validate: Callable[[Message], T], message: Message) -> T | None:
    try:
        return validate(message)
    except ValidationError:
        logger.warning("Ignoring an invalid %s", describe(message))
        return None


@dataclass
class _StreamListener:
    accepts: Callable[[Message], bool]
    dropping: bool = False


ChannelMessage = (
    SystemMessage
    | BroadcastMessage
    | PostgresChangesMessage
    | ChannelErrorMessage
    | ChannelCloseMessage
    | ChannelStateChange
    | Message
)


class RealtimeChannel(Generic[Change]):
    """
    Channel is an abstraction for a topic subscription on an existing socket connection.
    Each Channel has its own topic and a list of event-callbacks that respond to messages.
    Should only be instantiated through `AsyncRealtimeClient.channel(topic)`.
    """

    def __init__(
        self,
        socket: RealtimeClient,
        topic: str,
        options: RealtimeChannelOptions[Change] | None = None,
    ) -> None:
        """
        Initialize the Channel object.

        Args:
            socket: RealtimeClient object
            topic: Topic that it subscribes to on the realtime server
            options: Optional channel options.
        """
        self.socket = socket
        self.options: RealtimeChannelOptions[Change] = (
            options or RealtimeChannelOptions()
        )
        self.topic = topic
        self.presence: RealtimePresence = RealtimePresence()
        self.state = ChannelStates.CLOSED
        self.join_ref: str | None = None
        self._subscribe_attempt: object | None = None
        self._rejoin_pending = False
        self._rejoin_authorization_failed = False
        self._rejoin_attempt = 0
        self._rejoin_task: asyncio.Task[None] | None = None
        self._close_task: asyncio.Task[None] | None = None
        self._pending_subscribes = 0
        self._end_error: Exception | None = None
        self._presence_enabled = False
        self._presence_on = False
        self._presence_listeners: dict[asyncio.Queue[QueuedPresenceEvent], bool] = {}
        self._closed: asyncio.Future[Message] | None = None
        self._system_error: str | None = None
        self._message_listeners: dict[asyncio.Queue[QueuedMessage], bool] = {}
        self._stream_listeners: dict[asyncio.Queue[QueuedMessage], _StreamListener] = {}
        self._unread_messages: asyncio.Queue[QueuedMessage] = asyncio.Queue(
            maxsize=socket.max_queued_messages
        )
        self._dropping_unread = False
        self._tables_by_binding_id: dict[int, TableDefinition[Any, Any, Any]] = {}
        self.broadcast_endpoint_url = self._broadcast_endpoint_url()

    @property
    def joined(self) -> bool:
        return self.state == ChannelStates.JOINED

    def _receive(self, message: Message) -> None:
        if message.event == ChannelEvents.SYSTEM:
            self._remember_system_error(message)
        elif message.event not in (ChannelEvents.ERROR, ChannelEvents.CLOSE):
            self._system_error = None
        if message.event in (ChannelEvents.ERROR, ChannelEvents.CLOSE):
            if message.join_ref is not None and message.join_ref != self.join_ref:
                logger.debug("Ignoring %s of an earlier join", describe(message))
                return
            if message.event == ChannelEvents.CLOSE:
                self._on_close(message)
                return
            if self.state != ChannelStates.ERRORED:
                self._fail_pending_pushes()
                self._on_error()
        if message.event in (ChannelEvents.PRESENCE_STATE, ChannelEvents.PRESENCE_DIFF):
            self._apply_presence(message)
            return
        self._enqueue(message)

    def _remember_system_error(self, message: Message) -> None:
        reason = message.payload.get("message")
        error = message.payload.get("status") == "error" and isinstance(reason, str)
        self._system_error = reason if error else None

    def _fail_pending_pushes(self, cause: Exception | None = None) -> None:
        closed = self._closed
        self._closed = None
        if closed is None or closed.done():
            return
        reason = self._system_error if cause is None else None
        error = RealtimeChannelClosedError(self.topic, reason)
        error.__cause__ = cause
        closed.set_exception(error)
        closed.exception()

    def _apply_presence(self, message: Message) -> None:
        try:
            server_message = ServerMessageAdapter.validate_python(message)
        except ValueError:
            logger.warning(
                "Ignoring an invalid presence message: %s", describe(message)
            )
            return
        if isinstance(server_message, PresenceStateMessage):
            events = self.presence._on_state_event(
                server_message.payload, message.join_ref
            )
        elif isinstance(server_message, PresenceDiffMessage):
            events = self.presence._on_diff_event(
                server_message.payload, message.join_ref
            )
        else:
            return
        self._emit_presence(events)

    def _emit_presence(self, events: Sequence[QueuedPresenceEvent]) -> None:
        for event in events:
            self._publish(self._presence_listeners, event)

    def _enqueue(self, message: QueuedMessage) -> None:
        if not self._message_listeners and not self._stream_listeners:
            self._dropping_unread = self._put(
                self._unread_messages, message, self._dropping_unread
            )
        self._publish(self._message_listeners, message)
        for queue, listener in list(self._stream_listeners.items()):
            if isinstance(message, _ChannelFailed) or (
                isinstance(message, Message)
                and (message.event == ChannelEvents.CLOSE or listener.accepts(message))
            ):
                listener.dropping = self._put(queue, message, listener.dropping)

    def _publish[T](self, listeners: dict[asyncio.Queue[T], bool], message: T) -> None:
        for queue, dropping in list(listeners.items()):
            still_dropping = self._put(queue, message, dropping)
            if queue in listeners:
                listeners[queue] = still_dropping

    def _put[T](self, queue: asyncio.Queue[T], message: T, dropping: bool) -> bool:
        if queue.empty():
            dropping = False
        elif queue.full():
            queue.get_nowait()
            if not dropping:
                logger.warning(
                    "a message queue of channel %s is full, dropping its oldest "
                    "messages until it is read",
                    self.topic,
                )
            dropping = True
        queue.put_nowait(message)
        return dropping

    def _fail(self, error: Exception) -> None:
        self._end_error = error
        self._enqueue(_ChannelFailed(error))
        self._emit_presence([_ChannelFailed(error)])

    def _wait_for_rejoin(self, error: Exception | None) -> bool:
        if self._rejoin_pending:
            self.state = ChannelStates.ERRORED
            return True
        if self.state != ChannelStates.JOINED:
            return False
        logger.info("channel %s lost its connection", self.topic)
        self.state = ChannelStates.ERRORED
        self._rejoin_pending = True
        self._enqueue(ChannelStateChange(ChannelStates.ERRORED, error))
        return True

    def _on_connection_lost(self, error: Exception) -> bool:
        self._fail_pending_pushes(error)
        if self._wait_for_rejoin(error):
            return True
        self._on_error()
        self._fail(error)
        return False

    def _on_client_stopped(self) -> None:
        if self.state in (ChannelStates.JOINING, ChannelStates.ERRORED):
            self._subscribe_attempt = None
        self._fail_pending_pushes()
        if self._wait_for_rejoin(None):
            return
        self.state = ChannelStates.CLOSED
        self._emit_presence(self.presence._on_unsubscribe())

    def _on_error(self) -> None:
        if self.state in (ChannelStates.LEAVING, ChannelStates.CLOSED):
            return
        logger.info("channel %s errored", self.topic)
        joined = self.state == ChannelStates.JOINED
        self.state = ChannelStates.ERRORED
        if joined:
            self._rejoin_pending = True
            self._rejoin_task = asyncio.create_task(self._rejoin(wait_first=True))

    def _on_close(self, message: Message) -> None:
        self._fail_pending_pushes()
        if self.state == ChannelStates.LEAVING:
            self._enqueue(message)
            return
        logger.info("channel %s was closed by the server", self.topic)
        self.state = ChannelStates.CLOSED
        self._rejoin_pending = False
        self._enqueue(message)
        if not self._pending_subscribes:
            self._remove_from_client()
        self._emit_presence(self.presence._on_unsubscribe())
        self._fail(RealtimeChannelClosedError(self.topic, self._system_error))

    def _remove_from_client(self) -> None:
        if self.socket.channels.get(self.topic) is not self:
            return
        self.socket._remove_channel(self)
        self._close_task = asyncio.create_task(self._close_client_if_unused())

    async def _close_client_if_unused(self) -> None:
        try:
            await self.socket._close_if_unused()
        except Exception as error:
            logger.warning("could not close the unused connection: %r", error)

    async def __aenter__(self) -> Self:
        await self.subscribe()
        return self

    async def __aexit__(self, *args: object) -> None:
        try:
            await self.unsubscribe()
        except (
            websockets.ConnectionClosed,
            OSError,
            RealtimeNotConnectedError,
        ) as error:
            logger.warning("could not leave channel %s: %r", self.topic, error)

    async def subscribe(self) -> ReplyMessage:
        """
        Join the channel, connecting the client first if it is not connected.

        When the connection of the joined channel drops, the client joins it
        again on its own once it reconnected. After `RealtimeClient.aclose()`,
        it joins it again on the next connect. When the server reports an
        error of the channel with a `ChannelErrorMessage`, the client joins it
        again after 1, 2, 5 and then every 10 seconds, until a join succeeds.
        A join in flight that gets such an error is retried the same way, and
        this call keeps waiting for the later join.

        When the join fails, or the server closes the channel later, the
        channel is removed from the client, and the client disconnects once
        no channel is left.

        Returns:
            The server's reply to the join.

        Raises:
            RealtimeAuthorizationError: If the server rejects the access token, or
                the row level security policies deny the join of a private channel.
            RealtimeChannelJoinError: If the server rejects the join for another
                reason, given in its ``reason`` attribute, such as a Postgres
                changes subscription it could not confirm with
                `RealtimeChannelOptions.wait_for_postgres_changes()`.
            RealtimeTimeoutError: If the server does not reply within the
                ``request_timeout`` of the client, or the longer wait of
                `RealtimeChannelOptions.wait_for_postgres_changes()`.
            RealtimeNotConnectedError: If the connection drops before the server
                replies.
            RealtimeChannelClosedError: If the server closes the channel before it
                replies to the join.
            RealtimeError: If the ``postgres_changes`` bindings in the
                server's reply do not match the requested ones (the channel is left
                first), or if `unsubscribe()` or `RealtimeClient.aclose()` is called
                before the join completes.
        """
        self._raise_if_topic_is_taken()
        attempt = object()
        self._subscribe_attempt = attempt
        self._rejoin_pending = False
        self._rejoin_attempt = 0
        self.socket.channels[self.topic] = self
        self._presence_enabled = self.options.presence_enabled or bool(
            self._presence_listeners
        )
        self._pending_subscribes += 1
        try:
            await self.socket.connect()
            await self.socket._refresh_token()
            return await self._join(attempt, clear_messages=True)
        except BaseException as error:
            current = self._subscribe_attempt
            ended = current is attempt or current is None
            if ended and self.state != ChannelStates.JOINED:
                self._subscribe_attempt = None
                self.state = ChannelStates.CLOSED
                if isinstance(error, Exception) and self._end_error is None:
                    self._fail(error)
            raise
        finally:
            self._pending_subscribes -= 1
            if not self._pending_subscribes and self.state == ChannelStates.CLOSED:
                self._remove_from_client()

    async def _join(self, attempt: object, *, clear_messages: bool) -> ReplyMessage:
        while (reply := await self._join_once(attempt, clear_messages)) is None:
            await self._wait_before_rejoin(attempt)
            clear_messages = False
        return reply

    async def _wait_before_rejoin(self, attempt: object) -> None:
        while True:
            failure = self.socket._connection_failure
            if failure is not None and not failure.done():
                self._rejoin_attempt += 1
                delay = _rejoin_delay(self._rejoin_attempt)
                logger.info(
                    "joining channel %s again in %.0f seconds", self.topic, delay
                )
                stopped = asyncio.get_running_loop().create_future()
                self._closed = stopped
                await asyncio.wait(
                    (stopped, failure),
                    timeout=delay,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            self._raise_if_rejoin_ended(attempt, failure)
            try:
                await self.socket._refresh_token()
            except Exception as exception:
                logger.warning(
                    "could not refresh the access token to join %s again: %s",
                    self.topic,
                    type(exception).__name__,
                )
                continue
            self._raise_if_rejoin_ended(attempt, failure)
            return

    def _raise_if_rejoin_ended(
        self, attempt: object, failure: asyncio.Future[Message] | None
    ) -> None:
        self._raise_if_join_was_stopped(attempt)
        if self.state == ChannelStates.CLOSED:
            raise RealtimeChannelClosedError(self.topic, self._system_error)
        if failure is None or failure.done():
            raise RealtimeNotConnectedError(
                "RealtimeChannel.subscribe",
                f"the connection dropped before the join of {self.topic!r} completed",
            )

    async def _join_once(
        self, attempt: object, clear_messages: bool
    ) -> ReplyMessage | None:
        self._raise_if_join_was_stopped(attempt)
        self._raise_if_topic_is_taken()
        self.socket.channels[self.topic] = self
        if clear_messages:
            for queue in (
                self._unread_messages,
                *self._message_listeners,
                *self._stream_listeners,
            ):
                while not queue.empty():
                    queue.get_nowait()
            for queue in self._presence_listeners:
                events = [queue.get_nowait() for _ in range(queue.qsize())]
                for event in events:
                    if not isinstance(event, _ChannelFailed):
                        queue.put_nowait(event)
        options = replace(self.options, presence_enabled=self._presence_enabled)
        if self.socket.last_token is not None:
            options = replace(options, token=self.socket.last_token)
        payload = options.to_payload()
        join_ref = self.socket._make_ref()
        message = Message(
            topic=self.topic,
            event=ChannelEvents.JOIN,
            payload=payload.model_dump(exclude_none=True),
            ref=join_ref,
            join_ref=join_ref,
        )
        self._fail_pending_pushes()
        self.join_ref = join_ref
        self._system_error = None
        self._end_error = None
        self._closed = asyncio.get_running_loop().create_future()
        self.presence._on_join(join_ref)
        self._presence_on = self._presence_enabled
        self.state = ChannelStates.JOINING
        failure = self.socket._connection_failure
        try:
            msg = await self.socket._send(
                message,
                reply_timeout=options._join_timeout(self.socket.request_timeout),
                channel_closed=self._closed,
            )
        except asyncio.CancelledError:
            await self._stop_cancelled_join(attempt, join_ref, failure)
            raise
        except Exception as exc:
            self._raise_if_join_was_stopped(attempt)
            connection_failed = failure is not None and failure.done()
            if self.state == ChannelStates.ERRORED and not connection_failed:
                return None
            self.state = ChannelStates.CLOSED
            if isinstance(exc, RealtimeTimeoutError) and not connection_failed:
                await self._leave_cancelled_join(join_ref, failure)
                raise
            if connection_failed or isinstance(
                exc, (websockets.ConnectionClosed, OSError)
            ):
                cause = (
                    exc.__cause__
                    if isinstance(exc, RealtimeChannelClosedError)
                    else None
                )
                raise RealtimeNotConnectedError(
                    "RealtimeChannel.subscribe",
                    f"the connection dropped before the join of {self.topic!r} completed",
                ) from cause or exc
            raise
        logger.debug("join reply on %s: %s", self.topic, msg.payload.status)
        self._raise_if_join_was_stopped(attempt)
        if self.state == ChannelStates.ERRORED:
            return None
        if not isinstance(msg.payload, SuccessReplyMessage):
            self.state = ChannelStates.CLOSED
            reason = msg.payload.response.get("reason")
            raise _join_error(
                self.topic,
                reason if isinstance(reason, str) else repr(msg.payload.response),
            )
        server_bindings = msg.payload.response.postgres_changes
        if not self._postgres_changes_match(server_bindings):
            with contextlib.suppress(Exception):
                await self.unsubscribe()
            raise RealtimeError(
                "mismatch between server and client bindings for postgres changes"
            )
        self._map_binding_ids(server_bindings or ())
        if self.state == ChannelStates.JOINING:
            self.state = ChannelStates.JOINED
            self._rejoin_attempt = 0
        try:
            await self.socket._send_token_if_changed(self, payload.access_token)
        except asyncio.CancelledError:
            await self._stop_cancelled_join(attempt, join_ref, failure)
            raise
        return msg

    async def _rejoin(self, *, wait_first: bool = False) -> None:
        if not wait_first:
            self._rejoin_attempt = 0
        while self._rejoin_pending:
            attempt = object()
            self._subscribe_attempt = attempt
            try:
                if wait_first:
                    await self._wait_before_rejoin(attempt)
                await self._join(attempt, clear_messages=False)
            except Exception as error:
                if self._subscribe_attempt is not attempt or not self._rejoin_pending:
                    return
                retry_authorization = (
                    isinstance(error, RealtimeAuthorizationError)
                    and not self._rejoin_authorization_failed
                )
                if _is_fatal(error) and not retry_authorization:
                    self._fail_rejoin(error)
                    return
                self._rejoin_authorization_failed = isinstance(
                    error, RealtimeAuthorizationError
                )
                self.state = ChannelStates.ERRORED
                logger.warning("could not join channel %s again: %r", self.topic, error)
                if wait_first and self.socket._is_connected():
                    continue
                return
            if (
                self._subscribe_attempt is not attempt
                or self.state != ChannelStates.JOINED
            ):
                return
            self._rejoin_pending = False
            self._rejoin_authorization_failed = False
            logger.info("joined channel %s again", self.topic)
            self._enqueue(ChannelStateChange(ChannelStates.JOINED))
            return

    def _fail_rejoin(self, error: Exception) -> None:
        logger.error("gave up joining channel %s again: %r", self.topic, error)
        self._rejoin_pending = False
        self._rejoin_authorization_failed = False
        self._subscribe_attempt = None
        self.state = ChannelStates.CLOSED
        self._fail_pending_pushes()
        self._remove_from_client()
        self._emit_presence(self.presence._on_unsubscribe())
        self._fail(error)

    def _map_binding_ids(self, server_bindings: Sequence[PostgresRowChange]) -> None:
        tables = dict(self.options._postgres_changes_tables)
        self._tables_by_binding_id = {
            server.id: tables[client]
            for client, server in zip(
                self.options.postgres_changes_bindings, server_bindings, strict=False
            )
            if client in tables
        }

    def _postgres_changes_match(
        self, server_bindings: Sequence[PostgresRowChange] | None
    ) -> bool:
        if server_bindings is None:
            return True
        client_bindings = self.options.postgres_changes_bindings
        if len(server_bindings) < len(client_bindings):
            return False
        return all(
            (server.event, server.schema_, server.table, server.filter)
            == (client.event, client.schema, client.table, client.filter)
            for client, server in zip(client_bindings, server_bindings, strict=False)
        )

    def _raise_if_join_was_stopped(self, attempt: object) -> None:
        if self._subscribe_attempt is not attempt:
            raise RealtimeError(
                f"the join of channel {self.topic!r} was stopped by unsubscribe() "
                "or a closed connection before it completed"
            )

    async def _stop_cancelled_join(
        self,
        attempt: object,
        join_ref: str,
        failure: asyncio.Future[Message] | None,
    ) -> None:
        if self._subscribe_attempt is not attempt:
            return
        self.state = ChannelStates.CLOSED
        self._subscribe_attempt = None
        await self._leave_cancelled_join(join_ref, failure)

    async def _leave_cancelled_join(
        self, join_ref: str, failure: asyncio.Future[Message] | None
    ) -> None:
        if self.socket._connection_failure is not failure:
            return
        leave = Message(
            topic=self.topic,
            event=ChannelEvents.LEAVE,
            ref=self.socket._make_ref(),
            join_ref=join_ref,
            payload={},
        )
        with contextlib.suppress(Exception):
            async with asyncio.timeout(self.socket.request_timeout):
                await self.socket._send_no_wait(leave)

    def _raise_if_topic_is_taken(self) -> None:
        if self.socket.channels.get(self.topic, self) is not self:
            raise ValueError(
                f"another channel is already registered for {self.topic!r}"
            )

    def messages(self) -> AsyncGenerator[ChannelMessage | Change]:
        """
        The messages of the channel, in the order they arrived.

        Every iterator gets its own copy of the messages that arrive after its
        first read, so several loops can read the same channel. Messages that
        arrive while no iterator exists, like those right after `subscribe()`,
        are kept for the next one, and so are the unread messages of the last
        iterator when it is closed. Leaving an ``async for`` loop does not
        close it, so wrap it in `contextlib.aclosing` to hand its unread
        messages to the next loop.

        A postgres change that matched a binding given a `Table` subclass is a
        `TableChangesMessage` of its row type, and any other one a
        `PostgresChangesMessage`. A message of an event that this version does
        not know is yielded as a raw `Message`, and one that does not validate
        is logged and skipped, so the stream goes on.

        It also yields a `ChannelStateChange` when the connection of the
        joined channel drops or the client is closed, and when the client
        joined it again. Each iterator keeps at most
        ``max_queued_messages`` of the client until they are read;
        when the queue is full, the oldest message is dropped and a warning is
        logged. Presence events are not yielded here: read them from
        `presence_events()`.

        Returns:
            An async generator over each message of the channel, and each
            `ChannelStateChange`.

        Raises:
            RealtimeNotConnectedError: If the client is not connected, is closed
                while waiting for a message, or the channel was unsubscribed and
                its queued messages were read.
            RealtimeChannelClosedError: If the server closed the channel, after
                the `ChannelCloseMessage` is yielded.
            Exception: The error that ended the channel, such as an
                `RealtimeAuthorizationError` when the client could not join it again after
                a reconnect, the error that a failed `subscribe()` raised, or the
                error that dropped the connection of a channel that was not joined.
        """
        listener = _MessageListener()
        messages = self._listen_messages(listener)
        weakref.finalize(messages, self._remove_message_listener, listener)
        return messages

    async def _listen_messages(
        self, listener: _MessageListener
    ) -> AsyncGenerator[ChannelMessage | Change]:
        queue = self._add_message_listener()
        listener.queue = queue
        try:
            while True:
                if queue.empty():
                    self._raise_if_removed("RealtimeChannel.messages")
                    message = await self.socket._next_message(queue)
                else:
                    message = queue.get_nowait()
                if isinstance(message, ChannelStateChange):
                    yield message
                    continue
                if isinstance(message, _ChannelFailed):
                    raise message.error
                if message.event not in SERVER_MESSAGE_EVENTS:
                    yield message
                    continue
                server_message = _validate(
                    ServerMessageAdapter.validate_python, message
                )
                if server_message is None or isinstance(
                    server_message, (PresenceStateMessage, PresenceDiffMessage)
                ):
                    continue
                if isinstance(server_message, PostgresChangesMessage):
                    table = self._postgres_changes_table(server_message.payload.ids)
                    if table is not None:
                        yield cast("Change", _table_changes(server_message, table))
                        continue
                yield server_message
        finally:
            self._remove_message_listener(listener)

    def _add_message_listener(self) -> asyncio.Queue[QueuedMessage]:
        queue: asyncio.Queue[QueuedMessage] = asyncio.Queue(
            maxsize=self.socket.max_queued_messages
        )
        if self._message_listeners:
            self._message_listeners[queue] = False
            return queue
        unread, self._unread_messages = self._unread_messages, queue
        self._message_listeners[unread] = self._dropping_unread
        self._dropping_unread = False
        return unread

    def _remove_message_listener(self, listener: _MessageListener) -> None:
        queue, listener.queue = listener.queue, None
        if queue is None:
            return
        dropping = self._message_listeners.pop(queue)
        if not self._message_listeners:
            self._unread_messages = queue
            self._dropping_unread = dropping

    def _postgres_changes_table(
        self, ids: Sequence[int]
    ) -> TableDefinition[Any, Any, Any] | None:
        tables = self._tables_by_binding_id
        return next((tables[id] for id in ids if id in tables), None)

    def postgres_changes[Row](
        self, table: type[Table[Row, Any, Any]]
    ) -> AsyncGenerator[TableChangesMessage[Row]]:
        """
        Listen for the changes of one table.

        The listener is registered when this is called, so call it before
        `subscribe()` to get every change. Called later, it takes the changes
        of ``table`` that arrived while nothing read the channel. It yields
        the `TableChangesMessage` of each change that matched a binding given
        ``table``, in the order they arrived, and logs and skips a change that
        does not validate. At most ``max_queued_messages`` of the client are
        kept until they are read. The listener is removed when the iterator is
        closed or garbage collected.

        Args:
            table: A `Table` subclass that a binding of the channel options
                was given with `RealtimeChannelOptions.postgres_changes()`.

        Returns:
            An async generator over the changes of ``table``.

        Raises:
            ValueError: If no binding of the channel options was given
                ``table``, since the listener would never receive a change.
            RealtimeNotConnectedError: As `messages()` raises it, while
                reading.
            Exception: The error that ended the channel, as `messages()`
                raises it, while reading.
        """
        definition = table.__table__
        tables = self.options._postgres_changes_tables
        if all(bound is not definition for _, bound in tables):
            raise ValueError(
                f"no postgres_changes binding of channel {self.topic!r} was given "
                f"{table.__name__}; add one with RealtimeChannelOptions.postgres_changes()"
            )

        def accepts(message: Message) -> bool:
            return message.event == ChannelEvents.POSTGRES_CHANGES and (
                not self.joined or self._matches_table(message, definition)
            )

        queue = self._add_stream_listener(accepts)
        changes = self._listen_table_changes(queue, definition)
        weakref.finalize(changes, self._stream_listeners.pop, queue, None)
        return changes

    def _matches_table(
        self, message: Message, definition: TableDefinition[Any, Any, Any]
    ) -> bool:
        ids = message.payload.get("ids")
        tables = self._tables_by_binding_id
        return isinstance(ids, list) and any(
            isinstance(id, int) and tables.get(id) is definition for id in ids
        )

    @overload
    def broadcasts(self, event: str) -> AsyncGenerator[BroadcastMessage]: ...

    @overload
    def broadcasts[Event: BroadcastEvent](
        self, event: type[Event]
    ) -> AsyncGenerator[BroadcastEventMessage[Event]]: ...

    def broadcasts(
        self, event: str | type[BroadcastEvent]
    ) -> AsyncGenerator[BroadcastMessage] | AsyncGenerator[BroadcastEventMessage[Any]]:
        """
        Listen for the broadcasts of one event.

        The listener is registered when this is called, so call it before
        `subscribe()` to get every broadcast. Called later, it takes the
        broadcasts of the event that arrived while nothing read the channel.
        It yields them in the order they arrived, and logs and skips a
        broadcast that does not validate. At most
        ``max_queued_messages`` of the client are kept until they are read.
        The listener is removed when the iterator is closed or garbage
        collected.

        Given a `BroadcastEvent` subclass, it yields the broadcasts of the
        event named by its ``__event__`` as `BroadcastEventMessage`, whose
        `BroadcastEventMessage.decode()` validates the payload, so a payload
        that does not validate neither ends the stream nor is dropped.

        Args:
            event: The name of the event, or a `BroadcastEvent` subclass
                that names it.

        Returns:
            An async generator over the broadcasts of the event, as
            `BroadcastMessage` for a name.

        Raises:
            TypeError: If ``event`` is a class without a string
                ``__event__``.
            RealtimeNotConnectedError: As `messages()` raises it, while
                reading.
            Exception: The error that ended the channel, as `messages()`
                raises it, while reading.

        Examples:
            Decode the broadcasts of an event:

            ```python
            async for message in channel.broadcasts(Cursor):
                cursor = message.decode()
            ```
        """
        if isinstance(event, str):
            name, model = event, None
        else:
            name = getattr(event, "__event__", None)
            if not isinstance(name, str):
                raise TypeError(
                    f"{event.__name__} names no broadcast event; set its __event__"
                )
            model = event

        def accepts(message: Message) -> bool:
            return (
                message.event == ChannelEvents.BROADCAST
                and message.payload.get("event") == name
            )

        queue = self._add_stream_listener(accepts)
        if model is None:
            broadcasts = self._listen_broadcasts(queue)
        else:
            broadcasts = self._listen_broadcast_events(queue, model)
        weakref.finalize(broadcasts, self._stream_listeners.pop, queue, None)
        return broadcasts

    def _add_stream_listener(
        self, accepts: Callable[[Message], bool]
    ) -> asyncio.Queue[QueuedMessage]:
        queue: asyncio.Queue[QueuedMessage] = asyncio.Queue(
            maxsize=self.socket.max_queued_messages
        )
        unread = self._unread_messages
        kept = [unread.get_nowait() for _ in range(unread.qsize())]
        for message in kept:
            if isinstance(message, _ChannelFailed):
                queue.put_nowait(message)
            if isinstance(message, Message) and accepts(message):
                queue.put_nowait(message)
            else:
                unread.put_nowait(message)
        self._stream_listeners[queue] = _StreamListener(accepts)
        return queue

    def _raise_if_removed(self, func_name: str) -> None:
        if self.socket.channels.get(self.topic) is self:
            return
        if self.state == ChannelStates.CLOSED and self._end_error is not None:
            raise self._end_error
        raise RealtimeNotConnectedError(func_name, "the channel was unsubscribed")

    async def _next_stream_message(
        self, queue: asyncio.Queue[QueuedMessage], func_name: str
    ) -> Message:
        while True:
            if queue.empty():
                self._raise_if_removed(func_name)
                message = await self.socket._next_message(queue, func_name)
            else:
                message = queue.get_nowait()
            if isinstance(message, _ChannelFailed):
                raise message.error
            if isinstance(message, Message) and message.event != ChannelEvents.CLOSE:
                return message

    async def _listen_table_changes[Row](
        self,
        queue: asyncio.Queue[QueuedMessage],
        definition: TableDefinition[Row, Any, Any],
    ) -> AsyncGenerator[TableChangesMessage[Row]]:
        try:
            while True:
                message = await self._next_stream_message(
                    queue, "RealtimeChannel.postgres_changes"
                )
                if not self._matches_table(message, definition):
                    continue
                change = _validate(PostgresChangesMessage.model_validate, message)
                if change is not None:
                    yield _table_changes(change, definition)
        finally:
            self._stream_listeners.pop(queue, None)

    async def _listen_broadcasts(
        self, queue: asyncio.Queue[QueuedMessage]
    ) -> AsyncGenerator[BroadcastMessage]:
        try:
            while True:
                message = await self._next_stream_message(
                    queue, "RealtimeChannel.broadcasts"
                )
                broadcast = _validate(BroadcastMessage.model_validate, message)
                if broadcast is not None:
                    yield broadcast
        finally:
            self._stream_listeners.pop(queue, None)

    async def _listen_broadcast_events[Event: BroadcastEvent](
        self, queue: asyncio.Queue[QueuedMessage], model: type[Event]
    ) -> AsyncGenerator[BroadcastEventMessage[Event]]:
        async with contextlib.aclosing(self._listen_broadcasts(queue)) as broadcasts:
            async for message in broadcasts:
                yield BroadcastEventMessage(message.topic, message.payload, model)

    def presence_events(self) -> AsyncGenerator[PresenceEvent]:
        """
        Listen for the presence events of the channel.

        The listener is registered when this is called, so call it before
        `subscribe()`: a channel with a presence listener at subscribe turns
        presence on. For each change of the presence state, it yields a
        `PresenceJoin` per key with joined presences, then a `PresenceLeave`
        per key with left presences, then a `PresenceSync`. Unsubscribing, or
        a close by the server, yields a `PresenceLeave` for every key, then a
        `PresenceSync`. At most
        ``max_queued_messages`` of the client are kept until they are read.
        The listener is removed when the iterator is closed or garbage
        collected.

        Returns:
            An async generator over the presence events of the channel.

        Raises:
            RealtimeError: If the channel is joining or joined with
                presence off, since the listener would never receive an event.
                Add the listener before `subscribe()`, or turn presence on with
                `RealtimeChannelOptions.presence(enabled=True)`.
            Exception: The error that ended the channel, as `messages()`
                raises it, while reading.
        """
        joining_or_joined = self.state in (
            ChannelStates.JOINING,
            ChannelStates.JOINED,
            ChannelStates.ERRORED,
        )
        if joining_or_joined and not self._presence_on:
            raise RealtimeError(
                f"channel {self.topic!r} joined with presence off, so a presence "
                "listener would never receive an event; call presence_events() "
                "before subscribe() or set RealtimeChannelOptions.presence(enabled=True)"
            )
        queue: asyncio.Queue[QueuedPresenceEvent] = asyncio.Queue(
            maxsize=self.socket.max_queued_messages
        )
        if self.state == ChannelStates.CLOSED and self._end_error is not None:
            queue.put_nowait(_ChannelFailed(self._end_error))
        self._presence_listeners[queue] = False
        events = self._listen_presence(queue)
        weakref.finalize(events, self._presence_listeners.pop, queue, None)
        return events

    async def _listen_presence(
        self, queue: asyncio.Queue[QueuedPresenceEvent]
    ) -> AsyncGenerator[PresenceEvent]:
        try:
            while True:
                if queue.empty():
                    event = await self.socket._next_message(
                        queue, "RealtimeChannel.presence_events"
                    )
                else:
                    event = queue.get_nowait()
                if isinstance(event, _ChannelFailed):
                    raise event.error
                yield event
        finally:
            self._presence_listeners.pop(queue, None)

    async def unsubscribe(self) -> None:
        self._subscribe_attempt = None
        self._end_error = None
        self._rejoin_pending = False
        needs_leave = self.state in (ChannelStates.JOINED, ChannelStates.JOINING)
        self.state = ChannelStates.LEAVING
        self.socket._remove_channel(self)
        self._emit_presence(self.presence._on_unsubscribe())
        self._fail_pending_pushes()
        try:
            if needs_leave:
                await self._send_event(
                    "RealtimeChannel.unsubscribe", ChannelEvents.LEAVE, payload={}
                )
        finally:
            if self._subscribe_attempt is None:
                self.state = ChannelStates.CLOSED
                self._enqueue(
                    Message(
                        topic=self.topic,
                        event=ChannelEvents.CLOSE,
                        payload={},
                        ref=self.join_ref,
                        join_ref=self.join_ref,
                    )
                )
            await self.socket._close_if_unused()

    async def track(self, user_status: Mapping[str, JSON]) -> None:
        """
        Publish the presence of this connection, or replace it.

        The server removes it when the channel ends, so after the channel is
        joined again (`messages` yields a `ChannelStateChange` with the state
        `JOINED`), call `track()` again to be present.

        Wait at most ``request_timeout`` seconds of the client for the reply, or
        wrap the call in ``asyncio.timeout()`` for a shorter wait.

        Args:
            user_status: The presence payload, a JSON object.

        Raises:
            RealtimeChannelNotJoinedError: If the channel is not joined.
            RealtimeNotConnectedError: If the connection is closed or already failed
                when the message is sent.
            RealtimePushRejectedError: If the server replies with an error.
            RealtimeTimeoutError: If the server does not reply in time.
            RealtimeChannelClosedError: If the channel closes or errors, or the
                connection drops, before the server replies, for example when
                the server closes it for going over the presence rate limit.
        """
        join_ref = self.join_ref
        await self.send_presence("track", dict(user_status))
        if self.join_ref == join_ref:
            self._presence_on = True

    async def untrack(self) -> None:
        """
        Remove the presence of this connection.

        Wait at most ``request_timeout`` seconds of the client for the reply, or
        wrap the call in ``asyncio.timeout()`` for a shorter wait.

        Raises:
            RealtimeChannelNotJoinedError: If the channel is not joined.
            RealtimeNotConnectedError: If the connection is closed or already failed
                when the message is sent.
            RealtimePushRejectedError: If the server replies with an error.
            RealtimeTimeoutError: If the server does not reply in time.
            RealtimeChannelClosedError: If the channel closes or errors, or the
                connection drops, before the server replies.
        """
        await self._send_presence("untrack", {"event": "untrack"})

    def presence_state(self) -> RealtimePresenceState:
        """
        Get a snapshot of the presence state of this channel.

        Later presence messages do not change the returned value.

        Returns:
            Dictionary mapping presence keys to lists of presence payloads
        """
        return {key: list(presences) for key, presences in self.presence.state.items()}

    async def _send_event(
        self, func_name: str, event: ChannelEvents, payload: Mapping[str, JSON | bytes]
    ) -> ReplyMessage:
        message = Message(
            topic=self.topic,
            event=event,
            ref=self.socket._make_ref(),
            join_ref=self.join_ref,
            payload=payload,
        )
        with _raise_not_connected(self.socket, func_name, self.topic):
            return await self.socket._send(message)

    async def _send_event_no_wait(
        self, func_name: str, event: ChannelEvents, payload: Mapping[str, JSON | bytes]
    ) -> None:
        message = Message(
            topic=self.topic,
            event=event,
            ref=self.socket._make_ref(),
            join_ref=self.join_ref,
            payload=payload,
        )
        with _raise_not_connected(self.socket, func_name, self.topic):
            await self.socket._send_no_wait(message)

    async def send_broadcast(
        self,
        event: str,
        data: JSON | Buffer,
        *,
        persist: BroadcastPersistence | None = None,
    ) -> ReplyMessage | None:
        """
        Send a broadcast message through this channel.

        The channel must be joined. To broadcast without subscribing, use
        `http_send()`. Without ``broadcast_ack``, returning means the message
        was written to the connection, not that the server received it. With
        it, the call waits at most ``request_timeout`` seconds of the client for the
        server's reply and returns it.

        Args:
            event: The name of the broadcast event
            data: The payload to broadcast. A bytes-like object, such as
                ``bytes``, ``bytearray`` or ``memoryview``, is sent as a binary frame,
                and receivers get it as ``bytes`` in ``BroadcastPayload.payload``.
                Anything else is sent as JSON.
            persist: Stores the message on the server so that it can be
                replayed. Only ``broadcast_ack`` tells whether it was stored.

        Returns:
            With ``broadcast_ack``, the server's reply. Otherwise None.

        Raises:
            ValueError: If ``persist`` is set on a channel that is not
                private, or if the message is sent as a binary frame and the
                topic or the event is longer than 255 bytes in UTF-8.
            RealtimeChannelNotJoinedError: If the channel is not joined.
            RealtimePushRejectedError: With ``broadcast_ack``, if the server replies
                with an error. Its ``code`` is ``persistence_unauthorized`` or
                ``persistence_failed`` when the message was delivered but not
                stored, and ``persistence_invalid_ttl`` when the server refused
                the ``ttl`` and neither delivered nor stored it.
            RealtimeTimeoutError: With ``broadcast_ack``, if the server does
                not reply in time.
            RealtimeChannelClosedError: With ``broadcast_ack``, if the channel closes
                or errors, or the connection drops, before the server replies.
            RealtimeNotConnectedError: If the connection is closed or already failed.
                The error that closed or failed it, such as a
                ``websockets.ConnectionClosed`` or a `TimeoutError` when a
                heartbeat timed out, is the ``__cause__``.
        """
        self._check_persist("send_broadcast", persist)
        if not self.joined:
            raise RealtimeChannelNotJoinedError(
                "RealtimeChannel.send_broadcast", self.topic
            )
        if isinstance(data, Buffer):
            data = bytes(data)
        payload: dict[str, JSON | bytes] = {
            "type": "broadcast",
            "event": event,
            "payload": data,
        }
        if persist is not None:
            payload["meta"] = {"persist": persist._metadata()}
        if not self.options.broadcast_ack:
            await self._send_event_no_wait(
                "RealtimeChannel.send_broadcast", ChannelEvents.BROADCAST, payload
            )
            return None
        return await self._push(
            "RealtimeChannel.send_broadcast",
            "broadcast",
            ChannelEvents.BROADCAST,
            payload,
        )

    async def http_send(
        self,
        event: str,
        data: Mapping[str, JSON] | Buffer,
        *,
        persist: BroadcastPersistence | None = None,
    ) -> None:
        """
        Send a broadcast message through the Realtime REST API.

        The channel does not need to be subscribed, and the WebSocket
        connection is not used, so this suits fire and forget broadcasts from
        server code. The request is never retried, since a retry could
        deliver the broadcast twice. Returning means the server accepted the
        broadcast. The call may take the ``request_timeout`` of the client. Wrap it
        in ``asyncio.timeout()`` to give it less.

        Args:
            event: The name of the broadcast event
            data: The payload to broadcast, a JSON object. A bytes-like
                object is sent unchanged as ``application/octet-stream``.
            persist: Asks the server to store the message so that it can be
                replayed. The server stores it after it answers, so returning does
                not mean the message was stored.

        Raises:
            ValueError: If ``persist`` is set on a channel that is not
                private.
            RealtimeError: If the client has no ``http_session``.
            RealtimeAPIError: If the server answers with a status other
                than 202.
            RealtimeTimeoutError: If the call takes longer than the
                ``request_timeout`` of the client.
            SupabaseTransportError: If the request fails before a response
                is read.
        """
        self._check_persist("http_send", persist)
        session = self.socket.http_session
        if session is None:
            raise RealtimeError(
                "RealtimeChannel.http_send() needs the http_session of the RealtimeClient"
            )
        seconds = self.socket.request_timeout
        deadline = asyncio.timeout(seconds)
        try:
            async with deadline:
                response = await session.send(
                    await self._http_send_request(event, data, persist)
                )
        except TimeoutError:
            if deadline.expired():
                raise RealtimeTimeoutError("broadcast", self.topic, seconds) from None
            raise
        if response.status_code != 202:
            raise RealtimeAPIError(
                _error_message(response),
                status_code=response.status_code,
                response=response,
            )

    async def _http_send_request(
        self,
        event: str,
        data: Mapping[str, JSON] | Buffer,
        persist: BroadcastPersistence | None,
    ) -> Request:
        if isinstance(data, Buffer):
            content, content_type = bytes(data), "application/octet-stream"
        else:
            content, content_type = JSONParser.dump_json(dict(data)), "application/json"
        headers = self.socket.headers.override("Content-Type", content_type)
        if token := await self.socket._access_token():
            headers = headers.override("Authorization", f"Bearer {token}")
        url = self.broadcast_endpoint_url.joinpath(
            quote(self.topic.removeprefix("realtime:"), safe=""),
            "events",
            quote(event, safe=""),
            encoded=True,
        )
        if self.options.is_private:
            url = url.update_query(private="true")
        if persist is not None:
            url = url.update_query(persist._query())
        request = Request(
            url=url,
            method="POST",
            headers=headers,
            content=content,
            delay=None,
            retry=False,
        )
        request, _ = trace_request(
            request,
            self.socket.url,
            propagator=self.socket.trace_propagator,
            originate=self.socket.originate_traces,
        )
        return request

    def _check_persist(
        self, func_name: str, persist: BroadcastPersistence | None
    ) -> None:
        if persist is not None and not self.options.is_private:
            raise ValueError(
                f"RealtimeChannel.{func_name}() can only persist a message on a "
                f"private channel, and {self.topic!r} is public; nothing was sent"
            )

    def _broadcast_endpoint_url(self) -> URL:
        return self.socket.http_endpoint.joinpath("api", "broadcast")

    async def send_presence(self, event: str, data: JSON) -> None:
        """
        Send a ``presence`` message and wait for the server's reply.

        Args:
            event: The presence event, ``track`` or ``untrack``.
            data: The payload of the event.

        Raises:
            RealtimeChannelNotJoinedError: If the channel is not joined.
            RealtimeNotConnectedError: If the connection is closed or already failed
                when the message is sent.
            RealtimePushRejectedError: If the server replies with an error.
            RealtimeTimeoutError: If the server does not reply in time.
            RealtimeChannelClosedError: If the channel closes or errors, or the
                connection drops, before the server replies.
        """
        await self._send_presence(event, {"event": event, "payload": data})

    async def _send_presence(self, event: str, payload: Mapping[str, JSON]) -> None:
        if not self.joined:
            raise RealtimeChannelNotJoinedError(f"RealtimeChannel.{event}", self.topic)
        await self._push(
            f"RealtimeChannel.{event}",
            f"presence {event}",
            ChannelEvents.PRESENCE,
            payload,
        )

    async def _push(
        self,
        func_name: str,
        label: str,
        event: ChannelEvents,
        payload: Mapping[str, JSON | bytes],
    ) -> ReplyMessage:
        message = Message(
            topic=self.topic,
            event=event,
            ref=self.socket._make_ref(),
            join_ref=self.join_ref,
            payload=payload,
        )
        with _raise_not_connected(self.socket, func_name, self.topic):
            reply = await self.socket._send(message, channel_closed=self._closed)
        if isinstance(reply.payload, ErrorReplyMessage):
            reason = reply.payload.response.get("reason")
            code = reply.payload.response.get("error")
            raise RealtimePushRejectedError(
                label,
                self.topic,
                reason if isinstance(reason, str) else None,
                code=code if isinstance(code, str) else None,
            )
        return reply


@contextlib.contextmanager
def _raise_not_connected(
    socket: RealtimeClient, func_name: str, topic: str
) -> Generator[None]:
    failure = socket._connection_failure
    try:
        yield
    except RealtimeNotConnectedError:
        raise
    except Exception as error:
        failed_connection = (
            failure is not None
            and failure.done()
            and not failure.cancelled()
            and failure.exception() is error
        )
        if failed_connection or (
            not isinstance(error, RealtimeError)
            and isinstance(error, (websockets.ConnectionClosed, OSError))
        ):
            raise RealtimeNotConnectedError(
                func_name, f"the connection of the channel {topic!r} is closed"
            ) from error
        raise


def _error_message(response: Response) -> str:
    try:
        body = JSONParser.validate_json(response.content)
    except ValidationError:
        body = None
    if isinstance(body, dict):
        for key in ("error", "message"):
            if isinstance(message := body.get(key), str) and message:
                return message
    return f"the server answered the broadcast with status {response.status_code}"
