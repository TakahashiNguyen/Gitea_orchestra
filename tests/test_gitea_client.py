"""
Tests for Gitea client.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import httpx

from src.gitea_client.client import GiteaClient, ListIssuesParams, ListPRsParams


class TestGiteaClient:
    """Tests for GiteaClient."""

    @pytest.fixture
    def client(self):
        """Create a GiteaClient instance."""
        return GiteaClient(base_url="http://localhost:3000", token="test-token")

    def test_client_initialization(self, client):
        """Test client initialization."""
        assert client.base_url == "http://localhost:3000"
        assert client.token == "test-token"

    @pytest.mark.asyncio
    async def test_create_issue_comment_success(self, client):
        """Test posting a comment successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 201
                mock_response.json.return_value = {"id": 1, "body": "Test comment"}
                mock_request.return_value = mock_response

                result = await client.create_issue_comment("owner", "repo", 1, "Test comment")

                assert result["id"] == 1
                assert result["body"] == "Test comment"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_issue_comment_failure(self, client):
        """Test posting a comment with failure."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 404
                mock_response.text = "Not found"
                mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                    "Not found", request=MagicMock(), response=mock_response
                )
                mock_request.return_value = mock_response

                with pytest.raises(Exception) as exc_info:
                    await client.create_issue_comment("owner", "repo", 1, "Test comment")

                assert "Gitea API error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_repo_success(self, client):
        """Test getting repository successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "id": 1,
                    "name": "test-repo",
                    "full_name": "owner/test-repo",
                }
                mock_request.return_value = mock_response

                result = await client.get_repo("owner", "repo")

                assert result["id"] == 1
                assert result["name"] == "test-repo"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_repo_not_found(self, client):
        """Test getting repository not found."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 404
                mock_response.text = "Not found"
                mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
                    "Not found", request=MagicMock(), response=mock_response
                )
                mock_request.return_value = mock_response

                with pytest.raises(Exception) as exc_info:
                    await client.get_repo("owner", "repo")

                assert "Gitea API error" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_issue_success(self, client):
        """Test getting issue successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "id": 1,
                    "number": 1,
                    "title": "Test Issue",
                    "state": "open",
                }
                mock_request.return_value = mock_response

                result = await client.get_issue("owner", "repo", 1)

                assert result["id"] == 1
                assert result["title"] == "Test Issue"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_issues_success(self, client):
        """Test listing issues successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.json.return_value = [
                    {"id": 1, "number": 1, "title": "Issue 1", "state": "open"},
                    {"id": 2, "number": 2, "title": "Issue 2", "state": "closed"},
                ]
                mock_request.return_value = mock_response

                params = ListIssuesParams(owner="owner", repo="repo", state="open")
                result = await client.list_issues(params)

                assert len(result) == 2
                assert result[0]["title"] == "Issue 1"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_pr_success(self, client):
        """Test getting pull request successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "id": 1,
                    "number": 1,
                    "title": "Test PR",
                    "state": "open",
                }
                mock_request.return_value = mock_response

                result = await client.get_pr("owner", "repo", 1)

                assert result["id"] == 1
                assert result["title"] == "Test PR"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_prs_success(self, client):
        """Test listing pull requests successfully."""
        async with client:
            with patch.object(client.client, "request", new_callable=AsyncMock) as mock_request:
                mock_response = MagicMock()
                mock_response.status_code = 200
                mock_response.json.return_value = [
                    {"id": 1, "number": 1, "title": "PR 1", "state": "open"},
                    {"id": 2, "number": 2, "title": "PR 2", "state": "merged"},
                ]
                mock_request.return_value = mock_response

                params = ListPRsParams(owner="owner", repo="repo", state="open")
                result = await client.list_prs(params)

                assert len(result) == 2
                assert result[0]["title"] == "PR 1"
                mock_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_client_context_manager(self):
        """Test client works as async context manager."""
        client = GiteaClient(base_url="http://localhost:3000", token="test-token")

        async with client:
            assert client._client is not None
            assert isinstance(client._client, httpx.AsyncClient)

        # After exiting context, client should be closed
        assert client._client is None or client._client.is_closed

    @pytest.mark.asyncio
    async def test_client_without_context_manager_raises(self, client):
        """Test that using client without context manager raises error."""
        with pytest.raises(RuntimeError, match="Client not initialized"):
            _ = client.client
