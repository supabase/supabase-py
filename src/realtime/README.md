# Supabase Realtime Client

Python client for
[Supabase Realtime](https://supabase.com/docs/guides/realtime):

- **Broadcast**: send short-lived messages between clients, such as cursor
  positions.
- **Presence**: track and share state across clients, such as who is online.
- **Postgres changes**: receive the changes of your database.

The client is async only.

## Supabase Service Compatibility

`realtime` only guarantees compatibility with the
[latest Supabase Realtime release](https://github.com/supabase/realtime/releases).
Older releases are supported on a best-effort basis. If you self-host, upgrade
Realtime when you upgrade this SDK.

## Install

```bash
pip install realtime
uv add realtime
```

## Connect

```python
import asyncio

from realtime import connect_once

REALTIME_URL = "http://localhost:54321/realtime/v1"
API_KEY = "your-publishable-key"


async def get_token() -> str:
    return API_KEY


async def main() -> None:
    async with connect_once(REALTIME_URL, get_token) as client:
        async with client.channel("test-channel") as channel:
            async for message in channel.messages():
                print(message)


asyncio.run(main())
```

- The URL is `https://<project_ref>.supabase.co/realtime/v1`, or
  `http://localhost:54321/realtime/v1` with the Supabase CLI.
- Plain `http` or `ws` is only accepted for a loopback host. For any other host,
  pass `allow_insecure_http=True`.
- The token callback runs on connect, on every join and on every heartbeat, so
  it can return a refreshed access token. `client.set_auth()` sends a new token
  to the joined channels right away.
- `RealtimeClient(url, get_token)` connects when the first channel subscribes
  and closes the connection when the last channel leaves or on `aclose()`.
- `async with client.channel(...)` subscribes on entry and unsubscribes on exit.
- `subscribe()` raises `RealtimeChannelJoinError` when the server rejects the
  join, `RealtimeAuthorizationError` when it rejects the token or the RLS
  policies, `RealtimeTimeoutError` after `timeout` seconds (10 by default) and
  `RealtimeNotConnectedError` when the connection drops first.
- `channel.messages()` yields every message of the channel. `broadcasts()`,
  `postgres_changes()` and `presence_events()` yield those of one feature.
- Every `channel.messages()` iterator gets its own copy of the messages that
  arrive after its first read. `broadcasts()` and `postgres_changes()` listen
  from the call, so call them before subscribing to get every message. Messages
  that arrive while none reads are kept for the next one.
- Each iterator keeps at most `max_queued_messages` unread messages, 1000 by
  default, and drops the oldest when full.

## Reconnecting

The client reconnects on its own, with an exponential backoff up to 30 seconds,
and joins every channel again. Messages sent while disconnected are lost, and
the server drops presence, so
[call `track()` again](#track-again-after-a-rejoin) after a rejoin.

When the server reports an error of a channel, `channel.messages()` yields a
`ChannelErrorMessage` and the client joins the channel again after 1, 2, 5 and
then every 10 seconds.

`channel.messages()` yields a `ChannelStateChange` when the connection drops
(`ERRORED`) and when the channel is joined again (`JOINED`). If the rejoin is
rejected for good, `channel.messages()` raises the error.

```python
from realtime import ChannelStateChange, ChannelStates

async with client.channel("room") as channel:
    async for message in channel.messages():
        if isinstance(message, ChannelStateChange):
            if message.state == ChannelStates.ERRORED:
                print("Connection lost:", message.error)
            else:
                print("Joined again")
        else:
            print(message)
```

`client.connection_states()` yields every `ConnectionState`, and
`client.heartbeats()` yields every `HeartbeatStatus`.

```python
from realtime import ConnectionState

async for state in client.connection_states():
    if state == ConnectionState.CLOSED:
        print("Disconnected")
```

## Broadcast

A `BroadcastEvent` names its event in `__event__`, and `channel.broadcasts()`
yields the broadcasts of that event:

```python
from realtime import BroadcastEvent, RealtimeChannelOptions


class Cursor(BroadcastEvent):
    __event__ = "cursor"
    x: float
    y: float


options = RealtimeChannelOptions().broadcast(ack=False, listen_self=False)

async with client.channel("broadcast-test", options) as channel:
    await channel.send_broadcast("cursor", {"x": 1, "y": 2})
    async for message in channel.broadcasts(Cursor):
        cursor = message.decode()
        print(cursor.x, cursor.y)
```

- `decode()` raises a pydantic `ValidationError` for a payload that does not
  validate. The stream goes on, and `message.payload` holds the raw broadcast.
- `channel.broadcasts("cursor")` yields the raw `BroadcastMessage` of an event.

- `send_broadcast()` raises `RealtimeChannelNotJoinedError` when the channel is
  not joined.
- With `ack=True` it waits for the server, and raises
  `RealtimePushRejectedError` when the server rejects the message.
- With `listen_self=True` the client receives its own messages.
- A `bytes` payload is sent as a binary frame and received as `bytes`.
- `RealtimeChannelOptions().private()` lets RLS decide who may join.

### Broadcast without subscribing

`http_send()` sends a broadcast over the REST API, without a WebSocket
connection. It suits server code that only sends. The client needs an
`http_session` and the `apikey` header, which the `supabase` client passes for
you. It raises `RealtimeAPIError` on an error response and is never retried.

```python
import aiohttp
from supabase_utils.http.adapters.aiohttp import AsyncAiohttpSession

from realtime import RealtimeClient


async def get_token() -> str:
    return "your-publishable-key"


async with AsyncAiohttpSession(aiohttp.ClientSession()) as session:
    sender = RealtimeClient(
        "http://localhost:54321/realtime/v1",
        get_token,
        http_session=session,
        headers={"apikey": "your-publishable-key"},
    )
    await sender.channel("broadcast-test").http_send(
        "some-event", {"hello": "world"}
    )
```

## Presence

Call `presence_events()` before subscribing to turn presence on. To call it
after subscribing, or to only read `presence_state()`, turn presence on with
`RealtimeChannelOptions().presence(enabled=True)`.

```python
from realtime import (
    PresenceJoin,
    PresenceLeave,
    PresenceSync,
    RealtimeChannelOptions,
)

options = RealtimeChannelOptions().presence(key="user-1")
channel = client.channel("presence-test", options)
events = channel.presence_events()

async with channel:
    await channel.track({"user_id": 1})
    async for event in events:
        if isinstance(event, PresenceJoin):
            print("Joined:", event.new_presences)
        elif isinstance(event, PresenceLeave):
            print("Left:", event.left_presences)
        elif isinstance(event, PresenceSync):
            print("Online:", channel.presence_state())
```

`track()` and `untrack()` raise `RealtimeChannelNotJoinedError` when the channel
is not joined, `RealtimePushRejectedError` when the server rejects them, and
`RealtimeChannelClosedError` when the channel closes before the server replies.

### Track again after a rejoin

The server drops presence when the connection drops, and the client does not
track again on its own, so call `track()` again each time `channel.messages()`
yields a `ChannelStateChange` with `ChannelStates.JOINED`:

```python
from realtime import (
    ChannelStateChange,
    ChannelStates,
    RealtimeChannelOptions,
)

options = RealtimeChannelOptions().presence(key="user-1", enabled=True)

async with client.channel("presence-test", options) as channel:
    await channel.track({"user_id": 1})
    async for message in channel.messages():
        if (
            isinstance(message, ChannelStateChange)
            and message.state == ChannelStates.JOINED
        ):
            await channel.track({"user_id": 1})
```

The server allows a few presence messages per channel in a short window and
closes the channel when they exceed it, so track only when the state changes.

## Postgres changes

```python
from realtime import (
    PostgresChangesMessage,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)

options = (
    RealtimeChannelOptions()
    .postgres_changes(
        RealtimePostgresChangesListenEvent.UPDATE,
        schema="public",
        table="users",
        filter="username=eq.Realtime",
        select=["id", "username"],
    )
    .wait_for_postgres_changes()
)

async with client.channel("db-changes", options) as channel:
    async for message in channel.messages():
        if isinstance(message, PostgresChangesMessage):
            change = message.payload
            print(change.event, change.record, change.old_record)
```

- `record` is the new row, `None` for a delete. `old_record` is the old row,
  `None` for an insert. Without `REPLICA IDENTITY FULL`, or under RLS, it only
  holds the primary key.
- `select` limits the columns sent.
- `wait_for_postgres_changes()` makes `subscribe()` wait until the server
  streams the changes, and raise `RealtimeChannelJoinError` when the server
  cannot confirm them in time. Without it, `subscribe()` can return earlier, and
  a change made right after it can be missed. It needs Realtime v2.143.2 or
  later.
- `broadcast(replication_ready=True)` makes the server send a `SystemMessage`
  once it is ready to stream changes.

### Typed tables

Give `postgres_changes()` a table generated by
`supabase gen types --lang python`, and its changes come as a
`TableChangesMessage` typed by the row of the table:

```python
from postgrest import Column, Table
from pydantic import BaseModel
from realtime import (
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)


class TasksRow(BaseModel):
    id: int
    title: str
    project_id: int


class Tasks(Table[TasksRow]):
    __tablename__ = "tasks"
    id = Column[TasksRow, int]("id")
    title = Column[TasksRow, str]("title")
    project_id = Column[TasksRow, int]("project_id")
    __primary_key__ = (id,)


options = (
    RealtimeChannelOptions()
    .postgres_changes(
        RealtimePostgresChangesListenEvent.INSERT,
        Tasks,
        filter=Tasks.project_id == 1,
    )
    .postgres_changes(RealtimePostgresChangesListenEvent.DELETE, Tasks)
    .wait_for_postgres_changes()
)

async with client.channel("tasks", options) as channel:
    async for message in channel.postgres_changes(Tasks):
        change = message.payload
        if change.record is not None:
            print("Created", change.record.to_row().title)
        elif change.old_record is not None:
            print("Deleted", change.old_record[Tasks.id])
```

- `channel.postgres_changes(Tasks)` yields the changes of the bindings given
  `Tasks`, and raises `ValueError` when the options have none.

- `record[Tasks.title]` reads one column and `record.to_row()` the whole row.
  Both validate when they read, so a record without a column, from a `select` or
  a change with `errors`, still comes through.
- A change of a binding given the table by name stays a
  `PostgresChangesMessage`.

### Filters

A filter is `column=operator.value`, evaluated by the server on one table.

| Operator                 | Example                      |
| ------------------------ | ---------------------------- |
| `eq`, `neq`              | `id=eq.1`                    |
| `lt`, `lte`, `gt`, `gte` | `age=gte.18`                 |
| `in`                     | `status=in.(active,pending)` |
| `like`, `ilike`          | `title=like.%foo%`           |
| `is`                     | `deleted_at=is.null`         |
| `match`, `imatch`        | `title=match.^foo`           |
| `isdistinct`             | `value=isdistinct.1`         |

Prefix an operator with `not.` to negate it. Separate conditions with commas to
combine them with `AND`, for example `amount=gt.100,status=eq.open`.

## Cleanup

Leaving `async with client.channel(...)` unsubscribes. Otherwise remove channels
yourself:

```python
channel = client.channel("room")
await channel.subscribe()

await client.remove_channel(channel)
await client.remove_all_channels()
```

## Credits

Based on
[phoenix-js](https://github.com/phoenixframework/phoenix/tree/master/assets/js/phoenix).

## License

MIT
