"""Gitea API Errors.

Exception classes for Gitea API errors.
"""

from __future__ import annotations

from typing import Any


class GiteaAPIError(Exception):
    """Exception raised for Gitea API errors.

    Attributes:
        message: Error message.
        status_code: HTTP status code.
        response: Optional response body as dictionary.
    """

    def __init__(
        self, message: str, status_code: int, response: dict[str, Any] | None = None
    ) -> None:
        """Initialize the exception.

        Args:
            message: Error message.
            status_code: HTTP status code.
            response: Optional response body.
        """
        super().__init__(message)
        self.status_code = status_code
        self.response = response
