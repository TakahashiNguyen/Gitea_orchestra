# Architecture Decision Records (ADR)

## Process

1. **When to create**: Any significant architectural decision (tech choice, pattern, trade-off).
2. **Naming**: `NNNN-short-title.md` (zero-padded 4 digits, sequential).
3. **Format**: Use the template below (Markdown with YAML frontmatter).
4. **Append-only**: Never edit an existing ADR. To supersede, create a new ADR.
5. **Review**: ADRs are reviewed as part of the Architect phase (UC-02).

## Template

```markdown
---
adr: NNNN
title: Short Title
date: YYYY-MM-DD
status: Proposed | Accepted | Superseded | Deprecated
supersedes: NNNN  # if applicable
deciders: [list]
tags: [tag1, tag2]
---

# ADR NNNN: Short Title

## Context
What is the issue? What forces are at play?

## Decision
What was decided? Be specific.

## Consequences
### Positive
- Benefit 1
- Benefit 2

### Negative
- Trade-off 1
- Trade-off 2

### Neutral
- Note 1

## Alternatives Considered
| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| A | ... | ... | Rejected |
| B | ... | ... | Accepted |

## Links
- Related ADR: NNNN
- Issue: #XXX
- PR: #YYY
```

## Index

| ADR | Title | Date | Status |
|-----|-------|------|--------|
| [0001](0001-record-architecture-decisions.md) | Record Architecture Decisions | 2026-12-18 | Accepted |

## Supersession Chain

```
0001 (current)
```

When an ADR is superseded, update its `status: Superseded` and add `superseded_by: NNNN`.
The new ADR sets `supersedes: NNNN`.
