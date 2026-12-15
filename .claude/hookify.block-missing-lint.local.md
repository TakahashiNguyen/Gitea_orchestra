---
name: block-missing-lint
enabled: true
event: stop
pattern: ".*"
---

🔍 **Mandatory code quality checks required**

Before considering a task complete, you **must** run all three checks:

```bash
# Type checking (strict mode)
python -m mypy src/

# Linting
python -m ruff check src/

# Format check
python -m ruff format --check src/
```

**All checks must pass with zero errors.** This is enforced in CI (`.github/workflows/ci.yml`) and required by AGENTS.md.

**If any check fails:**
- Fix the issues before committing
- Do not skip or suppress errors without justification
- `Any` usage requires `# type: ignore[reason]` comment