---
name: block-init-py
enabled: true
event: file
pattern: "__init__\.py$"
action: block
---

🚫 **Creating `__init__.py` files is prohibited**

This project uses **PEP 420 implicit namespace packages** — do not create `__init__.py` files.

**Required action:**
- Remove the `__init__.py` file
- Use explicit submodule imports (e.g., `from src.orchestra.agents.architect import ArchitectAgent`)
- All imports must use explicit submodule paths

**Reference:** AGENTS.md → "Don't: Create `__init__.py` files"