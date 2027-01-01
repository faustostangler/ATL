"""Architectural edge graph builder, cycle detector, and snippet slicer.

Pure Functional Core helpers emitting `atlas.js`-compatible edge dictionaries
with exact import evidences, deterministic Tarjan SCC cycle lists, and
line-capped source snippets.
"""

from collections import deque
from collections.abc import Sequence
from typing import Any

from atl.contracts.ast_types import ImportEvidence, RepoSnapshot


def _trace_shortest_cycle(
    start: str,
    scc_set: set[str],
    adj: dict[str, list[str]],
) -> list[str]:
    """Trace a deterministic shortest directed cycle starting and ending at `start`."""

    # Perform BFS inside the SCC over sorted adjacency lists back to `start`.
    queue: deque[list[str]] = deque()
    visited: set[str] = set()
    for nxt in adj.get(start, ()):
        if nxt not in scc_set:
            continue
        if nxt == start:
            return [start, start]
        visited.add(nxt)
        queue.append([start, nxt])

    while queue:
        path = queue.popleft()
        node = path[-1]
        for nxt in adj.get(node, ()):
            if nxt not in scc_set:
                continue
            if nxt == start:
                return [*path, start]
            if nxt not in visited:
                visited.add(nxt)
                queue.append([*path, nxt])

    return [*sorted(scc_set), start]


def detect_cycles(edges: Sequence[tuple[str, str]]) -> list[list[str]]:
    """Detect strongly connected dependency cycles using iterative Tarjan SCC.

    Args:
        edges: Sequence of directed `(source, target)` node identifier pairs.

    Returns:
        Deterministically sorted list of closed cycle paths `[n0, n1, ..., n0]`
        for every SCC of size `>= 2` and every self-loop `(u, u)`.
    """

    # Build sorted deduplicated adjacency lists and collect all nodes.
    adj_sets: dict[str, set[str]] = {}
    self_loops: set[str] = set()
    for src, dst in edges:
        adj_sets.setdefault(src, set()).add(dst)
        adj_sets.setdefault(dst, set())
        if src == dst:
            self_loops.add(src)

    adj: dict[str, list[str]] = {node: sorted(nbrs) for node, nbrs in adj_sets.items()}
    nodes = sorted(adj.keys())

    # Execute iterative Tarjan SCC traversal to avoid Python recursion limits.
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    tarjan_stack: list[str] = []
    sccs: list[list[str]] = []

    for root in nodes:
        if root in indices:
            continue
        call_stack: list[tuple[str, int]] = [(root, 0)]
        indices[root] = index_counter
        lowlink[root] = index_counter
        index_counter += 1
        tarjan_stack.append(root)
        on_stack.add(root)

        while call_stack:
            node, nbr_idx = call_stack[-1]
            nbrs = adj[node]
            if nbr_idx < len(nbrs):
                call_stack[-1] = (node, nbr_idx + 1)
                nxt = nbrs[nbr_idx]
                if nxt not in indices:
                    indices[nxt] = index_counter
                    lowlink[nxt] = index_counter
                    index_counter += 1
                    tarjan_stack.append(nxt)
                    on_stack.add(nxt)
                    call_stack.append((nxt, 0))
                elif nxt in on_stack:
                    lowlink[node] = min(lowlink[node], indices[nxt])
            else:
                call_stack.pop()
                if call_stack:
                    parent = call_stack[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[node])
                if lowlink[node] == indices[node]:
                    component: list[str] = []
                    while True:
                        member = tarjan_stack.pop()
                        on_stack.remove(member)
                        component.append(member)
                        if member == node:
                            break
                    sccs.append(component)

    # Convert each cyclic SCC into a deterministic closed cycle path.
    cycles: list[list[str]] = []
    for scc in sccs:
        if len(scc) == 1:
            if scc[0] in self_loops:
                cycles.append([scc[0], scc[0]])
            continue
        start = min(scc)
        cycles.append(_trace_shortest_cycle(start, set(scc), adj))

    return sorted(cycles)


def _evidence_sort_key(item: dict[str, Any]) -> tuple[str, int, str, str]:
    """Return a deterministic sort key for serialized import evidence dicts."""
    return (
        str(item["source_path"]),
        int(item["lineno"]),
        str(item["target_module"]),
        str(item["kind"]),
    )


def build_edges(snapshot: RepoSnapshot) -> dict[str, Any]:
    """Compute sorted deduplicated architectural edges, evidences, and cycles."""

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

    # Collect weighted module and context evidences alongside symbol edges.
    module_evidences: dict[tuple[str, str], list[dict[str, Any]]] = {}
    context_evidences: dict[tuple[str, str], list[dict[str, Any]]] = {}
    context_mod_pairs: dict[tuple[str, str], set[tuple[str, str]]] = {}
    class_relations: set[tuple[str, str, str, str]] = set()
    call_edges: set[tuple[str, str]] = set()
    raise_edges: set[tuple[str, str, str]] = set()

    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        src_mod_id = f"mod:{mod.module}"
        src_ctx_id = f"ctx:{mod.context}"

        # Fall back to synthetic lineno=0 evidence when bare internal_imports are supplied.
        raw_evidences: tuple[ImportEvidence, ...]
        if mod.import_evidences:
            raw_evidences = mod.import_evidences
        else:
            raw_evidences = tuple(
                ImportEvidence(
                    target_module=imp,
                    symbols=(),
                    lineno=0,
                    kind="import",
                    resolution="resolved",
                )
                for imp in mod.internal_imports
            )

        for ev in raw_evidences:
            target_mod = modules_by_name.get(ev.target_module)
            if target_mod is None:
                continue
            dst_mod_id = f"mod:{target_mod.module}"
            record = {
                "source_module": mod.module,
                "source_path": mod.path,
                "target_module": target_mod.module,
                "target_path": target_mod.path,
                "symbols": list(ev.symbols),
                "lineno": ev.lineno,
                "kind": ev.kind,
                "resolution": ev.resolution,
            }
            if target_mod.module != mod.module:
                module_evidences.setdefault((src_mod_id, dst_mod_id), []).append(record)
            if target_mod.context != mod.context:
                ctx_pair = (src_ctx_id, f"ctx:{target_mod.context}")
                context_evidences.setdefault(ctx_pair, []).append(record)
                context_mod_pairs.setdefault(ctx_pair, set()).add((src_mod_id, dst_mod_id))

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

    # Build deterministically sorted edge payloads and Tarjan SCC cycles.
    context_deps_payload: list[dict[str, Any]] = []
    for src, dst in sorted(context_evidences.keys()):
        ev_list = sorted(context_evidences[(src, dst)], key=_evidence_sort_key)
        context_deps_payload.append(
            {
                "source": src,
                "target": dst,
                "weight": len(ev_list),
                "module_pairs": len(context_mod_pairs[(src, dst)]),
                "evidences": ev_list,
            }
        )

    module_deps_payload: list[dict[str, Any]] = []
    for src, dst in sorted(module_evidences.keys()):
        ev_list = sorted(module_evidences[(src, dst)], key=_evidence_sort_key)
        module_deps_payload.append(
            {
                "source": src,
                "target": dst,
                "weight": len(ev_list),
                "evidences": ev_list,
            }
        )

    ctx_cycles = detect_cycles(sorted(context_evidences.keys()))
    mod_cycles = detect_cycles(sorted(module_evidences.keys()))

    return {
        "context_deps": context_deps_payload,
        "module_deps": module_deps_payload,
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
        "cycles": {
            "contexts": ctx_cycles,
            "modules": mod_cycles,
        },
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


__all__: list[str] = ["build_edges", "detect_cycles", "slice_snippet"]
