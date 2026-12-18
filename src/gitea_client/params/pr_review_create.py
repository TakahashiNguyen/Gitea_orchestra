"""Gitea Create PR Review Parameters.

Data class for Gitea create pull request review operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CreatePRReviewParams:
    """Parameters for creating a pull request review.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        pr_number: Pull request number.
        body: Review body.
        event: Review event (COMMENT, APPROVE, REQUEST_CHANGES).
    """

    owner: str
    repo: str
    pr_number: int
    body: str
    event: str = "COMMENT"
