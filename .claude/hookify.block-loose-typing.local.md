---
name: block-loose-typing
enabled: true
event: file
conditions:
  - field: new_text
    operator: regex_match
    pattern: ":\\s*Any\\b"
  - field: new_text
    operator: regex_match
    pattern: ":\\s*object\\b"
  - field: new_text
    operator: regex_match
    pattern: "def\\s+\\w+\\s*\\([^)]*\\):\\s*[^\\n]*$"
  - field: new_text
    operator: regex_match
    pattern: "async\\s+def\\s+\\w+\\s*\\([^)]*\\):\\s*[^\\n]*$"
---

🚫 **Strict typing required (MyPy strict mode)**

This project requires **complete type annotations** for all functions, methods, class attributes, and module variables.

**Violations detected:**
- Missing return type annotations on functions/methods
- Missing parameter type annotations  
- Use of `Any` or `object` without justification comment
- Bare `list`, `dict`, `tuple` without type parameters

**Required:**
```python
# ✓ Good - complete annotations
def process_data(items: list[str], threshold: int = 10) -> dict[str, int]:
    ...

# ✗ Bad - missing return type
def process_data(items: list[str], threshold: int = 10):
    ...

# ✗ Bad - bare containers
def func(data: list) -> dict:
    ...

# ✗ Bad - Any without justification
def func(x: Any) -> Any:  # type: ignore[reason]  ← need justification
    ...
```

**MyPy strict mode is enforced** - zero errors required in CI.
Run `python -m mypy src/` to verify.