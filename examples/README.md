# supabase-py examples

Apps built on `supabase-py` from this repository, all running against the local
Supabase stack that the tests of the packages share.

| Example                  | What it shows                                                                                         |
| ------------------------ | ----------------------------------------------------------------------------------------------------- |
| [`taskboard`](taskboard) | A team task board: generated types, RLS, auth, storage, realtime, an Edge Function and a FastAPI API  |
| [`jobworker`](jobworker) | A background worker traced with OpenTelemetry: trace propagation, a job queue and trace ids on errors |

## Quick start

You need [uv](https://docs.astral.sh/uv/), Node.js for `npx`, and Docker. From
this directory:

```bash
uv sync --all-packages  # install the workspace, the examples included
make start-infra        # start the local stack and apply the migrations
make env                # write the URL and keys to the .env of each example
make demo               # walk through the taskboard as two users
make tests              # type check the examples and run their tests
```

The Makefile runs the beta channel of the Supabase CLI through `npx`, as
`SUPABASE_CLI_VERSION` in [`infra.mk`](../infra.mk) sets. Pass
`SUPABASE_CLI_VERSION=<version>` to pin a release, or `SUPABASE=supabase` to use
the CLI on your `PATH` instead. The stack uses ports 23320 to 23327, and Studio
runs on <http://127.0.0.1:23323>.

## Layout

- [`../supabase/`](../supabase) is the shared stack: `config.jsonc`, the
  migrations, the seed and the Edge Functions. The test objects of the packages
  live in their own schemas, like `postgrest_tests`, so `make types` only
  generates the schemas of the examples: `public` and `tracking` for the
  taskboard and `jobqueue` for the jobworker. Some of its settings are only
  there for those tests, like anonymous sign-ins, the fake Twilio and Google
  credentials and the PostgREST settings on the `authenticator` role, so do not
  copy it as the config of a real project.
- [`taskboard/`](taskboard) and [`jobworker/`](jobworker) are Python projects of
  the uv workspace, so they run on the packages under `src/`.

## Change the schema

1. `npx supabase@beta migration new <name>` in the root of the repository.
2. Write the SQL, then apply it with `migration up`, or `make reset-infra` to
   start from an empty database.
3. `make types` regenerates the `supabase_schema.py` of each example. The type
   checker then points at the code the change breaks.

`make check-types` fails when the committed types differ from what the database
generates. CI runs it and `make tests` when the example code or a package
changes.
