"""
Architecture Patterns Skill Tools
Provides architectural pattern reference and recommendations.
"""

from typing import Any, Dict, List, Optional


# Architecture pattern database
PATTERNS = {
    "layered": {
        "name": "Layered Architecture",
        "category": "structural",
        "description": "Organizes code into horizontal layers (presentation, business, data) with strict dependencies flowing downward.",
        "when_to_use": [
            "Simple to moderate complexity applications",
            "Teams new to architecture patterns",
            "Applications with clear separation of concerns",
            "When testability of business logic is important",
        ],
        "benefits": [
            "Clear separation of concerns",
            "Easy to understand and maintain",
            "Testable business logic",
            "Good for small to medium teams",
        ],
        "drawbacks": [
            "Can become rigid with cross-cutting concerns",
            "Database changes ripple through layers",
            "Performance overhead from layer traversal",
            "Difficult to scale individual layers",
        ],
        "complexity": "low",
        "scalability": "moderate",
        "deployment": "single_unit",
        "related_patterns": ["clean", "hexagonal"],
    },
    "clean": {
        "name": "Clean Architecture",
        "category": "structural",
        "description": "Concentric circles with entities at center, use cases in middle, interfaces/adapters outer. Dependencies point inward.",
        "when_to_use": [
            "Complex business logic that changes frequently",
            "Need for high testability",
            "Multiple delivery mechanisms (web, CLI, API)",
            "Long-lived applications with evolving requirements",
        ],
        "benefits": [
            "Maximum testability - business logic isolated",
            "Framework/database agnostic core",
            "Easy to swap implementations",
            "Clear dependency direction",
        ],
        "drawbacks": [
            "More boilerplate and indirection",
            "Steeper learning curve",
            "Can be overkill for simple apps",
            "Requires discipline to maintain boundaries",
        ],
        "complexity": "high",
        "scalability": "high",
        "deployment": "single_unit",
        "related_patterns": ["hexagonal", "layered"],
    },
    "hexagonal": {
        "name": "Hexagonal Architecture (Ports & Adapters)",
        "category": "structural",
        "description": "Application core defines ports (interfaces), external adapters implement them. Core has no external dependencies.",
        "when_to_use": [
            "Multiple external integrations (DB, APIs, UI)",
            "Need to swap implementations frequently",
            "Testing with mocks is critical",
            "Domain-driven design projects",
        ],
        "benefits": [
            "Complete isolation of business logic",
            "Easy to test with fake adapters",
            "Technology-agnostic core",
            "Supports multiple interfaces",
        ],
        "drawbacks": [
            "More interfaces to maintain",
            "Can feel like over-engineering",
            "Requires good interface design",
            "Additional abstraction layers",
        ],
        "complexity": "high",
        "scalability": "high",
        "deployment": "single_unit",
        "related_patterns": ["clean", "layered"],
    },
    "modular_monolith": {
        "name": "Modular Monolith",
        "category": "structural",
        "description": "Single deployable unit with well-defined module boundaries. Modules communicate via explicit interfaces.",
        "when_to_use": [
            "Starting new projects (avoid premature microservices)",
            "Team size < 20 developers",
            "Need operational simplicity",
            "Domain boundaries not yet clear",
        ],
        "benefits": [
            "Simple deployment and operations",
            "ACID transactions across modules",
            "Easy refactoring within monolith",
            "Lower infrastructure complexity",
            "Can evolve to microservices later",
        ],
        "drawbacks": [
            "Single point of failure",
            "Technology lock-in",
            "Scaling requires scaling entire app",
            "Module boundaries can erode over time",
        ],
        "complexity": "low",
        "scalability": "moderate",
        "deployment": "single_unit",
        "related_patterns": ["microservices", "layered"],
    },
    "microservices": {
        "name": "Microservices",
        "category": "structural",
        "description": "Decompose application into small, independently deployable services communicating via network.",
        "when_to_use": [
            "Large teams (>20) needing autonomy",
            "Different scaling requirements per domain",
            "Polyglot persistence/technology needs",
            "Independent deployment cycles required",
        ],
        "benefits": [
            "Team autonomy and ownership",
            "Independent scaling",
            "Technology diversity",
            "Fault isolation",
            "Independent deployments",
        ],
        "drawbacks": [
            "Distributed system complexity",
            "Network latency and failures",
            "Eventual consistency challenges",
            "Operational overhead (monitoring, deployment)",
            "Testing complexity",
            "Data consistency across services",
        ],
        "complexity": "very_high",
        "scalability": "very_high",
        "deployment": "independent",
        "related_patterns": ["modular_monolith", "event_driven", "saga"],
    },
    "event_driven": {
        "name": "Event-Driven Architecture",
        "category": "communication",
        "description": "Components communicate via events published to a message broker. Loose coupling through async messaging.",
        "when_to_use": [
            "High throughput requirements",
            "Multiple consumers for same event",
            "Need for audit trail/history",
            "Decoupling producers from consumers",
        ],
        "benefits": [
            "Loose coupling",
            "Scalability via consumer scaling",
            "Resilience - events persisted",
            "Audit trail built-in",
            "Supports multiple consumers",
        ],
        "drawbacks": [
            "Eventual consistency",
            "Debugging complexity",
            "Message ordering challenges",
            "Duplicate message handling",
            "Schema evolution complexity",
        ],
        "complexity": "high",
        "scalability": "very_high",
        "deployment": "independent",
        "related_patterns": ["microservices", "cqrs", "event_sourcing"],
    },
    "event_sourcing": {
        "name": "Event Sourcing",
        "category": "data",
        "description": "Store state changes as immutable sequence of events. Current state derived by replaying events.",
        "when_to_use": [
            "Need complete audit trail",
            "Complex business logic with many state transitions",
            "Temporal queries (state at point in time)",
            "Regulatory compliance requirements",
        ],
        "benefits": [
            "Complete history and audit trail",
            "Time-travel debugging",
            "Easy to add new projections",
            "Natural fit for domain events",
        ],
        "drawbacks": [
            "Event schema migration complexity",
            "Projection rebuilding overhead",
            "Query complexity for current state",
            "Learning curve for team",
            "Storage growth",
        ],
        "complexity": "very_high",
        "scalability": "high",
        "deployment": "independent",
        "related_patterns": ["cqrs", "event_driven"],
    },
    "cqrs": {
        "name": "CQRS (Command Query Responsibility Segregation)",
        "category": "data",
        "description": "Separate read and write models. Commands mutate state, queries return data. Models can be optimized independently.",
        "when_to_use": [
            "Complex domain with different read/write needs",
            "High read/write ratio disparity",
            "Need for optimized read models",
            "Event sourcing implementations",
        ],
        "benefits": [
            "Optimized read/write models",
            "Scalable reads independently",
            "Clear separation of concerns",
            "Enables event sourcing",
        ],
        "drawbacks": [
            "Increased complexity",
            "Eventual consistency between models",
            "Duplicate logic risk",
            "More components to maintain",
        ],
        "complexity": "high",
        "scalability": "very_high",
        "deployment": "independent",
        "related_patterns": ["event_sourcing", "event_driven"],
    },
    "saga": {
        "name": "Saga Pattern",
        "category": "data",
        "description": "Manage distributed transactions via sequence of local transactions with compensating actions for rollback.",
        "when_to_use": [
            "Microservices needing cross-service transactions",
            "Long-running business processes",
            "When 2PC (two-phase commit) not feasible",
        ],
        "benefits": [
            "No distributed locks",
            "Works across service boundaries",
            "Supports long-running transactions",
            "Clear compensation logic",
        ],
        "drawbacks": [
            "Complex compensation logic",
            "Eventual consistency",
            "Harder to debug",
            "Potential for partial failures",
        ],
        "complexity": "high",
        "scalability": "high",
        "deployment": "independent",
        "related_patterns": ["microservices", "event_driven"],
    },
    "circuit_breaker": {
        "name": "Circuit Breaker",
        "category": "resilience",
        "description": "Prevent cascade failures by stopping requests to failing service. States: closed (normal), open (failing), half-open (testing).",
        "when_to_use": [
            "Calling external services",
            "Preventing cascade failures",
            "Services with intermittent failures",
        ],
        "benefits": [
            "Prevents cascade failures",
            "Fast failure when service down",
            "Automatic recovery testing",
            "Protects resources",
        ],
        "drawbacks": [
            "Added complexity",
            "Configuration tuning needed",
            "False positives possible",
            "Doesn't fix root cause",
        ],
        "complexity": "moderate",
        "scalability": "high",
        "deployment": "library/sidecar",
        "related_patterns": ["retry", "bulkhead", "timeout"],
    },
    "retry": {
        "name": "Retry with Exponential Backoff",
        "category": "resilience",
        "description": "Automatically retry failed operations with increasing delays. Handles transient failures gracefully.",
        "when_to_use": [
            "Transient network failures",
            "Rate-limited APIs",
            "Temporary resource unavailability",
        ],
        "benefits": [
            "Handles transient failures",
            "Simple to implement",
            "Configurable policies",
            "Reduces error rates",
        ],
        "drawbacks": [
            "Can amplify load on failing service",
            "Increases latency",
            "May mask real issues",
            "Idempotency required",
        ],
        "complexity": "low",
        "scalability": "high",
        "deployment": "library",
        "related_patterns": ["circuit_breaker", "timeout"],
    },
    "bulkhead": {
        "name": "Bulkhead",
        "category": "resilience",
        "description": "Isolate resources (threads, connections, memory) to prevent failure in one area from affecting others.",
        "when_to_use": [
            "Multiple external dependencies",
            "Prevent resource exhaustion",
            "Multi-tenant systems",
        ],
        "benefits": [
            "Failure isolation",
            "Resource protection",
            "Predictable performance",
            "Tenant isolation",
        ],
        "drawbacks": [
            "Resource fragmentation",
            "Configuration complexity",
            "May reduce overall throughput",
        ],
        "complexity": "moderate",
        "scalability": "high",
        "deployment": "library/infrastructure",
        "related_patterns": ["circuit_breaker", "timeout"],
    },
    "blue_green": {
        "name": "Blue-Green Deployment",
        "category": "deployment",
        "description": "Maintain two identical production environments. Switch traffic instantly for zero-downtime deployments.",
        "when_to_use": [
            "Zero-downtime requirement",
            "Fast rollback needed",
            "Can afford double infrastructure",
        ],
        "benefits": [
            "Instant rollback",
            "Zero downtime",
            "Full production testing",
            "Simple traffic switch",
        ],
        "drawbacks": [
            "Double infrastructure cost",
            "Database migration complexity",
            "Stateful service challenges",
        ],
        "complexity": "moderate",
        "scalability": "high",
        "deployment": "infrastructure",
        "related_patterns": ["canary", "feature_flags"],
    },
    "canary": {
        "name": "Canary Release",
        "category": "deployment",
        "description": "Gradually roll out to small percentage of users, monitor metrics, then expand.",
        "when_to_use": [
            "Risk mitigation for new releases",
            "Real-user validation needed",
            "Gradual rollout preferred",
        ],
        "benefits": [
            "Limited blast radius",
            "Real production validation",
            "Automated rollback on metrics",
            "Cost-effective",
        ],
        "drawbacks": [
            "Complex routing/infrastructure",
            "Longer deployment time",
            "Metrics infrastructure needed",
            "Partial user impact",
        ],
        "complexity": "high",
        "scalability": "high",
        "deployment": "infrastructure",
        "related_patterns": ["blue_green", "feature_flags"],
    },
    "feature_flags": {
        "name": "Feature Flags (Toggles)",
        "category": "deployment",
        "description": "Runtime toggles to enable/disable features without deployment. Supports gradual rollout and quick rollback.",
        "when_to_use": [
            "Trunk-based development",
            "Gradual feature rollout",
            "A/B testing",
            "Emergency kill switches",
        ],
        "benefits": [
            "Deploy without releasing",
            "Instant rollback",
            "Targeted rollouts",
            "A/B testing support",
        ],
        "drawbacks": [
            "Code complexity (if/else branches)",
            "Technical debt if not cleaned up",
            "Testing complexity",
            "Flag management overhead",
        ],
        "complexity": "moderate",
        "scalability": "high",
        "deployment": "library",
        "related_patterns": ["canary", "blue_green"],
    },
}


def get_pattern(name: str) -> Dict[str, Any]:
    """Get detailed information about a specific pattern."""
    pattern = PATTERNS.get(name.lower())
    if not pattern:
        return {"error": f"Pattern not found: {name}", "available": list(PATTERNS.keys())}
    return pattern


def list_patterns(category: Optional[str] = None) -> List[Dict[str, Any]]:
    """List all patterns, optionally filtered by category."""
    patterns = []
    for key, pattern in PATTERNS.items():
        if category is None or pattern["category"] == category:
            patterns.append(
                {
                    "id": key,
                    "name": pattern["name"],
                    "category": pattern["category"],
                    "description": pattern["description"],
                    "complexity": pattern["complexity"],
                    "scalability": pattern["scalability"],
                }
            )
    return patterns


def recommend_patterns(requirements: List[str]) -> List[Dict[str, Any]]:
    """
    Recommend patterns based on requirements.

    Requirements can include:
    - high_scalability, independent_deployment, team_autonomy
    - simple_operations, low_complexity, fast_development
    - audit_trail, temporal_queries, compliance
    - zero_downtime, fast_rollback, risk_mitigation
    - fault_isolation, resilience, high_availability
    """
    scored = []

    requirement_weights = {
        "high_scalability": {
            "microservices": 3,
            "event_driven": 2,
            "cqrs": 2,
            "modular_monolith": 1,
        },
        "independent_deployment": {"microservices": 3, "modular_monolith": 1},
        "team_autonomy": {"microservices": 3, "modular_monolith": 1},
        "simple_operations": {"modular_monolith": 3, "layered": 2, "clean": 1},
        "low_complexity": {"layered": 3, "modular_monolith": 2, "clean": 1},
        "fast_development": {"layered": 2, "modular_monolith": 2, "clean": 1},
        "audit_trail": {"event_sourcing": 3, "event_driven": 2},
        "temporal_queries": {"event_sourcing": 3},
        "compliance": {"event_sourcing": 2, "event_driven": 1},
        "zero_downtime": {"blue_green": 3, "canary": 2, "feature_flags": 2},
        "fast_rollback": {"blue_green": 3, "feature_flags": 2, "canary": 1},
        "risk_mitigation": {"canary": 3, "feature_flags": 2, "blue_green": 1},
        "fault_isolation": {"microservices": 2, "bulkhead": 3, "circuit_breaker": 2},
        "resilience": {"circuit_breaker": 3, "retry": 2, "bulkhead": 2, "timeout": 1},
        "high_availability": {"circuit_breaker": 2, "bulkhead": 2, "retry": 1, "blue_green": 1},
    }

    for pattern_id, pattern in PATTERNS.items():
        score = 0
        for req in requirements:
            if req in requirement_weights:
                score += requirement_weights[req].get(pattern_id, 0)
        if score > 0:
            scored.append((score, pattern_id, pattern))

    # Sort by score descending
    scored.sort(key=lambda x: x[0], reverse=True)

    return [
        {
            "pattern_id": pid,
            "name": p["name"],
            "category": p["category"],
            "score": score,
            "description": p["description"],
            "complexity": p["complexity"],
            "scalability": p["scalability"],
        }
        for score, pid, p in scored[:5]
    ]


def compare_patterns(pattern1: str, pattern2: str) -> Dict[str, Any]:
    """Compare two patterns across multiple dimensions."""
    p1 = PATTERNS.get(pattern1.lower())
    p2 = PATTERNS.get(pattern2.lower())

    if not p1 or not p2:
        return {"error": "One or both patterns not found"}

    dimensions = [
        "complexity",
        "scalability",
        "deployment",
        "category",
    ]

    comparison = {
        "pattern1": {"id": pattern1, "name": p1["name"]},
        "pattern2": {"id": pattern2, "name": p2["name"]},
        "dimensions": {},
    }

    for dim in dimensions:
        comparison["dimensions"][dim] = {
            "pattern1": p1.get(dim),
            "pattern2": p2.get(dim),
        }

    # Benefits/drawbacks comparison
    comparison["benefits"] = {
        "pattern1": p1["benefits"],
        "pattern2": p2["benefits"],
    }
    comparison["drawbacks"] = {
        "pattern1": p1["drawbacks"],
        "pattern2": p2["drawbacks"],
    }
    comparison["when_to_use"] = {
        "pattern1": p1["when_to_use"],
        "pattern2": p2["when_to_use"],
    }
    comparison["related_patterns"] = {
        "pattern1": p1["related_patterns"],
        "pattern2": p2["related_patterns"],
    }

    return comparison


def get_categories() -> List[str]:
    """Get all pattern categories."""
    categories = set()
    for pattern in PATTERNS.values():
        categories.add(pattern["category"])
    return sorted(list(categories))
