"""Observability - Structured Logging.

Configures structured logging with structlog for the application.
All functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

import structlog

from src.config import settings

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger
    from structlog.types import EventDict, Processor


class LoggingConfig:
    """Configuration for structured logging.

    Provides static methods for log processors and logger setup.
    """

    @staticmethod
    def add_service_name(
        _logger: BoundLogger, _method_name: str, event_dict: EventDict
    ) -> EventDict:
        """Add service name to all log entries.

        Args:
            _logger: The logger instance (unused).
            _method_name: The logging method name (unused).
            event_dict: The event dictionary to modify.

        Returns:
            Modified event dictionary with service name added.
        """
        event_dict["service"] = "ai-orchestra-runner"
        return event_dict

    @staticmethod
    def add_log_level(_logger: BoundLogger, method_name: str, event_dict: EventDict) -> EventDict:
        """Add log level to event dict.

        Args:
            _logger: The logger instance (unused).
            method_name: The logging method name.
            event_dict: The event dictionary to modify.

        Returns:
            Modified event dictionary with log level added.
        """
        event_dict["level"] = method_name.upper()
        return event_dict

    @staticmethod
    def drop_color_message_key(
        _logger: BoundLogger, _method_name: str, event_dict: EventDict
    ) -> EventDict:
        """Remove color_message key if present.

        Args:
            _logger: The logger instance (unused).
            _method_name: The logging method name (unused).
            event_dict: The event dictionary to modify.

        Returns:
            Modified event dictionary with color_message removed.
        """
        event_dict.pop("color_message", None)
        return event_dict

    @staticmethod
    def setup_logging() -> None:
        """Configure structured logging for the application.

        Sets up standard library logging and structlog with appropriate processors
        based on configuration (JSON or console output).

        Uses settings from src.config for log level and format.
        """
        # Configure standard library logging
        logging.basicConfig(
            format="%(message)s",
            stream=sys.stdout,
            level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
        )

        # Configure structlog
        processors: list[Processor] = [
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            LoggingConfig.add_service_name,
            LoggingConfig.drop_color_message_key,
        ]

        if settings.LOG_FORMAT == "json":
            processors.append(structlog.processors.JSONRenderer())
        else:
            processors.append(structlog.dev.ConsoleRenderer(colors=True))

        structlog.configure(
            processors=processors,
            wrapper_class=structlog.stdlib.BoundLogger,
            logger_factory=structlog.stdlib.LoggerFactory(),
            cache_logger_on_first_use=True,
        )

    @staticmethod
    def get_logger(name: str) -> BoundLogger:
        """Get a structured logger instance.

        Args:
            name: Logger name (typically __name__).

        Returns:
            Configured structlog BoundLogger instance.
        """
        return structlog.get_logger(name)  # type: ignore[no-any-return]  # structlog returns Any


# Initialize logging on module import
LoggingConfig.setup_logging()


def get_logger(name: str) -> BoundLogger:
    """Get a structured logger instance by module name.

    Args:
        name: Logger name (typically __name__).

    Returns:
        Configured structlog BoundLogger instance.
    """
    return LoggingConfig.get_logger(name)
