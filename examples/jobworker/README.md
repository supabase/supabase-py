# jobworker

A background worker that counts the words of text files, with one OpenTelemetry
span per job. It uses:

- `trace_propagation`, so every request of a job to the database and to storage
  carries the `traceparent` of the job's span.
- The async client with the secret key, and types generated for its own
  `jobqueue` schema.
- A `claim_job` function that skips locked rows, so workers that run at once
  each get a different job.
- A database trigger that records the trace id of the requests that claim and
  finish a job, read from the `traceparent` header that PostgREST passes in
  `request.headers`. A row then leads to its trace.
- `trace_id` on errors, so a failed job leads to the failed request in the
  Supabase logs.

See [`examples/README.md`](../README.md) to start the stack.

## Run it

From `examples/jobworker`, after `make env` in `examples/`:

```bash
uv run --env-file .env jobworker demo   # queue files, drain, print spans
uv run --env-file .env jobworker drain  # drain the queue once
```

The spans go to the console, so you need no collector. In a real deployment, set
an exporter for your collector on the tracer provider in
[`__main__.py`](src/jobworker/__main__.py). Each database call adds a client
span of the SDK, under the `supabase.postgrest` scope, below the span of the
job. Storage calls add no span.

## Code

| Module                                     | What it does                                  |
| ------------------------------------------ | --------------------------------------------- |
| [`worker.py`](src/jobworker/worker.py)     | Claims, runs and finishes jobs inside spans   |
| [`__main__.py`](src/jobworker/__main__.py) | The `jobworker` command and the tracer setup  |
| [`tests/`](tests)                          | Checks the headers on the wire with the spans |

Turn on propagation when you create the client:

```python
from supabase import TracePropagationOptions, create_async_client

client = await create_async_client(
    "https://project.supabase.co",
    "sb_secret_...",
    trace_propagation=TracePropagationOptions(),
)
```

Without it, the client still sends a `traceparent` on each request, but with a
new trace id that is not sampled. The database client span still joins your
trace, so the span and the Supabase logs of its request do not share a trace id.
A trace that is not sampled sends only its `traceparent`, without `tracestate`
and `baggage`.

`make types` in `examples/` regenerates the types, and `make tests` runs pyrefly
and the tests of every example.
