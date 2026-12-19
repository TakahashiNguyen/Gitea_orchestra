"""Hardcoded operational constants for Orchestra.

This module contains ALL operational constants as plain Python constants (NO Pydantic Settings).
Secrets (GITEA_WEBHOOK_SECRET, tokens, API keys) MUST be read from environment/config at runtime —
NEVER hardcoded here, never in system prompts, never passed into gVisor sandbox.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

# =============================================================================
# USER ACCESS CONTROL
# =============================================================================
# TODO: Replace with actual Gitea usernames allowed to trigger /orchestra commands
ALLOWED_USERS: tuple[str, ...] = (
    # "username1",
    # "username2",
)

# Bot usernames for anti-loop detection (events from these users are ignored)
BOT_USERNAMES: tuple[str, ...] = ("gitea-orchestra-bot",)

# =============================================================================
# HUMAN APPROVAL GATES (per role)
# =============================================================================
# True = workflow pauses for human approval on Issue before proceeding
# False = role runs autonomously (Reviewer, Security)
REQUIRE_APPROVAL: dict[str, bool] = {
    "architect": True,
    "coder": True,
    "devops": True,
    "reviewer": False,
    "security": False,
}


# =============================================================================
# PATHS
# =============================================================================
SANDBOX_BASE_PATH = Path(tempfile.gettempdir()) / "orchestra-sandbox"
SANDBOX_TTL_DAYS = 7
STATE_PATH = Path(".agent-workflow")
DOCS_PATH = Path("docs")
CLAUDE_PROMPTS_PATH = Path(".claude/prompts")

# =============================================================================
# CONCURRENCY & TIMEOUTS
# =============================================================================
MAX_CONCURRENT_JOBS = 3
JOB_TIMEOUT_SECONDS = 1800  # 30 minutes per job
MAX_FEEDBACK_LOOPS = 3  # Cap Reviewer/Security <-> Architect/Coder loops

# =============================================================================
# SLASH COMMAND PARSER
# =============================================================================
# Pattern: /orchestra <role> <action> [args...]
# Supports role-specific actions + global approve/reject/status/cancel
SLASH_COMMAND_PATTERN = (
    r"^/orchestra\s+(architect|coder|reviewer|devops|security)\s+([\w-]+)(?:\s+(.*))?$"
)

# Valid actions per role
VALID_ACTIONS: dict[str, tuple[str, ...]] = {
    "architect": ("analyze", "propose", "revise"),
    "coder": ("implement", "plan", "fix"),
    "reviewer": ("review", "approve", "request-changes"),
    "devops": ("deploy", "pipeline", "config"),
    "security": ("scan", "audit", "threat-model"),
    # Global actions (target role is first arg)
    "global": ("approve", "reject", "status", "cancel", "cleanup"),
}

# =============================================================================
# GITEA MCP TOOL PERMISSIONS (Least Privilege)
# =============================================================================
# Propose mode: read-only tools
MCP_TOOLS_PROPOSE: dict[str, tuple[str, ...]] = {
    "architect": (
        "list_issues",
        "get_issue",
        "list_pull_requests",
        "get_pull_request",
        "get_file_contents",
        "get_repository_tree",
    ),
    "coder": (
        "list_issues",
        "get_issue",
        "get_pull_request",
        "get_file_contents",
        "get_repository_tree",
    ),
    "reviewer": (
        "list_pull_requests",
        "get_pull_request",
        "get_review",
        "get_review_comments",
        "get_file_contents",
    ),
    "devops": (
        "list_pull_requests",
        "get_pull_request",
        "get_issue",
        "get_file_contents",
        "get_repository_tree",
    ),
    "security": (
        "get_pull_request",
        "get_review_comments",
        "get_files",
        "get_file_contents",
        "get_repository_tree",
    ),
}

# Apply mode: write tools (strictly scoped)
MCP_TOOLS_APPLY: dict[str, tuple[str, ...]] = {
    "architect": (
        "issue_write",  # Comment on issue only (not create new)
        "pull_request_write",  # Create design PR -> develop
        "create_or_update_file",  # Write to docs/ only
    ),
    "coder": (
        "pull_request_write",  # Create/update feature PR -> develop
        "pull_request_review_write",  # Dismiss review (NOT merge)
        "create_or_update_file",  # Write code files in feature branch
    ),
    "reviewer": (
        "pull_request_review_write",  # Create/submit review on PR
    ),
    "devops": (
        "pull_request_write",  # Create/update PR -> develop (NOT merge)
        "create_or_update_file",  # Write CI/CD, K8s, Dockerfile in feature branch
    ),
    "security": (
        "pull_request_review_write",  # Create/submit security review on PR
    ),
}

# =============================================================================
# FORBIDDEN OPERATIONS (all roles)
# =============================================================================
# These operations are HARD-BLOCKED at the Python wrapper level
# regardless of what MCP server exposes
FORBIDDEN_TOOLS: tuple[str, ...] = (
    "create_issue",  # No role may create new issues
    "delete_issue",  # No role may delete issues
    "close_issue",  # No role may close issues
    "merge_pull_request",  # No role may merge PRs
    "dismiss_review",  # No role may dismiss reviews (except coder for own PR)
    "delete_branch",  # No role may delete branches
    "delete_repository",  # No role may delete repos
    "admin_*",  # No admin operations
)

# =============================================================================
# SECRET REDACTION PATTERNS
# =============================================================================
# Patterns to redact before writing to .agent-workflow/ or posting to Gitea
SECRET_PATTERNS: tuple[str, ...] = (
    r"(?i)(api[_-]?key|apikey)\s*[:=]\s*[\"']?([a-zA-Z0-9_\-]{20,})[\"']?",
    r"(?i)(secret[_-]?key|secretkey)\s*[:=]\s*[\"']?([a-zA-Z0-9_\-]{20,})[\"']?",
    r"(?i)(access[_-]?token|accesstoken)\s*[:=]\s*[\"']?([a-zA-Z0-9_\-]{20,})[\"']?",
    r"(?i)(auth[_-]?token|authtoken)\s*[:=]\s*[\"']?([a-zA-Z0-9_\-]{20,})[\"']?",
    r"(?i)(bearer\s+)([a-zA-Z0-9_\-]{20,})",
    r"(?i)(password|passwd)\s*[:=]\s*[\"']?([^\"'\s]{8,})[\"']?",
    r"(?i)(private[_-]?key|privatekey)\s*[:=]\s*[\"']?([^\"'\s]{20,})[\"']?",
    r"sk-[a-zA-Z0-9]{32,}",  # OpenAI/Anthropic style keys
    r"gh[pousr]_[a-zA-Z0-9]{36,}",  # GitHub tokens
    r"glpat-[a-zA-Z0-9]{20,}",  # GitLab tokens
    r"xox[baprs]-[a-zA-Z0-9-]{10,}",  # Slack tokens
)

# =============================================================================
# STATE FILE NAMES
# =============================================================================
STATE_FILE = "state.json"
LOCKS_DIR = "locks"
PROPOSALS_DIR = "proposals"
HISTORY_DIR = "history"
CONTEXT_FILE = "context.md"

PROPOSAL_FILES: dict[str, str] = {
    "architect": "architect.json",
    "coder": "coder.json",
    "reviewer": "reviewer.json",
    "devops": "devops.json",
    "security": "security.json",
}

# =============================================================================
# WEBHOOK EVENT FILTER
# =============================================================================
# Only process these event types
ALLOWED_WEBHOOK_EVENTS: tuple[str, ...] = ("issue_comment", "pull_request")
ALLOWED_ISSUE_COMMENT_ACTIONS: tuple[str, ...] = ("created",)
ALLOWED_PR_ACTIONS: tuple[str, ...] = ("merged",)  # develop -> main triggers cleanup

# =============================================================================
# SANDBOX STRUCTURE
# =============================================================================
# /tmp/orchestra-sandbox/<repo_name>/<issue_id>/
# ├── repo/              # Shallow clone of develop branch
# ├── workspace/         # Symlink -> repo/
# ├── .agent-workflow/   # Symlink/mount -> .agent-workflow/<issue_id>/
# └── .claude/           # Minimal claude CLI config (NO tokens)

# =============================================================================
# ROLE ORDER (sequential workflow)
# =============================================================================
ROLE_SEQUENCE: tuple[str, ...] = (
    "architect",
    "coder",
    "reviewer",
    "devops",
    "security",
)

# Roles that require human approval (sequential, blocking)
APPROVAL_ROLES: tuple[str, ...] = ("architect", "coder", "devops")

# Roles that run autonomously with direct feedback loops
AUTONOMOUS_ROLES: tuple[str, ...] = ("reviewer", "security")

# Roles that can receive feedback from autonomous roles
FEEDBACK_TARGETS: dict[str, tuple[str, ...]] = {
    "reviewer": ("coder",),
    "security": ("architect", "coder", "devops"),
}
