#!/usr/bin/env python3
"""Claude Code PreToolUse hook: Block creation or editing of __init__.py files."""

from __future__ import annotations

import json
import pathlib
import re
import sys

BLOCK_MESSAGE = (
    "❌ BLOCKED: Creating or modifying `__init__.py` is forbidden in this repository.\n"
    "This project uses PEP 420 implicit namespace packages. Place modules directly "
    "in their business-domain directories without `__init__.py`."
)


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0

    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {})

    # 1. Chặn các công cụ thao tác file trực tiếp (Write, Edit, MultiEdit)
    if tool_name in {"Write", "Edit", "MultiEdit"}:
        file_path_str = tool_input.get("file_path", "")
        if file_path_str and pathlib.Path(file_path_str).name == "__init__.py":
            print(BLOCK_MESSAGE, file=sys.stderr)
            return 2

    # 2. Chặn lệnh shell tạo __init__.py (ví dụ: touch, echo >, cat <<EOF > __init__.py)
    if tool_name == "Bash":
        command = tool_input.get("command", "")
        # Cho phép các lệnh xóa (rm, unlink, Remove-Item, find ... -delete)
        is_delete_cmd = bool(
            re.search(r"\b(rm|unlink|del|Remove-Item)\b|-delete\b", command)
        )
        if "__init__.py" in command and not is_delete_cmd:
            print(BLOCK_MESSAGE, file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
