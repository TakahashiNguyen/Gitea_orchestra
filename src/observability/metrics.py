"""Observability - Prometheus Metrics.

Defines and exports Prometheus metrics for the application.
All functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from fastapi import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, Info, generate_latest


class MetricsConfig:
    """Configuration for Prometheus metrics.

    Provides static methods for metric definitions and initialization.
    """

    # Application info
    app_info: Info = Info("ai_orchestra_runner", "AI Orchestra Runner information")

    # Webhook metrics
    webhook_requests_total: Counter = Counter(
        "ai_orchestra_webhook_requests_total",
        "Total number of webhook requests received",
        ["event_type", "status"],
    )

    webhook_processing_duration: Histogram = Histogram(
        "ai_orchestra_webhook_processing_duration_seconds",
        "Time spent processing webhook requests",
        ["event_type"],
        buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
    )

    webhook_signature_verification: Counter = Counter(
        "ai_orchestra_webhook_signature_verification_total",
        "Webhook signature verification results",
        ["result"],  # success, failure
    )

    # Orchestra metrics
    orchestra_executions_total: Counter = Counter(
        "ai_orchestra_executions_total",
        "Total number of orchestra executions",
        ["trigger_type", "status"],  # success, error, aborted
    )

    orchestra_execution_duration: Histogram = Histogram(
        "ai_orchestra_execution_duration_seconds",
        "Time spent in orchestra execution",
        ["trigger_type"],
        buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0],
    )

    orchestra_agent_duration: Histogram = Histogram(
        "ai_orchestra_agent_duration_seconds",
        "Time spent in each agent",
        ["agent_role"],
        buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0],
    )

    orchestra_proposals_generated: Counter = Counter(
        "ai_orchestra_proposals_generated_total",
        "Number of proposals generated",
        ["count"],  # number of proposals
    )

    orchestra_human_selections: Counter = Counter(
        "ai_orchestra_human_selections_total",
        "Human selections in HITL",
        ["action"],  # execute, refine, abort
    )

    # Sandbox metrics
    sandbox_executions_total: Counter = Counter(
        "ai_orchestra_sandbox_executions_total",
        "Total number of sandbox executions",
        ["mode", "status"],  # dry_run/production, success/failure
    )

    sandbox_execution_duration: Histogram = Histogram(
        "ai_orchestra_sandbox_execution_duration_seconds",
        "Time spent in sandbox execution",
        ["mode"],
        buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0],
    )

    sandbox_resource_usage: Gauge = Gauge(
        "ai_orchestra_sandbox_resource_usage",
        "Sandbox resource usage",
        ["resource"],  # memory_bytes, cpu_seconds
    )

    # Gitea API metrics
    gitea_api_requests_total: Counter = Counter(
        "ai_orchestra_gitea_api_requests_total",
        "Total Gitea API requests",
        ["endpoint", "method", "status"],
    )

    gitea_api_duration: Histogram = Histogram(
        "ai_orchestra_gitea_api_duration_seconds",
        "Gitea API request duration",
        ["endpoint"],
        buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0],
    )

    # LLM metrics
    llm_requests_total: Counter = Counter(
        "ai_orchestra_llm_requests_total",
        "Total LLM requests",
        ["model", "status"],
    )

    llm_request_duration: Histogram = Histogram(
        "ai_orchestra_llm_request_duration_seconds",
        "LLM request duration",
        ["model"],
        buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0],
    )

    llm_tokens_used: Counter = Counter(
        "ai_orchestra_llm_tokens_total",
        "Total LLM tokens used",
        ["model", "type"],  # prompt, completion
    )

    # Skill metrics
    skill_loads_total: Counter = Counter(
        "ai_orchestra_skill_loads_total",
        "Total skill loads",
        ["skill_name", "status"],
    )

    skill_executions_total: Counter = Counter(
        "ai_orchestra_skill_executions_total",
        "Total skill tool executions",
        ["skill_name", "tool_name", "status"],
    )

    # System metrics
    active_executions: Gauge = Gauge(
        "ai_orchestra_active_executions",
        "Number of currently active executions",
    )

    queue_depth: Gauge = Gauge(
        "ai_orchestra_queue_depth",
        "Number of pending webhook events in queue",
    )

    @staticmethod
    def metrics_endpoint() -> Response:
        """FastAPI endpoint for Prometheus metrics.

        Returns:
            Response: Prometheus metrics in text format.
        """
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @staticmethod
    def init_metrics(app_version: str = "1.0.0", git_commit: str = "unknown") -> None:
        """Initialize metrics with application info.

        Args:
            app_version: Application version string.
            git_commit: Git commit SHA for version tracking.
        """
        MetricsConfig.app_info.info({"version": app_version, "commit": git_commit})
