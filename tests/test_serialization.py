"""Tests for state serialization module."""

from __future__ import annotations

from src.orchestra.state.serialization import MinimalOrchestraState
from src.orchestra.state.serializer import StateSerializer

_EXPECTED_PROPOSAL_COUNT = 2


class TestMinimalOrchestraState:
    """Test MinimalOrchestraState model."""

    def test_create_minimal_state(self) -> None:
        """Test creating a minimal state."""
        state = MinimalOrchestraState(
            delivery_id="test-123",
            event_type="issue_comment",
            trigger_command="/orchestra",
            status="waiting_human",
            agent_roles=["architect", "coder"],
            proposals=[{"title": "Proposal 1"}, {"title": "Proposal 2"}],
            human_selection=None,
            repo_info={"owner": "testuser", "name": "testrepo"},
            issue_or_pr_info={"type": "issue", "number": 42},
        )
        assert state.delivery_id == "test-123"
        assert state.event_type == "issue_comment"
        assert len(state.proposals) == _EXPECTED_PROPOSAL_COUNT

    def test_encode_decode_roundtrip(self) -> None:
        """Test encode/decode roundtrip preserves data."""
        original = MinimalOrchestraState(
            delivery_id="test-456",
            event_type="pull_request_comment",
            trigger_command="/orchestra",
            status="executing",
            agent_roles=["architect", "coder", "reviewer"],
            proposals=[{"title": "Fix bug", "description": "Fix the login bug"}],
            human_selection={"action": "execute", "index": 0, "dry_run": True},
            repo_info={"owner": "owner", "name": "repo"},
            issue_or_pr_info={"type": "pull_request", "number": 10},
        )

        encoded = StateSerializer.encode_state_for_comment(original)
        assert encoded.startswith("v1:")
        assert ":" in encoded

        decoded = StateSerializer.decode_state_from_comment(encoded)
        assert decoded is not None
        assert decoded.delivery_id == original.delivery_id
        assert decoded.event_type == original.event_type
        assert decoded.status == original.status
        assert decoded.agent_roles == original.agent_roles
        assert len(decoded.proposals) == len(original.proposals)
        assert decoded.human_selection == original.human_selection
        assert decoded.repo_info == original.repo_info
        assert decoded.issue_or_pr_info == original.issue_or_pr_info

    def test_tampered_signature_rejected(self) -> None:
        """Test that tampered signatures are rejected."""
        original = MinimalOrchestraState(
            delivery_id="test-789",
            event_type="issue_comment",
            trigger_command="/orchestra",
            status="started",
        )
        encoded = StateSerializer.encode_state_for_comment(original)

        # Tamper with the payload
        parts = encoded.split(":")
        tampered = f"{parts[0]}:{parts[1]}:invalidsignature"

        decoded = StateSerializer.decode_state_from_comment(tampered)
        assert decoded is None

    def test_invalid_format_rejected(self) -> None:
        """Test that invalid format is rejected."""
        decoded = StateSerializer.decode_state_from_comment("invalid")
        assert decoded is None

        decoded = StateSerializer.decode_state_from_comment("v1:onlytwo")
        assert decoded is None

        decoded = StateSerializer.decode_state_from_comment("v2:payload:sig")
        assert decoded is None


class TestStateMarker:
    """Test state marker extraction and embedding."""

    def test_extract_marker(self) -> None:
        """Test extracting marker from comment body."""
        body = """# Proposals

## Option 1
Description

<!-- ORCHESTRA_STATE:v1:abc123:sig -->"""

        marker = StateSerializer.extract_state_marker(body)
        assert marker == "v1:abc123:sig"

    def test_extract_marker_not_found(self) -> None:
        """Test extraction when marker not present."""
        body = """# Proposals

## Option 1
Description"""

        marker = StateSerializer.extract_state_marker(body)
        assert marker is None

    def test_embed_marker_new(self) -> None:
        """Test embedding marker in new comment."""
        body = "# Proposals\n\n## Option 1\nDescription"
        encoded = "v1:abc123:sig"

        result = StateSerializer.embed_state_marker(body, encoded)
        assert "<!-- ORCHESTRA_STATE:v1:abc123:sig -->" in result
        assert result.endswith("<!-- ORCHESTRA_STATE:v1:abc123:sig -->")

    def test_embed_marker_replace(self) -> None:
        """Test replacing existing marker."""
        body = """# Proposals

## Option 1
Description

<!-- ORCHESTRA_STATE:v1:old:sig -->"""
        encoded = "v1:new:sig"

        result = StateSerializer.embed_state_marker(body, encoded)
        assert "<!-- ORCHESTRA_STATE:v1:new:sig -->" in result
        assert "<!-- ORCHESTRA_STATE:v1:old:sig -->" not in result
        # Should only have one marker
        assert result.count("ORCHESTRA_STATE") == 1
