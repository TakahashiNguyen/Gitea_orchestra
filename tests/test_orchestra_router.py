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
        # Mock the supervisor and graph to avoid actual LangGraph execution
        with patch("src.orchestra.router.get_supervisor") as mock_get_supervisor:
            mock_supervisor = MagicMock()
            mock_supervisor._graph = AsyncMock()
            mock_get_supervisor.return_value = mock_supervisor

            response = await async_client.post("/orchestra/resume", json=payload)
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "resumed"
            assert data["delivery_id"] == "test-delivery-123"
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
