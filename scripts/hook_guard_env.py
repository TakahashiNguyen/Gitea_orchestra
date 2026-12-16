"""PreToolUse guard: block Write/Edit on .env files.

Reads the hook payload JSON from stdin and exits 2 (block) when the
target file name starts or ends with ``.env``.
"""

from __future__ import annotations

import json
import pathlib
import sys


def main() -> int:
    """Exit 2 to block .env writes, 0 to allow everything else."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    file_path = payload.get("tool_input", {}).get("file_path", "")
    name = pathlib.Path(file_path).name
    if name != ".env.example" and (name.startswith(".env") or name.endswith(".env")):
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": (
                            "Blocked: direct Write/Edit on .env files is disabled "
                            "to protect secrets. Derive .env from .env.example instead."
                        ),
                    }
                }
            )
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
