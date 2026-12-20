"""MCP Tool Permissions Configuration.

Role-based tool filtering configuration for Orchestra agents.
"""

from __future__ import annotations

# Role-based tool permissions for PROPOSE mode
ROLE_TOOLS_PROPOSE: dict[str, list[str]] = {
    "architect": [
        "list_issues",
        "issue_read",
        "list_pull_requests",
        "pull_request_read",
        "get_file_contents",
    ],
    "coder": [
        "list_issues",
        "issue_read",
        "pull_request_read",
        "get_file_contents",
    ],
    "reviewer": [
        "list_pull_requests",
        "pull_request_read",
        "get_file_contents",
    ],
    "devops": [
        "list_pull_requests",
        "pull_request_read",
        "issue_read",
        "get_file_contents",
    ],
    "security": [
        "pull_request_read",
        "get_file_contents",
    ],
}

# Role-based tool permissions for APPLY mode
ROLE_TOOLS_APPLY: dict[str, list[str]] = {
    "architect": [
        "issue_write",
        "pull_request_write",
        "create_or_update_file",
    ],
    "coder": [
        "pull_request_write",
        "pull_request_review_write",
        "create_or_update_file",
        "branch_write",
    ],
    "reviewer": [
        "pull_request_review_write",
    ],
    "devops": [
        "pull_request_write",
        "create_or_update_file",
    ],
    "security": [
        "pull_request_review_write",
    ],
}
