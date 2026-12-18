"""Gitea File Model.

Pydantic model for Gitea file data.
"""

from __future__ import annotations

from pydantic import BaseModel


class GiteaFile(BaseModel):
    """Gitea file/content model.

    Attributes:
        name: File name.
        path: File path.
        sha: File SHA.
        size: File size in bytes.
        type: File type (file, dir, symlink, submodule).
        url: API URL.
        html_url: Web URL.
        git_url: Git URL.
        download_url: Download URL (optional).
        content: Base64 encoded content (optional).
        encoding: Content encoding (optional).
    """

    name: str
    path: str
    sha: str
    size: int
    type: str  # file, dir, symlink, submodule
    url: str
    html_url: str
    git_url: str
    download_url: str | None = None
    content: str | None = None  # base64 encoded
    encoding: str | None = None
