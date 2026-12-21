from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, ClassVar, Literal

from postgrest import PartialRow, TableDefinition
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator
from supabase_utils.types import JSON

from .types import (
    BroadcastPayload,
    ChannelEvents,
    PostgresChangesPayload,
    RawPresenceDiff,
    RawPresenceState,
    RealtimeChannelOptionsPayload,
    RealtimePostgresChangesListenEvent,
    TableChangesPayload,
)


class Message(BaseModel):
    """
    Dataclass abstraction for message
    """

    event: str
    payload: Mapping[str, JSON | bytes]
    topic: str
    ref: str | None = None
    join_ref: str | None = None


class JoinMessage(BaseModel):
    event: Literal[ChannelEvents.JOIN]
    topic: str
    ref: str
    payload: RealtimeChannelOptionsPayload


class PostgresRowChange(BaseModel):
    id: int
    event: RealtimePostgresChangesListenEvent
    table: str | None = None
    schema_: str | None = Field(alias="schema", default=None)
    filter: str | None = None
    select: list[str] | None = None


class ReplyPostgresChanges(BaseModel):
    postgres_changes: list[PostgresRowChange] | None = None


class SuccessReplyMessage(BaseModel):
    status: Literal["ok"]
    response: ReplyPostgresChanges


class ErrorReplyMessage(BaseModel):
    status: Literal["error"]
    response: dict[str, JSON]


class ReplyMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.REPLY]
    topic: str
    payload: SuccessReplyMessage | ErrorReplyMessage
    ref: str | None


class SuccessSystemPayload(BaseModel):
    channel: str
    extension: str
    message: str
    status: Literal["ok"]


class ErrorSystemPayload(BaseModel):
    channel: str
    extension: str
    message: str
    status: Literal["error"]


class SystemMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.SYSTEM]
    topic: str
    payload: SuccessSystemPayload | ErrorSystemPayload
    ref: None


class HeartbeatPayload(BaseModel):
    pass


class HeartbeatMessage(BaseModel):
    event: Literal[ChannelEvents.HEARTBEAT]
    topic: Literal["phoenix"]
    ref: str
    payload: HeartbeatPayload


class AccessTokenPayload(BaseModel):
    access_token: str


class AccessTokenMessage(BaseModel):
    event: Literal[ChannelEvents.ACCESS_TOKEN]
    topic: str
    payload: AccessTokenPayload
    ref: str | None


class PostgresChangesMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.POSTGRES_CHANGES]
    topic: str
    payload: PostgresChangesPayload
    ref: None

    @field_validator("payload", mode="before")
    @classmethod
    def _unwrap_data(cls, value: object) -> object:
        if isinstance(value, Mapping):
            data = value.get("data")
            if isinstance(data, Mapping):
                return {**data, "ids": value.get("ids", [])}
        return value


@dataclass(frozen=True)
class TableChangesMessage[Row]:
    """A postgres change that matched a binding given a `Table` subclass,
    yielded by `RealtimeChannel.messages()` in place of a
    `PostgresChangesMessage`."""

    topic: str
    payload: TableChangesPayload[Row]


def _table_changes[Row](
    message: PostgresChangesMessage, table: TableDefinition[Row, Any, Any]
) -> TableChangesMessage[Row]:
    change = message.payload
    return TableChangesMessage(
        topic=message.topic,
        payload=TableChangesPayload(
            event=change.event,
            schema=change.schema_,
            table=change.table,
            commit_timestamp=change.commit_timestamp,
            columns=change.columns,
            record=_partial(table, change.record),
            old_record=_partial(table, change.old_record),
            errors=change.errors,
            ids=change.ids,
        ),
    )


def _partial[Row](
    table: TableDefinition[Row, Any, Any], record: Mapping[str, Any] | None
) -> PartialRow[Row] | None:
    return None if record is None else table.decode_partial(record)


class BroadcastMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.BROADCAST]
    topic: str
    payload: BroadcastPayload
    ref: None


class BroadcastEvent(BaseModel):
    """The payload of one broadcast event, whose name is ``__event__``.

    Give a subclass to `RealtimeChannel.broadcasts()` to read the broadcasts
    of its event decoded into it. The event name has a dunder name, so a
    field can be named anything, ``event`` included.

    Examples:
        Declare the payload of the ``cursor`` event:

        ```python
        class Cursor(BroadcastEvent):
            __event__ = "cursor"
            x: float
            y: float
        ```
    """

    __event__: ClassVar[str]


@dataclass(frozen=True)
class BroadcastEventMessage[Event: BroadcastEvent]:
    """A broadcast of the event a `BroadcastEvent` subclass names, yielded by
    `RealtimeChannel.broadcasts()`.

    The payload is decoded when `decode()` is called, so a payload that does
    not validate, like one from a client on another version, still comes
    through and can be read from ``payload``.
    """

    topic: str
    payload: BroadcastPayload
    model: type[Event]
    """The `BroadcastEvent` subclass the payload is decoded into."""

    def decode(self) -> Event:
        """Decode the payload into ``model``.

        Returns:
            The payload, validated by ``model``.

        Raises:
            pydantic.ValidationError: If the payload does not validate, such
                as a binary payload or one without a field of ``model``.
        """
        return self.model.model_validate(self.payload.payload)


class PresenceMessage(BaseModel):
    event: Literal[ChannelEvents.PRESENCE]
    topic: str
    payload: dict[str, JSON]
    ref: None


class PresenceStateMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.PRESENCE_STATE]
    topic: str
    payload: RawPresenceState
    ref: None


class PresenceDiffMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.PRESENCE_DIFF]
    topic: str
    payload: RawPresenceDiff
    ref: None


class ChannelErrorMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.ERROR]
    topic: str
    payload: dict[str, JSON]
    ref: str | None


class ChannelCloseMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.CLOSE]
    topic: str
    payload: dict[str, JSON]
    ref: str | None


class ChannelLeaveMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.LEAVE]
    topic: str
    payload: dict[str, JSON]
    ref: str


ServerMessage = Annotated[
    SystemMessage
    | BroadcastMessage
    | PresenceStateMessage
    | PresenceDiffMessage
    | PostgresChangesMessage
    | ChannelErrorMessage
    | ChannelCloseMessage,
    Field(discriminator="event"),
]
ServerMessageAdapter: TypeAdapter[ServerMessage] = TypeAdapter(ServerMessage)
SERVER_MESSAGE_EVENTS = frozenset(
    event.value
    for event in (
        ChannelEvents.SYSTEM,
        ChannelEvents.BROADCAST,
        ChannelEvents.PRESENCE_STATE,
        ChannelEvents.PRESENCE_DIFF,
        ChannelEvents.POSTGRES_CHANGES,
        ChannelEvents.ERROR,
        ChannelEvents.CLOSE,
    )
)
"""The events of the `ServerMessage` types."""

ClientMessage = (
    JoinMessage
    | HeartbeatMessage
    | BroadcastMessage
    | PresenceMessage
    | AccessTokenMessage
    | ChannelLeaveMessage
)
