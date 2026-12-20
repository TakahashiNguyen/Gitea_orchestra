# Traceability Matrix

## Use Case → Code → Tests Mapping (PlantUML)

```plantuml
@startuml
package "Use Cases" as UC {
    [UC-01 Trigger Workflow] as UC1
    [UC-02 Architecture Proposal] as UC2
    [UC-03 Implement Code] as UC3
    [UC-04 Review & Fix Loop] as UC4
    [UC-05 Prepare Deployment] as UC5
    [UC-06 Security Scan Loop] as UC6
    [UC-07 Approve Phase] as UC7
    [UC-08 Merge & Release] as UC8
}

package "Source Code" as SRC {
    [src/webhook/webhook.py] as WH
    [src/orchestra/webhook_processor.py] as WP
    [src/orchestra/agents/architect.py] as ARCH
    [src/orchestra/agents/coder.py] as CODER
    [src/orchestra/agents/reviewer.py] as REV
    [src/orchestra/agents/devops.py] as DEV
    [src/orchestra/agents/security.py] as SEC
    [src/orchestra/workflow_executor.py] as WF
    [src/orchestra/sandbox/executor.py] as SANDBOX
    [src/orchestra/constants.py] as CONST
}

package "Tests" as TST {
    [tests/test_webhook_handler.py] as TWH
    [tests/test_agents.py] as TA
    [tests/test_sandbox_executor.py] as TSE
    [tests/test_orchestra_router.py] as TOR
    [tests/e2e/test_orchestra_e2e.py] as TE2E
}

UC1 ..> WH
UC1 ..> WP
UC1 ..> CONST
UC2 ..> ARCH
UC2 ..> WF
UC2 ..> CONST
UC3 ..> CODER
UC3 ..> WF
UC3 ..> SANDBOX
UC4 ..> REV
UC4 ..> WF
UC4 ..> CONST
UC5 ..> DEV
UC5 ..> WF
UC6 ..> SEC
UC6 ..> WF
UC6 ..> CONST
UC7 ..> WF
UC7 ..> CONST
UC8 ..> WH
UC8 ..> WF
UC8 ..> SANDBOX
UC8 ..> CONST

TWH ..> WH
TWH ..> WP
TA ..> ARCH
TA ..> CODER
TA ..> REV
TA ..> DEV
TA ..> SEC
TSE ..> SANDBOX
TOR ..> WF
TE2E ..> WH
TE2E ..> WF

note right of UC
Full traceability table below.
end note
@enduml
```

## Full Traceability Table

| UC ID | Use Case | Source Files | Test Files |
|-------|----------|--------------|------------|
| UC-01 | Trigger Workflow | `src/webhook/webhook.py`<br>`src/orchestra/webhook_processor.py`<br>`src/orchestra/constants.py` (webhook filters) | `tests/test_webhook_handler.py`<br>`tests/e2e/test_orchestra_e2e.py::test_orchestra_webhook_test_endpoint` |
| UC-02 | Architecture Proposal | `src/orchestra/agents/architect.py`<br>`src/orchestra/workflow_executor.py::_run_architect_phase`<br>`src/orchestra/state/new_models/workflow_state.py::ArchitectProposal`<br>`.claude/prompts/architect.md` | `tests/test_agents.py::test_architect_agent`<br>`tests/test_gitea_orchestra_agent.py` |
| UC-03 | Implement Code | `src/orchestra/agents/coder.py`<br>`src/orchestra/workflow_executor.py::_run_coder_phase`<br>`src/orchestra/sandbox/executor.py`<br>`src/orchestra/sandbox/main_executor.py`<br>`.claude/prompts/coder.md` | `tests/test_sandbox_executor.py`<br>`tests/test_sandbox.py` |
| UC-04 | Review & Fix Loop | `src/orchestra/agents/reviewer.py`<br>`src/orchestra/workflow_executor.py::_run_reviewer_phase`<br>`src/orchestra/workflow_executor.py::_reviewer_coder_interaction`<br>`src/orchestra/constants.py::MAX_FEEDBACK_LOOPS`<br>`.claude/prompts/reviewer.md` | `tests/test_agents.py::test_reviewer_agent`<br>`tests/e2e/test_agent_workflow.py` |
| UC-05 | Prepare Deployment | `src/orchestra/agents/devops.py`<br>`src/orchestra/workflow_executor.py::_run_devops_phase`<br>`.claude/prompts/devops.md` | `tests/test_agents.py::test_devops_agent` |
| UC-06 | Security Scan Loop | `src/orchestra/agents/security.py`<br>`src/orchestra/workflow_executor.py::_run_security_phase`<br>`src/orchestra/workflow_executor.py::_security_arch_coder_interaction`<br>`src/orchestra/constants.py::MAX_FEEDBACK_LOOPS`<br>`.claude/prompts/security.md` | `tests/test_agents.py::test_security_agent` |
| UC-07 | Approve Phase | `src/orchestra/router/endpoints.py::resume`<br>`src/orchestra/webhook_processor.py` (approval handling)<br>`src/orchestra/constants.py::REQUIRE_APPROVAL` | `tests/test_orchestra_router.py`<br>`tests/e2e/test_orchestra_e2e.py` |
| UC-08 | Merge & Release | `src/webhook/webhook.py` (pull_request.merged handler)<br>`src/orchestra/workflow_executor.py::_complete_workflow`<br>`src/orchestra/sandbox/cleanup.py`<br>`src/orchestra/constants.py::ALLOWED_PR_ACTIONS` | `tests/test_webhook_handler.py`<br>`tests/e2e/test_orchestra_e2e.py` |

## Key Constants ↔ Use Cases

| Constant | File | UC |
|----------|------|----|
| `MAX_FEEDBACK_LOOPS = 3` | `src/orchestra/constants.py:53` | UC-04, UC-06 |
| `REQUIRE_APPROVAL` | `src/orchestra/constants.py:30-36` | UC-07 |
| `AUTONOMOUS_ROLES` | `src/orchestra/constants.py:225` | UC-04, UC-06 |
| `FEEDBACK_TARGETS` | `src/orchestra/constants.py:228-231` | UC-06 |
| `FORBIDDEN_TOOLS` (includes `merge_pull_request`) | `src/orchestra/constants.py:147-156` | UC-08 |
| `ALLOWED_PR_ACTIONS = ("merged",)` | `src/orchestra/constants.py:199` | UC-08 |
| `SLASH_COMMAND_PATTERN` | `src/orchestra/constants.py:60-62` | UC-01 |

## State Files ↔ Use Cases

| State File | Path | UC |
|------------|------|----|
| `state.json` | `.agent-workflow/<id>/state.json` | All |
| `architect.json` | `.agent-workflow/<id>/proposals/architect.json` | UC-02 |
| `coder.json` | `.agent-workflow/<id>/proposals/coder.json` | UC-03 |
| `reviewer.json` | `.agent-workflow/<id>/proposals/reviewer.json` | UC-04 |
| `devops.json` | `.agent-workflow/<id>/proposals/devops.json` | UC-05 |
| `security.json` | `.agent-workflow/<id>/proposals/security.json` | UC-06 |
| `<role>.lock` | `.agent-workflow/<id>/locks/<role>.lock` | All |
| `events.jsonl` | `.agent-workflow/<id>/history/events.jsonl` | All |
| `context.md` | `.agent-workflow/<id>/context.md` | All |

## Test Coverage Gaps

| UC | Gap | Notes |
|----|-----|-------|
| UC-02 | No e2e test for Architect proposal generation | Requires Anthropic API or mock |
| UC-03 | Sandbox integration test needs gVisor | `LLM_MOCK=true` for CI |
| UC-04 | Loop cap test not yet implemented | Need test with >3 findings |
| UC-06 | Security multi-target loop test missing | Complex setup required |
| UC-08 | PR merge cleanup test missing | Requires full docker compose |

## Requirements Traceability (from DESIGN.md)

| DESIGN Section | Requirement | UC | Status |
|----------------|-------------|----|--------|
| 3 | Slash-command interface | UC-01 | ✅ Implemented |
| 4.1 | Role MCP permission matrix | All | ✅ In constants |
| 5.1 | State machine sequence | All | ✅ In workflow_executor |
| 5.2 | Guardrails | UC-02,03,05 | ✅ In workflow_executor |
| 5.3 | Human approval config | UC-07 | ✅ In constants |
| 6.1 | File-based state dir structure | All | ✅ In state_manager |
| 7.2 | Coder sandbox flow | UC-03 | ✅ In sandbox/executor |
| 7.4 | Cleanup triggers | UC-08 | ✅ Webhook handler |
| 8.1 | Webhook validation layers | UC-01 | ✅ In webhook_handler |
| 9 | Config (all env, no defaults) | All | ✅ In config.py |
| 12 | Risks & mitigations | All | Documented |