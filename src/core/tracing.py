"""Lightweight OpenTelemetry-compatible tracing with zero overhead when disabled.

Uses ``opentelemetry.trace`` when installed and ``ENABLE_TRACING=true``, while also supporting
an in-memory structured span collector for tests and diagnostics without adding heavy runtime
dependencies to the 512 MB free-tier container.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from src.core.config import get_settings
from src.core.logging import get_logger

logger = get_logger(__name__)

try:  # pragma: no cover - optional dependency
    from opentelemetry import trace as _otel_trace
except ImportError:
    _otel_trace = None  # type: ignore[assignment]


@dataclass
class SpanRecord:
    """Structured span capturing operation name, latency, status, and attributes."""

    name: str
    duration_ms: float
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict)


_ACTIVE_COLLECTOR: ContextVar[list[SpanRecord] | None] = ContextVar(
    "sc_copilot_span_collector",
    default=None,
)


@contextmanager
def collect_spans() -> Iterator[list[SpanRecord]]:
    """Capture structured spans emitted inside this context (for tests/benchmarks)."""
    spans: list[SpanRecord] = []
    token = _ACTIVE_COLLECTOR.set(spans)
    try:
        yield spans
    finally:
        _ACTIVE_COLLECTOR.reset(token)


@contextmanager
def trace_span(name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
    """Emit a lightweight timing span when tracing is enabled or a collector is active."""
    collector = _ACTIVE_COLLECTOR.get()
    enabled = collector is not None or get_settings().enable_tracing
    span_attrs: dict[str, Any] = dict(attributes)

    if not enabled:
        yield span_attrs
        return

    t0 = time.perf_counter()
    status = "ok"

    otel_cm = None
    if _otel_trace is not None and get_settings().enable_tracing:  # pragma: no cover
        tracer = _otel_trace.get_tracer("ai-supply-chain-copilot")
        otel_cm = tracer.start_as_current_span(name)
        otel_span = otel_cm.__enter__()
        for k, v in span_attrs.items():
            otel_span.set_attribute(k, str(v))

    try:
        yield span_attrs
    except Exception as exc:
        status = "error"
        span_attrs["error"] = str(exc)
        raise
    finally:
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        if otel_cm is not None:  # pragma: no cover
            otel_cm.__exit__(None, None, None)
        if collector is not None:
            collector.append(
                SpanRecord(
                    name=name,
                    duration_ms=duration_ms,
                    status=status,
                    attributes=span_attrs,
                )
            )
        elif get_settings().enable_tracing:
            logger.info(
                "trace_span name=%s status=%s duration_ms=%.2f attrs=%s",
                name,
                status,
                duration_ms,
                span_attrs,
            )
