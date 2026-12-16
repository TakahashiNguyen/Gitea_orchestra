"""PostToolUse hook: run `qa-check.sh --file` for edited Python files.

Reads the hook payload JSON from stdin, skips anything that is not a
``.py`` file under the project (so hook plumbing errors are never hidden:
only the tool's own checks report), then delegates to the existing
``scripts/qa-check.sh`` which needs the project venv at ``.venv``.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys

# Timeout in seconds: ruff + mypy + pytest on a single file can take a while
# on first run (mypy cache warm-up). Mirrors the old settings value of 120000
# milliseconds, expressed in the seconds schema Claude Code expects.
QA_TIMEOUT_SECONDS = 120


def _find_bash() -> str | None:
    """Return the Git Bash executable shipped with Git, or None.

    ``bash`` on PATH may resolve to WSL's bash, which cannot see Windows
    paths at all. Git for Windows installs its bash at
    ``<git-install>/usr/bin/bash.exe``; locate it via the ``git``
    executable's footprint instead of trusting PATH.
    """
    git_exe = shutil.which("git")
    if git_exe:
        git_dir = pathlib.Path(git_exe).resolve().parent
        candidates = [
            git_dir.parent / "usr" / "bin" / "bash.exe",
            git_dir / "usr" / "bin" / "bash.exe",
        ]
        for cand in candidates:
            if cand.exists():
                return str(cand)
    return shutil.which("bash")


def main() -> int:
    """Run qa-check.sh on the edited .py file; return its exit code."""
    # qa-check.sh prints emoji; the Windows console defaults to cp1252.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0

    file_path = payload.get("tool_input", {}).get("file_path", "")
    if not file_path or pathlib.Path(file_path).suffix != ".py":
        return 0

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or str(
        pathlib.Path(__file__).resolve().parent.parent
    )
    script = pathlib.Path(project_dir) / "scripts" / "qa-check.sh"
    if not script.exists():
        return 0

    bash_exe = _find_bash()
    if not bash_exe:
        return 0

    # Pass paths relative to the project root (forward slashes) so the
    # invocation does not depend on any drive-letter path scheme.
    try:
        rel_file = pathlib.Path(file_path).resolve().relative_to(
            pathlib.Path(project_dir).resolve()
        )
        rel_file_arg = rel_file.as_posix()
    except ValueError:
        rel_file_arg = file_path.replace("\\", "/")

    try:
        result = subprocess.run(
            [bash_exe, "scripts/qa-check.sh", "--file", rel_file_arg, "--fix"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=QA_TIMEOUT_SECONDS,
            cwd=project_dir,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 0
    output = (result.stdout or "") + (result.stderr or "")
    if output.strip():
        print(output, end="" if output.endswith("\n") else "\n")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
