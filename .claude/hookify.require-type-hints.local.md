---
name: require-type-hints
enabled: true
event: file
conditions:
  - field: file_path
    operator: regex_match
    pattern: \.py$
  - field: new_text
    operator: regex_match
    pattern: ^\s*(def|async def|class)\s+\w+\(.*\):.*
---

⚠️ **Type hints required** for all new functions, methods, and classes.

**MyPy strict mode is enabled** - all callables must have:
- Parameter type annotations
- Return type annotations
- Generic type parameters where applicable

**Example:**
```python
def process(data: list[str]) -> dict[str, int]:
    return {item: len(item) for item in data}

class Handler:
    async def handle(self, request: Request) -> Response: ...
```

Run `python -m mypy "{{file_path}}"` to verify.