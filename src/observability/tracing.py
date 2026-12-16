"""Observability - Distributed Tracing.

Configures OpenTelemetry tracing for the application.
All functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import structlog
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from src.config import settings


def setup_tracing(
    service_name: str = "ai-orchestra-runner",
    otlp_endpoint: str | None = None,
    enable_console: bool = False,
) -> trace.Tracer:
    """Set up OpenTelemetry tracing.

    Args:
        service_name: Name of the service for tracing.
        otlp_endpoint: OTLP collector endpoint (e.g., "http://jaeger:4317").
        enable_console: Whether to also export to console.

    Returns:
        Configured tracer instance.
    """
    # Create resource with service info
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": "1.0.0",
        }
    )

    # Create tracer provider
    provider = TracerProvider(resource=resource)

    # Add OTLP exporter if endpoint provided
    if otlp_endpoint:
        try:
            otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            structlog.get_logger(__name__).info(
                "OTLP trace exporter configured", endpoint=otlp_endpoint
            )
        except Exception as e:
            structlog.get_logger(__name__).warning(
                "Failed to configure OTLP exporter", error=str(e)
            )

    # Add console exporter for development
    if enable_console or settings.OTEL_CONSOLE_EXPORT:
        console_exporter = ConsoleSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(console_exporter))
        structlog.get_logger(__name__).info("Console trace exporter enabled")

    # Set global tracer provider
    trace.set_tracer_provider(provider)

    # Get tracer
    tracer = trace.get_tracer(__name__)

    # Auto-instrument libraries
    try:
        FastAPIInstrumentor().instrument()  # type: ignore[no-untyped-call]  # OpenTelemetry missing stubs
        HTTPXClientInstrumentor().instrument()  # type: ignore[no-untyped-call]  # OpenTelemetry missing stubs
        RedisInstrumentor().instrument()  # type: ignore[no-untyped-call]  # OpenTelemetry missing stubs
        LoggingInstrumentor().instrument(set_logging_format=True)  # type: ignore[no-untyped-call]  # OpenTelemetry missing stubs
        structlog.get_logger(__name__).info("Auto-instrumentation enabled")
    except Exception as e:
        structlog.get_logger(__name__).warning(
            "Failed to enable auto-instrumentation", error=str(e)
        )

    return tracer


def get_tracer(name: str) -> trace.Tracer:
    """Get a tracer instance.

    Args:
        name: Tracer name (typically __name__).

    Returns:
        OpenTelemetry tracer instance.
    """
    return trace.get_tracer(name)


# Initialize tracing if enabled
if settings.OTEL_ENABLED:
    setup_tracing(
        otlp_endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT,
        enable_console=settings.OTEL_CONSOLE_EXPORT,
    )
