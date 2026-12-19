# Gitea Orchestra - Documentation

## Overview

Gitea Orchestra is a multi-agent AI orchestration system that receives Gitea webhooks and coordinates 5 specialized AI agents (Architect, Coder, Reviewer, DevOps, Security) via **Claude Code CLI** running in **gVisor sandboxes**, with all interactions driven by **slash-commands on Gitea Web UI**.

## Documentation Structure

```
docs/
├── README.md                     # This file - documentation index
├── DESIGN.md                     # Approved design document (authoritative spec)
├── state-diagram.md              # State machine (PlantUML)
├── activity-sequence-diagrams.md # Activity + sequence diagrams (PlantUML)
├── architecture/                 # Architecture (C4 + UML + DFD + Deployment)
│   ├── overview.md               # C4 context / container / component diagrams
│   ├── uml-diagrams.md           # UML class diagram + feedback-loop sequence
│   ├── data-flow.md              # DFD level 0 / level 1
│   ├── deployment.md             # Deployment diagram (docker compose + gVisor)
│   ├── context-diagram.md        # C4 context diagram (PlantUML)
│   ├── container-diagram.md      # C4 container diagram (PlantUML)
│   ├── component-diagram.md      # C4 component diagram (PlantUML)
│   ├── package-diagram.md        # Package diagram (placeholder)
│   ├── class-diagram.md          # Class diagram (PlantUML)
│   ├── state-machine-diagram.md  # State machine (PlantUML)
│   └── tech-stack.md             # Technology stack (PlantUML)
├── usecases/                     # Use cases (consolidated, not per-issue)
│   ├── actors.md                 # Actors & responsibilities
│   ├── use-case-diagram.md       # Use case diagram (PlantUML)
│   ├── traceability.md           # UC <-> code <-> tests mapping
│   ├── traceability-matrix.md    # Traceability matrix (PlantUML)
│   ├── _template/
│   │   ├── specification.md      # Use case spec template
│   │   ├── activity-diagram.md   # Activity diagram template
│   │   └── sequence-diagram.md   # Sequence diagram template
│   ├── UC-01-trigger-workflow.md
│   ├── UC-02-architecture-proposal.md
│   ├── UC-03-implement-code.md
│   ├── UC-04-review-fix-loop.md
│   ├── UC-05-prepare-deployment.md
│   ├── UC-06-security-scan-loop.md
│   ├── UC-07-approve-phase.md
│   └── UC-08-merge-release.md
├── database/
│   └── state-store.md            # .agent-workflow file store schema
├── api/
│   └── endpoints.md              # REST endpoints + slash commands
└── adr/                          # Architecture Decision Records (append-only)
    ├── README.md                 # ADR process
    └── 0001-record-architecture-decisions.md
```

## Document Maintenance Rules

### Consolidated Docs (Not Per-Issue)
- All `docs/architecture/`, `docs/usecases/`, `docs/database/`, `docs/api/`
  are **single living documents** updated in place as the system evolves.
- No per-issue copies. Runtime workflow writes proposals to
  `.agent-workflow/<issue_id>/proposals/` only (see `database/state-store.md`).

### ADR: Append-Only
- Each ADR is a single Markdown file under `docs/adr/` named `NNNN-title.md`.
- Once written, an ADR is **never edited**.
- To change a decision, create a new ADR that `Supersedes: NNNN-title.md`.
- ADR template: `docs/adr/_template.md` (if present) or copy `0001-*.md`.

### Diagram Maintenance
- PlantUML source blocks (`@startuml`/`@enduml`) live inline in the `.md` file
  they illustrate.
- PlantUML diagrams render on Gitea/GitHub via the PlantUML plugin or locally
  with the PlantUML CLI/Graphviz renderer.
- Regenerate diagrams when the architecture changes; commit the updated `.md`.

## Quick Links

| Document | Purpose |
|----------|---------|
| [DESIGN.md](DESIGN.md) | Full system design (authoritative) |
| [state-diagram.md](state-diagram.md) | Workflow state machine + feedback loops + release gate |
| [activity-sequence-diagrams.md](activity-sequence-diagrams.md) | Activity + sequence diagrams |
| [architecture/overview.md](architecture/overview.md) | C4 diagrams (context, containers, components) |
| [architecture/context-diagram.md](architecture/context-diagram.md) | C4 context diagram |
| [architecture/container-diagram.md](architecture/container-diagram.md) | C4 container diagram |
| [architecture/component-diagram.md](architecture/component-diagram.md) | C4 component diagram |
| [architecture/package-diagram.md](architecture/package-diagram.md) | Package diagram (placeholder) |
| [architecture/class-diagram.md](architecture/class-diagram.md) | Class diagram |
| [architecture/state-machine-diagram.md](architecture/state-machine-diagram.md) | State machine |
| [architecture/tech-stack.md](architecture/tech-stack.md) | Technology stack |
| [architecture/uml-diagrams.md](architecture/uml-diagrams.md) | UML class + feedback-loop sequence |
| [architecture/data-flow.md](architecture/data-flow.md) | DFD level 0 / level 1 |
| [architecture/deployment.md](architecture/deployment.md) | Deployment topology |
| [usecases/actors.md](usecases/actors.md) | Actor definitions |
| [usecases/use-case-diagram.md](usecases/use-case-diagram.md) | Use case diagram |
| [usecases/traceability.md](usecases/traceability.md) | UC → code → tests traceability (table) |
| [usecases/traceability-matrix.md](usecases/traceability-matrix.md) | Traceability matrix (PlantUML + tables) |
| [usecases/_template/specification.md](usecases/_template/specification.md) | Use case specification template |
| [usecases/_template/activity-diagram.md](usecases/_template/activity-diagram.md) | Activity diagram template |
| [usecases/_template/sequence-diagram.md](usecases/_template/sequence-diagram.md) | Sequence diagram template |
| [usecases/UC-01-trigger-workflow.md](usecases/UC-01-trigger-workflow.md) | ... UC-08 |
| [database/state-store.md](database/state-store.md) | File-based state schema |
| [api/endpoints.md](api/endpoints.md) | REST API + slash commands |
| [adr/README.md](adr/README.md) | ADR process + index |

## Conventions

- Diagrams are authored in PlantUML (`@startuml`/`@enduml`) and rendered
  via the Gitea/GitHub PlantUML plugin or locally with `plantuml`.
- Dates: ISO 8601 (`YYYY-MM-DD`).
- File paths: POSIX style, relative to repo root.
- Code references: `src/path/to/file.py:LINE` (links in Markdown if repo hosted).
