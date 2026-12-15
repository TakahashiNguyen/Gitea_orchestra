---
name: block-test-failures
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

Test suite must pass before committing. Run tests for changed files.

**Action required:**
```bash
python -m pytest "{{file_path}}" -v
# or for related tests:
python -m pytest -k "{{file_path}}" -v
```

Fix all failing tests before committing.