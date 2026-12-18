#!/usr/bin/env python3
"""Claude Code PostToolUse hook: Enforce OOP file organization rules."""

from __future__ import annotations

import ast
import json
import os
import pathlib
import sys

MAX_LINES = 500
MAX_FILES_PER_FOLDER = 12


def check_file(file_path: pathlib.Path) -> list[str]:
    """Check a single Python file for OOP rule violations using AST."""
    errors: list[str] = []

    if not file_path.exists() or file_path.suffix != ".py":
        return errors

    if file_path.name == "__init__.py":
        errors.append(f"{file_path}: __init__.py files are forbidden (PEP 420)")
        return errors

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception:
        return errors

    lines = content.splitlines()
    if len(lines) > MAX_LINES:
        errors.append(f"{file_path}: {len(lines)} lines (max {MAX_LINES})")

    try:
        tree = ast.parse(content, filename=str(file_path))
    except SyntaxError:
        return errors  # Để qa-check (ruff/mypy) báo lỗi cú pháp

    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    if len(classes) > 1:
        errors.append(f"{file_path}: {len(classes)} classes (max 1)")

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            errors.append(
                f"{file_path}:{node.lineno}: module-level function '{node.name}' "
                "(use @staticmethod/@classmethod in a class)"
            )

    return errors


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0

    file_path_str = payload.get("tool_input", {}).get("file_path", "")
    if not file_path_str:
        return 0

    file_path = pathlib.Path(file_path_str).resolve()
    if file_path.suffix != ".py":
        return 0

    project_root = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or pathlib.Path.cwd()).resolve()
    src_root = project_root / "src"
    if not src_root.exists():
        for parent in file_path.parents:
            if (parent / "src").exists():
                src_root = (parent / "src").resolve()
                break

    all_errors: list[str] = check_file(file_path)
    all_warnings: list[str] = []

    parent_folder = file_path.parent
    if parent_folder.exists() and parent_folder.is_relative_to(src_root):
        py_files = list(parent_folder.glob("*.py"))
        if len(py_files) > MAX_FILES_PER_FOLDER:
            rel = parent_folder.relative_to(src_root)
            all_warnings.append(
                f"{rel}: {len(py_files)} Python files (> {MAX_FILES_PER_FOLDER}) - consider business-domain subfolders"
            )

    for parent in file_path.parents:
        if parent == src_root or not parent.is_relative_to(src_root):
            break
        init_file = parent / "__init__.py"
        if init_file.exists():
            rel = init_file.relative_to(src_root)
            all_errors.append(f"{rel}: __init__.py files are forbidden (PEP 420)")

    if all_warnings:
        print("⚠️ OOP Organization Warnings:", file=sys.stderr)
        for w in all_warnings:
            print(f"  {w}", file=sys.stderr)

    if all_errors:
        print("❌ OOP Rule Violations (Please refactor to fix):", file=sys.stderr)
        for e in all_errors:
            print(f"  {e}", file=sys.stderr)
        # Trả về exit code 2 để Claude Code tự động đọc stderr và sửa code
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
