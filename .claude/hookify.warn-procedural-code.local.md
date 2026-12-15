---
name: warn-procedural-code
enabled: true
event: file
conditions:
  - field: new_text
    operator: regex_match
    pattern: "^def\\s+\\w+\\s*\\([^)]*\\):\\s*\\n(?:\\s.*\\n){50,}"
  - field: new_text
    operator: regex_match
    pattern: "^async\\s+def\\s+\\w+\\s*\\([^)]*\\):\\s*\\n(?:\\s.*\\n){50,}"
---

⚠️ **Procedural code detected - OOP design required**

AGENTS.md requires: **Code must be designed with classes/responsibilities, not long procedural scripts.**

**Violations detected:**
- Functions/methods exceeding ~50 lines without class structure
- Top-level procedural code instead of class-based design
- Missing encapsulation of related functionality

**Required action:**
- Refactor into classes with clear responsibilities
- Each class in its own file (one class per file rule)
- Group related classes into domain-specific subdirectories

**Example:**
```python
# ✗ Bad - procedural script
def process_webhook(payload):
    # 100+ lines of logic
    ...

# ✓ Good - class-based
class WebhookProcessor:
    def __init__(self, settings: Settings):
        self.settings = settings
    
    def process(self, payload: AnyPayload) -> Result:
        ...
```