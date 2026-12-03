# supabase-py examples

Apps built on `supabase-py` from this repository, all running against one local
Supabase stack.

| Example                  | What it shows                                                                                        |
| ------------------------ | ---------------------------------------------------------------------------------------------------- |
| [`taskboard`](taskboard) | A team task board: generated types, RLS, auth, storage, realtime, an Edge Function and a FastAPI API |

## Quick start

You need [uv](https://docs.astral.sh/uv/), Node.js for `npx`, and Docker. From
this directory:

```bash
uv sync --all-packages  # install the workspace, the examples included
make start              # start the local stack and apply the migrations
make env                # write the URL and keys to taskboard/.env
make demo               # walk through the taskboard as two users
make tests              # type check it and run its tests
```

The Makefile runs the Supabase CLI release in `SUPABASE_CLI_VERSION` through
`npx`. Pass `SUPABASE=supabase` to use the CLI on your `PATH` instead. The stack
uses ports 58320 to 58327, apart from the test stacks under `src/`. Studio runs
on <http://127.0.0.1:58323>.

## Layout

- [`supabase/`](supabase) is the shared stack: `config.jsonc`, the migrations,
  the seed and the Edge Functions.
- [`taskboard/`](taskboard) is a Python project of the uv workspace, so it runs
  on the packages under `src/`.

## Change the schema

1. `npx supabase@<version> migration new <name>` in this directory.
2. Write the SQL, then apply it with `migration up`, or `make reset` to start
   from an empty database.
3. `make types` regenerates `taskboard/src/taskboard/supabase_schema.py`. The
   type checker then points at the code the change breaks.

`make check-types` fails when the committed types differ from what the database
generates. CI runs it and `make tests` on every change to the examples or the
packages.
