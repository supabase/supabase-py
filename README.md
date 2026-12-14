# `supabase-py`

[![CI](https://github.com/supabase/supabase-py/actions/workflows/ci.yml/badge.svg)](https://github.com/supabase/supabase-py/actions/workflows/ci.yml)
[![Version](https://img.shields.io/pypi/v/supabase?color=%2334D058)](https://pypi.org/project/supabase)
[![Coverage Status](https://coveralls.io/repos/github/supabase/supabase-py/badge.svg?branch=main)](https://coveralls.io/github/supabase/supabase-py?branch=main)

Python monorepo for all [Supabase](https://supabase.com) libraries.

> [!IMPORTANT]
>
> `main` holds v3, which is in early development and takes no external
> contributions or issues. The
> [`v2`](https://github.com/supabase/supabase-py/tree/v2) branch only takes
> critical bug fixes and security fixes. See [CONTRIBUTING.md](CONTRIBUTING.md).

- [supabase](src/supabase/README.md)
- [realtime](src/realtime/README.md)
- [supabase_functions](src/functions/README.md)
- [storage3](src/storage/README.md)
- [postgrest](src/postgrest/README.md)
- [supabase_auth](src/auth/README.md)
- [supabase_utils](src/utils/README.md)
- [supabase_typegen](src/typegen/README.md)

Documentation:
[supabase.com/docs](https://supabase.com/docs/reference/python/introduction)

## Support Policy

We support Python 3.12 and every later version that has not reached end of life.
[CI](.github/workflows/ci.yml) tests every supported version. Support for a
version may be dropped in a minor release once it reaches end of life.

The libraries are pure Python, tested on Linux, and should work wherever CPython
runs.

> [!IMPORTANT]
>
> Only CPython is supported. Other implementations, such as PyPy, may work but
> are not tested.

## Supabase Service Compatibility

The SDK supports the latest release of each Supabase service, unless a lowest
version is listed below. Older releases work on a best-effort basis. When you
self-host, upgrade your services along with the SDK.

| Service                                                        | Package                               | Lowest supported version |
| -------------------------------------------------------------- | ------------------------------------- | ------------------------ |
| [Auth](https://github.com/supabase/auth/releases)              | [`supabase_auth`](src/auth)           | Latest release           |
| [Storage](https://github.com/supabase/storage/releases)        | [`storage3`](src/storage)             | Latest release           |
| [Functions](https://github.com/supabase/edge-runtime/releases) | [`supabase_functions`](src/functions) | Latest release           |
| [PostgREST](https://github.com/PostgREST/postgrest/releases)   | [`postgrest`](src/postgrest)          | Latest release           |
| [Realtime](https://github.com/supabase/realtime/releases)      | [`realtime`](src/realtime)            | Latest release           |

Storage `list()` needs Storage v1.19.0 or newer.

## Local Development

You need [uv](https://docs.astral.sh/uv/), `make`, and for the `auth`,
`functions`, `postgrest`, `storage`, `realtime` and `supabase` tests and the
examples, Node.js for `npx` and Docker. They all run against one local Supabase
stack in [`supabase/`](supabase), on the beta channel of the Supabase CLI that
[`infra.mk`](infra.mk) sets.

```bash
git clone https://github.com/supabase/supabase-py.git
cd supabase-py
uv sync
```

Each package has its own `Makefile`. Prefix a target with the package name to
run it from the root:

```bash
make ci              # run every check and test, as CI does
make realtime.tests  # run the tests of one package
make install-hooks   # install the git hooks
make start-infra     # start the local stack, which the tests also do
make stop-infra      # stop it
make clean           # delete test and cache files
make help            # list every target
```
