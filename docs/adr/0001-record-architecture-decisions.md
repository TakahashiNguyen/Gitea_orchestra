---
adr: 0001
title: Record Architecture Decisions
date: 2026-12-18
status: Accepted
deciders: [TakahashiNg]
tags: [process, adr]
---

# ADR 0001: Record Architecture Decisions

## Context

Gitea Orchestra is a multi-agent AI orchestration system with many architectural
decisions (tech stack, patterns, trade-offs). Without a lightweight record,
decisions are lost in chat history or code comments, making onboarding and
future changes risky.

## Decision

Adopt **Architecture Decision Records (ADR)** as append-only Markdown files
under `docs/adr/NNNN-short-title.md`.

- Numbered sequentially (0001, 0002, ...).
- Never edit an existing ADR.
- To change a decision, create a new ADR that `supersedes: NNNN`.
- Template: `docs/adr/README.md`.
- Reviewed during Architect phase (UC-02).

## Consequences

### Positive
- Decisions are discoverable, versioned, and reviewable.
- Low overhead (Markdown in repo).
- Works with any tooling (GitHub, Gitea, local).

### Negative
- Requires discipline to create ADRs at decision time.
- Can accumulate; periodic review needed.

### Neutral
- Not a replacement for design docs (DESIGN.md) or specs.

## Alternatives Considered

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| ADR in repo (this) | Versioned, reviewable, low tooling | Manual discipline | Accepted |
| Architecture wiki | Rich formatting | Separate system, drift risk | Rejected |
| Code comments only | Near code | Hard to find, no history | Rejected |
| Confluence/Notion | Collaboration | External, access control, drift | Rejected |

## Links

- Process: `docs/adr/README.md`
- Template: `docs/adr/README.md` (template section)
- DESIGN.md: §10 (System Prompts), §11 (Implementation Plan)
