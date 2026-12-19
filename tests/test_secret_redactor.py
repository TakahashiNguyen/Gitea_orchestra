"""Tests for SecretRedactor."""

from __future__ import annotations

from src.orchestra.secret_redactor import SecretRedactor


class TestSecretRedactor:
    """Tests for SecretRedactor."""

    def test_redacts_api_key(self) -> None:
        """API key values are replaced with [REDACTED]."""
        redactor = SecretRedactor()
        out = redactor.redact("api_key = 'sk-abcdefghij0123456789abcdefghij01'")
        assert "abcdefghij" not in out
        assert "[REDACTED]" in out
        assert "api_key" in out

    def test_redacts_bearer_token(self) -> None:
        """Bearer tokens are redacted."""
        out = SecretRedactor().redact("Authorization: Bearer " + "a" * 30)
        assert "a" * 30 not in out

    def test_redacts_platform_tokens(self) -> None:
        """GitHub/GitLab/Slack/OpenAI style tokens are redacted."""
        redactor = SecretRedactor()
        for secret in (
            "ghp_" + "a" * 40,
            "glpat-" + "a" * 25,
            "xoxb-" + "a" * 20,
            "sk-" + "a" * 40,
        ):
            assert secret not in redactor.redact(secret), secret

    def test_plain_text_unchanged(self) -> None:
        """Text without secrets passes through unchanged."""
        text = "Just a normal comment about issue #42"
        assert SecretRedactor().redact(text) == text
