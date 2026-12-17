---
name: orchestra-setup
description: Orchestrates the Gitea + AI Orchestra runner setup via TUI, including: fresh deployment teardown, environment configuration, Gitea bootstrap (admin user, tokens), runner startup, template repository creation with webhook, and mandatory post-setup verification. Use when user wants to set up or reset a Gitea + Orchestra environment.
---

# Orchestra Setup Orchestrator

This skill coordinates the complete Gitea + AI Orchestra runner setup flow using the TUI script at `scripts/orchestra_setup_tui.py`.

## Workflow

The setup follows these phases (executed in order):

### Phase 1: Teardown (if requested)
- Detect existing compose project with volumes
- Offer to tear down containers and volumes (`--reset` flag confirms)

### Phase 2: Environment Configuration
- Write `.env` with all required secrets and configuration
- Runner internal port: **fixed at 5678** (container port)
- Runner host port: **0 = random** (user configurable)
- Gitea ports: HTTP 3000, SSH 22

### Phase 3: Gitea Startup & Bootstrap
- Start Gitea container
- Wait for Gitea API readiness
- Create admin user via Playwright (first signup = site admin)
- Create runner access token (scope: all)
- Create gitea-mcp token

### Phase 4: Runner Startup
- Build and start runner container
- Wait for `/healthz` and `/readyz` endpoints

### Phase 5: MCP Registration & Template Repository Creation
- Register gitea-mcp with Claude Code
- Create `orchestra-template` repository with `template: true`
- Configure webhook to runner on template repo (`http://ai-orchestra-runner:5678/webhook`)
- New repos from this template inherit the webhook
- **No system-level webhook** - only repo-level webhooks on template and derived repos

### Phase 6: Verification (Mandatory)
- Verify runner token against Gitea API
- Check `claude` CLI availability
- **Post-setup verification (always runs):**
  - Runner `/healthz` and `/readyz` OK
  - Gitea API access with runner token
  - Template repository webhook registered and active

## Configuration

All configuration is read from:
- CLI arguments (highest priority)
- `.env` file (reused values)
- Interactive prompts (when not `--yes`)

Key settings:
- `GITEA_URL`: Base URL for Gitea (e.g., http://localhost:3000)
- `RUNNER_PORT`: Internal runner port (hardcoded to 5678)
- `RUNNER_HOST_PORT`: Host port for runner (0 = random)
- `RUNNER_URL`: Internal Docker network URL (http://ai-orchestra-runner:5678)
- `GITEA_WEBHOOK_SECRET`: HMAC secret for webhook validation

## Usage Examples

```bash
# Interactive setup (verification always runs)
python scripts/orchestra_setup_tui.py

# Unattended setup
python scripts/orchestra_setup_tui.py --yes

# Full reset (tear down volumes, fresh start)
python scripts/orchestra_setup_tui.py --yes --reset

# No docker changes (bootstrap/verify only)
python scripts/orchestra_setup_tui.py --no-restart
```

## Outputs

On success:
- Running Gitea at `GITEA_URL`
- Running runner at internal `http://ai-orchestra-runner:5678` and random host port
- Template repository `orchestra-template` with webhook pre-configured
- New repos created from template inherit the webhook
- `gitea-mcp` registered with Claude Code
- All tokens in `.env`

## Error Handling

- Teardown failures: Report and exit (user must resolve manually)
- Gitea startup timeout: Retry up to 60 attempts (2 min), then fail
- Runner startup timeout: Retry up to 60 attempts (2 min), then fail
- Token conflicts: Recreate only with `--reset` or without `--no-restart`
- Template repo/webhook failures: Warning only (non-blocking)
- Verification failures: Report details, exit code 1

## 테스트 시나리오

### 정상 흐름
1. Clean environment (no existing compose project)
2. Run `python scripts/orchestra_setup_tui.py --yes --reset`
3. All phases complete successfully
4. Final output shows "READY: Gitea http://localhost:3000"

### 오류 흐름: 기존 배포 충돌
1. Existing compose project running
2. Run without `--reset`
3. Setup cancelled with message about existing deployment
4. User re-runs with `--reset`