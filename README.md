# Gitea Orchestra

Multi-agent AI orchestration system that receives Gitea webhooks and coordinates specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) to analyze, implement, and review code changes automatically.

## Quick Start

### 1. Configure Environment

```bash
cp .env.example .env
# Edit .env with your secrets (GITEA_SECRET_KEY, GITEA_INTERNAL_TOKEN, GITEA_WEBHOOK_SECRET, OPENAI_API_KEY)
```

### 2. Start Services

```bash
docker compose up -d
```

### 3. Setup Gitea Admin & Token

```bash
bash scripts/setup_gitea_admin.sh
```

This script:
- Waits for Gitea to be ready
- Creates admin user via Gitea CLI (`gitea admin user create`)
- Generates access token with full scopes
- Updates `.env` with `GITEA_RUNNER_TOKEN` and `GITEA_TOKEN`
- Restarts `ai-orchestra-runner` service
- Verifies token works with Gitea API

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

### OpenAI Webhook Mock Tests

```bash
pytest tests/e2e/test_openai_webhook_mock.py -v
```

### Live Integration Test (Gitea + OpenAI)

```bash
python scripts/test_openai_gitea_hook.py
```

This script:
- Registers webhook on test repository
- Creates test issue
- Posts `/ai propose` trigger comment
- Polls for AI Orchestra response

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
- `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_ORG_ID`
- `REDIS_URL`
- `RUNNER_HOST`, `RUNNER_PORT`, `LOG_LEVEL`
- `SANDBOX_RUNTIME`, `SANDBOX_WORKSPACE`, `SANDBOX_TIMEOUT`, `SANDBOX_MEMORY`, `SANDBOX_CPUS`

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
