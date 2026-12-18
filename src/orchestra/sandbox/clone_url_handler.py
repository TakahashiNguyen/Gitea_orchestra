"""Clone URL Handler.

Handles repository clone URL generation and rewriting for sandbox access.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.webhook.models.types import AnyPayload


class CloneURLHandler:
    """Handles repository clone URL generation and rewriting.

    Gitea webhook payloads may not include clone_url, so fall back to
    constructing it from the repository owner/name and GITEA_ROOT_URL.

    Attributes:
        gitea_url: Gitea server URL from settings.
        gitea_root_url: Gitea root URL for internal access.
        gitea_runner_token: Runner token for authenticated clone.
    """

    def __init__(
        self,
        gitea_url: str,
        gitea_root_url: str,
        gitea_runner_token: str,
    ) -> None:
        """Initialize the clone URL handler.

        Args:
            gitea_url: Gitea server URL.
            gitea_root_url: Gitea root URL for internal access.
            gitea_runner_token: Runner token for authenticated clone.
        """
        self._gitea_url = gitea_url
        self._gitea_root_url = gitea_root_url
        self._gitea_runner_token = gitea_runner_token

    def get_clone_url(self, payload: AnyPayload | None, state: OrchestraState | None = None) -> str:
        """Get repository clone URL from payload or state.

        Args:
            payload: Webhook payload object (may be None during checkpoint recovery).
            state: Orchestra state with persisted Gitea context (used when payload is None).

        Returns:
            Repository clone URL string, rewritten to the internal Docker
            hostname when running inside the orchestra container.
        """
        # Try to get URL from payload first
        if (
            payload is not None
            and hasattr(payload, "repository")
            and payload.repository
            and payload.repository.clone_url
        ):
            return self._rewrite_clone_url(payload.repository.clone_url)

        # Fallback: construct URL from persisted Gitea context in state
        if state is not None and state.gitea_owner and state.gitea_repo:
            internal = self._gitea_root_url
            if internal:
                # Build clone URL: http://gitea:3000/owner/repo.git
                internal_parts = urlparse(internal)
                if internal_parts.scheme and internal_parts.netloc:
                    return f"{internal_parts.scheme}://{internal_parts.netloc}/{state.gitea_owner}/{state.gitea_repo}.git"
        return ""

    def get_authenticated_clone_url(
        self, payload: AnyPayload | None, state: OrchestraState | None = None
    ) -> str:
        """Get authenticated clone URL using Gitea token.

        Args:
            payload: Webhook payload object (may be None during checkpoint recovery).
            state: Orchestra state with persisted Gitea context (used when payload is None).

        Returns:
            Authenticated clone URL string.
        """
        # Try to get URL from payload first
        clone_url = ""
        if (
            payload is not None
            and hasattr(payload, "repository")
            and payload.repository
            and payload.repository.clone_url
        ):
            clone_url = payload.repository.clone_url
        elif state is not None and state.gitea_owner and state.gitea_repo:
            internal = self._gitea_url
            if internal:
                internal_parts = urlparse(internal)
                if internal_parts.scheme and internal_parts.netloc:
                    clone_url = f"{internal_parts.scheme}://{internal_parts.netloc}/{state.gitea_owner}/{state.gitea_repo}.git"

        if not clone_url:
            return ""

        # Insert token into URL (http and https — internal Gitea is often plain http)
        scheme = "https://" if clone_url.startswith("https://") else "http://"
        if clone_url.startswith(scheme):
            clone_url = clone_url.replace(scheme, f"{scheme}oauth2:{self._gitea_runner_token}@", 1)
        return self._rewrite_clone_url(clone_url)

    def _rewrite_clone_url(self, clone_url: str) -> str:
        """Rewrite a clone URL to use the internal Gitea hostname.

        Gitea reports the clone URL using its external hostname (e.g.
        ``http://localhost:32792/...``) which is not reachable from inside the
        orchestra runner container. Rewrite the host/port to match
        ``settings.GITEA_URL`` (e.g. ``http://gitea:3000``) so the sandbox can
        clone the repository over the Docker network. Preserves userinfo
        (oauth2 token) if present.

        Args:
            clone_url: Original clone URL from the webhook payload.

        Returns:
            Clone URL with host/port rewritten to the internal Gitea address.
        """
        internal = self._gitea_url
        if not internal or not clone_url:
            return clone_url
        internal_parts = urlparse(internal)
        if not internal_parts.scheme or not internal_parts.netloc:
            return clone_url
        clone_parts = urlparse(clone_url)
        if not clone_parts.scheme or not clone_parts.netloc:
            return clone_url

        # Only rewrite when the clone URL points to localhost (external) rather
        # than the internal Docker hostname. If the hostname already matches
        # the internal hostname, still rewrite if the port differs.
        internal_host = internal_parts.hostname or ""
        clone_host = clone_parts.hostname or ""
        is_localhost = clone_host in ("localhost", "127.0.0.1", "::1")
        is_internal_host = clone_host == internal_host

        if is_internal_host and clone_parts.port == internal_parts.port:
            # Already using internal hostname AND port - don't rewrite
            return clone_url

        # Rewrite if:
        # - clone URL uses localhost (external from container perspective)
        # - clone URL uses internal hostname but different port
        # - clone URL uses any other external hostname (rewrite for safety)
        _ = is_localhost or is_internal_host or True  # Always rewrite for safety

        # Preserve userinfo (e.g., oauth2:token@) from the clone URL
        if clone_parts.username and clone_parts.password:
            userinfo = f"{clone_parts.username}:{clone_parts.password}@"
        elif clone_parts.username:
            userinfo = f"{clone_parts.username}@"
        else:
            userinfo = ""
        # Build new netloc with preserved userinfo
        new_netloc = f"{userinfo}{internal_parts.netloc}"
        # Use internal scheme for rewritten URLs
        return clone_url.replace(
            f"{clone_parts.scheme}://{clone_parts.netloc}",
            f"{internal_parts.scheme}://{new_netloc}",
        )
