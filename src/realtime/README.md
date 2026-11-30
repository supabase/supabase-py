<br />
<p align="center">
  <a href="https://supabase.io">
        <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/supabase/supabase/main/packages/common/assets/images/supabase-logo-wordmark--dark.svg">
      <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/supabase/supabase/main/packages/common/assets/images/supabase-logo-wordmark--light.svg">
      <img alt="Supabase Logo" width="300" src="https://raw.githubusercontent.com/supabase/supabase/main/packages/common/assets/images/logo-preview.jpg">
    </picture>
  </a>

  <h1 align="center">Supabase Realtime Client</h1>

  <h3 align="center">Send ephemeral messages with <b>Broadcast</b>, track and synchronize state with <b>Presence</b>, and listen to database changes with <b>Postgres Change Data Capture (CDC)</b>.</h3>

  <p align="center">
    <a href="https://supabase.com/docs/guides/realtime">Guides</a>
    ·
    <a href="https://supabase.com/docs/reference/python">Reference Docs</a>
    ·
    <a href="https://multiplayer.dev">Multiplayer Demo</a>
  </p>
</p>

# Overview

This client enables you to use the following Supabase Realtime's features:

- **Broadcast**: send ephemeral messages from client to clients with minimal latency. Use cases include sharing cursor positions between users.
- **Presence**: track and synchronize shared state across clients with the help of CRDTs. Use cases include tracking which users are currently viewing a specific webpage.
- **Postgres Change Data Capture (CDC)**: listen for changes in your PostgreSQL database and send them to clients.

# Supabase Service Compatibility

`realtime` only guarantees compatibility with the [latest Supabase Realtime release](https://github.com/supabase/realtime/releases). Older Supabase Realtime releases are supported on a best-effort basis, but compatibility is not guaranteed.

If you self-host Supabase Realtime, we recommend upgrading to the latest release when upgrading this SDK.

# Usage

## Installing the Package

```bash
pip3 install realtime
```

or using `uv`

```bash
uv add realtime
```

## Creating a Channel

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
            print("Connected!")
            async for message in channel.messages:
                print(message)


asyncio.run(main())
```

### Notes:

- `REALTIME_URL` is `http://localhost:54321/realtime/v1` when developing locally with the Supabase CLI and `https://<project_ref>.supabase.co/realtime/v1` when connecting to your Supabase project. The client switches to `ws`/`wss` and appends `/websocket` itself.
- A `ws` or `http` URL is only accepted for a loopback host: `localhost`, `127.0.0.0/8` or `::1`. Any other host, such as an emulator, a LAN address or a Docker service name, raises a `ValueError` unless you pass `allow_insecure_http=True`, since plain `ws` sends the token in clear text.
- The token callback is awaited when connecting, on every channel join and on every heartbeat, so it can return a refreshed user access token. `client.set_auth()` awaits it right away and sends a new token to the joined channels. A token passed as `client.set_auth(token)` is used instead of the callback until `client.set_auth()` is called without one. It must return a JWT whose claims contain `exp` and `role` (an existing database role), or the publishable key. An error it raises fails `subscribe()`. After a heartbeat the error is logged instead and the channels keep their token.
- `async with client.channel(...)` subscribes on entry and unsubscribes on exit. `subscribe()` raises `ChannelJoinError` with the server's `reason` if the server rejects the join, `AuthorizationError` (a `ChannelJoinError`) if it rejects the token or the RLS policies deny a private channel, `RealtimeTimeoutError` if it does not reply within `timeout` seconds and `NotConnectedError` if the connection drops first.
- `RealtimeClient(url, get_token)` creates a client without connecting. It connects when the first channel subscribes, shares that connection with every channel, and closes it when the last channel is unsubscribed or `aclose()` is called.
- Channel name can be any `string`.
- `subscribe()`, `unsubscribe()`, `track()`, `untrack()` and an acknowledged `send_broadcast()` wait `timeout` seconds for the server's reply, 10 by default, then raise `RealtimeTimeoutError`. Pass `timeout` to `connect_once` or `RealtimeClient` to change it, or wrap one call in `asyncio.timeout()` for a shorter wait.
- A channel keeps at most `max_queued_messages` unread messages, 1000 by default. When its queue is full, the oldest message is dropped and a warning is logged.

## Reconnecting

When the connection drops, the client reconnects on its own until `aclose()` is called. Each wait is drawn at random between 0 and a backoff that starts at 1 second and doubles up to 30 seconds. Every joined channel is joined again with its options and the current access token. The server removes the presence of a channel when the connection drops, so call `track()` again when the channel is joined again.

`channel.messages` yields a `ChannelStateChange` when the connection of the channel drops, with the state `ERRORED` and the error, and when the channel is joined again, with the state `JOINED`. Messages sent while the connection was down are lost. If the server rejects the new join for good, for example with an `AuthorizationError`, the channel is closed and `channel.messages` raises that error.

```python
from realtime import ChannelStateChange, ChannelStates

async with client.channel("room") as channel:
    async for message in channel.messages:
        if isinstance(message, ChannelStateChange):
            if message.state == ChannelStates.ERRORED:
                print("Connection lost:", message.error)
            else:
                print("Joined again")
        else:
            print(message)
```

`client.connection_state` is the `ConnectionState` of the connection: `CONNECTING`, `CONNECTED` or `CLOSED`. `client.connection_states()` yields the current state, then every change. `client.heartbeats()` yields a `HeartbeatStatus` for every heartbeat: `SENT`, then `OK` when the server acknowledges it, or `ERROR` or `TIMEOUT`, which drop the connection.

```python
from realtime import ConnectionState

async for state in client.connection_states():
    if state == ConnectionState.CLOSED:
        print("Disconnected")
```

## Broadcast

Your client can send and receive messages based on the `event`.

```python
from realtime import BroadcastMessage, RealtimeChannelOptions

options = RealtimeChannelOptions().broadcast(ack=False, listen_self=False)

async with client.channel("broadcast-test", options) as channel:
    await channel.send_broadcast("some-event", {"hello": "world"})
    async for message in channel.messages:
        if isinstance(message, BroadcastMessage):
            print(message.payload)
```

### Notes:

- `send_broadcast()` raises `ChannelNotJoinedError` without sending when the channel is not joined.
- With `ack=True`, `send_broadcast()` waits for the server to acknowledge the message and returns its reply, or raises `PushRejectedError` when the server rejects it.
- With `listen_self=True`, the client receives the broadcast messages it sends.
- A `bytes` payload is sent as a binary WebSocket frame, without JSON encoding, and receivers get it back as `bytes` in `message.payload.payload`.
- `RealtimeChannelOptions().private(True)` makes the server use RLS to decide whether the user may join the channel.
- Setting `replication_ready` to `true` instructs the server to emit a `system` message once the Postgres replication connection backing the channel is established and ready to stream changes. Its payload's `status` is `"ok"` (`message: "Replication connection established"`) on success or `"error"` if the connection is not ready in time.

```python
from realtime import (
    PostgresChangesMessage,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
    SystemMessage,
)

options = (
    RealtimeChannelOptions()
    .broadcast(replication_ready=True)
    .postgres_changes(
        RealtimePostgresChangesListenEvent.All, schema="public", table="messages"
    )
)

async with client.channel("db-changes", options) as channel:
    async for message in channel.messages:
        if isinstance(message, SystemMessage) and message.payload.status == "ok":
            print("Replication connection is ready:", message.payload.message)
        elif isinstance(message, PostgresChangesMessage):
            print("Change received!", message.payload)
```

### Broadcast without subscribing

`http_send()` posts a broadcast to the Realtime REST API. The channel does not need to be subscribed and no WebSocket connection is opened, which suits server code that only sends. The client needs an `http_session` and the `apikey` header of your project. The `supabase` client passes both to `client.realtime`.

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
    await sender.channel("broadcast-test").http_send("some-event", {"hello": "world"})
```

- The payload is a JSON object, or a `bytes` payload sent as `application/octet-stream`.
- It raises `RealtimeAPIError` when the server answers with a status other than 202, and `RealtimeTimeoutError` after `request_timeout` seconds, the `timeout` of the client by default. The request is never retried, since a retry could deliver the broadcast twice.

## Presence

Your client can track and sync state that's stored in the channel. Call `presence_events()` before subscribing: a channel with a presence listener at subscribe turns presence on. Without a listener, turn it on with `RealtimeChannelOptions().presence(enabled=True)` to read `presence_state()`.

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
            print("New users have joined: ", event.new_presences)
        elif isinstance(event, PresenceLeave):
            print("Users have left: ", event.left_presences)
        elif isinstance(event, PresenceSync):
            print("Online users: ", channel.presence_state())
```

`track()` and `untrack()` raise `ChannelNotJoinedError` when the channel is not joined, `PushRejectedError` when the server rejects them, and `ChannelClosedError` at once when the channel closes or the connection drops before the server replies, for example when the server closes it for going over the presence rate limit. Its `reason` holds the server's message, and after a dropped connection its `__cause__` holds the connection's error.

## Postgres CDC

Receive database changes on the client.

```python
from realtime import (
    PostgresChangesMessage,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)

options = (
    RealtimeChannelOptions()
    .postgres_changes(RealtimePostgresChangesListenEvent.All, schema="public")
    .postgres_changes(
        RealtimePostgresChangesListenEvent.Insert, schema="public", table="messages"
    )
    .postgres_changes(
        RealtimePostgresChangesListenEvent.Update,
        schema="public",
        table="users",
        filter="username=eq.Realtime",
    )
)

async with client.channel("db-changes", options) as channel:
    print("Ready to receive database changes!")
    async for message in channel.messages:
        if isinstance(message, PostgresChangesMessage):
            change = message.payload
            print(change.event, change.table, change.commit_timestamp)
            print("New row:", change.record)
            print("Old row:", change.old_record)
```

`record` is the row after the change and is `None` for a delete. `old_record`
is the row before the change and is `None` for an insert. Without
`REPLICA IDENTITY FULL` on the table, or under row level security,
`old_record` holds only the primary key columns. `errors` lists the errors the server reported for the change, such as
a row too large to send.

### Filters

`filter` is a `column=operator.value` expression evaluated server-side. The
following operators are supported:

| Operator                | Example                             | Meaning                            |
| ----------------------- | ----------------------------------- | ---------------------------------- |
| `eq`                    | `id=eq.1`                           | equal                              |
| `neq`                   | `id=neq.1`                          | not equal                          |
| `lt` `lte` `gt` `gte`   | `age=gte.18`                        | comparison                         |
| `in`                    | `status=in.(active,pending)`        | in list                            |
| `like` `ilike`          | `title=like.%foo%`                  | pattern match (case in/sensitive)  |
| `is`                    | `deleted_at=is.null`                | `IS null/true/false/unknown`       |
| `match` `imatch`        | `title=match.^foo`                  | POSIX regex match (`~` / `~*`)     |
| `isdistinct`            | `value=isdistinct.1`                | NULL-safe inequality               |

Any operator can be **negated** with the `not.` prefix, e.g.
`filter="status=not.in.(draft,archived)"`. Multiple conditions combined with
commas are applied as an `AND`, e.g.
`filter="amount=gt.100,status=in.(open,pending)"`.

> **Note:** Realtime evaluates filters server-side over a single table's WAL —
> there is no resource embedding or `or()` grouping, and `%` (not `*`) is the
> wildcard for `like`/`ilike`.

### Selecting columns

Use `select` to receive only a subset of columns instead of the full row. This
reduces payload size (helpful for large `bytea`/`jsonb` columns). The selected
columns must be selectable by the subscribing role:

```python
from realtime import (
    PostgresChangesMessage,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)

options = RealtimeChannelOptions().postgres_changes(
    RealtimePostgresChangesListenEvent.All,
    schema="public",
    table="users",
    select=["id", "first_name"],
)

async with client.channel("db-changes", options) as channel:
    async for message in channel.messages:
        if isinstance(message, PostgresChangesMessage):
            # the record only contains {"id": ..., "first_name": ...}
            print("Selected columns only: ", message.payload.record)
```

## Get All Channels

You can see all the channels that your client has instantiated.

```python
client.get_channels()
```

## Cleanup

It is highly recommended that you clean up your channels after you're done with them.

- Remove a single channel

```python
channel = client.channel("some-channel-to-remove")
await channel.subscribe()

await client.remove_channel(channel)
```

- Remove all channels

```python
await client.channel("a-channel-to-remove").subscribe()
await client.channel("another-channel-to-remove").subscribe()

await client.remove_all_channels()
```

Leaving `async with client.channel(...)` unsubscribes on its own.

## Credits

This repo draws heavily from [phoenix-js](https://github.com/phoenixframework/phoenix/tree/master/assets/js/phoenix).

## License

MIT.
