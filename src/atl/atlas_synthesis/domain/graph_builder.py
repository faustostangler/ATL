"""Architectural edge graph builder and bounded source snippet slicer.

Pure Functional Core helpers emitting `atlas.js`-compatible edge dictionaries
and line-capped source snippets.
"""

from atl.contracts.ast_types import RepoSnapshot


def build_edges(snapshot: RepoSnapshot) -> dict[str, list[dict[str, str]]]:
    """Compute sorted deduplicated architectural edges for a repository snapshot."""

    # Index known modules, classes, and callables across the snapshot.
    modules_by_name = {mod.module: mod for mod in snapshot.modules}
    class_id_by_name: dict[str, str] = {}
    callable_id_by_name: dict[str, str] = {}
    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        for fn in mod.functions:
            callable_id_by_name.setdefault(fn.name, f"fn:{mod.module}.{fn.name}")
        for cls in mod.classes:
            class_id_by_name.setdefault(cls.name, f"cls:{mod.module}.{cls.name}")
            for method in cls.methods:
                qname = f"{cls.name}.{method.name}"
                callable_id_by_name.setdefault(qname, f"fn:{mod.module}.{qname}")

    # Collect unique edge tuples across all five Cockpit edge groups.
    context_deps: set[tuple[str, str]] = set()
    module_deps: set[tuple[str, str]] = set()
    class_relations: set[tuple[str, str, str, str]] = set()
    call_edges: set[tuple[str, str]] = set()
    raise_edges: set[tuple[str, str, str]] = set()

    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        src_mod_id = f"mod:{mod.module}"
        src_ctx_id = f"ctx:{mod.context}"

        for imp in mod.internal_imports:
            target_mod = modules_by_name.get(imp)
            if target_mod is None:
                continue
            if imp != mod.module:
                module_deps.add((src_mod_id, f"mod:{imp}"))
            if target_mod.context != mod.context:
                context_deps.add((src_ctx_id, f"ctx:{target_mod.context}"))

        for cls in mod.classes:
            src_cls_id = f"cls:{mod.module}.{cls.name}"
            for base in cls.bases:
                base_head = base.split("[", 1)[0].split(".")[-1]
                target_cls_id = class_id_by_name.get(base_head)
                if target_cls_id and target_cls_id != src_cls_id:
                    class_relations.add((src_cls_id, target_cls_id, "inheritance", "inherits"))
            for field_name, target_cls in cls.compositions:
                target_head = target_cls.split(".")[-1]
                target_cls_id = class_id_by_name.get(target_head)
                if target_cls_id and target_cls_id != src_cls_id:
                    class_relations.add((src_cls_id, target_cls_id, "composition", field_name))

        all_callables = [*mod.functions]
        for cls in mod.classes:
            all_callables.extend(cls.methods)

        for fn in all_callables:
            qname = fn.qualified_name or fn.name
            src_fn_id = f"fn:{mod.module}.{qname}"
            for call in fn.calls:
                target_fn_id = callable_id_by_name.get(call)
                if target_fn_id and target_fn_id != src_fn_id:
                    call_edges.add((src_fn_id, target_fn_id))
            for exc in fn.raises:
                exc_name = exc.split("(", 1)[0].strip()
                if exc_name:
                    raise_edges.add((src_fn_id, f"exc:{exc_name}", exc_name))

    return {
        "context_deps": [{"source": s, "target": t} for s, t in sorted(context_deps)],
        "module_deps": [{"source": s, "target": t} for s, t in sorted(module_deps)],
        "class_relations": [
            {"source": s, "target": t, "kind": k, "label": lbl}
            for s, t, k, lbl in sorted(class_relations)
        ],
        "call_edges": [
            {"source": s, "target": t, "kind": "calls", "label": "calls"}
            for s, t in sorted(call_edges)
        ],
        "raise_edges": [
            {"source": s, "target": t, "kind": "raises", "label": lbl}
            for s, t, lbl in sorted(raise_edges)
        ],
    }


def slice_snippet(
    source: str | None,
    lineno: int,
    end_lineno: int,
    decorator_count: int,
    max_lines: int = 45,
) -> str:
    """Slice decorator-inclusive callable snippet capped at `max_lines`."""

    # Guard absent source text without raising.
    if source is None:
        return ""

    lines = source.splitlines()
    start_idx = max(1, lineno - decorator_count) - 1
    end_idx = min(len(lines), max(lineno, end_lineno))
    snippet_lines = lines[start_idx:end_idx]
    if len(snippet_lines) > max_lines:
        return "\n".join(snippet_lines[:max_lines]) + "\n# ... (truncated)"
    return "\n".join(snippet_lines)


__all__: list[str] = ["build_edges", "slice_snippet"]
