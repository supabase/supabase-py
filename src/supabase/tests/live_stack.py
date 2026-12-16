"""The shared local Supabase stack in `supabase/`, which `make start-infra`
starts."""

import re
import uuid
from collections.abc import Generator
from contextlib import contextmanager

from opentelemetry import context, trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags
from supabase_auth import Session

from supabase.httpx import create_client

URL = "http://127.0.0.1:23321"
PUBLISHABLE_KEY = "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH"
SERVICE_ROLE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZS1kZW1vIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImV4cCI6MTk4MzgxMjk5Nn0.EGIM96RAZx35lJzdJsyH-qQwv8Hdp7fsn3W0YpN81IU"
PASSWORD = "password123"
ROW_LEVEL_SECURITY_VIOLATION = "row-level security policy"
BUCKET = "supabase-tests"
SCHEMA = "supabase_tests"
TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
ORIGINATED_TRACEPARENT = re.compile(r"00-[0-9a-f]{32}-[0-9a-f]{16}-00")


def new_email() -> str:
    return f"{uuid.uuid4()}@example.com"


def new_path() -> str:
    return f"{uuid.uuid4()}.txt"


def new_topic() -> str:
    return f"room-{uuid.uuid4()}"


def third_party_session() -> Session:
    """The session of a new user, whose access token stands in for one of a
    third-party auth provider the project trusts."""
    with create_client(URL, PUBLISHABLE_KEY) as client:
        session = client.auth.sign_up(email=new_email(), password=PASSWORD).session
    assert session is not None
    return session


@contextmanager
def active_span() -> Generator[None]:
    span = NonRecordingSpan(
        SpanContext(
            trace_id=0x0AF7651916CD43DD8448EB211C80319C,
            span_id=0xB7AD6B7169203331,
            is_remote=False,
            trace_flags=TraceFlags(TraceFlags.SAMPLED),
        )
    )
    token = context.attach(trace.set_span_in_context(span))
    try:
        yield
    finally:
        context.detach(token)
