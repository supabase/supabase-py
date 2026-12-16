# readlist

A personal reading list on the command line. Each user saves links, marks them
as read and rates them. It uses:

- The sync `Client`, and types generated with `supabase gen types --lang python`
  for every query, in [`supabase_schema.py`](src/readlist/supabase_schema.py).
- Its own `readlist` schema, so the generated names carry a `Readlist` prefix.
- Row level security, so each user sees only their own list.
- A session kept in a file between commands, through a custom
  `SyncSupportedStorage`.

See [`examples/README.md`](../README.md) to start the stack.

## Run it

From `examples/readlist`, after `make env` in `examples/`:

```bash
uv run --env-file .env readlist signup me@example.com
uv run --env-file .env readlist add https://peps.python.org/pep-0695/ "PEP 695" --tag python
uv run --env-file .env readlist start 1
uv run --env-file .env readlist done 1 --rating 5
uv run --env-file .env readlist list --tag python
uv run --env-file .env readlist stats
```

The command reads `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`, so it also runs
against a hosted project once the
[migration](../../supabase/migrations/20261216000000_readlist.sql) is applied
there and the `readlist` schema is exposed in the API settings. It keeps the
session in `~/.config/readlist`, or in `$READLIST_HOME`. It reads the password
from `READLIST_PASSWORD`, or asks for it.

## Code

| Module                                            | What it does                                       |
| ------------------------------------------------- | -------------------------------------------------- |
| [`reading_list.py`](src/readlist/reading_list.py) | The typed queries of one user, the core of the app |
| [`session_file.py`](src/readlist/session_file.py) | The session storage in a file                      |
| [`__main__.py`](src/readlist/__main__.py)         | The `readlist` command                             |

A typed query on the sync client reads like the async one, without `await`:

```python
from supabase import Client
from readlist.supabase_schema import ReadlistItems, ReadlistItemsRow


def tagged(client: Client, tag: str) -> list[ReadlistItemsRow]:
    return (
        client.select(ReadlistItems)
        .where(ReadlistItems.tags.contains([tag]))
        .order(ReadlistItems.added_at.desc())
        .execute()
    )
```

`make readlist.types` in `examples/` regenerates the types, and
`make readlist.tests` runs pyrefly and the tests.
