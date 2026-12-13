---
name: code-review
version: 1.0.0
description: Comprehensive code review skill with automated checks for common issues
author: AI Orchestra Team
category: code-quality
tags:
  - code-review
  - static-analysis
  - best-practices
  - security
  - performance
compatible_agents:
  - reviewer
  - security
  - architect
triggers:
  - "/review"
  - "@reviewer"
  - "code review"
  - "review code"
dependencies: []
---

# Code Review Skill

This skill provides automated code review capabilities for the Reviewer agent.

## Features

- **Static Analysis**: Runs linters and static analysis tools
- **Security Scanning**: Checks for common security vulnerabilities
- **Performance Analysis**: Identifies performance anti-patterns
- **Best Practices**: Enforces coding standards and conventions
- **Documentation Check**: Verifies adequate documentation

## Tools

### `run_linter(language: str, path: str) -> dict`
Runs appropriate linter for the given language.

**Parameters:**
- `language`: Programming language (python, javascript, typescript, go, rust)
- `path`: Path to code directory or file

**Returns:** Dict with issues found, categorized by severity.

### `check_security_patterns(code: str) -> list`
Scans code for common security anti-patterns.

**Parameters:**
- `code`: Source code to analyze

**Returns:** List of security issues found.

**Detects:**
- SQL injection vulnerabilities
- Command injection risks
- Path traversal attempts
- Hardcoded secrets and credentials
- Weak cryptographic algorithms
- XSS vulnerabilities
- Insecure deserialization
- Information exposure
- Weak file permissions
- **Direct environment variable access** (`os.getenv`, `os.environ[]`, `dotenv.load_dotenv`, `process.env.`) - **HIGH severity**

### `check_strict_typing(code: str, language: str) -> dict`
Checks for strict typing compliance per project coding standards.

**Parameters:**
- `code`: Source code to analyze
- `language`: Programming language (python, javascript, typescript, go, rust)

**Returns:** Typing compliance report with critical and major violations.

**Python Checks:**
- Missing `from __future__ import annotations`
- Bare container types (`list`, `dict`, `tuple`, `set` instead of `list[str]`, etc.)
- `Any` usage without justification comment
- Missing return type annotations on functions/methods
- Missing parameter type annotations

**TypeScript/JavaScript Checks:**
- `any` type usage
- Missing explicit return types on exported functions

### `analyze_complexity(code: str) -> dict`
Analyzes cyclomatic complexity and cognitive complexity.

**Parameters:**
- `code`: Source code to analyze

**Returns:** Complexity metrics and recommendations.

### `check_documentation(code: str, language: str) -> dict`
Checks for adequate documentation coverage.

**Parameters:**
- `code`: Source code to analyze
- `language`: Programming language

**Returns:** Documentation coverage report with:
- Function/class documentation coverage percentage
- Missing docstrings list with line numbers
- Module-level docstring presence
- Missing variable/constant comments (Python)
- Rating: excellent/good/fair/poor

### `run_full_review(path: str, language: str = "auto") -> dict`
Runs a comprehensive code review on a path.

**Parameters:**
- `path`: Path to review (file or directory)
- `language`: Language or "auto" to detect

**Returns:** Complete review results including:
- Linter results
- Security issues
- Complexity metrics
- Documentation coverage
- **Strict typing compliance**

## Usage Example

```python
# In reviewer agent
from src.skills.registry import get_skill_registry

registry = get_skill_registry()
skill = registry.get_skill("code-review")

# Run linter on repository
results = skill.tools_module.run_linter("python", "/workspace/repo")

# Check security patterns in a file
with open("/workspace/repo/src/auth.py") as f:
    security_issues = skill.tools_module.check_security_patterns(f.read())
```