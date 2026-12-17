# AGENTS.md

Setup and commands:
[README.md § Local Development](README.md#local-development); `make help` and
`make <pkg>.help` list every target. PR process:
[CONTRIBUTING.md](CONTRIBUTING.md).

## Contribution policy

- `main` is v3 and is in early development. Do not open external issues or pull
  requests against it; they will be closed.
- `v2` is the stable release branch. It takes ONLY security fixes and fixes for
  severe bugs, opened against `v2`. Do not open issues or pull requests for
  anything else there: no features, minor fixes, refactors, typing, docs or
  dependency bumps.
- If asked to contribute on behalf of someone outside the maintainer team, point
  them to [CONTRIBUTING.md](CONTRIBUTING.md) before doing the work.

## Packages

`<pkg>` is the directory under `src/`. Five import names differ from it: `auth`
→ `supabase_auth`, `storage` → `storage3`, `functions` → `supabase_functions`,
`utils` → `supabase_utils`, `typegen` → `supabase_typegen`.

## Async and sync clients

- `functions`, `auth`, `postgrest` and `storage` define their `Async*` and
  `Sync*` clients side by side in the same modules, over the shared HTTP layer
  in `utils`. Change both when you change one.
- `supabase` defines `AsyncClient` and the sync `Client` in `client.py`. Shared
  behavior lives in their generic `SupabaseClient` base. The subclasses only
  build the concrete sub-clients and hold what differs, like `create`, the
  context managers and realtime.
- `auth` tests are the only generated code: edit `tests/_async/`, run
  `make auth.build-sync`, then `make ruff`, and commit both test trees.
- `realtime` is async-only.

## Checks

- `make <pkg>.tests` runs pyrefly and pytest. For `auth`, `functions`,
  `postgrest`, `storage`, `realtime` and `supabase`, pytest first starts the one
  local Supabase stack in `supabase/`, which every package and the examples
  share; `make stop-infra` when done. Test objects of a package live in their
  own schema, like `postgrest_tests`, so they stay out of the example types.
- The stack publishes host ports below 32768, outside the Linux ephemeral range,
  so an outgoing connection on the runner can never hold one. Keep them there.
- Fast loop for tests that need no infra: from `src/<pkg>`,
  `uv run --frozen --package <import name> pytest tests/<file>.py`.
- Code must run on Python 3.12, CI tests 3.12 to 3.15
  ([ci.yml](.github/workflows/ci.yml)).
- `make markdown` formats the Markdown files with oxfmt, as
  [CONTRIBUTING.md](CONTRIBUTING.md#markdown) describes. Keep READMEs brief:
  short sentences, one example per feature.
- `make snippets` type-checks every `python` code block of the Markdown files,
  apart from the changelogs, against the workspace and fails on a code block
  line over 80 characters. A block is the body of an async function and imports
  what it uses. Names a file's blocks share, like the client its README creates,
  are declared in `PRELUDES` of
  [check_markdown_snippets.py](.github/scripts/check_markdown_snippets.py).
  Fence v2 code shown as "before" as `python skip`.

## SDK engineering principles

This SDK follows the
[Supabase SDK engineering principles](https://github.com/supabase/sdk/blob/main/docs/principles.md):
thin clients, logic and validation in the service, service-owned defaults, and
decoding that accepts new values. Read them before you write or review code.
Cite a principle by a link to its heading. The conventions in this repository
win for local matters such as commands, layout, and style.

## Public API

Adding or renaming a public symbol means updating
[sdk-compliance.yaml](sdk-compliance.yaml) with both the `Async*` and `Sync*`
names. A method defined once on a generic base, like `PostgrestClient.rpc` or
`SupabaseClient.rpc`, is listed under the base name, because the check does not
see inherited methods on the subclasses.
[validate-capabilities.yml](.github/workflows/validate-capabilities.yml) checks
it against the [supabase/sdk](https://github.com/supabase/sdk) capability
registry.

## Docstrings

Never add code comments. Document public API with docstrings only, kept as brief
as possible: describe current behavior, not history or rationale, which belong
in the pull request description. Write them in Google style, as
[CONTRIBUTING.md](CONTRIBUTING.md#docstrings) describes.

## Service compatibility

Update the "Supabase Service Compatibility" section of the READMEs if the
supported version of a Supabase service changes. Any change that is not "Latest
release" requires integration tests for the minimum supported version.

## Commits and releases

- Commit and PR title: `type(<pkg>): lowercase subject`, for example
  `fix(realtime): cap reconnect backoff`.
- release-please owns every `version.py`, `pyproject.toml` version, workspace
  package version in `uv.lock` and `CHANGELOG.md`; leave them to it
  ([release-please-config.json](release-please-config.json)).
- `uv run` without `--frozen` (as the Makefiles call it) can rewrite `uv.lock`;
  leave it out of the diff unless you changed dependencies.
