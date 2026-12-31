"""Composition Root and user-facing entry points for ATL."""

from atl.presentation.composition import AtlasOrchestrator, RepoLayout, detect_repo_layout

__all__: list[str] = ["AtlasOrchestrator", "RepoLayout", "detect_repo_layout"]
