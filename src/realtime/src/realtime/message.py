from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal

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
    event: Literal[ChannelEvents.join]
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

    event: Literal[ChannelEvents.reply]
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

    event: Literal[ChannelEvents.system]
    topic: str
    payload: SuccessSystemPayload | ErrorSystemPayload
    ref: None


class HeartbeatPayload(BaseModel):
    pass


class HeartbeatMessage(BaseModel):
    event: Literal[ChannelEvents.heartbeat]
    topic: Literal["phoenix"]
    ref: str
    payload: HeartbeatPayload


class AccessTokenPayload(BaseModel):
    access_token: str


class AccessTokenMessage(BaseModel):
    event: Literal[ChannelEvents.access_token]
    topic: str
    payload: AccessTokenPayload
    ref: str | None


class PostgresChangesMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.postgres_changes]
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

    event: Literal[ChannelEvents.broadcast]
    topic: str
    payload: BroadcastPayload
    ref: None


class PresenceMessage(BaseModel):
    event: Literal[ChannelEvents.presence]
    topic: str
    payload: dict[str, JSON]
    ref: None


class PresenceStateMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.presence_state]
    topic: str
    payload: RawPresenceState
    ref: None


class PresenceDiffMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.presence_diff]
    topic: str
    payload: RawPresenceDiff
    ref: None


class ChannelErrorMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.error]
    topic: str
    payload: dict[str, JSON]
    ref: str | None


class ChannelCloseMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.close]
    topic: str
    payload: dict[str, JSON]
    ref: str | None


class ChannelLeaveMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event: Literal[ChannelEvents.leave]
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

ClientMessage = (
    JoinMessage
    | HeartbeatMessage
    | BroadcastMessage
    | PresenceMessage
    | AccessTokenMessage
    | ChannelLeaveMessage
)
