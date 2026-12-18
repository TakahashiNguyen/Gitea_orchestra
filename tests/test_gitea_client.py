"""Tests for Gitea client facade."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.gitea_client.base import GiteaBaseClient
from src.gitea_client.client import GiteaClient
from src.gitea_client.errors import GiteaAPIError
from src.gitea_client.params.issues_list import ListIssuesParams
from src.gitea_client.params.prs_list import ListPRsParams

TWO = 2


def _patch_request(
    subclient: GiteaBaseClient,
    status_code: int = 200,
    json_data: dict[str, Any] | list[dict[str, Any]] | None = None,
    raise_status_error: bool = False,
) -> patch:
    """Patch the httpx request on a subclient and return the mock."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    mock_response.json.return_value = json_data
    if raise_status_error:
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Not found", request=MagicMock(), response=mock_response
        )
    mock_request = AsyncMock(return_value=mock_response)
    return patch.object(subclient.client, "request", new=mock_request)


class TestGiteaClient:
    """Tests for GiteaClient facade."""

    @pytest.fixture
    def client(self) -> GiteaClient:
        """Create a GiteaClient instance."""
        return GiteaClient(base_url="http://localhost:3000", token="test-token")

    def test_client_initialization(self, client: GiteaClient) -> None:
        """Test client initialization propagates settings to subclients."""
        assert client.issues.base_url == "http://localhost:3000"
        assert client.issues.token == "test-token"

    @pytest.mark.asyncio
    async def test_create_issue_comment_success(self, client: GiteaClient) -> None:
        """Test posting a comment successfully."""
        async with client:
            with _patch_request(
                client.issues, status_code=201, json_data={"id": 1, "body": "Test comment"}
            ):
                result = await client.create_issue_comment("owner", "repo", 1, "Test comment")

                assert result["id"] == 1
                assert result["body"] == "Test comment"

    @pytest.mark.asyncio
    async def test_create_issue_comment_failure(self, client: GiteaClient) -> None:
        """Test posting a comment with failure."""
        async with client:
            with _patch_request(client.issues, status_code=404, raise_status_error=True):
                with pytest.raises(GiteaAPIError) as exc_info:
                    await client.create_issue_comment("owner", "repo", 1, "Test comment")

                assert "Gitea API error: 404" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_repo_success(self, client: GiteaClient) -> None:
        """Test getting repository successfully."""
        async with client:
            with _patch_request(
                client.files,
                status_code=200,
                json_data={"id": 1, "name": "test-repo", "full_name": "owner/test-repo"},
            ):
                result = await client.files.get_repo("owner", "repo")

                assert result["id"] == 1
                assert result["name"] == "test-repo"

    @pytest.mark.asyncio
    async def test_get_repo_not_found(self, client: GiteaClient) -> None:
        """Test getting repository not found."""
        async with client:
            with _patch_request(client.files, status_code=404, raise_status_error=True):
                with pytest.raises(GiteaAPIError) as exc_info:
                    await client.files.get_repo("owner", "repo")

                assert "Gitea API error: 404" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_issue_success(self, client: GiteaClient) -> None:
        """Test getting issue successfully."""
        async with client:
            with _patch_request(
                client.issues,
                status_code=200,
                json_data={"id": 1, "number": 1, "title": "Test Issue", "state": "open"},
            ):
                result = await client.issues.get_issue("owner", "repo", 1)

                assert result["id"] == 1
                assert result["title"] == "Test Issue"

    @pytest.mark.asyncio
    async def test_list_issues_success(self, client: GiteaClient) -> None:
        """Test listing issues successfully."""
        async with client:
            with _patch_request(
                client.issues,
                status_code=200,
                json_data=[
                    {"id": 1, "number": 1, "title": "Issue 1", "state": "open"},
                    {"id": 2, "number": 2, "title": "Issue 2", "state": "closed"},
                ],
            ):
                params = ListIssuesParams(owner="owner", repo="repo", state="open")
                result = await client.issues.list_issues(params)

                assert len(result) == TWO
                assert result[0]["title"] == "Issue 1"

    @pytest.mark.asyncio
    async def test_get_pr_success(self, client: GiteaClient) -> None:
        """Test getting pull request successfully."""
        async with client:
            with _patch_request(
                client.pulls,
                status_code=200,
                json_data={"id": 1, "number": 1, "title": "Test PR", "state": "open"},
            ):
                result = await client.pulls.get_pr("owner", "repo", 1)

                assert result["id"] == 1
                assert result["title"] == "Test PR"

    @pytest.mark.asyncio
    async def test_list_prs_success(self, client: GiteaClient) -> None:
        """Test listing pull requests successfully."""
        async with client:
            with _patch_request(
                client.pulls,
                status_code=200,
                json_data=[
                    {"id": 1, "number": 1, "title": "PR 1", "state": "open"},
                    {"id": 2, "number": 2, "title": "PR 2", "state": "merged"},
                ],
            ):
                params = ListPRsParams(owner="owner", repo="repo", state="open")
                result = await client.pulls.list_prs(params)

                assert len(result) == TWO
                assert result[0]["title"] == "PR 1"

    @pytest.mark.asyncio
    async def test_client_context_manager(self) -> None:
        """Test client works as async context manager."""
        client = GiteaClient(base_url="http://localhost:3000", token="test-token")

        async with client:
            assert client.issues._client is not None
            assert isinstance(client.issues._client, httpx.AsyncClient)

        # After exiting context, subclient HTTP clients should be closed
        assert client.issues._client.is_closed
        assert client.files._client.is_closed

    @pytest.mark.asyncio
    async def test_client_without_context_manager_raises(self, client: GiteaClient) -> None:
        """Test that using client without context manager raises error."""
        with pytest.raises(RuntimeError, match="Client not initialized"):
            _ = client.issues.client
