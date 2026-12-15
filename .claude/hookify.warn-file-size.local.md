---
name: warn-file-size
enabled: true
event: file
pattern: "(.|\n){500,}"
---

⚠️ **File size limit exceeded (500 lines max)**

This file appears to exceed the 500-line limit defined in AGENTS.md. 

**Required action:**
- Split this file into multiple smaller files
- Group related functionality into separate classes/modules
- Each class should live in its own file (one class per file rule)

**Guidance:**
- Large files indicate missing abstraction or violation of single responsibility
- Consider extracting classes into separate files under a domain-grouped subdirectory
- Run `wc -l <filename>` to verify line count