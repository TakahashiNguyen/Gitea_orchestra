---
name: setup-gitea-admin
description: "Setup Gitea admin user and verify integration"
disable-model-invocation: true
---

# Setup Gitea Admin Skill

Automates the creation and verification of Gitea admin users for the AI Orchestra integration.

## Usage

```
/setup-gitea-admin
```

## What it does

1. Waits for Gitea to be ready (health check)
2. Creates admin user via Gitea API (or CLI if API unavailable)
3. Generates personal access token with all scopes
4. Updates `.env` file with `GITEA_RUNNER_TOKEN` and `GITEA_TOKEN`
5. Optionally restarts `ai-orchestra-runner` service
6. Verifies token works with Gitea API

## Prerequisites

- Gitea container running and accessible
- Python environment with dependencies installed
- `src/gitea_client/client.py` available for API calls

## Implementation

See `script.py` for the Python implementation using `GiteaClient`.