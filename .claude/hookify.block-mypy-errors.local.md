---
name: block-mypy-errors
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

MyPy type check failed. Fix all type errors before committing.

**Action required:**
```bash
python -m mypy "{{file_path}}"
```

Re-run the edit after fixing.