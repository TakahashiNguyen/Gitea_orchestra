# Class Diagram (Workflow Core)

```plantuml
@startuml
' Core workflow state
class WorkflowState {
    +int issue_id
    +int pr_number?
    +AgentRole current_role?
    +WorkflowStatus status
    +datetime last_updated
    +str idempotency_key
    +list[str] participants
    +dict[str, bool] config
    +list[PhaseRecord] phase_history
    +complete_phase(role)
    +get_latest_proposal(role)
}

class PhaseRecord {
    +AgentRole role
    +WorkflowStatus status
    +datetime started_at
    +datetime completed_at?
    +int pr_number?
    +str error?
}

class AgentRole {
    <<enumeration>>
    ARCHITECT
    CODER
    REVIEWER
    DEVOPS
    SECURITY
}

class WorkflowStatus {
    <<enumeration>>
    PENDING
    IN_PROGRESS
    COMPLETED
    FAILED
    AWAITING_APPROVAL
}

' Proposals (immutable per phase)
class ArchitectProposal {
    +str overview
    +list[ADR] decisions
    +list[Component] components
    +TechStack tech_stack
    +Diagrams diagrams
}

class CoderProposal {
    +ImplementationPlan plan
    +list[str] files_changed
    +TestStrategy test_strategy
}

class ReviewerProposal {
    +list[Finding] findings
    +bool approved
}

class DevOpsProposal {
    +list[CIPipeline] pipelines
    +list[K8sManifest] manifests
    +dict[str, str] config
}

class SecurityProposal {
    +list[Vulnerability] vulnerabilities
    +ThreatModel threat_model
    +list[str] recommendations
}

' Supporting types
class ADR {
    +str title
    +str context
    +str decision
    +str consequences
    +datetime created_at
}

class Component {
    +str name
    +str description
    +list[str] responsibilities
    +list[str] interfaces
}

class TechStack {
    +list[str] languages
    +list[str] frameworks
    +list[str] databases
    +list[str] infrastructure
    +list[str] tools
}

class Diagrams {
    +str activity
    +str sequence
}

class Finding {
    +FindingSeverity severity
    +str file
    +int line
    +str message
    +str suggestion?
}

class FindingSeverity {
    <<enumeration>>
    CRITICAL
    HIGH
    MEDIUM
    LOW
    INFO
}

class Vulnerability {
    +str id
    +str title
    +Severity severity
    +str file?
    +str description
    +str remediation
}

class ThreatModel {
    +list[Asset] assets
    +list[Threat] threats
    +list[Mitigation] mitigations
}

' State manager
class StateManager {
    +Path base_path
    +get_state(issue_id) WorkflowState?
    +update_state(issue_id, state) void
    +_write_proposal(issue_id, role, proposal) void
    +_read_proposal(issue_id, role) Proposal?
    +_append_history(issue_id, event) void
}

' Workflow executor
class WorkflowExecutor {
    +int issue_id
    +str owner
    +str repo
    +StateManager state_manager
    +GiteaMCPClient mcp_client
    +ClaudeSDKAgentPool agent_pool
    +execute(trigger_role, action) bool
    +_run_architect_phase(state) bool
    +_run_coder_phase(state) bool
    +_run_reviewer_phase(state) bool
    +_run_devops_phase(state) bool
    +_run_security_phase(state) bool
    +_reviewer_coder_interaction(state, proposal, pr) void
    +_security_arch_coder_interaction(state, proposal, pr) void
}

' Agent pool + agents
class ClaudeSDKAgentPool {
    +int issue_id
    +GiteaMCPClient mcp_client
    +Path sandbox_base
    +create_agent(role, mode, working_dir?) Agent
}

class Agent {
    <<interface>>
    +run(context) ExecutionResult
}

class ClaudeSDKAgent {
    +AgentRole role
    +str mode
    +Path working_dir
    +str system_prompt
    +run(context) ExecutionResult
}

' MCP client
class GiteaMCPClient {
    +connect() AsyncContextManager
    +create_or_update_file(params) FileResponse
    +comment_issue(owner, repo, issue, body) void
    +create_pull_request(params) PRResponse
    +get_file_contents(owner, repo, path) str
    +list_pull_requests(owner, repo) list
}

' Relationships
WorkflowState "1" *-- "0..*" PhaseRecord
WorkflowState "1" --> "1" AgentRole
WorkflowState "1" --> "1" WorkflowStatus
WorkflowExecutor "1" --> "1" StateManager
WorkflowExecutor "1" --> "1" GiteaMCPClient
WorkflowExecutor "1" --> "1" ClaudeSDKAgentPool
WorkflowExecutor ..> ArchitectProposal : creates
WorkflowExecutor ..> CoderProposal : creates
WorkflowExecutor ..> ReviewerProposal : creates
WorkflowExecutor ..> DevOpsProposal : creates
WorkflowExecutor ..> SecurityProposal : creates
StateManager "1" --> "1" WorkflowState : manages
StateManager "1" --> "1" ArchitectProposal : writes
StateManager "1" --> "1" CoderProposal : writes
StateManager "1" --> "1" ReviewerProposal : writes
StateManager "1" --> "1" DevOpsProposal : writes
StateManager "1" --> "1" SecurityProposal : writes
ClaudeSDKAgentPool "1" --> "1..*" ClaudeSDKAgent : creates
ClaudeSDKAgent ..|> Agent
GiteaMCPClient ..> WorkflowExecutor : used by
@enduml
```