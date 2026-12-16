# TUI Components

Internal components for `orchestra_setup_tui.py`. Not meant to be invoked directly.

## Modules

| File | Purpose |
|------|---------|
| `config.py` | CLI argument parsing (`parse_args`), configuration collection (`collect_config`), `TuiConfig` dataclass |
| `docker.py` | `DockerManager` — compose up/down, service health checks, existing deployment detection |
| `env.py` | `EnvManager` — `.env` preparation, writing, legacy key cleanup |
| `gitea.py` | `GiteaBootstrap` — admin sign-up via Playwright, token creation/verification, webhook registration |
| `runner.py` | `RunnerManager` — runner `/healthz` + `/readyz` polling, `register_gitea_mcp` with Claude Code |
| `prompts.py` | Interactive prompts for TUI (password input, confirmations, selections) |

## Flow

```
orchestra_setup_tui.py:main()
  ├── parse_args() → TuiConfig
  ├── DockerManager.handle_existing_deployment()
  ├── EnvManager.prepare_values() + write()
  ├── DockerManager.up_service("gitea")
  ├── RunnerManager.wait_for_gitea()
  ├── GiteaBootstrap.signup_admin_if_missing()     # Playwright
  ├── GiteaBootstrap.create_runner_token()
  ├── EnvManager.write({"GITEA_RUNNER_TOKEN": token})
  ├── DockerManager.up_service("ai-orchestra-runner")
  ├── RunnerManager.wait_ready()                  # /healthz + /readyz
  ├── GiteaBootstrap.create_mcp_token()
  ├── RunnerManager.register_gitea_mcp()          # claude mcp add gitea
  └── GiteaBootstrap.create_system_webhook()      # admin webhook
```

## Dependencies

- `httpx` — async HTTP for Gitea API
- `playwright` — browser automation for admin sign-up
- `docker` CLI — compose operations
- `pydantic-settings` — validated configuration