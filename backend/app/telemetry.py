"""Traces and metrics. Spans carry identifiers and states only, never payloads or results.

OTLP export is enabled only when OTEL_EXPORTER_OTLP_ENDPOINT is set. Process-local counters
are exposed by the API as Prometheus text; cross-process gauges are read from PostgreSQL.
"""

import os

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter

tracer = trace.get_tracer("p09.runtime")
OUTCOMES = Counter("p09_task_outcomes_total", "Task outcomes recorded by this process", ["status"])


def record_outcome(status: str) -> None:
    OUTCOMES.labels(status=status).inc()


def configure_tracing() -> TracerProvider | None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return None
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    provider = TracerProvider()
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    return provider
