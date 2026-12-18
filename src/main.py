"""AI Orchestra Runner - Main Entry Point.

FastAPI application for receiving Gitea webhooks and orchestrating AI agents.

This module serves as the primary entry point for the AI Orchestra Runner service.
It configures the FastAPI application, sets up observability (logging, metrics, tracing),
and registers webhook and orchestra routers.

Environment variables are accessed exclusively through the validated Settings class
in src.config. Direct os.getenv/os.environ usage is prohibited.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.config import settings
from src.observability.logging import LoggingConfig
from src.observability.metrics import MetricsConfig
from src.observability.tracing import TracingConfig
from src.orchestra.router import router as orchestra_router
from src.webhook.claude_hook import router as claude_hook_router
from src.webhook.handler import router as webhook_router

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

# Setup structured logging
LoggingConfig.setup_logging()
logger = LoggingConfig.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager.

    Initializes metrics and tracing on startup, logs shutdown on exit.

    Args:
        _app: FastAPI application instance (unused).

    Yields:
        None: Control passes to the application during yield.
    """
    logger.info("Starting AI Orchestra Runner", version="1.0.0")
    MetricsConfig.init_metrics(app_version="1.0.0", git_commit=settings.GIT_COMMIT or "unknown")
    TracingConfig.setup_tracing()
    yield
    logger.info("Shutting down AI Orchestra Runner")


app = FastAPI(
    title="AI Orchestra Runner",
    description="Multi-Agent AI Orchestration for Gitea",
    version="1.0.0",
    lifespan=lifespan,
)

# Include routers
app.include_router(webhook_router, prefix="/webhook", tags=["webhook"])
app.include_router(claude_hook_router, prefix="/claude-webhook", tags=["claude-webhook"])
app.include_router(orchestra_router, prefix="/orchestra", tags=["orchestra"])


@app.get("/healthz", tags=["health"])
async def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "ai-orchestra-runner",
        "version": "1.0.0",
    }


@app.get("/readyz", tags=["health"])
async def readiness_check() -> dict[str, str]:
    """Readiness check endpoint."""
    # TODO: Add checks for Redis, Gitea connectivity
    return {
        "status": "ready",
        "service": "ai-orchestra-runner",
    }


@app.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus metrics endpoint."""
    return MetricsConfig.metrics_endpoint()


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Global exception handler."""
    logger.exception("Unhandled exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.main:app",
        host=settings.RUNNER_HOST,
        port=settings.RUNNER_PORT,
        reload=settings.LOG_LEVEL == "DEBUG",
        log_config=None,  # Use structlog
    )
