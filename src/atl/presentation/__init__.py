"""Composition Root and user-facing entry points for ATL.

Responsibility:
    Wire bounded context adapters together and expose CLI, server, and workspace
    orchestration entry points for generating and serving Code Atlas cockpits.

Start here if:
    You are running `atl`, tracing end-to-end orchestration, or debugging local
    workspace project discovery and serving.

Entry points:
    - `atl.presentation.composition.AtlasOrchestrator`
    - `atl.presentation.composition.detect_repo_layout`
    - `atl.presentation.workspace_service.WorkspaceProjectService`
    - `atl.presentation.workspace_service.discover_git_repositories`

Inputs:
    Repository paths, remote Git URLs, CLI arguments, and `AtlasSettings` values.

Outputs:
    Orchestrated Atlas builds, served loopback HTTP workspace endpoints, and
    static cockpit output directories.

Non-responsibilities:
    Does not implement AST parsing rules, Tarjan cycle detection, or Markdown
    dossier formatting directly.

See also:
    - ADR-0008
    - ADR-0013
    - SPEC-0013
"""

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
