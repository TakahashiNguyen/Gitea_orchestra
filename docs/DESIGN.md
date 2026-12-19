# Gitea Orchestra - Design Document

**Version**: 1.0  
**Date**: 2026-12-18  
**Status**: Approved for Implementation

---

## 1. Overview

Gitea Orchestra is a multi-agent AI orchestration system that receives Gitea webhooks and coordinates 5 specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) via **Claude Code CLI** running in **gVisor sandboxes**, with all interactions driven by **slash-commands on Gitea Web UI**.

### Core Principles
- **No Orchestrator**: Roles execute sequentially via state machine, no central coordinator
- **Human-in-the-Loop**: Configurable approval gates (Architect, Coder, DevOps require approval)
- **File-based State**: `.agent-workflow/<issue_id>/` persists all context, proposals, history
- **Least Privilege MCP**: Roles get only tools they need per phase (propose vs apply)
- **Slash-Command Only UI**: End users interact solely via `/orchestra <role> <action>` comments
- **Sandbox Isolation**: Each issue gets ephemeral gVisor sandbox, cleaned up after merge

---

## 2. Architecture

### 2.1 Component Diagram

```mermaid
flowchart TB
    subgraph EXT [External]
        USER[User\nGitea Web UI]
        GITEA[Gitea Server\nWebhooks + MCP]
    end
    
    subgraph APP [Orchestra Application]
        WH[Webhook Handler\nFastAPI + HMAC]
        LOCK[File Lock Manager]
        STATE[State Manager\n.agent-workflow/]
        
        subgraph ROLES [Role Agents]
            ARCH[Architect\nClaude CLI]
            CODER[Coder\nClaude CLI + Sandbox]
            REV[Reviewer\nClaude CLI]
            DEV[DevOps\nClaude CLI]
            SEC[Security\nClaude CLI]
        end
        
        SANDBOX[Sandbox Executor\ngVisor/runsc]
        MCP[Gitea MCP Client\nAnthropic SDK]
    end
    
    USER -->|Slash Command\nComment| GITEA
    GITEA -->|POST /webhook| WH
    WH -->|Validate| LOCK
    LOCK -->|Acquire| STATE
    STATE -->|Init| ARCH
    ARCH -->|Handoff| CODER
    CODER -->|Clone/Build/Test| SANDBOX
    CODER -->|Handoff| REV
    REV -->|Direct Interaction| CODER
    REV -->|Handoff| DEV
    DEV -->|Handoff| SEC
    SEC -->|Direct Interaction| ARCH
    SEC -->|Direct Interaction| CODER
    SEC -->|Complete| STATE
    STATE -->|Cleanup| SANDBOX
    ALL ROLES --> MCP
    MCP --> GITEA
```

### 2.2 Technology Stack

| Layer | Technology |
|-------|------------|
| Web Framework | FastAPI (async) |
| Configuration | Pydantic Settings v2 (`src/config.py`) |
| LLM Execution | Claude Code CLI (`claude-code-sdk` Python wrapper) |
| Sandbox | gVisor (`runsc`) |
| MCP Client | Anthropic SDK `async_mcp_tool` + Gitea MCP Server (Docker) |
| State Storage | File-based JSON/Markdown (`.agent-workflow/`) |
| Locking | File-based (`.agent-workflow/<issue_id>/locks/`) |
| Observability | structlog, Prometheus, OpenTelemetry |
| Testing | pytest, pytest-asyncio |

---

## 3. Slash-Command Interface

### 3.1 Syntax
```
/orchestra <role> <action> [args...]
```

### 3.2 Supported Commands

| Role | Actions | Description |
|------|---------|-------------|
| `architect` | `analyze`, `propose`, `revise` | Architecture analysis & design |
| `coder` | `implement`, `plan`, `fix` | Code implementation in sandbox |
| `reviewer` | `review`, `approve`, `request-changes` | Code review & direct coder interaction |
| `devops` | `deploy`, `pipeline`, `config` | CI/CD, K8s, deployment config |
| `security` | `scan`, `audit`, `threat-model` | Security scanning & threat modeling |

### 3.3 Examples
```
/orchestra architect analyze
/orchestra coder implement --focus=auth
/orchestra reviewer review --strict
/orchestra devops deploy --env=staging
/orchestra security scan --depth=full
```

### 3.4 Trigger Events
- **Only**: `issue_comment` event with `action: created`
- **Source**: Comments on **Issues** (not PR comments)
- **Parsing**: Regex `^/orchestra\s+(architect|coder|reviewer|devops|security)\s+(\w+)(?:\s+(.*))?$`

---

## 4. Role Definitions & MCP Permissions

### 4.1 Permission Matrix

| Role | Phase | MCP Tools (Read) | MCP Tools (Write) |
|------|-------|------------------|-------------------|
| **Architect** | Propose | `list_issues`, `get_issue`, `list_pull_requests`, `get_pull_request` | `issue_write` (design issue), `pull_request_write` (design PR), push to `docs/` |
| | Apply | - | - |
| **Coder** | Propose | `list_issues`, `get_issue`, `get_pull_request` | `pull_request_write` (feature PR), `pull_request_review_write` (dismiss) |
| | Apply | - | Push code to feature branch |
| **Reviewer** | Propose | `list_pull_requests`, `get_pull_request`, `get_review`, `get_review_comments` | `pull_request_review_write` (create/submit review) |
| | Apply | - | Direct interaction with Coder via state |
| **DevOps** | Propose | `list_pull_requests`, `get_pull_request` | `pull_request_write` (merge, update_branch), push to `.github/workflows/`, `k8s/` |
| | Apply | - | - |
| **Security** | Propose | `get_pull_request`, `get_review_comments`, `get_files` | `pull_request_review_write` (security review) |
| | Apply | - | Direct interaction with Architect/Coder via state |

### 4.2 Key Constraints
- **Roles cannot create PRs directly for merging** - they create feature/design PRs for user reference
- **Users manually create PR `develop → main`** for production merge
- **Roles reference PRs** in comments so users can access proposals
- **File operations** via `pull_request_write` (pushing files to branches)

---

## 5. State Machine

### 5.1 States

```
ISSUE_CREATED 
  → IDEMPOTENCY_CHECK → ACQUIRE_LOCK → INIT_STATE 
  → ARCHITECT_PROPOSE 
  → ARCH_HUMAN_REVIEW (configurable: YES) 
  → CODER_PROPOSE 
  → GUARDRAIL_CODE → CODE_HUMAN_REVIEW (configurable: YES) 
  → REVIEWER_PROPOSE (NO human gate, direct Coder interaction) 
  → DEVOPS_PROPOSE 
  → GUARDRAIL_DEVOPS → DEVOPS_HUMAN_REVIEW (configurable: YES) 
  → SECURITY_PROPOSE (NO human gate, direct Arch/Coder interaction) 
  → READY_TO_MERGE 
  → WAIT_USER_MERGE (user creates PR develop→main) 
  → USER_MERGED 
  → CLEANUP_SANDBOX → CLEANUP_LOCKS → [*]
```

### 5.2 Guardrails (Automated Gates)

| Transition | Validation |
|------------|------------|
| Architect → Coder | Architecture structure valid, tech choices documented, diagrams generated |
| Coder → Reviewer | Code compiles, tests pass, lint clean, type-check pass |
| Reviewer → DevOps | Critical findings addressed or explicitly accepted |
| DevOps → Security | Deployment config valid, secrets managed, CI passes |
| Security → Complete | Critical vulnerabilities remediated or risk accepted |

### 5.3 Human Approval Config (from settings)

```python
orchestra_require_approval = {
    "architect": True,   # Requires human approval
    "coder": True,       # Requires human approval
    "devops": True,      # Requires human approval
    "reviewer": False,   # Direct interaction with Coder
    "security": False    # Direct interaction with Arch/Coder
}
```

---

## 6. File-Based State Management

### 6.1 Directory Structure

```
.agent-workflow/
└── <issue_id>/
    ├── state.json              # Current workflow state
    ├── context.md              # Accumulated context (Markdown)
    ├── locks/
    │   └── <role>.lock         # File-based lock per role
    ├── proposals/
    │   ├── architect.json      # Architect proposal
    │   ├── coder.json          # Coder implementation plan
    │   ├── reviewer.json       # Review findings
    │   ├── devops.json         # DevOps plan
    │   └── security.json       # Security findings
    └── history/
        └── events.jsonl        # Immutable event log (JSONL)
```

### 6.2 State Schema (Pydantic Models)

**state.json**:
```python
class WorkflowState(BaseModel):
    issue_id: int
    pr_number: int | None = None
    current_role: Literal["architect", "coder", "reviewer", "devops", "security", "complete"]
    status: Literal["pending", "in_progress", "completed", "failed", "awaiting_approval"]
    last_updated: datetime
    idempotency_key: str
    participants: list[str]
    config: dict[str, bool]  # require_approval per role
    phase_history: list[PhaseRecord]
```

**proposals/architect.json**:
```python
class ArchitectProposal(BaseModel):
    overview: str
    decisions: list[ADR]  # title, context, decision, consequences
    components: list[Component]
    tech_stack: TechStack
    diagrams: Diagrams  # activity: str, sequence: str (Mermaid)
```

---

## 7. Sandbox Execution

### 7.1 Workspace Structure

```
/tmp/orchestra-sandbox/<issue_id>/
├── repo/                    # Shallow clone of target repo (branch: develop)
├── workspace/               # Symlink to repo/ (working directory)
├── .agent-workflow/         # Symlink to main .agent-workflow/<issue_id>/
└── .claude/                 # Claude CLI config (settings.json, prompts/)
```

### 7.2 Coder Flow in Sandbox

1. **Setup**: `git clone --depth=1 --branch=develop <repo_url> repo/`
2. **Branch**: `cd repo && git checkout -b feature/issue-<id>`
3. **Generate**: Claude Code CLI runs in `repo/`, writes code files
4. **Validate**: `pytest`, `ruff check`, `mypy` execute in sandbox
5. **Push**: `git push origin feature/issue-<id>` (via git CLI with token or MCP)
6. **PR**: Create PR to `develop` via MCP `pull_request_write`

### 7.3 SandboxExecutor Class

```python
class SandboxExecutor:
    async def setup_workspace(self, issue_id: int, repo_url: str) -> Path
    async def run_claude_cli(self, issue_id: int, prompt: str, role: str) -> ExecutionResult
    async def run_tests(self, issue_id: int) -> TestResult
    async def run_lint(self, issue_id: int) -> LintResult
    async def run_typecheck(self, issue_id: int) -> TypeCheckResult
    async def cleanup(self, issue_id: int) -> None
```

### 7.4 Cleanup Triggers

1. **Primary**: `pull_request_merged` event (develop → main merged)
2. **Fallback**: TTL 7 days (configurable `orchestra_sandbox_ttl_days`)
3. **Manual**: `/orchestra cleanup` command

---

## 8. Webhook Handler

### 8.1 Validation Layers (Sequential)

1. **HMAC Verification**: `X-Gitea-Signature` header vs `settings.gitea_webhook_secret`
2. **Whitelist Users**: Comment author in `settings.orchestra_allowed_users`
3. **Anti-loop**: Skip if author in `settings.orchestra_bot_usernames`
4. **Event Filter**: Only `issue_comment` + `action: created`
5. **Command Parse**: Extract role, action, args via regex
6. **Idempotency**: Check `hash(issue_id + comment_id + command)` not processed
7. **Lock Acquire**: File lock `.agent-workflow/<issue_id>/locks/<role>.lock`

### 8.2 Response

- **Immediate**: HTTP 200 OK (async processing)
- **Background**: Spawn workflow task
- **Errors**: Logged, commented on issue via MCP

---

## 9. Configuration (src/config.py)

```python
class Settings(BaseSettings):
    # Existing Gitea, Redis, Anthropic settings...
    
    # Orchestra settings (all env-configurable, no hardcoded defaults)
    orchestra_allowed_users: list[str] = Field(default_factory=list)
    orchestra_bot_usernames: list[str] = Field(default_factory=lambda: ["gitea-orchestra-bot"])
    orchestra_require_approval: dict[str, bool] = Field(default_factory=lambda: {
        "architect": True, "coder": True, "devops": True, "reviewer": False, "security": False
    })
    orchestra_sandbox_base_path: str = Field(default="/tmp/orchestra-sandbox")
    orchestra_sandbox_ttl_days: int = Field(default=7)
    orchestra_state_path: str = Field(default=".agent-workflow")
    orchestra_docs_path: str = Field(default="docs")
    orchestra_claude_prompts_path: str = Field(default=".claude/prompts")
    orchestra_max_concurrent_jobs: int = Field(default=3)
    orchestra_job_timeout_seconds: int = Field(default=1800)
    
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
```

**All values from environment variables** - no hardcoded defaults in code.

---

## 10. System Prompts (Per Role)

Location: `.claude/prompts/<role>.md`

Each prompt defines:
- Role identity & responsibilities
- Available MCP tools (implicit via SDK filter)
- Output format (JSON for proposals, Markdown for docs)
- Guardrail criteria
- Interaction protocols with other roles

---

## 11. Implementation Plan

### Phase 1: Foundation
1. Extend `src/config.py` with Orchestra settings
2. Create state models (`src/orchestra/state/`)
3. Implement file-based state manager
4. Implement file lock manager

### Phase 2: Webhook & Command Parser
1. Webhook handler with 7 validation layers
2. Slash-command parser
3. Idempotency checker
4. Background task dispatcher

### Phase 3: MCP Client & SDK Integration
1. `GiteaMCPClient` with `async_mcp_tool`
2. Role-based tool filtering
3. Claude Code SDK wrapper per role

### Phase 4: Role Agents
1. Base agent class with SDK + MCP integration
2. 5 role implementations (load prompt, filter tools, execute)
3. Proposal/findings serialization

### Phase 5: Sandbox Executor
1. `SandboxExecutor` class (gVisor integration)
2. Workspace lifecycle (clone, branch, test, push, cleanup)
3. Test/lint/typecheck runners

### Phase 6: State Machine Orchestration
1. Sequential role execution with handoffs
2. Guardrail validation functions
3. Human approval wait logic
4. Direct interaction protocols (Reviewer↔Coder, Security↔Arch/Coder)

### Phase 7: Documentation & Cleanup
1. Docs generator (architecture, usecase, ADR, diagrams)
2. Cleanup handlers (sandbox, locks, state archive)
3. E2E test adaptation

---

## 12. Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| Claude CLI version mismatch | Pin version in Dockerfile, test in CI |
| gVisor not available in CI | Mock sandbox mode for tests |
| MCP server connection failures | Retry with backoff, circuit breaker |
| Race conditions on webhooks | File-based locks + idempotency keys |
| Large sandbox disk usage | TTL cleanup + size monitoring |
| Prompt injection via comments | Whitelist users, sanitize command args |

---

## 13. Appendix: Diagrams Reference

- **State Machine**: `docs/state-diagram.md`
- **Activity & Sequence**: `docs/activity-sequence-diagrams.md`
- **Architecture**: This document (Component Diagram)

---

**Approval**: ✅ Design reviewed and approved for implementation.