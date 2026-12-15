---
name: block-env-files
enabled: true
event: file
conditions:
  - field: file_path
    operator: regex_match
    pattern: \.env(\..*)?$
---

🚫 **Editing .env files is blocked**. These contain secrets and should not be committed.

**Action:**
1. Use `.env.example` for template values
2. Set actual secrets via environment variables or secret manager
3. Never commit real credentials