#!/usr/bin/env python3
"""PostToolUse hook: Run QA checks (ruff, mypy, pytest) purely in Python.

Uses only Python standard library. Automatically locates `.venv` Python
(Windows & Unix) and executes checks directly without bash wrappers.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

QA_TIMEOUT_SECONDS = 120


def _find_venv_python(project_dir: pathlib.Path) -> str:
    """Locate the Python executable inside .venv, fallback to current Python."""
    candidates = [
        project_dir / ".venv" / "Scripts" / "python.exe",  # Windows
        project_dir / ".venv" / "bin" / "python",          # Linux / macOS
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return sys.executable


def _find_matching_test(project_dir: pathlib.Path, rel_file: pathlib.Path) -> pathlib.Path | None:
    """Find corresponding test file in tests/ for a source file (e.g. src/foo/bar.py -> tests/**/test_bar.py)."""
    tests_dir = project_dir / "tests"
    if not tests_dir.exists():
        return None

    if rel_file.parts and rel_file.parts[0] == "tests" and rel_file.name.startswith("test_"):
        return project_dir / rel_file

    test_filename = f"test_{rel_file.name}"
    matches = list(tests_dir.rglob(test_filename))
    return matches[0] if matches else None


def _run_step(cmd: list[str], cwd: pathlib.Path) -> tuple[int, str]:
    """Execute a subprocess command and return (returncode, combined_output)."""
    try:
        res = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=QA_TIMEOUT_SECONDS,
            check=False,
        )
        out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        return res.returncode, out
    except subprocess.TimeoutExpired:
        return 1, f"⏱️ Timeout ({QA_TIMEOUT_SECONDS}s) running: {' '.join(cmd)}"
    except OSError as exc:
        return 1, f"❌ Failed to run {' '.join(cmd)}: {exc}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0

    file_path_str = payload.get("tool_input", {}).get("file_path", "")
    if not file_path_str:
        return 0

    file_path = pathlib.Path(file_path_str).resolve()
    if file_path.suffix != ".py" or not file_path.exists():
        return 0

    project_dir = pathlib.Path(
        os.environ.get("CLAUDE_PROJECT_DIR") or pathlib.Path(__file__).resolve().parents[2]
    ).resolve()

    try:
        rel_file = file_path.relative_to(project_dir)
    except ValueError:
        # Bỏ qua file nằm ngoài dự án
        return 0

    rel_posix = rel_file.as_posix()
    venv_python = _find_venv_python(project_dir)

    # Danh sách các bước kiểm tra khớp với setup của Gitea Orchestra
    steps: list[tuple[str, list[str]]] = [
        ("Ruff Lint (--fix)", [venv_python, "-m", "ruff", "check", "--fix", rel_posix]),
        ("Ruff Format", [venv_python, "-m", "ruff", "format", rel_posix]),
        ("Mypy Type Check", [venv_python, "-m", "mypy", rel_posix]),
    ]

    # Chỉ chạy pytest nếu tìm thấy file test tương ứng để hook phản hồi nhanh
    test_file = _find_matching_test(project_dir, rel_file)
    if test_file is not None:
        rel_test = test_file.relative_to(project_dir).as_posix()
        steps.append(("Pytest", [venv_python, "-m", "pytest", "-q", rel_test]))

    failures: list[str] = []

    for label, cmd in steps:
        code, output = _run_step(cmd, project_dir)
        if code != 0:
            failures.append(f"### ❌ {label} failed on `{rel_posix}`:\n{output}")

    if failures:
        print("\n\n".join(failures), file=sys.stderr)
        # Exit code 2 buộc Claude đọc stderr và tự sửa lỗi lint/type/test
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
