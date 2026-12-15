---
name: security-audit
version: 1.0.0
description: Security vulnerability scanning and compliance checking for code and infrastructure
author: AI Orchestra Team
category: security
tags:
  - security
  - vulnerability
  - audit
  - compliance
  - owasp
  - sast
  - dast
  - secrets
compatible_agents:
  - security
  - devops
  - reviewer
triggers:
  - "/security"
  - "@security"
  - "vulnerability"
  - "security audit"
  - "compliance"
  - "owasp"
  - "secrets"
dependencies: []
---

# Security Audit Skill

This skill provides comprehensive security auditing capabilities for the Security agent.

## Capabilities

### 1. Static Application Security Testing (SAST)
- Language-specific vulnerability patterns
- OWASP Top 10 coverage
- CWE mapping
- Severity classification (CVSS-style)

### 2. Secret Detection
- API keys, tokens, passwords
- Cloud credentials (AWS, GCP, Azure)
- Database connection strings
- Private keys and certificates

### 3. Dependency Scanning
- Known vulnerabilities (CVE database)
- License compliance
- Outdated packages
- Transitive dependency analysis

### 4. Infrastructure Security
- Dockerfile best practices
- Kubernetes security configuration
- Terraform security checks
- Cloud misconfiguration detection

### 5. Compliance Frameworks
- OWASP ASVS
- NIST Cybersecurity Framework
- SOC 2
- PCI DSS
- GDPR

## Tools

### `scan_code(path: str, language: str) -> dict`
Scan source code for security vulnerabilities.

### `scan_secrets(path: str) -> dict`
Detect hardcoded secrets and credentials.

### `scan_dependencies(path: str) -> dict`
Check dependencies for known vulnerabilities.

### `scan_infrastructure(path: str) -> dict`
Audit infrastructure-as-code for security issues.

### `check_compliance(framework: str, path: str) -> dict`
Check compliance against security framework.

### `generate_report(findings: list, format: str = "json") -> str`
Generate formatted security report.

## Usage Example

```python
# In security agent
from src.skills.registry import get_skill_registry

registry = get_skill_registry()
skill = registry.get_skill("security-audit")

# Scan code for vulnerabilities
results = skill.tools_module.scan_code("/workspace/src", "python")

# Scan for secrets
secrets = skill.tools_module.scan_secrets("/workspace")

# Check dependencies
deps = skill.tools_module.scan_dependencies("/workspace/requirements.txt")

# Generate report
report = skill.tools_module.generate_report(results["findings"], "markdown")
```