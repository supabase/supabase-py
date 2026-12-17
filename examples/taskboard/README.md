# taskboard

A task board for teams. Users own projects, invite members as editors or
viewers, and move tasks across the board. It uses:

- Types generated with `supabase gen types --lang python` for every query, in
  [`supabase_schema.py`](src/taskboard/supabase_schema.py).
- Row level security for every permission, with helpers in a `private` schema.
  The database validates every write and fills in its defaults.
- Time tracking in a `tracking` schema of its own, exposed next to `public`.
- Auth with email and password, and `with_token()` on the server.
- Storage for attachments, with policies on the path of a file.
- A private Realtime channel per project, which only its members may join. It
  carries the changes of the tasks, decoded into the generated row type, and the
  presence of who views the board.
- The `digest` Edge Function, invoked with the user's token.
- A FastAPI app that takes the board's `TypedDict`s as request bodies.
- Sync admin jobs with the secret key: a report that reads the emails of the
  owners of stale projects through `auth_admin`, and archiving.
- A worker that scans every new attachment, traced with OpenTelemetry. Its
  client forwards the trace of each scan with `trace_propagation`, and a trigger
  stamps the trace id from `request.headers` on the scan, so a row leads to its
  trace. A queue in a `worker` schema hands out scans with `skip locked`, and
  claims a scan again when its worker died.
- A sync command line that keeps the user's session in a file, through a custom
  `SyncSupportedStorage`.

See [`examples/README.md`](../README.md) to start the stack.

## Run it

From `examples/`:

```bash
make demo    # two users share a project, live
make serve   # the HTTP API on http://127.0.0.1:8000/docs
make report  # every project, read with the secret key
make archive # archive the projects nobody updated for 90 days
make scan    # scan the new attachments and print the spans
make tests   # pyrefly, then pytest against the local stack
```

The demo assigns Bob a task. Keep its project, then sign in as Bob from
`examples/taskboard` and log time on the task. The session lasts across commands
until `logout`:

```bash
export TASKBOARD_PASSWORD=taskboard-demo-password
uv run --env-file .env taskboard demo --keep
uv run --env-file .env taskboard login bob@example.com
uv run --env-file .env taskboard tasks  # lists the id of each task
uv run --env-file .env taskboard log <task id> 90 --note "First draft"
uv run --env-file .env taskboard time
uv run --env-file .env taskboard logout
```

The session file lives in `~/.config/taskboard`, or in `$TASKBOARD_HOME`.
Without `TASKBOARD_PASSWORD`, `login` asks for the password.

## Code

| Module                                             | What it does                                       |
| -------------------------------------------------- | -------------------------------------------------- |
| [`board.py`](src/taskboard/board.py)               | The typed queries of one user, the core of the app |
| [`models.py`](src/taskboard/models.py)             | `Projection`s that shape the queries               |
| [`live.py`](src/taskboard/live.py)                 | Task changes and viewers of a project, live        |
| [`api.py`](src/taskboard/api.py)                   | The FastAPI app                                    |
| [`admin.py`](src/taskboard/admin.py)               | Jobs with the secret key and the sync client       |
| [`scanner.py`](src/taskboard/scanner.py)           | The attachment scans, one span per scan            |
| [`timesheet.py`](src/taskboard/timesheet.py)       | Time tracking of one user on the sync client       |
| [`session_file.py`](src/taskboard/session_file.py) | The session storage in a file                      |
| [`__main__.py`](src/taskboard/__main__.py)         | The `taskboard` command                            |

A typed query names columns through the generated tables, so a renamed column is
a type error:

```python
from supabase import AsyncClient
from taskboard.supabase_schema import Tasks, TasksRow, TaskStatus


async def open_tasks(client: AsyncClient, project_id: int) -> list[TasksRow]:
    return await (
        client.select(Tasks)
        .where(Tasks.project_id == project_id)
        .where(Tasks.status != TaskStatus.DONE)
        .order(Tasks.priority)
        .execute()
    )
```

Tables outside `public` carry their schema in the generated name, and the sync
client runs the same queries without `await`:

```python
from supabase import Client
from taskboard.supabase_schema import (
    TrackingTimeEntries,
    TrackingTimeEntriesRow,
)


def time_on(client: Client, task_id: int) -> list[TrackingTimeEntriesRow]:
    return (
        client.select(TrackingTimeEntries)
        .where(TrackingTimeEntries.task_id == task_id)
        .execute()
    )
```

## Show who views a board

Members join the private channel of a project with their presence, and
`viewer_updates()` yields the viewers whenever someone opens or leaves the
board:

```python
from supabase import AsyncClient
from taskboard.live import Viewer, live_board


async def watch(client: AsyncClient, project_id: int, me: Viewer) -> None:
    async with live_board(client, project_id, me) as board:
        async for viewers in board.viewer_updates():
            print("Viewing:", ", ".join(v.username for v in viewers))
```

The policies on `realtime.messages` let only the members of a project join its
channel.

## Trace a worker

Turn on trace propagation when you create the client:

```python
from supabase import TracePropagationOptions, create_async_client

client = await create_async_client(
    "https://project.supabase.co",
    "sb_secret_...",
    trace_propagation=TracePropagationOptions(),
)
```

Every request then carries the `traceparent` of the active span, so the Supabase
logs of a request share the trace id of your span. A failed scan stores the
`trace_id` of its error. Without propagation, the database client span still
joins your trace, but the request carries a new trace id that is not sampled.
`make scan` prints the spans to the console. In a real deployment, export them
to your collector instead.

## Regenerate the types

`make types` in `examples/` runs the CLI from this directory. The CLI looks for
`supabase_typegen` in the active virtual environment, or else in the nearest
`.venv`. Without it, it writes types for supabase-py v2.
