"""Gitea Label Model."""

from __future__ import annotations

from pydantic import BaseModel


class Label(BaseModel):
    """Gitea label model.

    Attributes:
        id: Unique label ID.
        name: Label name.
        color: Label color (hex).
        description: Label description (optional).
    """

    id: int
    name: str
    color: str
    description: str | None = None
