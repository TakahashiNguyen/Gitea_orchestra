"""Gitea Base Client.

Base HTTP client for Gitea API interactions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urljoin

import httpx

from src.config import settings
from src.gitea_client.errors import GiteaAPIError
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from types import TracebackType

# Type alias for httpx request keyword arguments
RequestKwargs = dict[str, object]

logger = LoggingConfig.get_logger(__name__)

# Exception message constants
_MSG_API_ERROR = "Gitea API error: "
_MSG_REQUEST_FAILED = "Request failed: "
_MSG_CLIENT_NOT_INITIALIZED = "Client not initialized. Use async context manager."


class GiteaBaseClient:
    """Base async client for Gitea REST API.

    Attributes:
        base_url: Gitea server base URL.
        token: Authentication token.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        """Initialize the Gitea client.

        Args:
            base_url: Gitea server base URL. Defaults to settings.GITEA_URL.
            token: Authentication token. Defaults to settings.GITEA_RUNNER_TOKEN.
            timeout: Request timeout in seconds.
        """
        self.base_url = base_url or settings.GITEA_URL
        self.token = token or settings.GITEA_RUNNER_TOKEN
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> GiteaBaseClient:
        """Enter async context manager.

        Returns:
            Self for chaining.
        """
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"token {self.token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=self.timeout,
        )
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit async context manager and close client."""
        if self._client:
            await self._client.aclose()

    @property
    def client(self) -> httpx.AsyncClient:
        """Get the HTTP client.

        Returns:
            AsyncClient instance.

        Raises:
            RuntimeError: If client not initialized.
        """
        if not self._client:
            raise RuntimeError(_MSG_CLIENT_NOT_INITIALIZED)
        return self._client

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs: RequestKwargs,
    ) -> httpx.Response:
        """Make HTTP request with error handling.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: API path.
            **kwargs: Additional arguments for httpx request.

        Returns:
            HTTP response.

        Raises:
            GiteaAPIError: On HTTP error or request failure.
        """
        url = urljoin(self.base_url + "/", path.lstrip("/"))
        try:
            response = await self.client.request(method, url, **kwargs)  # type: ignore[arg-type]
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            logger.exception(
                "Gitea API error",
                method=method,
                path=path,
                status_code=e.response.status_code,
                response=e.response.text,
            )
            raise GiteaAPIError(
                f"{_MSG_API_ERROR}{e.response.status_code}",
                e.response.status_code,
                e.response.json() if e.response.content else None,
            ) from e
        except httpx.RequestError as e:
            logger.exception("Gitea request failed", method=method, path=path, error=str(e))
            raise GiteaAPIError(f"{_MSG_REQUEST_FAILED}{e}", 0) from e
        else:
            return response
