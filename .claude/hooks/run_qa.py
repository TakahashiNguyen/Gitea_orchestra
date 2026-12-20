#!/usr/bin/env python3
"""PostToolUse hook: Run QA checks (pyflakes, mypy, pytest) in-process.

Runs every check directly in Python, without shelling out. The hook timeout in
`.claude/settings.json` enforces the QA_TIMEOUT_SECONDS budget.

shortcut: pyflakes thay ruff check, nang cap khi ruff co Python API.
shortcut: khong co ruff format in-process, bo buoc format.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import sys

try:
    import mypy.api
    import pyflakes.api
    import pyflakes.reporter
    import pytest
except ImportError:  # pragma: no cover - dev deps missing
    mypy = pyflakes = pytest = None  # type: ignore[assignment]

QA_TIMEOUT_SECONDS = 120


def _run_step(tool: str, target: str, cwd: pathlib.Path) -> tuple[int, str]:
    """Run one QA check in-process and return (returncode, combined_output)."""
    stdout, stderr = io.StringIO(), io.StringIO()
    try:
        with (
            contextlib.chdir(cwd),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            if pytest is None or mypy is None or pyflakes is None:
                return 1, f"❌ QA dependencies missing; cannot run {tool}"
            if tool == "pytest":
                code = int(pytest.main(["-q", target]))
            elif tool == "mypy":
                out, err, status = mypy.api.run([target])
                stdout.write(out)
                stderr.write(err)
                code = int(status)
            else:
                reporter = pyflakes.reporter.Reporter(stdout, stderr)
                findings = pyflakes.api.checkPath(str(cwd / target), reporter)
                code = 1 if findings else 0
    except Exception as exc:
        return 1, f"❌ Failed to run {tool} on {target}: {exc}"
    out = (stdout.getvalue() + "\n" + stderr.getvalue()).strip()
    return code, out


def _find_matching_test(project_dir: pathlib.Path, rel_file: pathlib.Path) -> pathlib.Path | None:
    """Find the test file in tests/ for a source file (src/foo/bar.py -> tests/**/test_bar.py)."""
    tests_dir = project_dir / "tests"
    if not tests_dir.exists():
        return None

    if rel_file.parts and rel_file.parts[0] == "tests" and rel_file.name.startswith("test_"):
        return project_dir / rel_file

    test_filename = f"test_{rel_file.name}"
    matches = list(tests_dir.rglob(test_filename))
    return matches[0] if matches else None


def main() -> int:
    """Entry point: read hook payload and run QA checks on the edited Python file."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")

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

    # Danh sách các bước kiểm tra khớp với setup của Gitea Orchestra
    steps: list[tuple[str, str, str]] = [
        ("Pyflakes Lint (thay ruff check)", "pyflakes", rel_posix),
        ("Mypy Type Check", "mypy", rel_posix),
    ]

    # Chỉ chạy pytest nếu tìm thấy file test tương ứng để hook phản hồi nhanh
    test_file = _find_matching_test(project_dir, rel_file)
    if test_file is not None:
        rel_test = test_file.relative_to(project_dir).as_posix()
        steps.append(("Pytest", "pytest", rel_test))

    failures: list[str] = []

    for label, tool, target in steps:
        code, output = _run_step(tool, target, project_dir)
        if code != 0:
            failures.append(f"### ❌ {label} failed on `{rel_posix}`:\n{output}")

    if failures:
        print("\n\n".join(failures), file=sys.stderr)
        # Exit code 2 buộc Claude đọc stderr và tự sửa lỗi lint/type/test
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
