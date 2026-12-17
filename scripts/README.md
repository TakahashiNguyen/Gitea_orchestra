# Gitea Orchestra Scripts

Utility scripts for development, testing, and CI/CD operations.

## Core Scripts

### `orchestra_setup_tui.py`
Interactive TUI for complete Gitea + Orchestra setup.
- Detects existing deployments, offers reset
- Generates secrets, writes `.env`
- Starts Gitea, creates admin user via Playwright
- Generates runner token, starts runner, verifies `/healthz` + `/readyz`
- Registers gitea-mcp with Claude Code
- Registers system webhook

```bash
# Interactive
python scripts/orchestra_setup_tui.py

# Unattended (uses defaults/env)
python scripts/orchestra_setup_tui.py --yes

# Unattended with full reset (destroys volumes)
python scripts/orchestra_setup_tui.py --yes --reset
```

### `run_e2e_isolated.py`
Run E2E tests in an isolated Docker Compose project.
- Generates random project name (or use `--project-name`)
- Starts `docker compose up -d --build` with project isolation
- Waits for services to be healthy
- Runs pytest against isolated environment
- Tears down project (containers + volumes) after tests

```bash
# Run all E2E tests in isolation
python scripts/run_e2e_isolated.py

# Run specific test filter
python scripts/run_e2e_isolated.py -k "test_full_orchestra_flow"

# Keep project running on failure for debugging
python scripts/run_e2e_isolated.py --keep-on-failure
```

### `setup_gitea_admin.py` / `setup_gitea_admin.sh`
Create Gitea admin user and runner token.
- Python version: uses `GiteaClient` API (preferred)
- Shell version: uses `docker exec gitea admin` CLI (fallback)
- Updates `.env` with new token
- Restarts runner service
- Verifies token works

```bash
# Python version (uses GiteaClient)
python scripts/setup_gitea_admin.py

# Shell version (uses gitea CLI inside container)
bash scripts/setup_gitea_admin.sh
```

## Quality Assurance

### `qa-setup.sh`
Create Python virtual environment and install dev dependencies.
```bash
bash scripts/qa-setup.sh
# or
bash scripts/qa-setup.sh --force  # recreate venv
```

### `qa-check.sh` / `qa-check.ps1`
Run linting (Ruff), type checking (MyPy), and tests (pytest).
```bash
# Check all
bash scripts/qa-check.sh

# Check specific file with auto-fix
bash scripts/qa-check.sh --file src/orchestra/agents/base.py --fix

# Verbose output
bash scripts/qa-check.sh --verbose
```

## Hook Scripts (for Claude Code)

### `hook_guard_env.py`
PreToolUse hook: blocks Write/Edit on `.env` files to protect secrets.

### `hook_post_edit.py`
PostToolUse hook: runs `qa-check.sh --file` on edited Python files.

## Subdirectories

### `tui/`
Components for the interactive setup TUI (`orchestra_setup_tui.py`):
- `config.py` — CLI args and config collection
- `docker.py` — Docker Compose operations
- `env.py` — `.env` file management
- `gitea.py` — Gitea bootstrap (admin, tokens, webhooks)
- `runner.py` — Runner health checks
- `prompts.py` — Interactive prompts

## Quick Reference

| Task | Command |
|------|---------|
| Full interactive setup | `python scripts/orchestra_setup_tui.py` |
| Unattended CI setup | `python scripts/orchestra_setup_tui.py --yes` |
| Run E2E tests isolated | `python scripts/run_e2e_isolated.py` |
| Setup QA environment | `bash scripts/qa-setup.sh` |
| Run QA checks | `bash scripts/qa-check.sh` |
| Create admin + token | `python scripts/setup_gitea_admin.py` |
| Type check only | `python -m mypy src` |
| Lint + format | `python -m ruff check --fix src && python -m ruff format src` |
| Run unit tests | `python -m pytest tests/ --ignore=tests/e2e` |