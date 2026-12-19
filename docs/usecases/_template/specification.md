# Use Case Template: UC-XX

## UC-XX: <Use Case Name>

**Version**: 1.0  
**Date**: YYYY-MM-DD  
**Status**: Draft / Approved / Implemented / Verified  
**Priority**: High / Medium / Low  

---

## 1. Summary

| Attribute | Value |
|-----------|-------|
| **Actor(s)** | Primary: <actor>; Secondary: <actor> |
| **Trigger** | <event or command> |
| **Preconditions** | <what must be true before> |
| **Postconditions** | <what is true after success> |
| **Guarantees** | <safety, liveness, idempotency> |

---

## 2. Basic Flow (Happy Path)

| Step | Actor | Action | System Response |
|------|-------|--------|-----------------|
| 1 | | | |
| 2 | | | |
| 3 | | | |

---

## 3. Alternative / Error Flows

| Flow | Trigger | Behavior |
|------|---------|----------|
| A1 | <condition> | <steps> |
| E1 | <error> | <recovery> |

---

## 4. Business Rules & Constraints

| Rule | Description | Enforcement |
|------|-------------|-------------|
| BR-1 | | |
| BR-2 | | |

---

## 5. Non-Functional Requirements

| NFR | Target | Measurement |
|-----|--------|-------------|
| Latency | < X ms | |
| Throughput | > Y ops/s | |
| Availability | 99.z% | |
| Durability | no data loss | |

---

## 6. Data & Interfaces

### Inputs

| Name | Type | Source | Validation |
|------|------|--------|------------|
| | | | |

### Outputs

| Name | Type | Destination | Format |
|------|------|-------------|--------|
| | | | |

### State Changes

| Store | Change | Trigger |
|-------|--------|---------|
| | | |

---

## 7. Security & Privacy

| Aspect | Requirement |
|--------|-------------|
| Authentication | |
| Authorization | |
| Data Protection | |
| Audit | |

---

## 8. Traceability

| Links |
|-------|
| **Requirements**: REQ-XXX |
| **Design**: DESIGN.md §N |
| **Code**: `src/...` |
| **Tests**: `tests/...` |
| **ADR**: `docs/adr/NNNN-*.md` |

---

## 9. Open Questions / Risks

| ID | Question / Risk | Owner | Status |
|----|-----------------|-------|--------|
| | | | |

---

## 10. Change Log

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | YYYY-MM-DD | | Initial draft |

---

## 11. Diagrams (PlantUML)

```plantuml
@startuml
participant <Actor>
participant <System>
<Actor>->>+<System>: <action>
<System->>-<Actor>: <result>
@enduml
```