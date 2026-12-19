# Actors & Responsibilities

## Primary Actors

| Actor | Type | Description | Authentication |
|-------|------|-------------|----------------|
| **User** | Human | Initiates workflow via `/orchestra` slash command on Gitea issue | Gitea account (whitelisted in `orchestra_allowed_users`) |
| **Gitea Server** | System | Hosts repos, issues, PRs; sends webhooks; exposes MCP | Service token (`GITEA_RUNNER_TOKEN`) |

## AI Agent Roles (Internal Actors)

| Role | Phase | MCP Mode | Human Approval | Direct Feedback Loops |
|------|-------|----------|----------------|----------------------|
| **Architect** | 1 | Propose: read-only / Apply: write docs, design PR | **YES** | Receives from Security (design/threat-model) |
| **Coder** | 2 | Propose: read-only / Apply: write code, feature PR | **YES** | Receives from Reviewer, Security (code) |
| **Reviewer** | 3 | Propose: read, write review / Apply: none | NO | Sends to Coder (code quality, perf) |
| **DevOps** | 4 | Propose: read-only / Apply: write CI/K8s, config PR | **YES** | Receives from Security (infra/config) |
| **Security** | 5 | Propose: read, write review / Apply: none | NO | Sends to Architect, Coder, DevOps |

## Responsibility Matrix

| Responsibility | Architect | Coder | Reviewer | DevOps | Security |
|----------------|-----------|-------|----------|--------|----------|
| Requirements analysis | ✅ | | | | |
| Architecture design (C4, ADR) | ✅ | | | | |
| Tech stack selection | ✅ | | | | |
| Diagram generation (activity, sequence) | ✅ | | | | |
| Documentation (architecture/, usecases/) | ✅ | | | | |
| Implementation planning | | ✅ | | | |
| Code generation (in sandbox) | | ✅ | | | |
| Test / lint / type-check | | ✅ | | | |
| Feature branch + PR to develop | | ✅ | | | |
| Code quality review | | | ✅ | | |
| Security review (SAST) | | | | | ✅ |
| Dependency scan | | | | | ✅ |
| Threat modeling | | | | | ✅ |
| CI/CD pipeline | | | | ✅ | |
| K8s / Docker manifests | | | | ✅ | |
| Deployment config | | | | ✅ | |
| Merge develop → main | | | | | ❌ (user only) |

## Trigger Conditions

| Actor | Trigger | Event |
|-------|---------|-------|
| User | `/orchestra <role> <action>` | `issue_comment.created` |
| Gitea | PR merged (develop → main) | `pull_request.merged` |

## Communication Protocols

- **User ↔ Agent**: Slash commands on issue comments only.
- **Agent ↔ Gitea**: MCP tools (read in propose mode, write in apply mode).
- **Agent ↔ Agent**: Via `.agent-workflow/<issue_id>/` state files (proposals, findings).
- **Reviewer ↔ Coder**: Direct loop, no human gate.
- **Security ↔ Architect/Coder/DevOps**: Direct loop per finding kind, no human gate.

## Non-Goals (Explicitly Out of Scope)

- No agent creates issues (`create_issue` forbidden).
- No agent merges PRs (`merge_pull_request` forbidden).
- No agent deletes branches/issues.
- No agent performs admin operations.
- No direct agent-to-agent RPC; all via state files + MCP.
