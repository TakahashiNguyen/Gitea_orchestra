"""Secret redaction for Orchestra outputs.

Redacts secrets (API keys, tokens, passwords) from text using
constants.SECRET_PATTERNS before anything is persisted or posted to Gitea.
"""

from __future__ import annotations

import re

from src.orchestra.constants import SECRET_PATTERNS

_REDACTED = "[REDACTED]"


class SecretRedactor:
    """Redacts secrets from text using SECRET_PATTERNS."""

    def __init__(self) -> None:
        """Compile the redaction patterns once."""
        self._patterns = [re.compile(pattern) for pattern in SECRET_PATTERNS]

    def redact(self, text: str) -> str:
        """Return text with every matched secret replaced by [REDACTED].

        Patterns with a capture group keep the label prefix (e.g.
        "api_key = ") and redact only the secret value.
        """
        result = text
        for pattern in self._patterns:
            result = pattern.sub(self._replace, result)
        return result

    @staticmethod
    def _replace(match: re.Match[str]) -> str:
        """Keep group 1 (label) when present, redact the secret value."""
        if match.lastindex and match.group(1) is not None:
            return f"{match.group(1)}{_REDACTED}"
        return _REDACTED


if __name__ == "__main__":
    redactor = SecretRedactor()
    out = redactor.redact("api_key = 'sk-abcdefghij0123456789abcdefghij01'")
    assert "abcdefghij" not in out, out
    assert "api_key" in out and "[REDACTED]" in out, out
    out2 = redactor.redact("token: ghp_" + "a" * 40)
    assert "ghp_" not in out2.replace("[REDACTED]", ""), out2
    assert redactor.redact("nothing secret here") == "nothing secret here"
    print("secret_redactor self-check OK")
