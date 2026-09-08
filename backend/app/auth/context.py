from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkspaceContext:
    user_id: str
    workspace_id: str
    email: str | None = None
