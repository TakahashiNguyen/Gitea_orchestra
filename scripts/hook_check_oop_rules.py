#!/usr/bin/env python3
"""Claude Code hook: Enforce OOP file organization rules.

Checks:
1. One class per file (no multiple classes)
2. No module-level functions (def) - use @staticmethod/@classmethod
3. Max 500 lines per file
4. Folder clustering when >12 files (warning only)
5. No __init__.py files

Reads hook payload from stdin, exits 0 on success, 1 on violation.
"""

from __future__ import annotations

import json
import pathlib
import sys


MAX_LINES = 500
MAX_FILES_PER_FOLDER = 12


def check_file(file_path: pathlib.Path) -> list[str]:
    """Check a single Python file for OOP rule violations. Returns list of errors."""
    errors: list[str] = []

    if not file_path.exists() or file_path.suffix != ".py":
        return errors

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception:
        return errors

    lines = content.splitlines()

    # Check 1: Max 500 lines
    if len(lines) > MAX_LINES:
        errors.append(f"{file_path}: {len(lines)} lines (max {MAX_LINES})")

    # Check 2: Count class definitions
    class_count = sum(1 for line in lines if line.strip().startswith("class "))
    if class_count > 1:
        errors.append(f"{file_path}: {class_count} classes (max 1)")

    # Check 3: Module-level functions (def at column 0, not inside class)
    in_class = False
    class_indent = 0
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(stripped)

        if stripped.startswith("class "):
            in_class = True
            class_indent = indent
            continue

        if in_class and indent <= class_indent and stripped:
            in_class = False

        if stripped.startswith("def ") and not in_class and indent == 0:
            errors.append(f"{file_path}:{i+1}: module-level function '{stripped.split('(')[0].split()[1]}' (use @staticmethod/@classmethod in a class)")

    return errors


def check_folder_clustering(root: pathlib.Path) -> list[str]:
    """Check folders for >12 Python files. Returns warnings."""
    warnings: list[str] = []

    for dir_path in root.rglob("*"):
        if not dir_path.is_dir():
            continue

        py_files = list(dir_path.glob("*.py"))
        if len(py_files) > MAX_FILES_PER_FOLDER:
            rel = dir_path.relative_to(root)
            warnings.append(f"{rel}: {len(py_files)} Python files (> {MAX_FILES_PER_FOLDER}) - consider business-domain subfolders")

    return warnings


def check_no_init_files(root: pathlib.Path) -> list[str]:
    """Check for forbidden __init__.py files. Returns errors."""
    errors: list[str] = []

    for init_file in root.rglob("__init__.py"):
        if init_file.is_file():
            rel = init_file.relative_to(root)
            errors.append(f"{rel}: __init__.py files are forbidden (PEP 420 implicit namespace packages)")

    return errors


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0

    file_path_str = payload.get("tool_input", {}).get("file_path", "")
    if not file_path_str:
        return 0

    file_path = pathlib.Path(file_path_str)
    project_root = pathlib.Path.cwd()

    # Find project root (where src/ is)
    src_root = None
    for parent in file_path.parents:
        if (parent / "src").exists():
            src_root = parent / "src"
            break

    if not src_root:
        src_root = project_root / "src"

    all_errors: list[str] = []
    all_warnings: list[str] = []

    # Check the specific file that was edited
    if file_path.suffix == ".py":
        all_errors.extend(check_file(file_path))

    # Check folder clustering only for the parent folder of the edited file
    if file_path.suffix == ".py":
        parent_folder = file_path.parent
        if parent_folder.exists() and parent_folder.is_relative_to(src_root):
            py_files = list(parent_folder.glob("*.py"))
            if len(py_files) > MAX_FILES_PER_FOLDER:
                rel = parent_folder.relative_to(src_root)
                all_warnings.append(f"{rel}: {len(py_files)} Python files (> {MAX_FILES_PER_FOLDER}) - consider business-domain subfolders")

    # Check for __init__.py only in the edited file's folder chain up to src_root
    if file_path.suffix == ".py":
        for parent in file_path.parents:
            if parent == src_root or not parent.is_relative_to(src_root):
                break
            init_file = parent / "__init__.py"
            if init_file.exists():
                rel = init_file.relative_to(src_root)
                all_errors.append(f"{rel}: __init__.py files are forbidden (PEP 420 implicit namespace packages)")

    # Output results
    if all_warnings:
        print("⚠️  OOP Organization Warnings:", file=sys.stderr)
        for w in all_warnings:
            print(f"  {w}", file=sys.stderr)

    if all_errors:
        print("❌ OOP Rule Violations:", file=sys.stderr)
        for e in all_errors:
            print(f"  {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())