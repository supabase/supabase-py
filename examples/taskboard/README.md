# taskboard

A task board for teams. Users own projects, invite members as editors or
viewers, and move tasks across the board. It uses:

- Types generated with `supabase gen types --lang python` for every query, in
  [`supabase_schema.py`](src/taskboard/supabase_schema.py).
- Row level security for every permission, with helpers in a `private` schema.
- Auth with email and password, and `with_token()` on the server.
- Storage for attachments, with policies on the path of a file.
- Realtime changes of the tasks, decoded into the generated row type.
- The `digest` Edge Function, invoked with the user's token.
- A FastAPI app and a sync admin report that uses the secret key.

See [`examples/README.md`](../README.md) to start the stack.

## Run it

From `examples/`:

```bash
make demo    # two users share a project, live
make serve   # the HTTP API on http://127.0.0.1:8000/docs
make report  # every project, read with the secret key
make tests   # pyrefly, then pytest against the local stack
```

## Code

| Module                                     | What it does                                       |
| ------------------------------------------ | -------------------------------------------------- |
| [`board.py`](src/taskboard/board.py)       | The typed queries of one user, the core of the app |
| [`models.py`](src/taskboard/models.py)     | `Projection`s that shape the queries               |
| [`live.py`](src/taskboard/live.py)         | Realtime changes of a project's tasks              |
| [`api.py`](src/taskboard/api.py)           | The FastAPI app                                    |
| [`admin.py`](src/taskboard/admin.py)       | Jobs with the secret key and the sync client       |
| [`__main__.py`](src/taskboard/__main__.py) | The `taskboard` command                            |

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

## Regenerate the types

`make types` in `examples/` runs the CLI from this directory. The CLI looks for
`supabase_typegen` in the active virtual environment, or else in the nearest
`.venv`. Without it, it writes types for supabase-py v2.
