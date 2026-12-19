# API Endpoints

## Overview

Gitea Orchestra exposes a FastAPI application with these route groups:

| Prefix | Router | Purpose |
|--------|--------|---------|
| `/webhook` | `webhook_router` | Gitea webhook receiver |
| `/claude-webhook` | `claude_hook_router` | Claude CLI webhook simulation |
| `/orchestra` | `orchestra_router` | State inspection & control |
| `/healthz`, `/readyz`, `/metrics` | App-level | Observability |

---

## Webhook Endpoints (`/webhook`)

### POST `/webhook` / `/webhook/`

**Primary entry point** for Gitea webhooks.

**Headers**:
- `X-Gitea-Event`: Event type (e.g., `issue_comment`, `pull_request`)
- `X-Gitea-Delivery`: Unique delivery ID
- `X-Gitea-Signature`: HMAC-SHA256 signature

**Body**: Gitea webhook payload (JSON)

**Validation Layers** (sequential, fail-fast):
1. HMAC verification (`X-Gitea-Signature` vs `GITEA_WEBHOOK_SECRET`)
2. Whitelist: `comment.author` in `orchestra_allowed_users`
3. Anti-loop: `comment.author` not in `orchestra_bot_usernames`
4. Event filter: `issue_comment` + `action: created` OR `pull_request` + `action: merged`
5. Command parse: Regex `^/orchestra\s+(architect|coder|reviewer|devops|security)\s+(\w+)(?:\s+(.*))?$`
6. Idempotency: `hash(issue_id + comment_id + command)` not seen
7. Lock acquire: `.agent-workflow/<issue_id>/locks/<role>.lock`

**Response**: `200 OK` immediately (async processing in background)

```json
{
  "accepted": true,
  "message": "Webhook accepted for processing",
  "delivery_id": "abc123"
}
```

**Errors**: `401` (HMAC), `403` (not whitelisted), `400` (invalid payload), `409` (lock busy)

---

### GET `/webhook/test` / `/webhook/test/`

Health/test endpoint for webhook connectivity.

**Response**: `200 OK` with basic info.

---

## Claude Webhook Endpoints (`/claude-webhook`)

### POST `/claude-webhook/simulate`

Simulate a Gitea webhook for local testing.

**Body**:
```json
{
  "event": "issue_comment",
  "action": "created",
  "comment": {
    "id": 123,
    "body": "/orchestra architect analyze",
    "user": { "login": "testuser" }
  },
  "issue": { "number": 42 },
  "repository": { "owner": { "login": "owner" }, "name": "repo" }
}
```

**Response**: Same as `/webhook` but synchronous for testing.

---

### GET `/claude-webhook/test`

Test endpoint for Claude webhook.

---

## Orchestra Endpoints (`/orchestra`)

### POST `/orchestra/resume`

Resume a paused workflow (approval, reject, loop-cap user response).

**Body** (`HumanSelectionRequest`):
```json
{
  "identifier": "owner/repo/issue/42",
  "role": "architect",
  "action": "approve",
  "reason": "optional rejection reason"
}
```

**Actions**: `approve`, `reject`, `status`, `cancel`, `cleanup`

**Response** (`StatusResponse`):
```json
{
  "status": "running",
  "current_role": "coder",
  "message": "Approved. Proceeding to Coder phase.",
  "state": { ... }  // MinimalOrchestraState
}
```

---

### GET `/orchestra/status/{delivery_id}`

Get workflow status by webhook delivery ID.

**Path**: `delivery_id` (from `X-Gitea-Delivery` header)

**Response** (`StatusResponse`):
```json
{
  "status": "awaiting_approval",
  "current_role": "architect",
  "message": "Waiting for /orchestra architect approve",
  "state": { ... }
}
```

---

### GET `/orchestra/logs/{delivery_id}`

Get workflow logs by delivery ID.

**Response** (`LogsResponse`):
```json
{
  "delivery_id": "abc123",
  "logs": [
    {"timestamp": "2026-12-18T10:30:00Z", "level": "INFO", "message": "Starting Architect phase"},
    {"timestamp": "2026-12-18T10:35:00Z", "level": "INFO", "message": "Proposal written"}
  ]
}
```

---

### GET `/orchestra/health`

Orchestra service health check.

**Response**:
```json
{
  "status": "healthy",
  "version": "1.0.0",
  "checks": {
    "state_store": "ok",
    "mcp": "ok",
    "sandbox": "ok"
  }
}
```

---

## App-Level Endpoints

### GET `/healthz`

Liveness probe. Returns `200 OK` if process alive.

```json
{"status": "ok"}
```

---

### GET `/readyz`

Readiness probe. Returns `200 OK` if ready to serve (MCP connected, state store accessible).

```json
{"status": "ready", "checks": {"mcp": true, "state": true}}
```

---

### GET `/metrics`

Prometheus metrics exposition (`text/plain`).

Includes:
- `orchestra_webhook_total` (counter)
- `orchestra_workflow_duration_seconds` (histogram)
- `orchestra_active_workflows` (gauge)
- `orchestra_sandbox_active` (gauge)
- `orchestra_lock_wait_seconds` (histogram)

---

## Slash Commands (User Interface)

**Not REST endpoints** - parsed from Gitea issue comments.

### Syntax
```
/orchestra <role> <action> [args...]
```

### Role-Specific Actions

| Role | Actions | Description |
|------|---------|-------------|
| `architect` | `analyze`, `propose`, `revise` | Architecture analysis & design |
| `coder` | `implement`, `plan`, `fix` | Code implementation in sandbox |
| `reviewer` | `review`, `approve`, `request-changes` | Code review & direct coder interaction |
| `devops` | `deploy`, `pipeline`, `config` | CI/CD, K8s, deployment config |
| `security` | `scan`, `audit`, `threat-model` | Security scanning & threat modeling |

### Global Actions (target role is first arg)

| Action | Description |
|--------|-------------|
| `approve` | Approve current phase (Architect, Coder, DevOps) |
| `reject` | Reject current phase, restart with reason |
| `status` | Show current workflow status |
| `cancel` | Cancel workflow, cleanup |
| `cleanup` | Delete sandbox, release locks, archive state |

### Examples
```
/orchestra architect analyze
/orchestra coder implement --focus=auth
/orchestra reviewer review --strict
/orchestra devops deploy --env=staging
/orchestra security scan --depth=full
/orchestra architect approve
/orchestra coder reject --reason="missing tests"
/orchestra status
/orchestra cleanup
```

### Trigger Conditions
- **Only**: `issue_comment` event with `action: created`
- **Source**: Comments on **Issues** (not PR comments)
- **Parsing**: Regex `^/orchestra\s+(architect|coder|reviewer|devops|security)\s+(\w+)(?:\s+(.*))?$`

---

## Error Response Format

All endpoints return consistent error format:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable description",
    "details": { "field": "value" }
  }
}
```

**Common Codes**:
| Code | HTTP | Description |
|------|------|-------------|
| `HMAC_INVALID` | 401 | Signature verification failed |
| `NOT_AUTHORIZED` | 403 | User not in whitelist |
| `INVALID_COMMAND` | 400 | Slash command parse failed |
| `IDEMPOTENCY_DUPLICATE` | 409 | Command already processed |
| `LOCK_BUSY` | 409 | Role lock held by another |
| `ROLE_MISMATCH` | 400 | Approval role != current phase |
| `WORKFLOW_NOT_FOUND` | 404 | No state for issue/PR |
| `INTERNAL_ERROR` | 500 | Unexpected failure |

---

## Observability

### Structured Logging
- Output: stdout (JSON lines via structlog)
- Levels: DEBUG, INFO, WARNING, ERROR
- Fields: `timestamp`, `level`, `logger`, `message`, `issue_id`, `role`, `delivery_id`, `trace_id`

### Distributed Tracing
- OpenTelemetry (OTLP) when `OTEL_ENABLED=true`
- Trace context propagated: webhook → background task → agents → MCP

### Health Check Dependencies
| Check | Dependency | Failure Action |
|-------|------------|----------------|
| `mcp` | Gitea MCP Server | Degraded (no Gitea ops) |
| `state` | `.agent-workflow/` FS | Unhealthy |
| `sandbox` | `runsc` binary | Degraded (no Coder/DevOps/Security) |

---

## Related

- [state-diagram.md](../state-diagram.md) - Webhook triggers state transitions
- [usecases/UC-01-trigger-workflow.md](../usecases/UC-01-trigger-workflow.md) - Webhook flow
- [usecases/UC-07-approve-phase.md](../usecases/UC-07-approve-phase.md) - Resume endpoint
- [usecases/UC-08-merge-release.md](../usecases/UC-08-merge-release.md) - PR merged webhook
