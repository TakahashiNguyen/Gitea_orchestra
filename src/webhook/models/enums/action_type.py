"""Action Type Enum."""

from __future__ import annotations

from enum import StrEnum


class ActionType(StrEnum):
    """Action types for issue/PR events.

    Values:
        CREATED: Resource was created.
        UPDATED: Resource was updated.
        CLOSED: Resource was closed.
        REOPENED: Resource was reopened.
        EDITED: Resource was edited.
        DELETED: Resource was deleted.
        ASSIGNED: Resource was assigned.
        UNASSIGNED: Resource was unassigned.
        LABELED: Label was added.
        UNLABELED: Label was removed.
        SYNCHRONIZE: PR was synchronized (new commits).
        OPENED: PR was opened.
        MERGED: PR was merged.
    """

    CREATED = "created"
    UPDATED = "updated"
    CLOSED = "closed"
    REOPENED = "reopened"
    EDITED = "edited"
    DELETED = "deleted"
    ASSIGNED = "assigned"
    UNASSIGNED = "unassigned"
    LABELED = "labeled"
    UNLABELED = "unlabeled"
    SYNCHRONIZE = "synchronize"
    OPENED = "opened"
    MERGED = "merged"
