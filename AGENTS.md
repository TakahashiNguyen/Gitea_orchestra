# AGENTS.md — Gitea Orchestra Repository Context

This file provides context for AI agents (Copilot, Cursor, etc.) working on the Gitea Orchestra project.

---

## Project Overview

**Gitea Orchestra** is a multi-agent AI orchestration system that receives Gitea webhooks and coordinates specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) to analyze, implement, and review code changes automatically.

**Key Components**:
- **Webhook Handler** (`src/webhook/`) — Receives and validates Gitea webhooks
- **Orchestra Router** (`src/orchestra/router.py`) — Coordinates agent execution flow
- **Agent System** (`src/orchestra/agents/`) — 5 specialized agents with distinct roles
- **Sandbox Executor** (`src/orchestra/sandbox/`) — Secure execution environment for code changes
- **Skills System** (`src/skills/`, `skills/`) — Reusable capabilities for agents
- **Gitea Client** (`src/gitea_client/`) — API client for Gitea interactions
- **Observability** (`src/observability/`) — Logging, metrics, tracing

---

## Technology Stack

- **Language**: Python 3.12+
- **Framework**: FastAPI (async web framework)
- **Config**: Pydantic Settings v2 (strict env validation)
- **Async**: asyncio, httpx
- **Message Queue**: Redis (pub/sub, distributed locking)
- **Orchestration**: LangGraph (agent workflows)
- **LLM**: Claude Code CLI (headless `claude -p`; no external LLM API)
- **Sandbox**: gVisor (runsc) for secure code execution
- **Observability**: structlog, Prometheus, OpenTelemetry
- **Testing**: pytest, pytest-asyncio
- **Linting**: Ruff (with MyPy strict mode)

---

## Coding Standards (MANDATORY)

All code in this repository **must** comply with the standards defined in:
- `/memories/repo/coding-standards.md` — Full technical standards
- `.github/copilot-instructions.md` — AI assistant instructions

**Structural constraints (MANDATORY, enforced in review)**:

| Constraint | Rule |
|------------|------|
| File size | No source file over **500 lines** |
| OOP design | Code must be designed with classes/responsibilities, not long procedural scripts |
| One class per file | Each class lives in its **own file** (dataclasses/models grouped by model file are exempt only when trivially small) |
| Directory size | A directory with **more than 12 files** must be split into subdirectories grouped by **business domain** |

**Summary of Key Requirements**:

| Requirement | Standard |
|-------------|----------|
| Type Annotations | Complete for all functions, methods, class attrs, module vars |
| `Any` Usage | Prohibited without justification comment |
| Docstrings | Google Style (Python) — required for all public APIs |
| Variable Comments | Required for all constants and class attributes |
| Env Config | **Only** via `src/config.py` Pydantic Settings — no `os.getenv` |
| MyPy | `strict = true` — zero errors required |
| Ruff | `ANN`, `D` (google), `UP`, `I` rules enabled |

---

## Project Structure

```
├── src/
│   ├── config.py                 # Pydantic Settings (SINGLE SOURCE OF TRUTH for env)
│   ├── main.py                   # FastAPI app entry point
│   ├── gitea_client/             # Gitea API client
│   │   ├── client.py
│   │   └── models.py
│   ├── observability/            # Logging, metrics, tracing
│   │   ├── logging.py
│   │   ├── metrics.py
│   │   └── tracing.py
│   ├── orchestra/                # Core orchestration
│   │   ├── agents/               # 5 specialized agents
│   │   │   ├── base.py
│   │   │   ├── architect.py
│   │   │   ├── coder.py
│   │   │   ├── devops.py
│   │   │   ├── reviewer.py
│   │   │   └── security.py
│   │   ├── sandbox/              # Secure execution
│   │   │   ├── executor.py
│   │   │   ├── main_executor.py
│   │   │   ├── plan.py
│   │   │   ├── runner.py
│   │   │   ├── script_generator.py
│   │   │   └── cleanup.py
│   │   ├── state/                # Pydantic state models
│   │   │   ├── agent_output.py
│   │   │   ├── agent_role.py
│   │   │   ├── execution_result.py
│   │   │   ├── orchestra_state.py
│   │   │   ├── solution_proposal.py
│   │   │   └── trigger_type.py
│   │   ├── router.py
│   │   ├── proposer.py
│   │   ├── executor.py
│   │   └── webhook_processor.py
│   ├── skills/                   # Skills framework
│   │   ├── loader.py
│   │   └── registry.py
│   ├── security/                 # Security utilities
│   └── webhook/                  # Webhook handling
│       ├── handler.py
│       └── models.py
├── skills/                       # Agent skills (code-review, security-audit, etc.)
│   ├── code-review/
│   ├── security-audit/
│   ├── devops-automation/
│   └── architecture-patterns/
├── tests/                        # Unit tests
├── pyproject.toml               # Tool config + Python dependencies (single source of truth)
├── pytest.ini                   # Pytest configuration
├── Dockerfile                   # Container image definition
├── docker-compose.yml           # Service orchestration
├── .env                         # Environment variables (local)
├── .env.example                 # Environment variables template
└── gitea/                       # Gitea configuration
    ├── app.ini
    └── entrypoint.sh
```

---

## Environment Variables

**All environment variables are defined and validated in `src/config.py`**. Never access `os.environ` or `os.getenv` directly.

Key variables:
- `GITEA_URL`, `GITEA_TOKEN`, `GITEA_WEBHOOK_SECRET`, `GITEA_RUNNER_TOKEN`
- `REDIS_URL`
- `RUNNER_HOST`, `RUNNER_PORT`, `LOG_LEVEL`
- `SANDBOX_RUNTIME`, `SANDBOX_WORKSPACE`, `SANDBOX_TIMEOUT`, `SANDBOX_MEMORY`, `SANDBOX_CPUS`
- `MAX_CONCURRENT_JOBS`, `JOB_TIMEOUT_SECONDS`
- `OTEL_ENABLED`, `OTEL_EXPORTER_OTLP_ENDPOINT`

---

## Agent System Prompts

The 5 agents have specialized system prompts in `src/orchestra/agents/*.py`:

| Agent | Role | Key Responsibilities |
|-------|------|---------------------|
| **Architect** | System design | High-level architecture, tech selection, scalability |
| **Coder** | Implementation | Code generation, implementation plans, refactoring |
| **Reviewer** | Code review | Quality, bugs, performance, security, standards |
| **DevOps** | Operations | CI/CD, deployment, infrastructure, observability |
| **Security** | Security | Vulnerabilities, threat modeling, secure coding |

**All agents must generate code complying with the coding standards above.**

---

## Skills System

Skills are reusable capabilities loaded by agents:
- `code-review` — Automated code review with linters, security scans, complexity analysis
- `security-audit` — Security vulnerability scanning
- `devops-automation` — CI/CD pipeline generation
- `architecture-patterns` — Architectural pattern references

Skills are defined in `skills/<name>/` with `SKILL.md`, `skill.yaml`, and `tools.py`.

---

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

## Docker Commands

```bash
# Build and start all services
docker compose up --build -d

# Start services (without rebuild)
docker compose up -d

# Stop all services
docker compose down

# View logs
docker compose logs -f ai-orchestra-runner

# Restart a service
docker compose restart ai-orchestra-runner

# Check service status
docker compose ps
```

---

## CI Pipeline

The CI workflow (`.github/workflows/ci.yml`) runs:
1. **Lint & Type Check**: `ruff check`, `ruff format --check`, `mypy src/`
2. **Unit Tests**: `pytest` with coverage

All checks must pass for PRs to merge.

---

## Common Patterns

### Accessing Settings
```python
from src.config import settings

# Correct
url = settings.GITEA_URL

# WRONG - never do this
import os
url = os.getenv("GITEA_URL")
```

### Creating Pydantic Models
```python
from pydantic import BaseModel, Field

class MyModel(BaseModel):
    """Model description.

    Attributes:
        name: User's full name.
        age: Age in years, must be positive.
    """
    name: str = Field(..., description="User's full name")
    age: int = Field(..., gt=0, description="Age in years")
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

---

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
| Observability setup | `src/observability/` |

---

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
- **Create `__init__.py` files** — the project uses PEP 420 implicit namespace packages; all imports must use explicit submodule paths