---
name: project-conventions
description: Coding standards and structural rules for Gitea Orchestra. Apply when writing, modifying, or reviewing code.
user-invocable: false
---

## Core Repository Invariants

1. **No `__init__.py` Files**: PEP 420 namespace packages are enforced. Never create `__init__.py`. Use explicit submodule imports.
2. **Environment Variables**: Never call `os.getenv()` or `os.environ`. Access config solely through `src.config.settings`.
3. **Strict Typing**:
   - Add `from __future__ import annotations` at the top of every file.
   - Explicit return types and parameter types on all functions/methods.
   - Prohibit `Any` without explicit justification.
4. **Documentation**: Google-style docstrings required on all public modules, classes, and functions (`Args:`, `Returns:`, `Raises:`).
5. **Imports**: Use absolute imports from `src.` root (e.g., `from src.config import settings`).
6. **Async**: Use `async`/`await` consistently; prefer `httpx.AsyncClient` for HTTP calls.
7. **Error Handling**: Use specific exception types; avoid bare `except:` clauses.
8. **Testing**: All new code must have corresponding tests in `tests/` using `pytest-asyncio`.
