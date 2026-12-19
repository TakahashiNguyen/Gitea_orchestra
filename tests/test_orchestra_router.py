"""Tests for orchestra router endpoints."""

from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from src.orchestra.state.serialization import MinimalOrchestraState
from src.orchestra.state.serializer import StateSerializer

HTTP_OK = 200
HTTP_VALIDATION_ERROR = 422


class TestOrchestraRouter:
    """Tests for orchestra router endpoints."""

    @pytest.fixture(autouse=True)
    def set_client(self, async_client: AsyncClient) -> None:
        """Set async client for test methods."""
        self.async_client = async_client

    @pytest.mark.asyncio
    async def test_orchestra_health_endpoint(self) -> None:
        """Test orchestra health endpoint."""
        response = await self.async_client.get("/orchestra/health")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "ai-orchestra"
        assert data["version"] == "1.0.0"

    @pytest.mark.asyncio
    async def test_orchestra_status_endpoint(self, async_client: AsyncClient) -> None:
        """Test orchestra status endpoint."""
        response = await async_client.get("/orchestra/status/test-delivery-123")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["delivery_id"] == "test-delivery-123"
        assert "status" in data
        assert "current_step" in data
        assert "proposals_count" in data
        assert "error" in data

    @pytest.mark.asyncio
    async def test_orchestra_resume_endpoint(self, async_client: AsyncClient) -> None:
        """Test orchestra resume endpoint."""
        # Use the new format: owner/repo/type/number
        payload = {
            "delivery_id": "owner/repo/issue/123",
            "action": "execute",
            "index": 0,
            "dry_run": False,
        }
        response = await async_client.post("/orchestra/resume", json=payload)
        assert response.status_code == HTTP_OK
        data = response.json()
        # Since no state exists in comments, we get an error (expected)
        assert data["status"] == "error"
        assert data["delivery_id"] == "owner/repo/issue/123"
        assert data["error"] == "No orchestration state found in comments"

        # Mock GiteaClient to avoid actual Gitea execution

        with patch("src.orchestra.router.endpoints.GiteaClient") as mock_gitea_client:
            # Build a valid encoded state so the endpoint finds it in comments
            state = MinimalOrchestraState(
                delivery_id="d1",
                event_type="issue_comment",
                trigger_command="/propose",
                status="proposing",
                proposals=[{"index": 0, "title": "T", "description": "D"}],
            )
            encoded = StateSerializer.encode_state_for_comment(state)
            body = StateSerializer.embed_state_marker("test", encoded)

            # Mock GiteaClient to return a comment containing the state
            mock_client_instance = AsyncMock()
            mock_client_instance.get_issue_comments = AsyncMock(
                return_value=[{"id": 1, "body": body}]
            )
            mock_client_instance.edit_issue_comment = AsyncMock()
            mock_gitea_client.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
            mock_gitea_client.return_value.__aexit__ = AsyncMock(return_value=False)

            payload = {
                "delivery_id": "owner/repo/issue/123",
                "action": "execute",
                "index": 0,
                "dry_run": False,
            }
            response = await async_client.post("/orchestra/resume", json=payload)
            assert response.status_code == HTTP_OK
            data = response.json()
            assert data["status"] == "received"
            assert data["delivery_id"] == "owner/repo/issue/123"
            assert data["action"] == "execute"
            assert data["index"] == 0
            assert data["dry_run"] is False

    @pytest.mark.asyncio
    async def test_orchestra_resume_missing_fields(self, async_client: AsyncClient) -> None:
        """Test orchestra resume with missing required fields."""
        payload = {"delivery_id": "test-delivery-123"}
        response = await async_client.post("/orchestra/resume", json=payload)
        assert response.status_code == HTTP_VALIDATION_ERROR  # Validation error

    @pytest.mark.asyncio
    async def test_orchestra_resume_invalid_action(self, async_client: AsyncClient) -> None:
        """Test orchestra resume with invalid action."""
        with patch("src.orchestra.router.endpoints.GiteaClient") as mock_gitea_client:
            # Build a valid encoded state so the endpoint finds it in comments
            state = MinimalOrchestraState(
                delivery_id="d1",
                event_type="issue_comment",
                trigger_command="/propose",
                status="proposing",
                proposals=[{"index": 0, "title": "T", "description": "D"}],
            )
            encoded = StateSerializer.encode_state_for_comment(state)
            body = StateSerializer.embed_state_marker("test", encoded)

            # Mock GiteaClient to return a comment containing the state
            mock_client_instance = AsyncMock()
            mock_client_instance.get_issue_comments = AsyncMock(
                return_value=[{"id": 1, "body": body}]
            )
            mock_client_instance.edit_issue_comment = AsyncMock()
            mock_gitea_client.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
            mock_gitea_client.return_value.__aexit__ = AsyncMock(return_value=False)

            payload = {
                "delivery_id": "owner/repo/issue/123",
                "action": "invalid_action",
                "index": 0,
            }
            response = await async_client.post("/orchestra/resume", json=payload)
            # Should return error for invalid action
            assert response.status_code == HTTP_OK
            data = response.json()
            assert data["status"] == "error"
            assert "Invalid action" in data["error"]
