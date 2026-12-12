---
name: architecture-patterns
version: 1.0.0
description: Architecture pattern reference and guidance for system design decisions
author: AI Orchestra Team
category: architecture
tags:
  - architecture
  - patterns
  - system-design
  - microservices
  - event-driven
  - domain-driven-design
compatible_agents:
  - architect
  - coder
  - devops
triggers:
  - "/design"
  - "@architect"
  - "architecture"
  - "pattern"
  - "microservices"
  - "system design"
dependencies: []
---

# Architecture Patterns Skill

This skill provides a comprehensive reference of architectural patterns for the Architect agent.

## Pattern Categories

### 1. Structural Patterns
- **Layered Architecture** - Separation of concerns through horizontal layers
- **Hexagonal Architecture** - Ports and adapters for testability
- **Clean Architecture** - Dependency rule with entities at center
- **Modular Monolith** - Modular boundaries within single deployment

### 2. Communication Patterns
- **Synchronous (REST/gRPC)** - Request-response with tight coupling
- **Asynchronous (Message Queues)** - Event-driven with loose coupling
- **Event Sourcing** - State changes as immutable event log
- **CQRS** - Separate read/write models for scalability

### 3. Data Patterns
- **Database per Service** - Polyglot persistence for microservices
- **Saga Pattern** - Distributed transactions via choreography/orchestration
- **Eventual Consistency** - Accept temporary inconsistency for availability
- **Read Replicas** - Scale reads independently

### 4. Deployment Patterns
- **Blue-Green Deployment** - Zero-downtime with instant rollback
- **Canary Release** - Gradual rollout with metrics validation
- **Feature Flags** - Runtime toggles for safe deployment
- **Sidecar Pattern** - Cross-cutting concerns in separate process

### 5. Resilience Patterns
- **Circuit Breaker** - Prevent cascade failures
- **Retry with Backoff** - Handle transient failures
- **Bulkhead** - Isolate failures to prevent system-wide impact
- **Timeout** - Prevent resource exhaustion

## Tools

### `get_pattern(name: str) -> dict`
Get detailed information about a specific pattern.

### `list_patterns(category: str = None) -> list`
List all patterns, optionally filtered by category.

### `recommend_patterns(requirements: list) -> list`
Recommend patterns based on requirements.

### `compare_patterns(pattern1: str, pattern2: str) -> dict`
Compare two patterns across multiple dimensions.

## Usage Example

```python
# In architect agent
from src.skills.registry import get_skill_registry

registry = get_skill_registry()
skill = registry.get_skill("architecture-patterns")

# Get pattern details
microservices = skill.tools_module.get_pattern("microservices")

# Get recommendations for requirements
patterns = skill.tools_module.recommend_patterns([
    "high_scalability",
    "independent_deployment",
    "team_autonomy",
])

# Compare patterns
comparison = skill.tools_module.compare_patterns("monolith", "microservices")
```