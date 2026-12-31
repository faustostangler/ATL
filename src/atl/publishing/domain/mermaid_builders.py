"""Repo-agnostic pure Mermaid diagram builders driven by `ZonePolicy`.

Converts immutable `atl.contracts` snapshots, commits, and deltas into valid
Mermaid flowchart, classDiagram, and xychart-beta definitions.
"""

from collections.abc import Sequence

from atl.contracts.ast_types import ClassInfo, ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import CommitRecord


def safe_id(raw: str) -> str:
    """Convert an arbitrary string into a Mermaid-safe identifier."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("safe_id is not implemented yet.")


def safe_flow_label(raw: str) -> str:
    """Escape a label for safe inclusion inside a Mermaid flowchart node."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("safe_flow_label is not implemented yet.")


def safe_class_member(raw: str) -> str:
    """Sanitize a field or method signature for Mermaid classDiagram syntax."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("safe_class_member is not implemented yet.")


def build_strategic_contexts_diagram(
    snapshot: RepoSnapshot,
    zone_policy: ZonePolicy | None = None,
    root_pkg: str = "atl",
) -> str:
    """Render a strategic context-map Mermaid flowchart grouped by zone."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_strategic_contexts_diagram is not implemented yet.")


def build_dependency_graph(snapshot: RepoSnapshot) -> str:
    """Render an internal module dependency Mermaid flowchart."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_dependency_graph is not implemented yet.")


def build_class_diagram(module: ModuleSnapshot, cls: ClassInfo) -> str:
    """Render a Mermaid classDiagram for a single class and its members."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_class_diagram is not implemented yet.")


def build_behavior_call_graph(snapshot: RepoSnapshot) -> str:
    """Render a callable call-and-raise Mermaid flowchart."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_behavior_call_graph is not implemented yet.")


def build_commit_diff_diagram(deltas: Sequence[SymbolDelta]) -> str:
    """Render a Mermaid flowchart summarizing added, modified, and removed symbols."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_commit_diff_diagram is not implemented yet.")


def build_evolution_timeline(commits: Sequence[CommitRecord]) -> str:
    """Render a chronological Mermaid flowchart of commits."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_evolution_timeline is not implemented yet.")


def build_growth_chart(
    commits: Sequence[CommitRecord],
    symbol_counts: Sequence[int],
) -> str:
    """Render a Mermaid xychart-beta chart tracking symbol growth across commits."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_growth_chart is not implemented yet.")


__all__: list[str] = [
    "build_behavior_call_graph",
    "build_class_diagram",
    "build_commit_diff_diagram",
    "build_dependency_graph",
    "build_evolution_timeline",
    "build_growth_chart",
    "build_strategic_contexts_diagram",
    "safe_class_member",
    "safe_flow_label",
    "safe_id",
]
