"""MCP Tool Permissions Configuration.

Role-based tool filtering configuration for Orchestra agents.
"""

from __future__ import annotations

# Role-based tool permissions for PROPOSE mode
ROLE_TOOLS_PROPOSE: dict[str, list[str]] = {
    "architect": [
        "list_issues",
        "get_issue",
        "list_pull_requests",
        "get_pull_request",
        "get_file_contents",
        "get_repository_tree",
    ],
    "coder": [
        "list_issues",
        "get_issue",
        "get_pull_request",
        "get_file_contents",
        "get_repository_tree",
    ],
    "reviewer": [
        "list_pull_requests",
        "get_pull_request",
        "get_review",
        "get_review_comments",
        "get_file_contents",
    ],
    "devops": [
        "list_pull_requests",
        "get_pull_request",
        "get_file_contents",
        "get_repository_tree",
    ],
    "security": [
        "get_pull_request",
        "get_review_comments",
        "get_files",
        "get_file_contents",
        "get_repository_tree",
    ],
}

# Role-based tool permissions for APPLY mode
ROLE_TOOLS_APPLY: dict[str, list[str]] = {
    "architect": [
        "issue_write",  # create design issue
        "pull_request_write",  # create design PR
        "create_or_update_file",  # write to docs/
    ],
    "coder": [
        "pull_request_write",  # create/update feature PR
        "pull_request_review_write",  # dismiss review
        "create_or_update_file",  # write code files
    ],
    "reviewer": [
        "pull_request_review_write",  # create/submit review
    ],
    "devops": [
        "pull_request_write",  # merge, update_branch
        "create_or_update_file",  # write to .github/workflows/, k8s/
    ],
    "security": [
        "pull_request_review_write",  # create/submit security review
    ],
}
