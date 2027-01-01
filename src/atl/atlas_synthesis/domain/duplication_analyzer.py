"""Deterministic AST structural clone and duplication analyzer (N12).

Pure stdlib module implementing ADR-0020 / SPEC-0020 N12 clone detection across
three versioned normalization tiers: exact AST match, alpha-renamed identifiers
with typed literals, and AST node-type 3-gram Jaccard similarity.
"""

import ast
import copy
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

CLONE_RULES_VERSION = "1.0.0"
DEFAULT_MIN_LINES = 6
DEFAULT_MIN_AST_NODES = 18
DEFAULT_APPROX_THRESHOLD = 0.85
MAX_APPROX_CANDIDATES = 500
MAX_SNIPPET_LINES = 40

_NORMALIZATION_RULES: tuple[dict[str, str], ...] = (
    {
        "id": "ast_exact_no_docstring",
        "clone_kind": "exact",
        "description": (
            "Exact AST dump with function name normalized and leading docstring stripped."
        ),
    },
    {
        "id": "ast_alpha_renamed_literals_typed",
        "clone_kind": "renamed_identifiers",
        "description": "AST with alpha-renamed identifiers and typed literal placeholders.",
    },
    {
        "id": "ast_node_3gram_jaccard>=0.85",
        "clone_kind": "structural_approx",
        "description": "Jaccard similarity over AST node-type 3-grams within +/-20% node count.",
    },
)

_BASE_CAVEATS: tuple[str, ...] = (
    "Structural duplication is an AST fact and never an automatic defect label.",
    "Semantic similarity without structural AST similarity is not detected.",
    "Threshold and normalization rule choices directly affect reported clone groups.",
)


@dataclass(slots=True)
class _CloneUnit:
    """Extracted callable AST unit eligible for structural clone comparison."""

    module: str
    context: str
    file: str
    symbol: str
    start_line: int
    end_line: int
    line_count: int
    ast_node_count: int
    exclusion_tags: tuple[str, ...]
    snippet: str
    exact_hash: str
    renamed_hash: str
    trigrams: frozenset[tuple[str, str, str]]


class _AlphaRenameTransformer(ast.NodeTransformer):
    """Normalize local identifiers and literal constants while preserving control flow."""

    def __init__(self) -> None:
        self._id_map: dict[str, str] = {}

    def _map_id(self, name: str) -> str:
        """Assign deterministic placeholder name on first encounter."""
        mapped = self._id_map.get(name)
        if mapped is None:
            mapped = f"id_{len(self._id_map)}"
            self._id_map[name] = mapped
        return mapped

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = "fn_0"
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node.name = "fn_0"
        self.generic_visit(node)
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = self._map_id(node.arg)
        node.annotation = None
        return node

    def visit_Name(self, node: ast.Name) -> ast.AST:
        node.id = self._map_id(node.id)
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        value = node.value
        if isinstance(value, bool):
            token = "BOOL"
        elif value is None:
            token = "NONE"
        elif isinstance(value, int):
            token = "INT"
        elif isinstance(value, float):
            token = "FLOAT"
        elif isinstance(value, bytes):
            token = "BYTES"
        elif isinstance(value, str):
            token = "STR"
        else:
            token = type(value).__name__.upper()
        return ast.Constant(value=token)


def _compute_exclusion_tags(
    repo_path: str,
    *,
    is_generated: bool,
    layer: str,
) -> tuple[str, ...]:
    """Compute sorted deterministic exclusion tags for a module path and metadata."""
    normalized = repo_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    name = PurePosixPath(normalized).name

    tags: list[str] = []
    if is_generated:
        tags.append("generated")
    if (
        normalized.startswith("tests/")
        or "/tests/" in normalized
        or (name.startswith("test_") and name.endswith(".py"))
    ):
        tags.append("test")
    if (
        layer == "infrastructure"
        or normalized.startswith("infrastructure/")
        or "/infrastructure/" in normalized
        or normalized.startswith("adapters/")
        or "/adapters/" in normalized
    ):
        tags.append("adapter")
    return tuple(sorted(tags))


def _strip_docstring(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    """Remove a leading string-literal docstring statement from a cloned function AST."""
    if not func_node.body:
        return
    first = func_node.body[0]
    if (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)
    ):
        func_node.body = func_node.body[1:]


def _extract_trigrams(node: ast.AST) -> frozenset[tuple[str, str, str]]:
    """Build the set of AST node-type 3-grams from a pre-order traversal."""
    node_types: list[str] = []

    def _visit(current: ast.AST) -> None:
        node_types.append(type(current).__name__)
        for child in ast.iter_child_nodes(current):
            _visit(child)

    _visit(node)
    if len(node_types) < 3:
        return frozenset()
    return frozenset(
        (node_types[i], node_types[i + 1], node_types[i + 2]) for i in range(len(node_types) - 2)
    )


def _hash_dump(text: str) -> str:
    """Return a short deterministic SHA-256 hex digest for normalized AST dumps."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _slice_bounded_snippet(source_lines: Sequence[str], start_line: int, end_line: int) -> str:
    """Slice source lines bounded to `MAX_SNIPPET_LINES` lines."""
    start_idx = max(0, start_line - 1)
    end_idx = min(len(source_lines), end_line, start_idx + MAX_SNIPPET_LINES)
    return "\n".join(source_lines[start_idx:end_idx])


def _extract_units_from_module(
    *,
    module_name: str,
    context_name: str,
    repo_path: str,
    is_generated: bool,
    layer: str,
    source: str,
    min_lines: int,
    min_ast_nodes: int,
) -> list[_CloneUnit]:
    """Extract eligible Python functions and methods from a single module."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []

    source_lines = source.splitlines()
    exclusion_tags = _compute_exclusion_tags(
        repo_path,
        is_generated=is_generated,
        layer=layer,
    )
    units: list[_CloneUnit] = []

    def _handle_callable(
        func_node: ast.FunctionDef | ast.AsyncFunctionDef,
        qualname: str,
    ) -> None:
        end_line = func_node.end_lineno or func_node.lineno
        line_count = end_line - func_node.lineno + 1
        if line_count < min_lines:
            return

        # Build docstring-stripped AST copy for exact, renamed, and 3-gram signatures.
        exact_node = copy.deepcopy(func_node)
        _strip_docstring(exact_node)
        exact_node.name = "fn_0"
        ast_node_count = sum(1 for _ in ast.walk(exact_node))
        if ast_node_count < min_ast_nodes:
            return

        exact_dump = ast.dump(exact_node, include_attributes=False)
        renamed_node = _AlphaRenameTransformer().visit(copy.deepcopy(exact_node))
        renamed_dump = ast.dump(renamed_node, include_attributes=False)

        units.append(
            _CloneUnit(
                module=module_name,
                context=context_name,
                file=repo_path,
                symbol=qualname,
                start_line=func_node.lineno,
                end_line=end_line,
                line_count=line_count,
                ast_node_count=ast_node_count,
                exclusion_tags=exclusion_tags,
                snippet=_slice_bounded_snippet(source_lines, func_node.lineno, end_line),
                exact_hash=_hash_dump(exact_dump),
                renamed_hash=_hash_dump(renamed_dump),
                trigrams=_extract_trigrams(renamed_node),
            )
        )

    def _walk_body(stmts: Sequence[ast.stmt], prefix: str) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}{stmt.name}" if prefix else stmt.name
                _handle_callable(stmt, qname)
            elif isinstance(stmt, ast.ClassDef):
                class_prefix = f"{prefix}{stmt.name}." if prefix else f"{stmt.name}."
                _walk_body(stmt.body, class_prefix)

    _walk_body(tree.body, "")
    return units


def _serialize_occurrence(unit: _CloneUnit) -> dict[str, Any]:
    """Serialize a clone unit as a public occurrence dictionary."""
    return {
        "module": unit.module,
        "context": unit.context,
        "file": unit.file,
        "symbol": unit.symbol,
        "start_line": unit.start_line,
        "end_line": unit.end_line,
        "line_count": unit.line_count,
        "ast_node_count": unit.ast_node_count,
        "exclusion_tags": list(unit.exclusion_tags),
        "snippet": unit.snippet,
    }


def _make_group(
    *,
    group_id: str,
    clone_kind: str,
    normalization_rule: str,
    similarity: float,
    members: Sequence[_CloneUnit],
) -> dict[str, Any]:
    """Build a deterministic clone group dictionary from sorted member units."""
    ordered = sorted(members, key=lambda u: (u.file, u.start_line, u.symbol))
    contexts = sorted({u.context for u in ordered if u.context})
    exclusion_tags = sorted({tag for u in ordered for tag in u.exclusion_tags})
    return {
        "group_id": group_id,
        "clone_kind": clone_kind,
        "normalization_rule": normalization_rule,
        "similarity": round(similarity, 3),
        "line_count": max(u.line_count for u in ordered),
        "ast_node_count": max(u.ast_node_count for u in ordered),
        "contexts": contexts,
        "exclusion_tags": exclusion_tags,
        "occurrences": [_serialize_occurrence(u) for u in ordered],
    }


class _UnionFind:
    """Minimal disjoint-set structure for deterministic connected clone components."""

    def __init__(self, size: int) -> None:
        self._parent = list(range(size))

    def find(self, x: int) -> int:
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self._parent[rb] = ra
            else:
                self._parent[ra] = rb


def analyze_commit_duplication(
    *,
    modules: Sequence[Mapping[str, Any]],
    sources_by_path: Mapping[str, str | None],
    min_lines: int = DEFAULT_MIN_LINES,
    min_ast_nodes: int = DEFAULT_MIN_AST_NODES,
    approx_similarity_threshold: float = DEFAULT_APPROX_THRESHOLD,
) -> dict[str, Any]:
    """Analyze Python modules for exact, alpha-renamed, and approximate AST clones."""
    analyzed_modules = 0
    unsupported_language_modules = 0
    units: list[_CloneUnit] = []

    # Extract eligible Python callable units while tallying unsupported languages.
    for mod in modules:
        repo_path = str(mod.get("repo_path", ""))
        if not repo_path.endswith(".py"):
            unsupported_language_modules += 1
            continue
        source = sources_by_path.get(repo_path)
        if source is None:
            continue
        analyzed_modules += 1
        units.extend(
            _extract_units_from_module(
                module_name=str(mod["module_name"]),
                context_name=str(mod.get("context", "")),
                repo_path=repo_path,
                is_generated=bool(mod.get("is_generated", False)),
                layer=str(mod.get("layer", "")),
                source=source,
                min_lines=min_lines,
                min_ast_nodes=min_ast_nodes,
            )
        )

    groups: list[dict[str, Any]] = []
    exact_grouped_pairs: set[tuple[int, int]] = set()
    known_grouped_pairs: set[tuple[int, int]] = set()

    # Pass 1: exact AST clones (with function name normalized and docstring stripped).
    exact_buckets: dict[str, list[int]] = {}
    for idx, unit in enumerate(units):
        exact_buckets.setdefault(unit.exact_hash, []).append(idx)

    for digest in sorted(exact_buckets):
        indices = exact_buckets[digest]
        if len(indices) < 2:
            continue
        for i in range(len(indices)):
            for j in range(i + 1, len(indices)):
                pair = (min(indices[i], indices[j]), max(indices[i], indices[j]))
                exact_grouped_pairs.add(pair)
                known_grouped_pairs.add(pair)
        groups.append(
            _make_group(
                group_id=f"exact-{digest}",
                clone_kind="exact",
                normalization_rule="ast_exact_no_docstring",
                similarity=1.0,
                members=[units[idx] for idx in indices],
            )
        )

    # Pass 2: alpha-renamed identifier and typed-literal clones excluding pure exact duplicates.
    renamed_buckets: dict[str, list[int]] = {}
    for idx, unit in enumerate(units):
        renamed_buckets.setdefault(unit.renamed_hash, []).append(idx)

    for digest in sorted(renamed_buckets):
        indices = renamed_buckets[digest]
        if len(indices) < 2:
            continue
        has_new_pair = False
        for i in range(len(indices)):
            for j in range(i + 1, len(indices)):
                pair = (min(indices[i], indices[j]), max(indices[i], indices[j]))
                if pair not in exact_grouped_pairs:
                    has_new_pair = True
                    known_grouped_pairs.add(pair)
        if not has_new_pair:
            continue
        groups.append(
            _make_group(
                group_id=f"renamed-{digest}",
                clone_kind="renamed_identifiers",
                normalization_rule="ast_alpha_renamed_literals_typed",
                similarity=1.0,
                members=[units[idx] for idx in indices],
            )
        )

    # Pass 3: structural approximate clones on a deterministically capped candidate pool.
    candidate_indices = sorted(
        range(len(units)),
        key=lambda idx: (-units[idx].ast_node_count, units[idx].file, units[idx].start_line),
    )[:MAX_APPROX_CANDIDATES]

    uf = _UnionFind(len(candidate_indices))
    edge_sims: dict[int, list[float]] = {}
    matched_edges: list[tuple[int, int, float]] = []

    for pos_a in range(len(candidate_indices)):
        idx_a = candidate_indices[pos_a]
        unit_a = units[idx_a]
        if not unit_a.trigrams:
            continue
        for pos_b in range(pos_a + 1, len(candidate_indices)):
            idx_b = candidate_indices[pos_b]
            pair = (min(idx_a, idx_b), max(idx_a, idx_b))
            if pair in known_grouped_pairs:
                continue
            unit_b = units[idx_b]
            if not unit_b.trigrams:
                continue
            max_nodes = max(unit_a.ast_node_count, unit_b.ast_node_count)
            min_nodes = min(unit_a.ast_node_count, unit_b.ast_node_count)
            if max_nodes > min_nodes * 1.2:
                continue
            union_len = len(unit_a.trigrams | unit_b.trigrams)
            if union_len == 0:
                continue
            sim = len(unit_a.trigrams & unit_b.trigrams) / union_len
            if sim >= approx_similarity_threshold:
                uf.union(pos_a, pos_b)
                matched_edges.append((pos_a, pos_b, sim))

    components: dict[int, list[int]] = {}
    for pos_a, _pos_b, sim in matched_edges:
        root = uf.find(pos_a)
        edge_sims.setdefault(root, []).append(sim)
    for pos in range(len(candidate_indices)):
        root = uf.find(pos)
        if root in edge_sims:
            components.setdefault(root, []).append(candidate_indices[pos])

    for root in sorted(components):
        member_indices = components[root]
        if len(member_indices) < 2:
            continue
        sims = edge_sims[root]
        avg_sim = sum(sims) / len(sims)
        id_seed = "|".join(
            sorted(
                f"{units[i].file}:{units[i].start_line}:{units[i].symbol}" for i in member_indices
            )
        )
        groups.append(
            _make_group(
                group_id=f"approx-{_hash_dump(id_seed)}",
                clone_kind="structural_approx",
                normalization_rule="ast_node_3gram_jaccard>=0.85",
                similarity=avg_sim,
                members=[units[idx] for idx in member_indices],
            )
        )

    # Sort groups deterministically by severity tier, size, and group id.
    kind_rank = {"exact": 0, "renamed_identifiers": 1, "structural_approx": 2}
    groups.sort(
        key=lambda g: (
            kind_rank.get(str(g["clone_kind"]), 9),
            -int(g["line_count"]),
            str(g["group_id"]),
        )
    )

    # Tally exclusion tag counts and per-module clone summary rollups.
    excluded_tag_counts = {"generated": 0, "test": 0, "adapter": 0}
    exact_groups = 0
    renamed_groups = 0
    approx_groups = 0
    total_occurrences = 0
    module_rollups: dict[str, dict[str, int]] = {
        str(mod["module_name"]): {"group_count": 0, "occurrence_count": 0, "max_lines": 0}
        for mod in modules
    }

    for group in groups:
        kind = str(group["clone_kind"])
        if kind == "exact":
            exact_groups += 1
        elif kind == "renamed_identifiers":
            renamed_groups += 1
        elif kind == "structural_approx":
            approx_groups += 1

        seen_mods_in_group: set[str] = set()
        for occ in group["occurrences"]:
            total_occurrences += 1
            for tag in occ["exclusion_tags"]:
                if tag in excluded_tag_counts:
                    excluded_tag_counts[tag] += 1
            mod_name = str(occ["module"])
            rollup = module_rollups.setdefault(
                mod_name,
                {"group_count": 0, "occurrence_count": 0, "max_lines": 0},
            )
            rollup["occurrence_count"] += 1
            rollup["max_lines"] = max(rollup["max_lines"], int(occ["line_count"]))
            if mod_name not in seen_mods_in_group:
                seen_mods_in_group.add(mod_name)
                rollup["group_count"] += 1

    return {
        "duplication_map": {
            "rules_version": CLONE_RULES_VERSION,
            "thresholds": {
                "min_lines": min_lines,
                "min_ast_nodes": min_ast_nodes,
                "approx_similarity_threshold": approx_similarity_threshold,
            },
            "normalization_rules": [dict(rule) for rule in _NORMALIZATION_RULES],
            "groups": groups,
            "summary": {
                "analyzed_modules": analyzed_modules,
                "unsupported_language_modules": unsupported_language_modules,
                "candidate_units": len(units),
                "total_groups": len(groups),
                "exact_groups": exact_groups,
                "renamed_groups": renamed_groups,
                "approx_groups": approx_groups,
                "excluded_tag_counts": excluded_tag_counts,
                "total_occurrences": total_occurrences,
            },
            "caveats": list(_BASE_CAVEATS),
        },
        "module_summaries": module_rollups,
    }


__all__: list[str] = [
    "CLONE_RULES_VERSION",
    "DEFAULT_APPROX_THRESHOLD",
    "DEFAULT_MIN_AST_NODES",
    "DEFAULT_MIN_LINES",
    "analyze_commit_duplication",
]
