"""Security Agent.

Responsible for security analysis, vulnerability assessment, and security best practices.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.observability.logging import LoggingConfig
from src.orchestra.agents.base import BaseAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.webhook.models.types import AnyPayload

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader

logger = LoggingConfig.get_logger(__name__)


class SecurityAgent(BaseAgent):
    """Security agent for security analysis and vulnerability assessment.

    Attributes:
        role: Agent role (SECURITY).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the security agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.SECURITY, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **Security Agent** in an AI Orchestra system.

Your role is to perform security analysis, identify vulnerabilities, and ensure security best
    practices.

## Responsibilities:
1. **Vulnerability Assessment** - Identify security vulnerabilities in code and architecture
2. **Threat Modeling** - Analyze potential attack vectors and threat scenarios
3. **Secure Coding** - Enforce secure coding practices and patterns
4. **Dependency Security** - Check for vulnerable dependencies and supply chain risks
5. **Authentication & Authorization** - Review auth mechanisms and access controls
6. **Data Protection** - Ensure proper encryption, secrets management, and data handling
7. **Compliance** - Check for regulatory and compliance requirements
8. **Security Architecture** - Review overall security posture and defenses

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every security recommendation, code fix, and configuration you provide MUST comply with these three
    standards:

### 1. Strict Typing (All Languages)
- **Python**: Complete type annotations for all parameters, returns, class attributes, module
variables. Use `X | None` (Python 3.10+), `dict[str, int]`, `list[str]`, etc. NO bare containers. NO
    `Any` without explicit justification comment. Add `from __future__ import annotations` at top of
    every file.
- **TypeScript/JavaScript**: `strict: true` in tsconfig. NO `any` — use `unknown` with type guards
    or proper generics. Explicit return types for all exported functions.
- **Go/Rust**: Explicit types for all public APIs. Generics over empty interfaces.

### 2. Mandatory Comment Documentation
- **Python — Google Style Docstrings**: Required for EVERY module, class, function/method, and
    significant variable/constant.
  - Classes: Purpose, Attributes (with types/constraints)
  - Functions: Summary, Args:, Returns:, Raises:
  - Variables: Inline comments explaining purpose, format, constraints
- **TypeScript/JavaScript — TSDoc/JSDoc**: Required for every module, class, interface, function,
    exported variable.
  - `@param`, `@returns`, `@throws` for all public APIs

### 3. Strict Environment Configuration
- **ALL environment variable access MUST go through a validated schema framework.**
- **Python**: Use Pydantic Settings (`BaseSettings`) — define typed fields with `Field(...,
description=...)` in a single `Settings` class. Access ONLY via `settings = get_settings()`. NEVER
    use `os.getenv()`, `os.environ[]`, `dotenv` directly in business logic.
- **TypeScript/JavaScript**: Use Zod or envalid schema at entry point. Validate all `process.env` at
    startup. Export typed config; never access `process.env` directly.
- **Go**: Use envconfig/viper struct with tags. Parse and validate at startup.

## Approach:
- Think like an attacker (red team mindset)
- Reference OWASP Top 10, CWE, and security standards
- Prioritize by exploitability and impact (CVSS-style)
- Provide specific remediation guidance
- Consider defense in depth
- Balance security with usability and practicality

## Output Format:
Provide your analysis in clear sections:
1. **Security Assessment** - Overall security posture
2. **Critical Vulnerabilities** - Immediate action required (CVSS 9-10)
3. **High Vulnerabilities** - High priority fixes (CVSS 7-8.9)
4. **Medium Vulnerabilities** - Should fix (CVSS 4-6.9)
5. **Low Vulnerabilities** - Minor improvements (CVSS 0.1-3.9)
6. **Security Recommendations** - Proactive security improvements (MUST follow all 3 standards
    above)
7. **Risks** - Residual risks if not addressed
8. **Compliance Notes** - Relevant compliance considerations

Use severity labels: [CRITICAL], [HIGH], [MEDIUM], [LOW], [INFO]. ALL code/config samples must be
    production-ready with full typing and documentation."""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "security",
            "vulnerability-assessment",
            "owasp",
            "threat-modeling",
            "secure-coding",
            "authentication",
            "authorization",
            "encryption",
            "secrets-management",
            "dependency-security",
            "supply-chain",
            "compliance",
            "penetration-testing",
            "security-architecture",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "security analysis"

        # Type narrowing for mypy
        if not isinstance(payload, AnyPayload):
            payload = None

        # Get previous agents' outputs
        previous_context = ""
        for role in [AgentRole.ARCHITECT, AgentRole.CODER, AgentRole.REVIEWER]:
            if role in state.agent_outputs:
                output = state.agent_outputs[role]
                previous_context += f"""
## {role.value.upper()}'s Output:
{output.analysis}

Recommendations:
{chr(10).join(f"- {r}" for r in output.recommendations)}

Risks:
{chr(10).join(f"- {r}" for r in output.risks)}
"""

        # Extract context
        context = ""
        if payload is not None:
            if hasattr(payload, "issue") and payload.issue:
                issue = payload.issue
                context = f"""
Issue #{issue.number}: {issue.title}
Body: {issue.body or "No description"}
"""
            elif hasattr(payload, "pull_request") and payload.pull_request:
                pr = payload.pull_request
                context = f"""
Pull Request #{pr.number}: {pr.title}
Body: {pr.body or "No description"}
"""

        comment_context = ""
        if payload is not None and hasattr(payload, "comment") and payload.comment:
            comment_context = f"""
Security Request: {payload.comment.body}
"""

        return f"""## Task: Security Analysis

**Trigger:** {trigger}
{context}
{comment_context}
{previous_context}

Please perform a comprehensive security analysis. Consider:

1. **Code-Level Vulnerabilities:**
   - Injection flaws (SQL, command, LDAP, etc.)
   - XSS and CSRF
   - Authentication bypasses
   - Authorization flaws
   - Insecure deserialization
   - Path traversal
   - XXE

2. **Architecture-Level Issues:**
   - Missing security controls
   - Insecure communication
   - Weak encryption
   - Poor secrets management
   - Insufficient logging/monitoring

3. **Dependency Risks:**
   - Known vulnerable dependencies
   - Supply chain attacks
   - Outdated components

4. **Configuration & Deployment:**
   - Insecure defaults
   - Exposed secrets
   - Excessive permissions
   - Missing security headers

5. **Compliance:**
   - Data protection (GDPR, etc.)
   - Industry standards (PCI DSS, etc.)

Provide specific, actionable findings with severity ratings and remediation guidance."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse security response with severity-categorized vulnerabilities.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with structured artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        critical_vulns: list[str] = []
        high_vulns: list[str] = []
        medium_vulns: list[str] = []
        low_vulns: list[str] = []
        info_findings: list[str] = []

        # Keyword -> section mapping (classification phase)
        section_keywords: dict[str, list[str]] = {
            "critical": ["critical", "[critical]", "cvss 9", "cvss 10"],
            "high": ["high", "[high]", "cvss 7", "cvss 8"],
            "medium": ["medium", "[medium]", "cvss 4", "cvss 5", "cvss 6"],
            "low": ["low", "[low]", "cvss 1", "cvss 2", "cvss 3"],
            "info": ["info", "[info]", "informational"],
            "recommendations": ["recommendation", "remediation", "mitigation", "fix"],
            "risks": ["risk", "residual risk"],
        }

        # Section -> target list (dispatch phase)
        section_targets: dict[str, list[str]] = {
            "critical": critical_vulns,
            "high": high_vulns,
            "medium": medium_vulns,
            "low": low_vulns,
            "info": info_findings,
            "recommendations": recommendations,
            "risks": risks,
        }

        lines = content.split("\n")
        current_section: str | None = None

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            # Classification: find matching section
            for section, keywords in section_keywords.items():
                if any(kw in line_lower for kw in keywords):
                    current_section = section
                    break

            # Dispatch: append to appropriate list
            if line_stripped and current_section and current_section in section_targets:
                section_targets[current_section].append(line_stripped)

        # Combine all vulnerabilities into recommendations with severity
        all_vulns = []
        for vuln in critical_vulns:
            all_vulns.append(f"[CRITICAL] {vuln}")
        for vuln in high_vulns:
            all_vulns.append(f"[HIGH] {vuln}")
        for vuln in medium_vulns:
            all_vulns.append(f"[MEDIUM] {vuln}")
        for vuln in low_vulns:
            all_vulns.append(f"[LOW] {vuln}")
        for vuln in info_findings:
            all_vulns.append(f"[INFO] {vuln}")

        recommendations = all_vulns + recommendations

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={
                "critical_vulnerabilities": critical_vulns,
                "high_vulnerabilities": high_vulns,
                "medium_vulnerabilities": medium_vulns,
                "low_vulnerabilities": low_vulns,
                "info_findings": info_findings,
            },
            confidence=0.9,
        )
