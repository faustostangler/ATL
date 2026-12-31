"""Repo-agnostic pure Mermaid diagram builders driven by `ZonePolicy`.

Converts immutable `atl.contracts` snapshots, commits, and deltas into valid
Mermaid flowchart, classDiagram, and xychart-beta definitions.
"""

import re
from collections.abc import Sequence

from atl.contracts.ast_types import ClassInfo, ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import CommitRecord

_NON_IDENT_RE = re.compile(r"[^A-Za-z0-9_]+")


def safe_id(raw: str) -> str:
    """Convert an arbitrary string into a Mermaid-safe identifier."""
    cleaned = _NON_IDENT_RE.sub("_", raw).strip("_")
    return cleaned or "node"


def safe_flow_label(raw: str) -> str:
    """Escape a label for safe inclusion inside a Mermaid flowchart node."""
    return (
        raw.replace("\r", " ")
        .replace("\n", " ")
        .replace('"', "'")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def safe_class_member(raw: str) -> str:
    """Sanitize a field or method signature for Mermaid classDiagram syntax."""
    return (
        raw.replace("\r", " ")
        .replace("\n", " ")
        .replace("{", "(")
        .replace("}", ")")
        .replace('"', "'")
    )


def build_strategic_contexts_diagram(
    snapshot: RepoSnapshot,
    zone_policy: ZonePolicy | None = None,
    root_pkg: str = "atl",
) -> str:
    """Render a strategic context-map Mermaid flowchart grouped by zone."""
    policy = zone_policy or ZonePolicy.default_hexagonal(root_pkg)
    by_zone: dict[str, set[str]] = {}
    mod_by_name = {mod.module: mod for mod in snapshot.modules}

    for mod in snapshot.modules:
        ctx = mod.context or mod.module.split(".", 1)[0]
        zone = policy.classify_zone(f"{root_pkg}.{ctx}")
        by_zone.setdefault(zone, set()).add(ctx)

    lines: list[str] = ["flowchart LR"]
    for zone in sorted(by_zone):
        lines.append(f'    subgraph {safe_id(zone)}["{safe_flow_label(zone)}"]')
        for ctx in sorted(by_zone[zone]):
            lines.append(f'        ctx_{safe_id(ctx)}["{safe_flow_label(ctx)}"]')
        lines.append("    end")

    edges: set[tuple[str, str]] = set()
    for mod in snapshot.modules:
        src_ctx = mod.context or mod.module.split(".", 1)[0]
        for imp in mod.internal_imports:
            target_mod = mod_by_name.get(imp)
            if target_mod is None:
                continue
            dst_ctx = target_mod.context or target_mod.module.split(".", 1)[0]
            if src_ctx != dst_ctx:
                edges.add((src_ctx, dst_ctx))

    for src_ctx, dst_ctx in sorted(edges):
        lines.append(f"    ctx_{safe_id(src_ctx)} --> ctx_{safe_id(dst_ctx)}")
    return "\n".join(lines)


def build_dependency_graph(snapshot: RepoSnapshot) -> str:
    """Render an internal module dependency Mermaid flowchart."""
    mod_names = {mod.module for mod in snapshot.modules}
    lines: list[str] = ["flowchart LR"]
    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        lines.append(f'    mod_{safe_id(mod.module)}["{safe_flow_label(mod.module)}"]')

    edges: set[tuple[str, str]] = set()
    for mod in snapshot.modules:
        for imp in mod.internal_imports:
            if imp in mod_names and imp != mod.module:
                edges.add((mod.module, imp))

    for src, dst in sorted(edges):
        lines.append(f"    mod_{safe_id(src)} --> mod_{safe_id(dst)}")
    return "\n".join(lines)


def build_class_diagram(module: ModuleSnapshot, cls: ClassInfo) -> str:
    """Render a Mermaid classDiagram for a single class and its members."""
    cls_id = safe_id(cls.name)
    lines: list[str] = ["classDiagram", f"    class {cls_id} {{"]
    for field in cls.fields:
        annotation = f": {field.type_annotation}" if field.type_annotation else ""
        lines.append(f"        +{safe_class_member(field.name + annotation)}")
    for method in cls.methods:
        lines.append(f"        +{safe_class_member(method.signature)}")
    lines.append("    }")

    for base in cls.bases:
        base_id = safe_id(base.split("[", 1)[0].split(".")[-1])
        if base_id != cls_id:
            lines.append(f"    {base_id} <|-- {cls_id}")

    for field_name, target in cls.compositions:
        target_id = safe_id(target.split(".")[-1])
        if target_id != cls_id:
            lines.append(f"    {cls_id} *-- {target_id} : {safe_flow_label(field_name)}")
    del module
    return "\n".join(lines)


def build_behavior_call_graph(snapshot: RepoSnapshot) -> str:
    """Render a callable call-and-raise Mermaid flowchart."""
    lines: list[str] = ["flowchart LR"]
    edges: set[tuple[str, str, str]] = set()
    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        callables = [*mod.functions]
        for cls in mod.classes:
            callables.extend(cls.methods)
        for fn in callables:
            qname = fn.qualified_name or fn.name
            src_label = f"{mod.module}.{qname}"
            for call in fn.calls:
                edges.add((src_label, call, "calls"))
            for exc in fn.raises:
                edges.add((src_label, exc.split("(", 1)[0].strip(), "raises"))

    for src, dst, kind in sorted(edges):
        if kind == "raises":
            lines.append(
                f'    {safe_id(src)}["{safe_flow_label(src)}"] -. raises .-> '
                f'{safe_id(dst)}["{safe_flow_label(dst)}"]'
            )
        else:
            lines.append(
                f'    {safe_id(src)}["{safe_flow_label(src)}"] --> '
                f'{safe_id(dst)}["{safe_flow_label(dst)}"]'
            )
    return "\n".join(lines)


def build_commit_diff_diagram(deltas: Sequence[SymbolDelta]) -> str:
    """Render a Mermaid flowchart summarizing added, modified, and removed symbols."""
    lines: list[str] = ["flowchart TB"]
    for delta in deltas:
        node_id = safe_id(f"{delta.change}_{delta.module}_{delta.symbol}")
        label = safe_flow_label(f"{delta.change}: {delta.kind} {delta.symbol}")
        lines.append(f'    {node_id}["{label}"]')
    return "\n".join(lines)


def build_evolution_timeline(commits: Sequence[CommitRecord]) -> str:
    """Render a chronological Mermaid flowchart of commits."""
    lines: list[str] = ["flowchart LR"]
    for idx, commit in enumerate(commits):
        node_id = f"c_{safe_id(commit.short_sha)}"
        label = safe_flow_label(f"{commit.short_sha} {commit.subject[:40]}")
        lines.append(f'    {node_id}["{label}"]')
        if idx > 0:
            prev_id = f"c_{safe_id(commits[idx - 1].short_sha)}"
            lines.append(f"    {prev_id} --> {node_id}")
    return "\n".join(lines)


def build_growth_chart(
    commits: Sequence[CommitRecord],
    symbol_counts: Sequence[int],
) -> str:
    """Render a Mermaid xychart-beta chart tracking symbol growth across commits."""
    labels = ", ".join(f'"{safe_flow_label(c.short_sha)}"' for c in commits)
    values = ", ".join(str(count) for count in symbol_counts)
    max_val = max(symbol_counts, default=1)
    return "\n".join(
        [
            "xychart-beta",
            '    title "Symbol Growth Across Commits"',
            f"    x-axis [{labels}]",
            f'    y-axis "Symbols" 0 --> {max(1, max_val)}',
            f"    line [{values}]",
        ]
    )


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
