# Gitea Orchestra

Multi-agent AI orchestration system that receives Gitea webhooks and coordinates specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) to analyze, implement, and review code changes automatically.

## Quick Start

Use the interactive TUI to set up everything in one go:

```bash
python scripts/orchestra_setup_tui.py
```

This TUI will:
1. Detect an existing compose project for this repository (even one started from a checkout
   that no longer exists) and offer to delete it **with its volumes** before setting up fresh
2. Prompt for the Gitea port, admin credentials, and token name (or use CLI params/env defaults)
3. Write the required secrets to `.env` (valid existing secrets are reused)
4. Start Gitea and wait for it to become ready
5. Create the admin user via Playwright (first sign-up auto-promotes to site admin)
6. Generate a runner access token via Gitea API and save it to `.env`
7. Start the runner and verify the token plus `/healthz` + `/readyz`
8. Warn if the `claude` CLI (model backend) is missing from PATH

### Unattended / CI Usage

```bash
# Fully unattended (uses defaults/env, no prompts, keeps any existing stack)
python scripts/orchestra_setup_tui.py --yes

# Fully unattended, deleting an existing stack and its volumes (irreversible)
python scripts/orchestra_setup_tui.py --yes --reset

# Override specific values via CLI params
python scripts/orchestra_setup_tui.py --gitea-port 3001 --admin-user myadmin

# Skip docker compose changes (bootstrap/verify only)
python scripts/orchestra_setup_tui.py --no-restart

# See all options
python scripts/orchestra_setup_tui.py --help
```

`--yes` never deletes volumes on its own; only `--reset` (or answering yes at the prompt) does.

### Manual Setup (Alternative)

If you prefer manual steps:

1. **Configure Environment**
   ```bash
   cp .env.example .env
   # Edit .env with your secrets (GITEA_SECRET_KEY, GITEA_INTERNAL_TOKEN, GITEA_WEBHOOK_SECRET)
   # Install Claude Code CLI (`npm install -g @anthropic-ai/claude-code`) and log in — it is the model backend
   ```

2. **Start Services**
   ```bash
   docker compose up -d
   ```

3. **Setup Gitea Admin & Token** (handled automatically by the TUI above)

## Testing

### Unit Tests

```bash
pytest tests/ -v
```

### Playwright E2E Tests (Gitea UI)

```bash
# Install Playwright browsers
playwright install chromium

# Run Playwright tests
pytest tests/e2e/test_gitea_login_playwright.py -v
```

## Architecture

- **Webhook Handler** (`src/webhook/`) — Receives and validates Gitea webhooks with HMAC
- **Orchestra Router** (`src/orchestra/router.py`) — Coordinates agent execution flow
- **Agent System** (`src/orchestra/agents/`) — 5 specialized agents with distinct roles
- **Sandbox Executor** (`src/orchestra/sandbox/`) — Secure execution environment
- **Gitea Client** (`src/gitea_client/`) — API client for Gitea interactions
- **Observability** (`src/observability/`) — Logging, metrics, tracing

## Environment Variables

All environment variables are defined and validated in `src/config.py`. Never access `os.environ` or `os.getenv` directly in application logic.

Key variables:
- `GITEA_URL`, `GITEA_TOKEN`, `GITEA_WEBHOOK_SECRET`, `GITEA_RUNNER_TOKEN`
- `RUNNER_HOST`, `RUNNER_PORT`, `LOG_LEVEL`
- `SANDBOX_RUNTIME`, `SANDBOX_WORKSPACE`, `SANDBOX_TIMEOUT`, `SANDBOX_MEMORY`, `SANDBOX_CPUS`
- `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` — optional, for custom Claude API endpoint/auth

## Development

```bash
# Type checking
mypy src/

# Linting
ruff check src/
ruff format --check src/

# Run all tests with coverage
pytest --cov=src --cov-report=term-missing
```

## License

MIT
