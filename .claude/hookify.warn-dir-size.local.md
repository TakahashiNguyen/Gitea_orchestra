---
name: warn-dir-size
enabled: true
event: bash
pattern: "(Write|Edit|MultiEdit).*src/"
---

⚠️ **Directory size limit check (12 files max)**

AGENTS.md requires: **A directory with more than 12 files must be split into subdirectories grouped by business domain.**

**Before creating new files in src/ or subdirectories:**
- Check current file count: `ls -1 <target_dir> | wc -l`
- If ≥12 files, create a domain-grouped subdirectory first
- Move related files into the new subdirectory
- Update imports to use explicit submodule paths

**Example structure:**
```
src/orchestra/agents/          # ✓ Domain-grouped (5 agent files)
src/orchestra/sandbox/         # ✓ Domain-grouped (6 sandbox files)  
src/orchestra/state/           # ✓ Domain-grouped (7 state models)
```