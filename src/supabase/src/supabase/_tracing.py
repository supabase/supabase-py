from __future__ import annotations

from typing import TYPE_CHECKING

from supabase_utils.http._tracing import TracePropagator

if TYPE_CHECKING:
    from collections.abc import Callable

    from .types import TracePropagationOptions


def _opentelemetry_inject() -> Callable[[dict[str, str]], None]:
    try:
        from opentelemetry import propagate
    except ImportError as error:
        raise ImportError(
            "trace_propagation needs the opentelemetry-api package, install it"
            ' with pip install "supabase[opentelemetry]"'
        ) from error
    return propagate.inject


def require_opentelemetry(options: TracePropagationOptions | None) -> None:
    """Raise `ImportError` when `options` turn on trace propagation without
    the opentelemetry-api package installed."""
    if options is not None:
        _opentelemetry_inject()


def trace_propagator(
    options: TracePropagationOptions | None,
) -> TracePropagator | None:
    """The propagator that forwards the active OpenTelemetry trace context,
    or None when `options` leave trace propagation off."""
    if options is None:
        return None
    return TracePropagator(
        inject=_opentelemetry_inject(),
        respect_sampling_decision=options.respect_sampling_decision,
    )
