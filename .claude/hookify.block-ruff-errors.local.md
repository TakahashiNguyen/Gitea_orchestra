---
name: block-ruff-errors
enabled: true
event: file
conditions:
  - field: file_path
    operator: regex_match
    pattern: \.py$
  - field: new_text
    operator: regex_match
    pattern: .
---

Ruff lint check failed on this Python file. Fix all errors before committing.

**Action required:**
```bash
python -m ruff check "{{file_path}}" --fix
python -m ruff format "{{file_path}}"
```

Re-run the edit after fixing.