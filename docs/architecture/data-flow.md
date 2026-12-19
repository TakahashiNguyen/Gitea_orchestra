# Data Flow Diagrams

## DFD Level 0 (Context Diagram)

```mermaid
flowchart LR
    USER[User] -->|1. /orchestra command| SYSTEM[Gitea Orchestra]
    GITEA[Gitea Server] -->|2. Webhook (issue_comment)| SYSTEM
    SYSTEM -->|3. MCP Tools (read/write)| GITEA
    SYSTEM -.->|4. Sandbox exec| SAND[gVisor Sandbox]
    SAND -.->|5. Git push| GITEA
    SYSTEM -->|6. State file I/O| FS[(.agent-workflow/)]
    SYSTEM -.->|7. Lock acquire/release| LOCKS[(Lock files)]
    SYSTEM -->|8. Logs/Metrics/Traces| OBS[(Observability)]

    classDef user fill:#e8eaf6,stroke:#3f51b5;
    classDef sys fill:#c8e6c9,stroke:#2e7d32;
    classDef ext fill:#fff3e0,stroke:#ef6c00;
    classDef store fill:#e8f5e9,stroke:#2e7d32;

    class USER user;
    class SYSTEM sys;
    class GITEA ext;
    class SAND ext;
    class FS,LOCKS,OBS store;
```

**External Entities**: User, Gitea Server
**Data Stores**: `.agent-workflow/` (state), Lock files, Observability
**Process**: Gitea Orchestra (single process boundary at DFD Level 0)

---

## DFD Level 1 (Process Decomposition)

```mermaid
flowchart TB
    subgraph EXT [External Entities]
        USER[User]
        GITEA[Gitea Server]
    end

    subgraph SYS [Gitea Orchestra System]
        P1[1.0 Webhook\nHandler]
        P2[2.0 Command\nParser]
        P3[3.0 Lock &\nIdempotency]
        P4[4.0 State\nManager]
        P5[5.0 Role\nOrchestrator]
        
        subgraph ROLES [Role Agents]
            P5A[5.1 Architect]
            P5B[5.2 Coder]
            P5C[5.3 Reviewer]
            P5D[5.4 DevOps]
            P5E[5.5 Security]
        end
        
        P6[6.0 MCP\nClient]
        P7[7.0 Sandbox\nExecutor]
    end

    subgraph STORES [Data Stores]
        D1[(D1: .agent-workflow/\nworkflow state)]
        D2[(D2: Lock files)]
        D3[(D3: Sandbox workspaces)]
        D4[(D4: Observability)]
    end

    %% Data flows
    USER -->|command| GITEA
    GITEA -->|webhook payload| P1
    P1 -->|validated payload| P2
    P2 -->|parsed command| P3
    P3 -->|lock acquired| P4
    P3 -.->|idempotency key| P4
    P4 -->|initial state| P5
    P5 -->|phase plan| P5A
    P5A -->|proposal| P4
    P5A -->|MCP read/write| P6
    P5 -->|handoff| P5B
    P5B -->|sandbox setup| P7
    P5B -->|MCP write| P6
    P5B -.->|push code| GITEA
    P5 -.->|handoff| P5C
    P5C -->|MCP read| P6
    P5C -->|MCP write review| P6
    P5C -.->|direct loop| P5B
    P5 -.->|handoff| P5D
    P5D -->|MCP write| P6
    P5D -.->|push CI/K8s| GITEA
    P5 -.->|handoff| P5E
    P5E -->|MCP read| P6
    P5E -->|MCP write review| P6
    P5E -.->|direct loop| P5A
    P5E -.->|direct loop| P5B
    P5E -.->|direct loop| P5D
    P5 -->|complete| P4
    P4 -->|final state| D1
    P3 -->|lock acquire/release| D2
    P7 -->|workspace I/O| D3
    P1 -.->|logs| D4
    P5 -.->|metrics| D4
    P6 -.->|traces| D4

    classDef proc fill:#e3f2fd,stroke:#1565c0;
    classDef role fill:#fff3e0,stroke:#ef6c00;
    classDef store fill:#e8f5e9,stroke:#2e7d32;
    classDef ext fill:#e8eaf6,stroke:#3f51b5;

    class P1,P2,P3,P4,P5,P6,P7 proc;
    class P5A,P5B,P5C,P5D,P5E role;
    class D1,D2,D3,D4 store;
    class USER,GITEA ext;
```

### Process Descriptions

| ID | Process | Description |
|----|---------|-------------|
| 1.0 | Webhook Handler | FastAPI endpoint, HMAC verify, whitelist, anti-loop |
| 2.0 | Command Parser | Regex `/orchestra <role> <action> [args]`, validation |
| 3.0 | Lock & Idempotency | File lock per role, idempotency key dedup |
| 4.0 | State Manager | Read/write `.agent-workflow/<issue_id>/` (state.json, proposals, context, history) |
| 5.0 | Role Orchestrator | Sequential state machine, guardrails, handoffs, loop budgets |
| 5.1–5.5 | Role Agents | Load prompt, call Claude SDK with role-scoped MCP tools |
| 6.0 | MCP Client | Anthropic SDK `async_mcp_tool` to Gitea MCP Server |
| 7.0 | Sandbox Executor | gVisor `runsc`, clone repo, branch, test, lint, type-check |

### Data Store Descriptions

| ID | Store | Contents |
|----|-------|----------|
| D1 | `.agent-workflow/<issue_id>/` | `state.json`, `context.md`, `proposals/*.json`, `locks/*.lock`, `history/events.jsonl` |
| D2 | Lock files | `{holder_role, acquired_at, expires_at, pid}` per role |
| D3 | Sandbox workspaces | `/tmp/orchestra-sandbox/<issue_id>/{repo,workspace,.agent-workflow,.claude}` |
| D4 | Observability | Structured logs (stdout), Prometheus metrics (`/metrics`), OTel traces |

---

## Key Data Flows (Detail)

### 1. Webhook → State Initialization

```
User --(/orchestra architect analyze)--> Gitea
Gitea --(POST /webhook)--> 1.0 Webhook Handler
1.0 --(validated payload)--> 2.0 Command Parser
2.0 --(role=architect, action=analyze)--> 3.0 Lock & Idempotency
3.0 --(lock acquired, idempotency new)--> 4.0 State Manager
4.0 --(create .agent-workflow/<id>/, state=PENDING)--> D1
4.0 --(WorkflowState)--> 5.0 Role Orchestrator
5.0 --(start Architect)--> 5.1 Architect
5.1 --(read issue, repo context via MCP)--> 6.0 MCP Client
6.0 --(MCP calls)--> Gitea
5.1 --(ArchitectProposal)--> 4.0 State Manager
4.0 --(write proposals/architect.json)--> D1
5.0 --(guardrail check)--> 5.0 Role Orchestrator
5.0 --(await human approval)--> D1 (state=AWAITING_APPROVAL)
```

### 2. Coder Phase with Sandbox

```
5.0 --(handoff)--> 5.2 Coder
5.2 --(read ArchitectProposal)--> D1
5.2 --(setup sandbox)--> 7.0 Sandbox Executor
7.0 --(git clone --branch=develop)--> Gitea
7.0 --(create branch feature/issue-<id>)--> D3
5.2 --(Claude CLI in sandbox)--> 7.0 Sandbox Executor
7.0 --(write code files)--> D3
7.0 --(pytest, ruff, mypy)--> D3
7.0 --(git push)--> Gitea
5.2 --(MCP create PR)--> 6.0 MCP Client
6.0 --(PR create)--> Gitea
5.2 --(CoderProposal)--> 4.0 State Manager
4.0 --(write proposals/coder.json)--> D1
5.0 --(guardrail: compile+test+lint pass)--> 5.0 Role Orchestrator
5.0 --(await human approval)--> D1 (state=AWAITING_APPROVAL)
```

### 3. Reviewer-Coder Feedback Loop (Autonomous)

```
5.0 --(handoff)--> 5.3 Reviewer
5.3 --(fetch PR diff via MCP)--> 6.0 MCP Client
6.0 --(PR diff)--> Gitea
5.3 --(analyze)--> ReviewerProposal(findings)
5.3 --(post review comment)--> 6.0 MCP Client --> Gitea
5.3 --(write proposals/reviewer.json)--> D1
5.0 --(if findings)--> loop to 5.2 Coder
5.2 --(fix findings)--> 7.0 Sandbox Executor --> D3
5.2 --(push, update PR)--> Gitea
5.0 --(loop_budget++ < MAX_FEEDBACK_LOOPS)--> 5.3 Reviewer
5.0 --(loop_budget >= MAX_FEEDBACK_LOOPS)--> ping user, pause
```

### 4. Security Phase with Multi-Target Feedback

```
5.0 --(handoff)--> 5.5 Security
5.5 --(SAST, deps, threat model)--> SecurityProposal
5.5 --(post security review)--> Gitea
5.5 --(write proposals/security.json)--> D1
5.0 --(route findings)--> 5.1 Architect (design) / 5.2 Coder (code) / 5.4 DevOps (infra)
5.1/5.2/5.4 --(fix)--> respective targets
5.0 --(loop_budget++ < MAX_FEEDBACK_LOOPS)--> 5.5 Security
5.0 --(loop_budget >= MAX_FEEDBACK_LOOPS)--> ping user, pause
```

### 5. Completion & Release Gate

```
5.0 --(all guardrails pass)--> state=COMPLETED
5.0 --(comment PR link)--> Gitea
5.0 --(wait)--> state=WAIT_USER_MERGE
User --(merge develop->main)--> Gitea
Gitea --(pull_request webhook, action=merged)--> 1.0 Webhook Handler
1.0 --(trigger cleanup)--> 7.0 Sandbox Executor (delete D3)
3.0 --(release locks)--> D2
4.0 --(archive state)--> D1
```

---

## Security Boundaries

| Boundary | Data Crossing | Protection |
|----------|---------------|------------|
| User ↔ Gitea | Slash commands, comments | HTTPS, Gitea auth |
| Gitea ↔ Orchestra | Webhook payload, MCP calls | HMAC (webhook), MCP auth (token) |
| Orchestra ↔ Sandbox | Code, test output | gVisor isolation, no secrets in sandbox |
| Orchestra ↔ State files | Workflow state, proposals | File permissions, host FS only |
| Orchestra ↔ Observability | Logs, metrics, traces | No secrets (redacted at source) |

**Secret Redaction**: `SECRET_PATTERNS` in `src/orchestra/constants.py` applied
before writing to state files or posting to Gitea.
