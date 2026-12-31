"""Repo-agnostic pure Markdown dossier renderers.

All renderers accept `repo_name` and `src_root` explicitly with zero hardcoded
repository names.
"""

from collections.abc import Sequence

from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import CommitRecord
from atl.publishing.domain.mermaid_builders import (
    build_behavior_call_graph,
    build_commit_diff_diagram,
    build_dependency_graph,
    build_evolution_timeline,
    build_growth_chart,
    build_strategic_contexts_diagram,
)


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
    refs = ", ".join(commit.refs) if commit.refs else "none"
    diff_mermaid = build_commit_diff_diagram(deltas)
    context_mermaid = build_strategic_contexts_diagram(
        snapshot,
        zone_policy=zone_policy,
        root_pkg=root_pkg,
    )
    delta_lines = [
        f"- **{d.change}** `{d.kind}` `{d.module}.{d.symbol}` {d.summary}".rstrip() for d in deltas
    ] or ["- No symbol changes recorded."]
    return "\n".join(
        [
            f"# {repo_name} Commit Dossier: `{commit.short_sha}`",
            "",
            f"- **Subject:** {commit.subject}",
            f"- **Author:** {commit.author}",
            f"- **Date:** {commit.iso_date}",
            f"- **Refs:** {refs}",
            f"- **Source Root:** `{src_root}`",
            "",
            "## Symbol Deltas",
            "",
            *delta_lines,
            "",
            "```mermaid",
            diff_mermaid,
            "```",
            "",
            "## Context Topology",
            "",
            "```mermaid",
            context_mermaid,
            "```",
            "",
        ]
    )


def render_history_index(
    commits: Sequence[CommitRecord],
    dossier_paths: Sequence[str],
    *,
    repo_name: str = "ATL",
) -> str:
    """Render `history/INDEX.md` linking all chronological commit dossiers."""
    rows = [
        f"| `{commit.short_sha}` | {commit.iso_date} | {commit.subject} | [{path}](./{path}) |"
        for commit, path in zip(commits, dossier_paths, strict=False)
    ]
    return "\n".join(
        [
            f"# {repo_name} Architecture History Index",
            "",
            "| Commit | Date | Subject | Dossier |",
            "| :--- | :--- | :--- | :--- |",
            *rows,
            "",
        ]
    )


def render_latest_atlas(
    snapshot: RepoSnapshot,
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
) -> str:
    """Render `LATEST_ATLAS.md` documenting current repository modules and graphs."""
    mod_lines = [
        f"- `{mod.module}` (`{mod.path}`, context `{mod.context}`, layer `{mod.layer}`)"
        for mod in sorted(snapshot.modules, key=lambda m: m.module)
    ] or ["- No modules indexed."]
    return "\n".join(
        [
            f"# {repo_name} Latest Atlas",
            "",
            f"Revision: `{snapshot.rev}` · Source root: `{src_root}`",
            "",
            "## Context Map",
            "",
            "```mermaid",
            build_strategic_contexts_diagram(
                snapshot,
                zone_policy=zone_policy,
                root_pkg=root_pkg,
            ),
            "```",
            "",
            "## Module Dependency Graph",
            "",
            "```mermaid",
            build_dependency_graph(snapshot),
            "```",
            "",
            "## Call and Raise Graph",
            "",
            "```mermaid",
            build_behavior_call_graph(snapshot),
            "```",
            "",
            "## Modules",
            "",
            *mod_lines,
            "",
        ]
    )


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
    symbol_count = sum(
        len(m.classes) + len(m.functions) + len(m.type_aliases) for m in snapshot.modules
    )
    counts = [symbol_count for _ in commits]
    return "\n".join(
        [
            f"# {repo_name} Strategic Overview",
            "",
            f"Source root: `{src_root}` · Modules: `{len(snapshot.modules)}` "
            f"· Commits: `{len(commits)}`",
            "",
            "## Context Map",
            "",
            "```mermaid",
            build_strategic_contexts_diagram(
                snapshot,
                zone_policy=zone_policy,
                root_pkg=root_pkg,
            ),
            "```",
            "",
            "## Evolution Timeline",
            "",
            "```mermaid",
            build_evolution_timeline(commits),
            "```",
            "",
            "## Symbol Growth",
            "",
            "```mermaid",
            build_growth_chart(commits, counts),
            "```",
            "",
        ]
    )


def render_master_readme(
    *,
    repo_name: str = "ATL",
    src_root: str = "src",
    commit_count: int = 0,
    module_count: int = 0,
) -> str:
    """Render master `README.md` indexing all generated Atlas artifacts."""
    return "\n".join(
        [
            f"# {repo_name} Code Atlas",
            "",
            f"Generated documentation for `{src_root}` "
            f"({commit_count} commits, {module_count} modules).",
            "",
            "## Artifacts",
            "",
            "- [Interactive 5-Axis Cockpit](./atlas.html)",
            "- [Strategic Overview](./STRATEGIC_OVERVIEW.md)",
            "- [Latest Atlas](./LATEST_ATLAS.md)",
            "- [Commit History Index](./history/INDEX.md)",
            "",
        ]
    )


__all__: list[str] = [
    "render_commit_dossier",
    "render_history_index",
    "render_latest_atlas",
    "render_master_readme",
    "render_strategic_overview",
]
