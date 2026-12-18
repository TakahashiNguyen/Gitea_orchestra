"""Gitea Event Type Enum."""

from __future__ import annotations

from enum import StrEnum


class GiteaEventType(StrEnum):
    """Gitea webhook event types.

    Values:
        ISSUE_COMMENT: Comment on an issue.
        PULL_REQUEST_COMMENT: Comment on a pull request.
        ISSUES: Issue lifecycle events.
        PULL_REQUEST: Pull request lifecycle events.
        PUSH: Push events.
        REPOSITORY: Repository lifecycle events.
        RELEASE: Release events.
    """

    ISSUE_COMMENT = "issue_comment"
    PULL_REQUEST_COMMENT = "pull_request_comment"
    ISSUES = "issues"
    PULL_REQUEST = "pull_request"
    PUSH = "push"
    REPOSITORY = "repository"
    RELEASE = "release"
