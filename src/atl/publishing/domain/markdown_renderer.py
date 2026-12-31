"""Repo-agnostic pure Markdown dossier renderers.

All renderers accept `repo_name` and `src_root` explicitly with zero hardcoded
repository names.
"""

from collections.abc import Sequence

from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import CommitRecord


def render_commit_dossier(
    commit: CommitRecord,
    snapshot: RepoSnapshot,
    deltas: Sequence[SymbolDelta],
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
) -> str:
    """Render a dated Markdown dossier documenting one commit and its deltas."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("render_commit_dossier is not implemented yet.")


def render_history_index(
    commits: Sequence[CommitRecord],
    dossier_paths: Sequence[str],
    *,
    repo_name: str = "ATL",
) -> str:
    """Render `history/INDEX.md` linking all chronological commit dossiers."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("render_history_index is not implemented yet.")


def render_latest_atlas(
    snapshot: RepoSnapshot,
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
) -> str:
    """Render `LATEST_ATLAS.md` documenting current repository modules and graphs."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("render_latest_atlas is not implemented yet.")


def render_strategic_overview(
    snapshot: RepoSnapshot,
    commits: Sequence[CommitRecord],
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
) -> str:
    """Render `STRATEGIC_OVERVIEW.md` with context map and evolution timeline."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("render_strategic_overview is not implemented yet.")


def render_master_readme(
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    commit_count: int = 0,
    module_count: int = 0,
) -> str:
    """Render master `README.md` indexing all generated Atlas artifacts."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("render_master_readme is not implemented yet.")


__all__: list[str] = [
    "render_commit_dossier",
    "render_history_index",
    "render_latest_atlas",
    "render_master_readme",
    "render_strategic_overview",
]
