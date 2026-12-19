"""Observability - Distributed Tracing.

Configures OpenTelemetry tracing for the application.
All functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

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
from src.observability.logging import LoggingConfig


class TracingConfig:
    """Configuration for OpenTelemetry distributed tracing.

    Provides static methods for tracing setup and tracer retrieval.
    """

    @staticmethod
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
                LoggingConfig.get_logger(__name__).info(
                    "OTLP trace exporter configured", endpoint=otlp_endpoint
                )
            except Exception as e:
                LoggingConfig.get_logger(__name__).warning(
                    "Failed to configure OTLP exporter", error=str(e)
                )

        # Add console exporter for development
        if enable_console or settings.OTEL_CONSOLE_EXPORT:
            console_exporter = ConsoleSpanExporter()
            provider.add_span_processor(BatchSpanProcessor(console_exporter))
            LoggingConfig.get_logger(__name__).info("Console trace exporter enabled")

        # Set global tracer provider
        trace.set_tracer_provider(provider)

        # Get tracer
        tracer = trace.get_tracer(__name__)

        # Auto-instrument libraries
        try:
            FastAPIInstrumentor().instrument()
            HTTPXClientInstrumentor().instrument()
            RedisInstrumentor().instrument()
            LoggingInstrumentor().instrument(set_logging_format=True)
            LoggingConfig.get_logger(__name__).info("Auto-instrumentation enabled")
        except Exception as e:
            LoggingConfig.get_logger(__name__).warning(
                "Failed to enable auto-instrumentation", error=str(e)
            )

        return tracer

    @staticmethod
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
    TracingConfig.setup_tracing(
        otlp_endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT,
        enable_console=settings.OTEL_CONSOLE_EXPORT,
    )
