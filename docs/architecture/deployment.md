# Deployment Diagram

## Docker Compose Topology

```mermaid
flowchart TB
    subgraph HOST [Host Machine]
        FS[(Host FS\n.agent-workflow/)]
        DOCKER_SOCK[/var/run/docker.sock]
    end

    subgraph COMPOSE [Docker Compose Network: orchestra-network]
        subgraph GITEA_SVC [gitea:3000]
            GIT_APP[Gitea 28.4]
            GIT_DB[(SQLite\n/data/gitea/gitea.db)]
        end

        subgraph REDIS_SVC [redis:6379]
            REDIS_APP[Redis 7-alpine]
            REDIS_DB[(Redis DB 0)]
        end

        subgraph RUNNER_SVC [ai-orchestra-runner:5678]
            RUNNER_APP[FastAPI App]
            SANDBOX_EXEC[SandboxExecutor]
            
            subgraph SANDBOXES [gVisor Sandboxes (ephemeral)]
                SAND1[/tmp/orchestra-sandbox/issue-1/]
                SAND2[/tmp/orchestra-sandbox/issue-2/]
                SANDN[...]
            end
        end
    end

    %% Connections
    GIT_APP --> GIT_DB
    REDIS_APP --> REDIS_DB
    
    RUNNER_APP -->|MCP HTTP| GITEA_SVC
    RUNNER_APP -->|Locks/Queue| REDIS_SVC
    RUNNER_APP -->|State I/O| FS
    RUNNER_APP -->|Docker API| DOCKER_SOCK
    RUNNER_APP -.->|runsc| SANDBOXES
    SANDBOXES -.->|git push| GITEA_SVC
    SANDBOXES -.->|state symlink| FS

    classDef svc fill:#e3f2fd,stroke:#1565c0;
    classDef db fill:#e8f5e9,stroke:#2e7d32;
    classDef host fill:#e8eaf6,stroke:#3f51b5;
    classDef sandbox fill:#fff3e0,stroke:#ef6c00;

    class GIT_APP,REDIS_APP,RUNNER_APP svc;
    class GIT_DB,REDIS_DB db;
    class FS,DOCKER_SOCK host;
    class SANDBOXES sandbox;
```

---

## Service Details

### Gitea (gitea:3000)
- **Image**: `gitea/gitea:28.4`
- **Database**: SQLite at `/data/gitea/gitea.db` (volume `gitea-data`)
- **Config**: `/etc/gitea` (volume `gitea-config`)
- **Ports**: 3000 (HTTP), 22 (SSH)
- **Webhook**: Points to `http://ai-orchestra-runner:5678/webhook`
- **MCP Server**: Runs in same container, accessible at `http://gitea:3000/mcp`

### Redis (redis:6379)
- **Image**: `redis:7-alpine`
- **DB**: Database 0 (volume `redis-data`)
- **Usage**: Distributed locking, task queue, pub/sub for multi-instance runner

### AI Orchestra Runner (ai-orchestra-runner:5678)
- **Build**: Local `Dockerfile`
- **Ports**: 5678 (FastAPI)
- **Volumes**:
  - `runner-workspace` → `/workspace` (sandbox base)
  - `./skills` → `/app/skills:ro` (agent skills)
  - `/var/run/docker.sock` → `/var/run/docker.sock:ro` (for gVisor)
- **Security**: `seccomp:unconfined` (required for `runsc` re-exec)
- **Health**: `curl -sf http://localhost:5678/healthz`

---

## Sandbox Architecture

```mermaid
flowchart TB
    subgraph RUNNER_CONTAINER [ai-orchestra-runner]
        SANDBOX_EXEC[SandboxExecutor]
        
        subgraph ISSUE_1 [Issue 1 Workspace]
            REPO1[repo/\nshallow clone develop]
            WS1[workspace/ -> repo/]
            STATE_SYMLINK1[.agent-workflow/ -> host FS]
            CLAUDE1[.claude/\nminimal config]
        end
        
        subgraph ISSUE_N [Issue N Workspace]
            REPON[repo/]
            WSN[workspace/]
            STATE_SYMLINKN[.agent-workflow/]
            CLAUDEN[.claude/]
        end
    end

    HOST_FS[(Host FS\n.agent-workflow/)] <--symlink--> STATE_SYMLINK1
    HOST_FS <--symlink--> STATE_SYMLINKN

    SANDBOX_EXEC -->|runsc run| ISSUE_1
    SANDBOX_EXEC -->|runsc run| ISSUE_N

    classDef exec fill:#e3f2fd,stroke:#1565c0;
    classDef ws fill:#fff3e0,stroke:#ef6c00;
    classDef host fill:#e8eaf6,stroke:#3f51b5;

    class SANDBOX_EXEC exec;
    class REPO1,WS1,STATE_SYMLINK1,CLAUDE1,REPON,WSN,STATE_SYMLINKN,CLAUDEN ws;
    class HOST_FS host;
```

### Sandbox Filesystem Layout

```
/tmp/orchestra-sandbox/<issue_id>/
├── repo/                      # Shallow clone of target repo (branch: develop)
│   ├── .git/
│   ├── src/
│   ├── tests/
│   └── ...
├── workspace/                 # Symlink -> repo/ (working directory)
├── .agent-workflow/           # Symlink -> host .agent-workflow/<issue_id>/
│   ├── state.json
│   ├── context.md
│   ├── proposals/
│   ├── locks/
│   └── history/
└── .claude/                   # Minimal Claude CLI config (NO tokens)
    └── settings.json
```

**Lifecycle**:
1. Created at CODER_PROPOSE start (`SandboxExecutor.setup_workspace`)
2. Used for all Coder/DevOps/Security sandbox work
3. Deleted at CLEANUP_SANDBOX after user merges `develop` -> `main`
   (triggered by `pull_request` webhook with `action: merged`)

---

## Network Flows

| From | To | Protocol | Purpose |
|------|-----|----------|---------|
| User Browser | Gitea:3000 | HTTPS | Web UI, slash commands |
| Gitea | Runner:5678 | HTTP | Webhook POST `/webhook` |
| Runner | Gitea:3000 | HTTP | MCP tool calls (REST) |
| Runner | Redis:6379 | RESP | Locks, queue, pub/sub |
| Runner | Host FS | POSIX | `.agent-workflow/` state |
| Runner | Docker Socket | HTTP | gVisor sandbox management |
| Sandbox | Gitea:3000 | HTTPS | `git push` (feature branch) |
| Sandbox | Host FS | POSIX | Symlinked state access |

---

## Ports Summary

| Service | Internal | External (Host) | Protocol |
|---------|----------|-----------------|----------|
| Gitea HTTP | 3000 | `${GITEA_HTTP_PORT}` (default 3000) | HTTP |
| Gitea SSH | 22 | `${GITEA_SSH_PORT}` (default 2222) | SSH |
| Redis | 6379 | (internal only) | RESP |
| Runner | 5678 | `${RUNNER_PORT}` (default 5678) | HTTP |
| Sandbox | (ephemeral) | (none) | gVisor internal |

---

## Volumes

| Volume | Mount Point | Purpose |
|--------|-------------|---------|
| `gitea-data` | `/data` | Gitea SQLite DB, repos, attachments |
| `gitea-config` | `/etc/gitea` | Gitea config (`app.ini`) |
| `redis-data` | `/data` | Redis persistence |
| `runner-workspace` | `/workspace` | Sandbox base directory |
| (bind) `./skills` | `/app/skills:ro` | Agent skill definitions |
| (bind) `/var/run/docker.sock` | `/var/run/docker.sock:ro` | Docker API for `runsc` |

---

## Health Checks

| Service | Check | Interval | Timeout | Retries | Start Period |
|---------|-------|----------|---------|---------|--------------|
| Gitea | `wget -q --spider http://localhost:3000/api/healthz` | 30s | 10s | 3 | 40s |
| Redis | `redis-cli ping` | 30s | 10s | 3 | 10s |
| Runner | `curl -sf http://localhost:5678/healthz` | 30s | 10s | 3 | 30s |

---

## Environment Variables (Runner)

Key variables injected into `ai-orchestra-runner`:

| Variable | Source | Purpose |
|----------|--------|---------|
| `GITEA_URL` | compose | `http://gitea:3000` |
| `GITEA_TOKEN` / `GITEA_RUNNER_TOKEN` | `.env` | Gitea PAT for MCP |
| `GITEA_WEBHOOK_SECRET` | `.env` | HMAC verification |
| `ANTHROPIC_API_KEY` | `.env` | Claude API access |
| `CLAUDE_MODEL` | `.env` | Model selector (e.g., `claude-sonnet-5-5`) |
| `REDIS_URL` | compose | `redis://redis:6379/0` |
| `SANDBOX_RUNTIME` | compose | `runsc` |
| `SANDBOX_WORKSPACE` | compose | `/workspace` |
| `OTEL_ENABLED` | `.env` | OpenTelemetry toggle |

---

## Failure Domains

| Component Failure | Impact | Mitigation |
|-------------------|--------|------------|
| Gitea down | No webhooks, no MCP | Gitea SQLite is single-node; HA not configured |
| Redis down | No locks, no queue | Redis is single-node; use `orchestra_max_concurrent_jobs=1` |
| Runner down | No processing | Single replica; restart policy `unless-stopped` |
| gVisor (`runsc`) unavailable | Coder/DevOps/Security fail | Mock sandbox mode for tests (`LLM_MOCK=true`) |
| Host FS full | State write fails | TTL cleanup, monitoring |

---

## Scaling Notes

- **Runner**: Single instance (file locks on host FS require single writer).
  For HA: move locks to Redis, run multiple runners behind load balancer.
- **Sandbox**: One per issue, created on-demand, cleaned up after merge.
  Max concurrent: `orchestra_max_concurrent_jobs` (default 3).
- **Gitea**: Single SQLite instance. For scale: PostgreSQL + Gitea HA.
