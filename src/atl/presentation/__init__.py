"""Composition Root and user-facing entry points for ATL."""

from atl.presentation.composition import AtlasOrchestrator, RepoLayout, detect_repo_layout
from atl.presentation.workspace_service import (
    WorkspaceProjectService,
    discover_git_repositories,
)

__all__: list[str] = [
    "AtlasOrchestrator",
    "RepoLayout",
    "WorkspaceProjectService",
    "detect_repo_layout",
    "discover_git_repositories",
]
