# Orchestra State Machine - Multi-Role Agent Workflow

```mermaid
stateDiagram-v2
    [*] --> ISSUE_CREATED: Webhook issue_comment / pull_request

    %% --- INITIALIZATION ---
    ISSUE_CREATED --> IDEMPOTENCY_CHECK: Kiểm tra idempotency key
    IDEMPOTENCY_CHECK --> DUPLICATE_DETECTED: Đã xử lý
    IDEMPOTENCY_CHECK --> ACQUIRE_LOCK: Mới
    DUPLICATE_DETECTED --> [*]: Bỏ qua (log)
    
    ACQUIRE_LOCK --> LOCK_ACQUIRED: Thành công
    ACQUIRE_LOCK --> LOCK_FAILED: Thất bại (retry/backoff)
    LOCK_FAILED --> ACQUIRE_LOCK: Retry với exponential backoff
    
    LOCK_ACQUIRED --> INIT_STATE: Tạo .agent-workflow/<issue_id>/
    INIT_STATE --> ARCHITECT_PROPOSE: Khởi động Architect

    %% --- ARCHITECT PHASE ---
    state ARCHITECT_PROPOSE {
        [*] --> READ_CONTEXT: Đọc issue, repo context
        READ_CONTEXT --> ANALYZE: Phân tích yêu cầu
        ANALYZE --> GENERATE_PROPOSAL: Tạo architecture proposal
        GENERATE_PROPOSAL --> WRITE_DOCS: Ghi docs/architecture/, docs/usecase/ (consolidated)
        WRITE_DOCS --> GENERATE_DIAGRAMS: Tạo activity & sequence diagrams
        GENERATE_DIAGRAMS --> CREATE_DESIGN_PR: Tạo PR thiết kế (nếu cần)
        CREATE_DESIGN_PR --> GUARDRAIL_ARCH: Validate cấu trúc, tech choices
    }
    
    GUARDRAIL_ARCH --> ARCH_HUMAN_REVIEW: Cần human approval? (YES - configurable)
    ARCH_HUMAN_REVIEW --> ARCH_APPROVED: Approve
    ARCH_HUMAN_REVIEW --> ARCH_REJECTED: Request changes
    ARCH_REJECTED --> GENERATE_PROPOSAL: Loop back
    ARCH_APPROVED --> ARCHITECT_DONE

    %% --- CODER PHASE ---
    ARCHITECT_DONE --> CODER_PROPOSE: Khởi động Coder
    state CODER_PROPOSE {
        [*] --> READ_ARCH: Đọc architect proposal
        READ_ARCH --> PLAN_IMPLEMENT: Tạo implementation plan
        PLAN_IMPLEMENT --> CLONE_REPO_SANDBOX: Clone repo vào sandbox workspace
        CLONE_REPO_SANDBOX --> CREATE_FEATURE_BRANCH: Tạo branch feature/issue-<id>
        CREATE_FEATURE_BRANCH --> WRITE_CODE: Implement code (claude cli trong sandbox)
        WRITE_CODE --> RUN_TESTS: Chạy test, lint, type-check
        RUN_TESTS --> CREATE_PR: Tạo PR vào develop
    }
    
    CREATE_PR --> GUARDRAIL_CODE: Validate compile, test pass, lint clean
    GUARDRAIL_CODE --> CODE_HUMAN_REVIEW: Cần human approval? (YES - configurable)
    CODE_HUMAN_REVIEW --> CODE_APPROVED: Approve
    CODE_HUMAN_REVIEW --> CODE_REJECTED: Request changes
    CODE_REJECTED --> PLAN_IMPLEMENT: Loop back
    CODE_APPROVED --> CODER_DONE

    %% --- REVIEWER PHASE (no human approval gate) ---
    CODER_DONE --> REVIEWER_PROPOSE: Khởi động Reviewer
    state REVIEWER_PROPOSE {
        [*] --> FETCH_PR: Lấy PR diff
        FETCH_PR --> RUN_REVIEW: Code review (quality, security, perf)
        RUN_REVIEW --> WRITE_FINDINGS: Ghi findings vào .agent-workflow/
        WRITE_FINDINGS --> POST_REVIEW: Đăng review comment trên PR
        POST_REVIEW --> INTERACT_CODER: Tương tác trực tiếp với Coder sửa findings
    }
    
    INTERACT_CODER --> FINDINGS_FIXED: Findings đã fix?
    FINDINGS_FIXED --> REVIEWER_DONE: Yes
    FINDINGS_FIXED --> RUN_REVIEW: No - re-review

    %% --- DEVOPS PHASE ---
    REVIEWER_DONE --> DEVOPS_PROPOSE: Khởi động DevOps
    state DEVOPS_PROPOSE {
        [*] --> ANALYZE_DEPLOY: Phân tích deployment needs
        ANALYZE_DEPLOY --> GENERATE_CI: Tạo/update CI pipeline
        GENERATE_CI --> GENERATE_K8S: Tạo K8s manifests (nếu cần)
        GENERATE_K8S --> UPDATE_DEPLOY_CONFIG: Cập nhật deploy config
    }
    
    UPDATE_DEPLOY_CONFIG --> GUARDRAIL_DEVOPS: Config valid, secrets ok?
    GUARDRAIL_DEVOPS --> DEVOPS_HUMAN_REVIEW: Cần human approval? (YES - configurable)
    DEVOPS_HUMAN_REVIEW --> DEVOPS_APPROVED: Approve
    DEVOPS_HUMAN_REVIEW --> DEVOPS_REJECTED: Request changes
    DEVOPS_REJECTED --> ANALYZE_DEPLOY: Loop back
    DEVOPS_APPROVED --> DEVOPS_DONE

    %% --- SECURITY PHASE (no human approval gate) ---
    DEVOPS_DONE --> SECURITY_PROPOSE: Khởi động Security
    state SECURITY_PROPOSE {
        [*] --> SCAN_CODE: Quét vulnerability, secrets
        SCAN_CODE --> SCAN_DEPS: Quét dependencies
        SCAN_DEPS --> THREAT_MODEL: Threat modeling
        THREAT_MODEL --> WRITE_FINDINGS: Ghi security findings
        WRITE_FINDINGS --> POST_SECURITY_REVIEW: Đăng security review
        POST_SECURITY_REVIEW --> INTERACT_ARCH_CODER: Tương tác trực tiếp với Architect/Coder sửa findings
    }
    
    INTERACT_ARCH_CODER --> SEC_FINDINGS_FIXED: Findings đã fix?
    SEC_FINDINGS_FIXED --> SECURITY_DONE: Yes
    SEC_FINDINGS_FIXED --> SCAN_CODE: No - re-scan

    %% --- COMPLETION ---
    SECURITY_DONE --> READY_TO_MERGE: Tất cả gate passed
    READY_TO_MERGE --> WAIT_USER_MERGE: Chờ user tạo PR develop→main
    WAIT_USER_MERGE --> USER_MERGED: User gộp develop→main
    USER_MERGED --> CLEANUP_SANDBOX: Xóa sandbox workspace
    CLEANUP_SANDBOX --> CLEANUP_LOCKS: Dọn dẹp locks, archive state
    CLEANUP_LOCKS --> [*]: Hoàn tất

    %% --- FAILURE PATHS ---
    GUARDRAIL_ARCH --> FAILURE: Validation fail (no human override)
    GUARDRAIL_CODE --> FAILURE
    GUARDRAIL_DEVOPS --> FAILURE
    FAILURE --> ROLLBACK_STATE: Rollback .agent-workflow state
    ROLLBACK_STATE --> NOTIFY_USER: Thông báo user qua comment
    NOTIFY_USER --> [*]

    %% Styling
    classDef waiting fill:#e8f5e9,stroke:#2e7d32;
    classDef running fill:#fff3e0,stroke:#ef6c00;
    classDef human fill:#e3f2fd,stroke:#1565c0;
    classDef guard fill:#fce4ec,stroke:#c2185b;
    classDef success fill:#c8e6c9,stroke:#2e7d32;
    classDef fail fill:#ffcdd2,stroke:#c62828;
    classDef nohuman fill:#e8eaf6,stroke:#3f51b5;

    class ISSUE_CREATED,IDEA_IDEMPOTENCY_CHECK,ACQUIRE_LOCK,INIT_STATE waiting;
    class ARCHITECT_PROPOSE,CODER_PROPOSE,REVIEWER_PROPOSE,DEVOPS_PROPOSE,SECURITY_PROPOSE running;
    class ARCH_HUMAN_REVIEW,CODE_HUMAN_REVIEW,DEVOPS_HUMAN_REVIEW human;
    class GUARDRAIL_ARCH,GUARDRAIL_CODE,GUARDRAIL_DEVOPS guard;
    class ARCHITECT_DONE,CODER_DONE,REVIEWER_DONE,DEVOPS_DONE,SECURITY_DONE,READY_TO_MERGE,USER_MERGED,CLEANUP_SANDBOX,CLEANUP_LOCKS success;
    class DUPLICATE_DETECTED,LOCK_FAILED,FAILURE,ROLLBACK_STATE,NOTIFY_USER fail;
    class REVIEWER_PROPOSE,SECURITY_PROPOSE,INTERACT_CODER,INTERACT_ARCH_CODER,FINDINGS_FIXED,SEC_FINDINGS_FIXED nohuman;
```

---

## Cấu trúc docs (Consolidated - Q6)

```
docs/
├── architecture/
│   ├── overview.md           # Tổng quan kiến trúc (cập nhật liên tục)
│   ├── decisions.md          # ADR (Architecture Decision Records) - append only
│   ├── components.md         # Component diagram + mô tả
│   ├── data-flow.md          # Data flow diagram
│   ├── tech-stack.md         # Lựa chọn công nghệ
│   ├── activity-diagram.md   # Activity diagram (Mermaid)
│   └── sequence-diagram.md   # Sequence diagram (Mermaid)
├── usecase/
│   ├── actors.md             # Actors & use cases
│   ├── scenarios.md          # Use case scenarios
│   └── acceptance.md         # Acceptance criteria
└── adr/
    └── <short-title>.md      # Individual ADR files (append only)
```

---

## Idempotency Key (Q7)
```
key = hash(issue_id + comment_id + trigger_command)
```

---

## File-based Lock (Q8)
```
.agent-workflow/<issue_id>/locks/<role>.lock
Content: { "holder_role": "architect", "acquired_at": "ISO8601", "expires_at": "ISO8601", "pid": 12345 }
```

---

## Human Approval Config (Q10)
| Role | Require Human Approval |
|------|------------------------|
| Architect | **YES** |
| Coder | **YES** |
| Reviewer | NO (direct interaction with Coder) |
| DevOps | **YES** |
| Security | NO (direct interaction with Architect/Coder) |

---

## Sandbox Workspace (Q12)
```
/tmp/orchestra-sandbox/<issue_id>/
├── repo/                 # Cloned repo (shallow clone)
├── .claude/              # Claude config for this session
├── workspace/            # Working directory for code generation
└── .agent-workflow/      # Symlink to main .agent-workflow/<issue_id>/
```
**Lifecycle**: Created at CODER_PROPOSE start → Deleted at CLEANUP_SANDBOX after issue closed/merged