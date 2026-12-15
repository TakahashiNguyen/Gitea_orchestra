---
name: block-debug-code
enabled: true
event: file
conditions:
  - field: file_path
    operator: regex_match
    pattern: \.py$
  - field: new_text
    operator: regex_match
    pattern: (print\(|console\.log\(|debugger|pdb\.set_trace\(|breakpoint\(|logging\.debug\(|icecream|ic\()
---

❌ **Debug code detected**. Remove all debug statements before committing.

**Found patterns:** print(), console.log(), debugger, pdb.set_trace(), breakpoint(), logging.debug(), icecream/ic()

**Action:** Remove or replace with proper logging using `structlog`.