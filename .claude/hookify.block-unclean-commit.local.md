---
name: block-unclean-commit
enabled: true
event: stop
pattern: .*
---

⚠️ **Pre-commit QA Gate**: Before committing, verify all checks pass.

**Required commands (run in order):**
```bash
# 1. Ruff lint + format
python -m ruff check . --fix
python -m ruff format .

# 2. MyPy type check
python -m mypy src/ tests/

# 3. Full test suite
python -m pytest -x -v

# 4. Security check
python -m bandit -r src/ -f json -o bandit-report.json || true
```

**All must pass.** Fix any failures before committing.