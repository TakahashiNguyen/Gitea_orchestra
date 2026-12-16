"""
Tests for orchestra router endpoints.
"""

import json
from unittest.mock import AsyncMock, patch, MagicMock

import pytest


class TestOrchestraRouter:
    """Tests for orchestra router endpoints."""

    @pytest.fixture(autouse=True)
    def set_client(self, async_client):
        """Set async client for test methods."""
        self.async_client = async_client

    @pytest.mark.asyncio
    async def test_orchestra_health_endpoint(self):
        """Test orchestra health endpoint."""
        response = await self.async_client.get("/orchestra/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "ai-orchestra"
        assert data["version"] == "1.0.0"

    @pytest.mark.asyncio
    async def test_orchestra_status_endpoint(self, async_client):
        """Test orchestra status endpoint."""
        response = await async_client.get("/orchestra/status/test-delivery-123")
        assert response.status_code == 200
        data = response.json()
        assert data["delivery_id"] == "test-delivery-123"
        assert "status" in data
        assert "current_step" in data
        assert "proposals_count" in data
        assert "error" in data

    @pytest.mark.asyncio
    async def test_orchestra_resume_endpoint(self, async_client):
        """Test orchestra resume endpoint."""
        # Use the new format: owner/repo/type/number
        payload = {
            "delivery_id": "owner/repo/issue/123",
            "action": "execute",
            "index": 0,
            "dry_run": False,
        }
        response = await async_client.post("/orchestra/resume", json=payload)
        assert response.status_code == 200
        data = response.json()
        # Since no state exists in comments, we get an error (expected)
        assert data["status"] == "error"
        assert data["delivery_id"] == "owner/repo/issue/123"
        assert data["error"] == "No orchestration state found in comments"

        # Mock the supervisor and graph AND GiteaClient to avoid actual LangGraph/Gitea execution
        with (
            patch("src.orchestra.router.get_supervisor") as mock_get_supervisor,
            patch("src.orchestra.router.endpoints.GiteaClient") as mock_gitea_client,
        ):
            mock_supervisor = MagicMock()
            mock_supervisor._graph = AsyncMock()
            mock_supervisor._graph.ainvoke = AsyncMock(return_value={})
            mock_get_supervisor.return_value = mock_supervisor

            # Build a valid encoded state so the endpoint finds it in comments
            from src.orchestra.state.serialization import (
                MinimalOrchestraState,
                encode_state_for_comment,
                embed_state_marker,
            )

            state = MinimalOrchestraState(
                delivery_id="d1",
                event_type="issue_comment",
                trigger_command="/propose",
                status="proposing",
                proposals=[{"index": 0, "title": "T", "description": "D"}],
            )
            encoded = encode_state_for_comment(state)
            body = embed_state_marker("test", encoded)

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
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "received"
            assert data["delivery_id"] == "owner/repo/issue/123"
            assert data["action"] == "execute"
            assert data["index"] == 0
            assert data["dry_run"] is False

    @pytest.mark.asyncio
    async def test_orchestra_resume_missing_fields(self, async_client):
        """Test orchestra resume with missing required fields."""
        payload = {"delivery_id": "test-delivery-123"}
        response = await async_client.post("/orchestra/resume", json=payload)
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_orchestra_resume_invalid_action(self, async_client):
        """Test orchestra resume with invalid action."""
        payload = {
            "delivery_id": "test-delivery-123",
            "action": "invalid_action",
            "index": 0,
        }
        with patch("src.orchestra.router.get_supervisor") as mock_get_supervisor:
            mock_supervisor = MagicMock()
            mock_supervisor._graph = AsyncMock()
            mock_get_supervisor.return_value = mock_supervisor

            response = await async_client.post("/orchestra/resume", json=payload)
            # Should still accept but may fail later in processing
            assert response.status_code == 200
