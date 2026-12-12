---
name: gen-test
description: Generate pytest-asyncio unit or integration tests matching Gitea Orchestra testing conventions
disable-model-invocation: true
---

Generate tests for target module: $ARGUMENTS

1. Inspect target functions/classes in `src/`.
2. Reference existing patterns in `tests/` and fixtures in `tests/conftest.py`.
3. Use `@pytest.mark.asyncio` for async handlers and mock external network calls (Gitea, Redis, OpenAI).
4. Run `pytest -q <new_test_path>` to verify syntax and execution.
