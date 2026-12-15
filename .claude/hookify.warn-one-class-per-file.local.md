---
name: warn-one-class-per-file
enabled: true
event: file
conditions:
  - field: new_text
    operator: regex_match
    pattern: "class\\s+\\w+.*?:"
  - field: new_text
    operator: regex_match
    pattern: "class\\s+\\w+.*?:.*\\n.*class\\s+\\w+.*?:"
---

⚠️ **One class per file violation**

AGENTS.md requires **each class to live in its own file**. This edit appears to add a second class to the same file.

**Required action:**
- Move the additional class to its own file
- Use explicit submodule imports (no `__init__.py` files — project uses PEP 420 implicit namespace packages)
- Group related classes into domain-specific subdirectories if needed

**Exceptions:**
- Trivially small dataclasses/models grouped by model file are exempt
- Only when they are genuinely small and tightly coupled