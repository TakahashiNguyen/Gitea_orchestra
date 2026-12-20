# Data Flow Diagrams

## DFD Level 0 (Context Diagram)

```plantuml
@startuml
left to right direction
USER[User] --> SYSTEM[Gitea Orchestra] : 1. /orchestra command
GITEA[Gitea Server] --> SYSTEM : 2. Webhook (issue_comment)
SYSTEM --> GITEA : 3. MCP Tools (read/write)
SYSTEM ..> SAND[gVisor Sandbox] : 4. Sandbox exec
SAND ..> GITEA : 5. Git push
SYSTEM --> FS[(.agent-workflow/)] : 6. State file I/O
SYSTEM ..> LOCKS[(Lock files)] : 7. Lock acquire/release
SYSTEM --> OBS[(Observability)] : 8. Logs/Metrics/Traces
' style stripped: classDef user fill:#e8eaf6,stroke:#3f51b5;
' style stripped: classDef sys fill:#c8e6c9,stroke:#2e7d32;
' style stripped: classDef ext fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef store fill:#e8f5e9,stroke:#2e7d32;
' style stripped: class USER user;
' style stripped: class SYSTEM sys;
' style stripped: class GITEA ext;
' style stripped: class SAND ext;
' style stripped: class FS,LOCKS,OBS store;
@enduml```

**External Entities**: User, Gitea Server
**Data Stores**: `.agent-workflow/` (state), Lock files, Observability
**Process**: Gitea Orchestra (single process boundary at DFD Level 0)

---

## DFD Level 1 (Process Decomposition)

```plantuml
@startuml
' direction: flowchart TB
package "External Entities" as EXT {
rectangle "User" as USER
rectangle "Gitea Server" as GITEA
}
package "Gitea Orchestra System" as SYS {
rectangle "1.0 Webhook Handler" as P1
rectangle "2.0 Command Parser" as P2
rectangle "3.0 Lock & Idempotency" as P3
rectangle "4.0 State Manager" as P4
rectangle "5.0 Role Orchestrator" as P5
package "Role Agents" as ROLES {
rectangle "5.1 Architect" as P5A
rectangle "5.2 Coder" as P5B
rectangle "5.3 Reviewer" as P5C
rectangle "5.4 DevOps" as P5D
rectangle "5.5 Security" as P5E
}
rectangle "6.0 MCP Client" as P6
rectangle "7.0 Sandbox Executor" as P7
}
package "Data Stores" as STORES {
database "D1: .agent-workflow/ workflow state" as D1
database "D2: Lock files" as D2
database "D3: Sandbox workspaces" as D3
database "D4: Observability" as D4
}
' Data flows
USER --> GITEA : command
GITEA --> P1 : webhook payload
P1 --> P2 : validated payload
P2 --> P3 : parsed command
P3 --> P4 : lock acquired
P3 ..> P4 : idempotency key
P4 --> P5 : initial state
P5 --> P5A : phase plan
P5A --> P4 : proposal
P5A --> P6 : MCP read/write
P5 --> P5B : handoff
P5B --> P7 : sandbox setup
P5B --> P6 : MCP write
P5B ..> GITEA : push code
P5 ..> P5C : handoff
P5C --> P6 : MCP read
P5C --> P6 : MCP write review
P5C ..> P5B : direct loop
P5 ..> P5D : handoff
P5D --> P6 : MCP write
P5D ..> GITEA : push CI/K8s
P5 ..> P5E : handoff
P5E --> P6 : MCP read
P5E --> P6 : MCP write review
P5E ..> P5A : direct loop
P5E ..> P5B : direct loop
P5E ..> P5D : direct loop
P5 --> P4 : complete
P4 --> D1 : final state
P3 --> D2 : lock acquire/release
P7 --> D3 : workspace I/O
P1 ..> D4 : logs
P5 ..> D4 : metrics
P6 ..> D4 : traces
' style stripped: classDef proc fill:#e3f2fd,stroke:#1565c0;
' style stripped: classDef role fill:#fff3e0,stroke:#ef6c00;
' style stripped: classDef store fill:#e8f5e9,stroke:#2e7d32;
' style stripped: classDef ext fill:#e8eaf6,stroke:#3f51b5;
' style stripped: class P1,P2,P3,P4,P5,P6,P7 proc;
' style stripped: class P5A,P5B,P5C,P5D,P5E role;
' style stripped: class D1,D2,D3,D4 store;
' style stripped: class USER,GITEA ext;
@enduml```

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
