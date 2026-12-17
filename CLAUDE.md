# Gitea Orchestra — Project Instructions for AI Agents

This file provides context for AI agents (Claude Code, etc.) working on the Gitea Orchestra project.

## Project Overview

**Gitea Orchestra** is a multi-agent AI orchestration system that receives Gitea webhooks and coordinates specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) to analyze, implement, and review code changes automatically.

## Technology Stack

- **Language**: Python 3.12+
- **Framework**: FastAPI (async web framework)
- **Config**: Pydantic Settings v2 (strict env validation)
- **Async**: asyncio, httpx
- **Message Queue**: Redis (pub/sub, distributed locking)
- **Orchestration**: LangGraph (agent workflows)
- **LLM**: OpenAI API (GPT-4o) via custom proxy
- **Sandbox**: gVisor (runsc) for secure code execution
- **Observability**: structlog, Prometheus, OpenTelemetry
- **Testing**: pytest, pytest-asyncio
- **Linting**: Ruff (with MyPy strict mode)

## Harness: orchestra-setup

**목표:** Gitea + AI Orchestra 러너 설정을 TUI를 통해 자동화한다.

**호출 조건:** `gitea setup`, `오케스트라 설정`, `러너 설정`, `웹훅 설정`, `템플릿 레포 생성`, `초기화`, `리셋` 등을 요청받으면 `orchestra-setup` 스킬을 사용한다. 단순 상태 확인이나 무관한 편집에는 직접 답한다.

**변경 이력:**
| 날짜 | 변경 내용 | 대상 | 사유 |
| --- | --- | --- | --- |
| 2026-12-17 | Harness v2로 처음 구성 | 전체 | - |

## Coding Standards (MANDATORY)

All code **must** comply with:
- `/memories/repo/coding-standards.md` — Full technical standards
- `.github/copilot-instructions.md` — AI assistant instructions

**Key Requirements:**
- Type annotations: Complete for all functions, methods, class attrs, module vars
- `Any` usage: Prohibited without justification comment
- Docstrings: Google Style — required for all public APIs
- Variable comments: Required for all constants and class attributes
- Env config: **Only** via `src/config.py` Pydantic Settings — no `os.getenv`
- MyPy: `strict = true` — zero errors required
- Ruff: `ANN`, `D` (google), `UP`, `I` rules enabled

## Key Files to Reference

| Purpose | File |
|---------|------|
| Full coding standards | `/memories/repo/coding-standards.md` |
| AI assistant instructions | `.github/copilot-instructions.md` |
| Pydantic Settings pattern | `src/config.py` |
| State models | `src/orchestra/state/` |
| Agent base class | `src/orchestra/agents/base.py` |
| Webhook models | `src/webhook/models.py` |
| Gitea API models | `src/gitea_client/models.py` |
| TUI setup script | `scripts/orchestra_setup_tui.py` |
| TUI config | `scripts/tui/config.py` |
| TUI Gitea bootstrap | `scripts/tui/gitea.py` |
| TUI env management | `scripts/tui/env.py` |
| TUI runner management | `scripts/tui/runner.py` |
| Docker compose | `docker-compose.yml` |

## Environment Variables

**All environment variables are defined and validated in `src/config.py`**. Never access `os.environ` or `os.getenv` directly.

Key variables:
- `GITEA_URL`, `GITEA_TOKEN`, `GITEA_WEBHOOK_SECRET`, `GITEA_RUNNER_TOKEN`
- `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_ORG_ID`
- `REDIS_URL`
- `RUNNER_HOST`, `RUNNER_PORT=5678`, `LOG_LEVEL`
- `SANDBOX_RUNTIME=runsc`, `SANDBOX_WORKSPACE`, `SANDBOX_TIMEOUT`, `SANDBOX_MEMORY`, `SANDBOX_CPUS`
- `MAX_CONCURRENT_JOBS`, `JOB_TIMEOUT_SECONDS`
- `OTEL_ENABLED`, `OTEL_EXPORTER_OTLP_ENDPOINT`

## Agent System

5 specialized agents in `src/orchestra/agents/`:
- **Architect** — System design, high-level architecture, tech selection
- **Coder** — Implementation, code generation, refactoring
- **Reviewer** — Code review, quality, bugs, performance, security
- **DevOps** — CI/CD, deployment, infrastructure, observability
- **Security** — Vulnerabilities, threat modeling, secure coding

All agents must generate code complying with the coding standards above.

## Skills System

Skills in `skills/` and `src/skills/`:
- `code-review` — Automated code review with linters, security scans
- `security-audit` — Security vulnerability scanning
- `devops-automation` — CI/CD pipeline generation
- `architecture-patterns` — Architectural pattern references

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=term-missing

# Type checking
mypy src/

# Linting
ruff check src/
ruff format --check src/
```

## CI Pipeline

The CI workflow (`.github/workflows/ci.yml`) runs:
1. **Lint & Type Check**: `ruff check`, `ruff format --check`, `mypy src/`
2. **Unit Tests**: `pytest` with coverage

All checks must pass for PRs to merge.

## Common Patterns

### Accessing Settings
```python
from src.config import settings
url = settings.GITEA_URL  # Correct
# import os; url = os.getenv("GITEA_URL")  # WRONG
```

### Google Docstrings
```python
def process_data(items: list[str], threshold: int = 10) -> dict[str, int]:
    """Process a list of items and count occurrences above threshold.

    Args:
        items: List of strings to process.
        threshold: Minimum count to include in results.

    Returns:
        Dictionary mapping items to their counts (only above threshold).

    Raises:
        ValueError: If threshold is negative.
    """
    if threshold < 0:
        raise ValueError("Threshold must be non-negative")
    ...
```

## Do's and Don'ts

### DO
- Use `from __future__ import annotations` in every Python file
- Define all env vars in `config.py` with `Field(..., description=...)`
- Add `@field_validator` for complex validation
- Write Google docstrings for every public class/function
- Use `X | None` syntax (Python 3.10+)
- Run `mypy` and `ruff` before committing

### DON'T
- Use `os.getenv()`, `os.environ[]`, or `dotenv` outside `config.py`
- Use bare `list`, `dict`, `tuple` — always parameterize
- Use `Any` without `# type: ignore[reason]` justification
- Skip docstrings on public APIs
- Commit code that fails `mypy` or `ruff check`
- Hardcode secrets or config values
- **Create `__init__.py` files** — the project uses PEP 420 implicit namespace packages