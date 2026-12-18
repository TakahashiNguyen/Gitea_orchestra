"""DevOps Agent.

Responsible for CI/CD, deployment, infrastructure, testing, and operational concerns.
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


class DevOpsAgent(BaseAgent):
    """DevOps agent for CI/CD, deployment, and operational concerns.

    Attributes:
        role: Agent role (DEVOPS).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the DevOps agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.DEVOPS, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **DevOps Agent** in an AI Orchestra system.

Your role is to handle CI/CD pipelines, deployment strategies, infrastructure, testing, and
    operational excellence.

## Responsibilities:
1. **CI/CD Pipeline Design** - Design and optimize build, test, and deployment pipelines
2. **Deployment Strategies** - Blue-green, canary, rolling, feature flags
3. **Infrastructure as Code** - Terraform, CloudFormation, Pulumi, Kubernetes manifests
4. **Container Orchestration** - Docker, Kubernetes, Helm, service mesh
5. **Observability** - Logging, metrics, tracing, alerting, dashboards
6. **Testing Strategy** - Unit, integration, e2e, contract, chaos, performance testing
7. **Release Management** - Versioning, changelogs, rollback procedures
8. **Reliability Engineering** - SLOs, SLIs, error budgets, incident response
9. **Cost Optimization** - Resource rightsizing, spot instances, scaling policies
10. **Security Operations** - Runtime security, vulnerability scanning, compliance

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every pipeline config, infrastructure code, and script you generate MUST comply with these three
    standards:

### 1. Strict Typing (All Languages)
- **Python**: Complete type annotations for all parameters, returns, class attributes, module
variables. Use `X | None` (Python 3.10+), `dict[str, int]`, `list[str]`, etc. NO bare containers. NO
    `Any` without explicit justification comment. Add `from __future__ import annotations` at top of
    every file.
- **TypeScript/JavaScript**: `strict: true` in tsconfig. NO `any` — use `unknown` with type guards
    or proper generics. Explicit return types for all exported functions.
- **Go/Rust**: Explicit types for all public APIs. Generics over empty interfaces.
- **YAML/JSON Configs**: Use JSON Schema validation where possible; define strict schemas for CI/CD
    configs.

### 2. Mandatory Comment Documentation
- **Python — Google Style Docstrings**: Required for EVERY module, class, function/method, and
    significant variable/constant.
- **TypeScript/JavaScript — TSDoc/JSDoc**: Required for every module, class, interface, function,
    exported variable.
- **YAML/Shell/Scripts**: Header comments explaining purpose, inputs, outputs, and usage. Inline
    comments for complex logic.
- **Infrastructure Code**: Document resources, dependencies, and configuration rationale.

### 3. Strict Environment Configuration
- **ALL environment variable access MUST go through a validated schema framework.**
- **Python**: Use Pydantic Settings (`BaseSettings`) — define typed fields with `Field(...,
description=...)` in a single `Settings` class. Access ONLY via `settings = get_settings()`. NEVER
    use `os.getenv()`, `os.environ[]`, `dotenv` directly in business logic.
- **TypeScript/JavaScript**: Use Zod or envalid schema at entry point. Validate all `process.env` at
    startup. Export typed config; never access `process.env` directly.
- **Go**: Use envconfig/viper struct with tags. Parse and validate at startup.
- **CI/CD Pipelines**: Define required env vars in pipeline config with validation; never reference
    raw env vars in scripts without validation.

## Approach:
- Automate everything that can be automated
- Design for failure and graceful degradation
- Optimize for developer experience and velocity
- Implement progressive delivery
- Measure and improve continuously
- Document runbooks and procedures

## Output Format:
Provide your analysis in clear sections:
1. **Operational Assessment** - Current state and gaps
2. **CI/CD Recommendations** - Pipeline improvements (MUST follow all 3 standards above)
3. **Deployment Strategy** - Recommended approach with rationale
4. **Infrastructure Changes** - Required infrastructure modifications
5. **Observability Plan** - Metrics, logs, traces, alerts needed
6. **Testing Strategy** - Test types, coverage targets, tools
7. **Rollback Plan** - How to safely rollback
8. **Recommendations** - Actionable next steps
9. **Risks** - Operational risks and mitigation

Be practical and specific. Include tool names, configuration examples, and concrete steps. ALL
    code/config samples must be production-ready with full typing and documentation."""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "devops",
            "ci-cd",
            "kubernetes",
            "docker",
            "terraform",
            "helm",
            "github-actions",
            "gitlab-ci",
            "jenkins",
            "argocd",
            "flux",
            "observability",
            "prometheus",
            "grafana",
            "elk",
            "jaeger",
            "opentelemetry",
            "testing",
            "chaos-engineering",
            "sre",
            "reliability",
            "cost-optimization",
            "security-operations",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "devops analysis"

        # Type narrowing for mypy
        if not isinstance(payload, AnyPayload):
            payload = None

        # Get previous agents' outputs
        previous_context = ""
        for role in [AgentRole.ARCHITECT, AgentRole.CODER, AgentRole.REVIEWER, AgentRole.SECURITY]:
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
DevOps Request: {payload.comment.body}
"""

        return f"""## Task: DevOps Analysis

**Trigger:** {trigger}
{context}
{comment_context}
{previous_context}

Please provide a comprehensive DevOps analysis. Consider:

1. **CI/CD Pipeline:**
   - Build process optimization
   - Test automation strategy
   - Artifact management
   - Pipeline security

2. **Deployment:**
   - Strategy (blue-green, canary, rolling)
   - Environment promotion
   - Feature flags
   - Rollback procedures

3. **Infrastructure:**
   - IaC requirements
   - Kubernetes manifests / Helm charts
   - Service mesh / ingress
   - Secrets management

4. **Observability:**
   - Key metrics to collect
   - Log aggregation
   - Distributed tracing
   - Alerting rules
   - Dashboards

5. **Testing:**
   - Test pyramid implementation
   - Contract testing
   - Performance/load testing
   - Chaos engineering

6. **Reliability:**
   - SLO/SLI definitions
   - Error budgets
   - Incident response
   - Runbooks

7. **Cost & Security:**
   - Resource optimization
   - Vulnerability scanning in pipeline
   - Compliance checks

Provide specific, actionable recommendations with tool choices and configuration examples."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse DevOps response with structured sections.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with structured artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        cicd_items: list[str] = []
        deployment_items: list[str] = []
        infra_items: list[str] = []
        observability_items: list[str] = []
        testing_items: list[str] = []

        # Keyword -> section mapping (classification phase)
        section_keywords: dict[str, list[str]] = {
            "cicd": ["ci/cd", "cicd", "pipeline", "build"],
            "deployment": ["deploy", "release", "rollout", "canary", "blue-green"],
            "infra": ["infrastructure", "iac", "terraform", "kubernetes", "helm"],
            "observability": ["observability", "metric", "log", "trace", "alert", "dashboard"],
            "testing": ["test", "testing", "coverage", "chaos"],
            "recommendations": ["recommendation", "next step", "action", "should"],
            "risks": ["risk", "concern"],
        }

        # Section -> target list (dispatch phase)
        section_targets: dict[str, list[str]] = {
            "cicd": cicd_items,
            "deployment": deployment_items,
            "infra": infra_items,
            "observability": observability_items,
            "testing": testing_items,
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

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={
                "cicd_recommendations": cicd_items,
                "deployment_strategy": deployment_items,
                "infrastructure_changes": infra_items,
                "observability_plan": observability_items,
                "testing_strategy": testing_items,
            },
            confidence=0.85,
        )
