"""The local Supabase stack of `infra/`, which `make start-infra` starts."""

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager

from opentelemetry import context, trace
from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags

URL = "http://127.0.0.1:53321"
PUBLISHABLE_KEY = "sb_publishable_ACJWlzQHlZjBrEguHvfOxg_3BJgxAaH"
JWT_SECRET = "super-secret-jwt-token-with-at-least-32-characters-long"
PASSWORD = "password123"
ROW_LEVEL_SECURITY_VIOLATION = "row-level security policy"
BUCKET = "private"
TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
ORIGINATED_TRACEPARENT = re.compile(r"00-[0-9a-f]{32}-[0-9a-f]{16}-00")


def new_email() -> str:
    return f"{uuid.uuid4()}@example.com"


def new_path() -> str:
    return f"{uuid.uuid4()}.txt"


def new_topic() -> str:
    return f"room-{uuid.uuid4()}"


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def third_party_token(sub: str) -> str:
    """A JWT of an authenticated user, signed with the project's JWT secret."""
    header = _base64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    claims = {
        "sub": sub,
        "role": "authenticated",
        "aud": "authenticated",
        "exp": int(time.time()) + 600,
    }
    payload = _base64url(json.dumps(claims).encode())
    signature = hmac.new(
        JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256
    ).digest()
    return f"{header}.{payload}.{_base64url(signature)}"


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
