"""Pure temporal `schema_version: "1.1"` Atlas payload builder.

Transforms aligned commit records, snapshots, deltas, and branch descriptors
into the JSON-serializable Cockpit payload with strict sibling-branch isolation.
"""

import ast
import builtins
import re
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from atl.atlas_synthesis.domain.architecture_rules import (
    evaluate_architecture_rules,
    parse_architecture_rules,
)
from atl.atlas_synthesis.domain.class_cohesion import (
    compute_class_cohesion,
    find_dynamic_self_attr_methods,
)
from atl.atlas_synthesis.domain.concurrency_analyzer import analyze_commit_concurrency
from atl.atlas_synthesis.domain.config_analyzer import analyze_commit_config
from atl.atlas_synthesis.domain.coverage import (
    QUALITY_COVERAGE_THRESHOLD_PCT,
    QUALITY_DOCSTRING_THRESHOLD,
    classify_module_quality,
    parse_coverage_report,
)
from atl.atlas_synthesis.domain.delivery_analyzer import (
    DEFAULT_WORKFLOW_PATHS,
    analyze_commit_delivery,
)
from atl.atlas_synthesis.domain.documents import (
    extract_doc_id_from_path,
    parse_adr_spec_document,
)
from atl.atlas_synthesis.domain.duplication_analyzer import analyze_commit_duplication
from atl.atlas_synthesis.domain.effects_analyzer import (
    EFFECT_CATEGORIES,
    EFFECTS_TABLE_VERSION,
    PURITY_STATES,
    analyze_module_effects,
    compute_effect_boundary_paths,
    summarize_commit_effects,
)
from atl.atlas_synthesis.domain.errors import SnapshotMismatchError
from atl.atlas_synthesis.domain.errors_analyzer import analyze_commit_errors
from atl.atlas_synthesis.domain.events_analyzer import analyze_commit_events
from atl.atlas_synthesis.domain.execution_artifacts import (
    MUTATION_ARTIFACT_PATHS,
    SUITE_ARTIFACT_PATHS,
    aggregate_context_mutation_adequacy,
    build_mutation_adequacy_by_module,
    build_suite_execution,
    parse_json_artifact,
)
from atl.atlas_synthesis.domain.external_deps import (
    analyze_external_dependencies,
    diff_external_dependencies,
)
from atl.atlas_synthesis.domain.graph_builder import build_edges, slice_snippet
from atl.atlas_synthesis.domain.metrics import (
    CumulativeState,
    classify_commit_category,
    compute_docstring_coverage,
    compute_temporal_intervals,
    derive_brand_mark,
    summarize_touch_window,
    update_cumulative_metrics,
)
from atl.atlas_synthesis.domain.ownership_analyzer import (
    CODEOWNERS_CANDIDATE_PATHS,
    analyze_commit_ownership,
)
from atl.atlas_synthesis.domain.persistence_analyzer import (
    analyze_commit_persistence,
    diff_persistence_maps,
)
from atl.atlas_synthesis.domain.public_surface import (
    diff_public_surfaces,
    empty_public_surface_diff,
    extract_public_surface,
)
from atl.atlas_synthesis.domain.runtime_overlay import analyze_runtime_overlay
from atl.atlas_synthesis.domain.test_adequacy import (
    build_context_test_adequacy,
    build_live_risk_rows,
    build_module_test_adequacy,
    detect_test_double_modules,
)
from atl.contracts.ast_types import (
    ClassInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
)
from atl.contracts.atlas_types import SCHEMA_VERSION, ZonePolicy
from atl.contracts.git_types import WORKTREE_REV, BranchRecord, CommitRecord

SourceLookup = Callable[[str, str], str | None]

_EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
}


_SOURCE_PREVIEW_MAX_LINES = 80
_PROJECT_DOC_MAX_CHARS = 12000
_REF_ID_RE = re.compile(r"\b((?:ADR|SPEC)-\d{3,4})\b", re.IGNORECASE)
_REF_EXCERPT_MAX_CHARS = 180
_BUILTIN_NAMES: frozenset[str] = frozenset(dir(builtins))


def _max_cc_owner_sort_key(owner: dict[str, Any]) -> tuple[int, int, str, str, int]:
    """Return sort key: `-cc`, `-max_nesting_depth`, `module`, `symbol`, `line`."""
    return (
        -int(owner["cc"]),
        -int(owner.get("max_nesting_depth", 0)),
        str(owner["module"]),
        str(owner["symbol"]),
        int(owner["line"]),
    )


def _max_nesting_owner_sort_key(owner: dict[str, Any]) -> tuple[int, int, str, str, int]:
    """Return sort key: `-max_nesting_depth`, `-cc`, `module`, `symbol`, `line`."""
    return (
        -int(owner.get("max_nesting_depth", 0)),
        -int(owner["cc"]),
        str(owner["module"]),
        str(owner["symbol"]),
        int(owner["line"]),
    )


def _empty_cc_buckets() -> dict[str, int]:
    """Return zero-initialized Wave 35 cyclomatic complexity bucket counts."""
    return {"1_5": 0, "6_10": 0, "11_20": 0, "21_30": 0, "gt_30": 0}


def _cc_bucket_key(cc: int) -> str:
    """Map an integer cyclomatic complexity score to its canonical bucket key."""
    if cc <= 5:
        return "1_5"
    if cc <= 10:
        return "6_10"
    if cc <= 20:
        return "11_20"
    if cc <= 30:
        return "21_30"
    return "gt_30"


def _aggregate_complexity_summary(
    candidates: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate Wave 35 complexity summary fields for a module or context."""
    buckets = _empty_cc_buckets()
    callable_count = len(candidates)
    if callable_count == 0:
        return {
            "cc_mean": None,
            "cc_buckets": buckets,
            "callable_count": 0,
            "top_cc_functions": [],
            "max_cc_owner": None,
            "max_nesting_owner": None,
        }

    # Populate complexity buckets and compute rounded arithmetic mean.
    total_cc = 0
    for item in candidates:
        cc = int(item["cc"])
        total_cc += cc
        buckets[_cc_bucket_key(cc)] += 1

    sorted_by_cc = sorted(candidates, key=_max_cc_owner_sort_key)
    max_nesting_owner = min(candidates, key=_max_nesting_owner_sort_key)
    return {
        "cc_mean": round(total_cc / callable_count, 2),
        "cc_buckets": buckets,
        "callable_count": callable_count,
        "top_cc_functions": [dict(item) for item in sorted_by_cc[:5]],
        "max_cc_owner": dict(sorted_by_cc[0]),
        "max_nesting_owner": dict(max_nesting_owner),
    }


def _resolve_calls_for_function(
    fn: FunctionInfo,
    mod: ModuleSnapshot,
    project_symbols: frozenset[str],
    owner_class: str | None,
) -> tuple[dict[str, list[str]], int, int]:
    """Partition static call targets into `project`, `external`, `builtin`, and `dynamic`.

    Args:
        fn: Parsed immutable callable descriptor.
        mod: Enclosing module snapshot supplying import context.
        project_symbols: Known project callable/class short and qualified names.
        owner_class: Enclosing class name when resolving a method, or `None`.

    Returns:
        Tuple `(calls_resolved, call_occurrences, distinct_call_targets)`.
    """
    project: set[str] = set()
    external: set[str] = set()
    builtin: set[str] = set()
    dynamic: set[str] = set()

    external_roots = {imp.split(".", 1)[0] for imp in mod.external_imports}
    internal_leaf_names = {imp.rsplit(".", 1)[-1] for imp in mod.internal_imports}
    owner_prefix = f"{owner_class}." if owner_class else ""

    # Classify each extracted call descriptor into exactly one canonical bucket.
    for target in fn.calls:
        if not target:
            continue
        root = target.split(".", 1)[0]
        if target in {"getattr", "setattr", "eval", "exec", "__import__"}:
            dynamic.add(target)
        elif target in _BUILTIN_NAMES and "." not in target and target not in project_symbols:
            builtin.add(target)
        elif (
            target in project_symbols
            or (owner_prefix and target.startswith(owner_prefix))
            or root in internal_leaf_names
            or root in project_symbols
        ):
            project.add(target)
        elif root in external_roots:
            external.add(target)
        elif target in _BUILTIN_NAMES:
            builtin.add(target)
        else:
            dynamic.add(target)

    resolved = {
        "project": sorted(project),
        "external": sorted(external),
        "builtin": sorted(builtin),
        "dynamic": sorted(dynamic),
    }
    distinct_count = len(project) + len(external) + len(builtin) + len(dynamic)
    return resolved, len(fn.calls), distinct_count


def _compute_fan_metrics(
    node_ids: Iterable[str],
    edges: Sequence[tuple[str, str]],
) -> dict[str, dict[str, int | float | None]]:
    """Compute cycle-safe direct/transitive fan and neutral instability per node ID.

    Edge direction follows ADR-0025: `(source, target)` means `source` depends
    on `target`. Self-loops are ignored and a node never counts itself.
    """
    out_adj: dict[str, set[str]] = {}
    in_adj: dict[str, set[str]] = {}
    for src, dst in edges:
        if src == dst:
            continue
        out_adj.setdefault(src, set()).add(dst)
        in_adj.setdefault(dst, set()).add(src)

    def _reachable(start: str, adj: dict[str, set[str]]) -> set[str]:
        visited: set[str] = set()
        queue: deque[str] = deque(adj.get(start, ()))
        while queue:
            current = queue.popleft()
            if current == start or current in visited:
                continue
            visited.add(current)
            for nxt in adj.get(current, ()):
                if nxt != start and nxt not in visited:
                    queue.append(nxt)
        return visited

    metrics: dict[str, dict[str, int | float | None]] = {}
    for node_id in node_ids:
        direct_out = out_adj.get(node_id, set())
        direct_in = in_adj.get(node_id, set())
        trans_out = _reachable(node_id, out_adj)
        trans_in = _reachable(node_id, in_adj)
        fan_in_direct = len(direct_in)
        fan_out_direct = len(direct_out)
        denom = fan_in_direct + fan_out_direct
        instability: float | None = round(fan_out_direct / denom, 4) if denom > 0 else None
        metrics[node_id] = {
            "fan_in_direct": fan_in_direct,
            "fan_in_transitive": len(trans_in),
            "fan_out_direct": fan_out_direct,
            "fan_out_transitive": len(trans_out),
            "instability": instability,
        }
    return metrics


def _empty_fan_metrics() -> dict[str, int | float | None]:
    """Return zero-count fan metrics with undefined (`None`) instability."""
    return {
        "fan_in_direct": 0,
        "fan_in_transitive": 0,
        "fan_out_direct": 0,
        "fan_out_transitive": 0,
        "instability": None,
    }


def _bound_ref_excerpt(text: str) -> str:
    """Normalize whitespace and cap a reference evidence excerpt length."""
    collapsed = " ".join(text.split())
    if len(collapsed) <= _REF_EXCERPT_MAX_CHARS:
        return collapsed
    return collapsed[: _REF_EXCERPT_MAX_CHARS - 3].rstrip() + "..."


def _extract_docstring_ref_matches(
    source: str | None,
    fallback_summary: str,
) -> list[tuple[str, int, str]]:
    """Extract `(doc_id, line, excerpt)` tuples from Python AST docstrings.

    Args:
        source: Raw Python source text for the module, or ``None``.
        fallback_summary: Parsed module summary used when source text is absent.

    Returns:
        List of `(canonical_doc_id, 1_based_line, bounded_excerpt)` tuples.
    """
    matches: list[tuple[str, int, str]] = []

    # Prefer AST-backed docstring extraction to obtain exact 1-based line numbers.
    if isinstance(source, str) and source:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if not isinstance(
                    node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    continue
                if not node.body:
                    continue
                first = node.body[0]
                if not (
                    isinstance(first, ast.Expr)
                    and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)
                ):
                    continue
                base_line = first.lineno
                for offset, raw_line in enumerate(first.value.value.splitlines()):
                    for found in _REF_ID_RE.finditer(raw_line):
                        matches.append(
                            (
                                found.group(1).upper(),
                                base_line + offset,
                                _bound_ref_excerpt(raw_line),
                            )
                        )
            return matches

    # Fall back to scanning the summary string when source text is unavailable.
    if fallback_summary:
        for found in _REF_ID_RE.finditer(fallback_summary):
            matches.append((found.group(1).upper(), 1, _bound_ref_excerpt(fallback_summary)))
    return matches


def _build_ref_evidences(
    *,
    commit: CommitRecord,
    snapshot: RepoSnapshot,
    sources_by_path: dict[str, str | None],
) -> tuple[
    dict[str, list[dict[str, Any]]],
    dict[str, dict[str, list[dict[str, Any]]]],
    dict[str, dict[str, list[dict[str, Any]]]],
]:
    """Build deterministic `ref_evidences` maps for commit, contexts, and modules.

    Args:
        commit: Commit metadata containing commit message refs and short SHA.
        snapshot: Snapshot containing modules, ADR files, and SPEC files.
        sources_by_path: Mapping from repository-relative module path to source text.

    Returns:
        Tuple `(commit_evidences, by_context, by_module)` mapping canonical
        document IDs (`ADR-NNNN` / `SPEC-NNNN`) to sorted evidence lists.
    """
    commit_evidences: dict[str, list[dict[str, Any]]] = {}
    by_context: dict[str, dict[str, list[dict[str, Any]]]] = {}
    by_module: dict[str, dict[str, list[dict[str, Any]]]] = {}
    seen_commit: set[tuple[str, str, str, str, str, int, str]] = set()

    def _add_record(
        target: dict[str, list[dict[str, Any]]],
        doc_id: str,
        record: dict[str, Any],
        seen: set[tuple[str, str, str, str, str, int, str]] | None = None,
    ) -> None:
        key = (
            doc_id,
            str(record["entity_kind"]),
            str(record["entity_id"]),
            str(record["source_kind"]),
            str(record["file"]),
            int(record["line"]),
            str(record["excerpt"]),
        )
        if seen is not None:
            if key in seen:
                return
            seen.add(key)
        target.setdefault(doc_id, []).append(record)

    # Record deterministic commit-message references.
    subject_excerpt = _bound_ref_excerpt(commit.subject)
    for raw_ref in sorted(set(commit.refs)):
        doc_id = raw_ref.upper()
        record = {
            "entity_kind": "commit",
            "entity_id": commit.short_sha,
            "source_kind": "commit_message",
            "commit_sha": commit.short_sha,
            "file": "",
            "line": 0,
            "excerpt": subject_excerpt,
        }
        _add_record(commit_evidences, doc_id, record, seen_commit)

    # Record deterministic indexed ADR/SPEC document entries.
    for doc_path in sorted((*snapshot.adr_files, *snapshot.spec_files)):
        doc_id = extract_doc_id_from_path(doc_path)
        record = {
            "entity_kind": "commit",
            "entity_id": commit.short_sha,
            "source_kind": "document_index",
            "commit_sha": commit.short_sha,
            "file": doc_path,
            "line": 1,
            "excerpt": _bound_ref_excerpt(doc_path),
        }
        _add_record(commit_evidences, doc_id, record, seen_commit)

    # Record deterministic module and context docstring references with exact file and line.
    seen_mod: dict[str, set[tuple[str, str, str, str, str, int, str]]] = {}
    seen_ctx: dict[str, set[tuple[str, str, str, str, str, int, str]]] = {}
    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        ctx_name = mod.context or mod.module.split(".", 1)[0]
        source = sources_by_path.get(mod.path)
        doc_matches = _extract_docstring_ref_matches(source, mod.doc.summary)
        for doc_id, lineno, excerpt in doc_matches:
            mod_record = {
                "entity_kind": "module",
                "entity_id": f"mod:{mod.module}",
                "source_kind": "docstring",
                "commit_sha": commit.short_sha,
                "file": mod.path,
                "line": lineno,
                "excerpt": excerpt,
            }
            _add_record(commit_evidences, doc_id, mod_record, seen_commit)
            _add_record(
                by_module.setdefault(mod.module, {}),
                doc_id,
                mod_record,
                seen_mod.setdefault(mod.module, set()),
            )
            ctx_record = {
                "entity_kind": "context",
                "entity_id": f"ctx:{ctx_name}",
                "source_kind": "docstring",
                "commit_sha": commit.short_sha,
                "file": mod.path,
                "line": lineno,
                "excerpt": excerpt,
            }
            _add_record(
                by_context.setdefault(ctx_name, {}),
                doc_id,
                ctx_record,
                seen_ctx.setdefault(ctx_name, set()),
            )

    def _sort_map(
        raw_map: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        return {
            doc_id: sorted(
                records,
                key=lambda r: (
                    str(r["entity_kind"]),
                    str(r["entity_id"]),
                    str(r["source_kind"]),
                    str(r["file"]),
                    int(r["line"]),
                    str(r["excerpt"]),
                ),
            )
            for doc_id, records in sorted(raw_map.items())
        }

    return (
        _sort_map(commit_evidences),
        {name: _sort_map(ev_map) for name, ev_map in sorted(by_context.items())},
        {name: _sort_map(ev_map) for name, ev_map in sorted(by_module.items())},
    )


def _extract_project_doc(
    source_lookup: SourceLookup | None,
    rev: str,
    short_sha: str,
    candidate_paths: Sequence[str],
    *,
    max_chars: int = _PROJECT_DOC_MAX_CHARS,
) -> dict[str, Any]:
    """Extract a bounded commit-scoped Markdown project document record.

    Probes candidate repository paths in order at `rev` and returns the first
    available document truncated to `max_chars`, or an explicit absent record.

    Args:
        source_lookup: Optional callable reading file text at `(rev, repo_path)`.
        rev: Full commit revision or `WORKTREE_REV` passed to `source_lookup`.
        short_sha: Short commit SHA recorded for document provenance.
        candidate_paths: Ordered repository-relative POSIX paths to probe.
        max_chars: Maximum character length retained in `body`.

    Returns:
        Dictionary matching the `commit["project_docs"][key]` schema with keys
        `status`, `path`, `commit_sha`, `title`, `body`, `truncated`, and
        `total_chars`.
    """
    absent_record: dict[str, Any] = {
        "status": "absent",
        "path": "",
        "commit_sha": short_sha,
        "title": "",
        "body": "",
        "truncated": False,
        "total_chars": 0,
    }
    if source_lookup is None:
        return absent_record

    # Probe candidate paths in deterministic order until a document blob is found.
    matched_path = ""
    raw_text: str | None = None
    for candidate in candidate_paths:
        content = source_lookup(rev, candidate)
        if content is not None:
            matched_path = candidate
            raw_text = content
            break

    if raw_text is None:
        return absent_record

    # Extract the first level-1 Markdown heading as title, falling back to filename.
    title = ""
    for line in raw_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            break
    if not title:
        title = PurePosixPath(matched_path).name

    # Apply the deterministic character cap while preserving total source length.
    total_chars = len(raw_text)
    truncated = total_chars > max_chars
    body = raw_text[:max_chars] if truncated else raw_text

    return {
        "status": "available",
        "path": matched_path,
        "commit_sha": short_sha,
        "title": title,
        "body": body,
        "truncated": truncated,
        "total_chars": total_chars,
    }


def _build_source_preview(
    source_lookup: SourceLookup | None,
    rev: str,
    repo_path: str,
) -> dict[str, Any] | None:
    """Return bounded 80-line source preview dict when source text is available."""
    if source_lookup is None:
        return None
    raw_source = source_lookup(rev, repo_path)
    if raw_source is None:
        return None
    all_lines = raw_source.splitlines()
    total_lines = len(all_lines)
    return {
        "lines": all_lines[:_SOURCE_PREVIEW_MAX_LINES],
        "total_lines": total_lines,
        "truncated": total_lines > _SOURCE_PREVIEW_MAX_LINES,
    }


def _detect_languages(modules: Sequence[dict[str, Any]]) -> list[str]:
    """Return canonical language names sorted by frequency descending, then alphabetically."""
    counts: dict[str, int] = {}

    # Tally recognized source extensions across modules in the latest snapshot.
    for mod in modules:
        repo_path = str(mod.get("repo_path", ""))
        ext = PurePosixPath(repo_path).suffix.lower()
        language = _EXTENSION_LANGUAGE_MAP.get(ext)
        if language is not None:
            counts[language] = counts.get(language, 0) + 1

    return [name for name, _count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def _serialize_callable(
    fn: FunctionInfo,
    module_name: str,
    rev: str,
    repo_path: str,
    source_lookup: SourceLookup | None,
    *,
    mod_effects: dict[str, Any] | None = None,
    fn_churn: int = 0,
    fn_temporal: dict[str, Any] | None = None,
    calls_resolved: dict[str, list[str]] | None = None,
    call_occurrences: int = 0,
    distinct_call_targets: int = 0,
) -> dict[str, Any]:
    """Serialize a `FunctionInfo` record with its capped source snippet and Wave 35 metrics."""
    source = source_lookup(rev, repo_path) if source_lookup is not None else None
    snippet = slice_snippet(
        source=source,
        lineno=fn.lineno,
        end_lineno=fn.end_lineno,
        decorator_count=len(fn.decorators),
    )
    qname = fn.qualified_name or fn.name
    analyzed = bool(mod_effects and mod_effects.get("analyzed"))
    fn_effect = mod_effects.get("by_function", {}).get(qname) if mod_effects else None
    if fn_effect is not None:
        purity_state = str(fn_effect["purity_state"])
        effects_list = list(fn_effect["effects"])
        unknown_calls = list(fn_effect["unknown_calls"])
    else:
        purity_state = "no_known_effect_collected" if analyzed else "unavailable"
        effects_list = []
        unknown_calls = []

    temporal = fn_temporal or compute_temporal_intervals(None, snapshot_ts=0)
    resolved = calls_resolved or {
        "project": [],
        "external": [],
        "builtin": [],
        "dynamic": [],
    }
    phys_loc = max(1, fn.end_lineno - fn.lineno + 1)

    return {
        "id": f"fn:{module_name}.{qname}",
        "name": fn.name,
        "qualified_name": qname,
        "is_async": fn.is_async,
        "decorators": list(fn.decorators),
        "signature": fn.signature,
        "returns": fn.returns,
        "lineno": fn.lineno,
        "end_lineno": fn.end_lineno,
        "loc": phys_loc,
        "doc_summary": fn.doc.summary,
        "doc_args": dict(fn.doc.args),
        "doc_returns": fn.doc.returns,
        "doc_raises": dict(fn.doc.raises),
        "calls": list(fn.calls),
        "calls_resolved": resolved,
        "call_occurrences": call_occurrences,
        "distinct_call_targets": distinct_call_targets,
        "fan_in_callers": 0,
        "raises": list(fn.raises),
        "comments": list(fn.comments),
        "complexity": fn.complexity,
        "max_nesting_depth": fn.max_nesting_depth,
        "churn": fn_churn,
        **temporal,
        **_empty_fan_metrics(),
        "snippet": snippet,
        "purity_state": purity_state,
        "effects": effects_list,
        "unknown_calls": unknown_calls,
        "boundary_paths": [],
    }


def _serialize_class(
    cls: ClassInfo,
    mod: ModuleSnapshot,
    rev: str,
    churn: int,
    source_lookup: SourceLookup | None,
    *,
    mod_effects: dict[str, Any] | None = None,
    mod_source: str | None = None,
    cls_temporal: dict[str, Any] | None = None,
    fn_churn_map: dict[tuple[str, str], int] | None = None,
    fn_touch_meta_map: dict[tuple[str, str], dict[str, tuple[int, str, int]]] | None = None,
    snapshot_ts: int = 0,
    project_symbols: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Serialize a `ClassInfo` record including fields, cohesion, temporal, and methods."""
    module_name = mod.module
    repo_path = mod.path
    methods: list[dict[str, Any]] = []
    for method in cls.methods:
        qname = method.qualified_name or f"{cls.name}.{method.name}"
        m_key = (module_name, qname)
        m_churn = fn_churn_map.get(m_key, 0) if fn_churn_map else 0
        m_meta = fn_touch_meta_map.get(m_key) if fn_touch_meta_map else None
        m_temporal = compute_temporal_intervals(m_meta, snapshot_ts=snapshot_ts)
        m_resolved, m_occ, m_distinct = _resolve_calls_for_function(
            method, mod, project_symbols, owner_class=cls.name
        )
        methods.append(
            _serialize_callable(
                method,
                module_name,
                rev,
                repo_path,
                source_lookup,
                mod_effects=mod_effects,
                fn_churn=m_churn,
                fn_temporal=m_temporal,
                calls_resolved=m_resolved,
                call_occurrences=m_occ,
                distinct_call_targets=m_distinct,
            )
        )

    dynamic_methods = find_dynamic_self_attr_methods(mod_source, cls.name)
    cohesion = compute_class_cohesion(
        cls,
        is_stub=repo_path.endswith(".pyi"),
        is_generated=mod.is_generated,
        dynamic_self_methods=dynamic_methods,
    )
    temporal = cls_temporal or compute_temporal_intervals(None, snapshot_ts=snapshot_ts)

    return {
        "id": f"cls:{module_name}.{cls.name}",
        "name": cls.name,
        "kind": cls.kind,
        "type_params": cls.type_params,
        "bases": list(cls.bases),
        "decorators": list(cls.decorators),
        "lineno": cls.lineno,
        "end_lineno": cls.end_lineno,
        "doc_summary": cls.doc.summary,
        "doc_attributes": dict(cls.doc.attributes),
        "fields": [
            {
                "name": field.name,
                "annotation": field.type_annotation,
                "default": field.default,
                "doc": field.description,
                "lineno": field.lineno,
            }
            for field in cls.fields
        ],
        "enum_members": [{"name": name, "value": value} for name, value in cls.enum_members],
        "compositions": [{"field": field, "target": target} for field, target in cls.compositions],
        "churn": churn,
        "cohesion": cohesion,
        **temporal,
        **_empty_fan_metrics(),
        "methods": methods,
    }


def _update_lineage_history(
    lineage_records: dict[str, dict[str, Any]],
    index: int,
    commit: CommitRecord,
    deltas: Sequence[SymbolDelta],
) -> None:
    """Append commit delta events into the structured lineage history map."""
    for delta in deltas:
        if delta.kind == "module":
            continue
        key = f"{delta.module}::{delta.kind}::{delta.symbol}"
        state = "removed" if delta.change == "removed" else "active"
        event = {
            "index": index,
            "sha": commit.short_sha,
            "ts": commit.file_ts,
            "change": delta.change,
            "subject": commit.subject,
        }
        existing = lineage_records.get(key)
        if existing is None:
            lineage_records[key] = {
                "module": delta.module,
                "kind": delta.kind,
                "symbol": delta.symbol,
                "state": state,
                "summary": delta.summary,
                "created_index": index,
                "created_ts": commit.file_ts,
                "created_sha": commit.short_sha,
                "last_index": index,
                "last_ts": commit.file_ts,
                "last_sha": commit.short_sha,
                "last_subject": commit.subject,
                "history": [event],
            }
        else:
            if delta.summary:
                existing["summary"] = delta.summary
            existing["state"] = state
            existing["last_index"] = index
            existing["last_ts"] = commit.file_ts
            existing["last_sha"] = commit.short_sha
            existing["last_subject"] = commit.subject
            existing["history"].append(event)


def _merge_external_lineage(
    lineage_records: dict[str, dict[str, Any]],
    external_lineage: dict[tuple[str, str, str], dict[str, str]],
) -> None:
    """Preserve upstream lineage records absent from synthesized delta history."""
    for (mod_name, kind, symbol), entry in external_lineage.items():
        key = f"{mod_name}::{kind}::{symbol}"
        if key in lineage_records:
            continue
        lineage_records[key] = {
            "module": mod_name,
            "kind": kind,
            "symbol": symbol,
            "state": entry.get("state", "active"),
            "summary": entry.get("summary", ""),
            "created_index": -1,
            "created_ts": entry.get("created_ts", ""),
            "created_sha": entry.get("created_sha", ""),
            "last_index": -1,
            "last_ts": entry.get("last_ts", ""),
            "last_sha": entry.get("last_sha", ""),
            "last_subject": entry.get("last_subject", ""),
            "history": [],
        }


def _build_branches_payload(
    *,
    commits: Sequence[CommitRecord],
    branches: Sequence[BranchRecord] | None,
    resolved_default_branch: str,
    target_branch_name: str,
) -> tuple[list[dict[str, Any]], dict[int, list[str]], str]:
    """Assemble `branches[]`, per-commit branch tags, and default `head_sha`."""
    sha_to_index = {commit.sha: idx for idx, commit in enumerate(commits)}
    worktree_index = sha_to_index.get(WORKTREE_REV)
    branch_names_by_index: dict[int, list[str]] = {}

    if not branches:
        all_indices = list(range(len(commits)))
        for idx in all_indices:
            branch_names_by_index[idx] = [resolved_default_branch]
        tip = next((c for c in reversed(commits) if c.sha != WORKTREE_REV), None)
        tip_sha = tip.short_sha if tip else WORKTREE_REV
        full_tip_sha = tip.sha if tip else WORKTREE_REV
        tip_ts = tip.file_ts if tip is not None else 0
        return (
            [
                {
                    "name": resolved_default_branch,
                    "tip_sha": tip_sha,
                    "full_tip_sha": full_tip_sha,
                    "is_default": True,
                    "is_current": True,
                    "commit_indices": all_indices,
                    "commit_count": len(all_indices),
                    "unique_commit_count": 0,
                    "tip_ts": tip_ts,
                    "branch_number": 1,
                    "branch_code": "#b1",
                }
            ],
            branch_names_by_index,
            tip_sha,
        )

    indices_by_name: dict[str, list[int]] = {}
    for branch in branches:
        b_indices = [sha_to_index[sha] for sha in branch.commit_shas if sha in sha_to_index]
        if (
            worktree_index is not None
            and branch.name == target_branch_name
            and worktree_index not in b_indices
        ):
            b_indices.append(worktree_index)
        indices_by_name[branch.name] = b_indices
        for idx in b_indices:
            branch_names_by_index.setdefault(idx, []).append(branch.name)

    default_index_set = set(indices_by_name.get(resolved_default_branch, []))
    branches_payload: list[dict[str, Any]] = []
    head_sha = commits[-1].short_sha if commits else WORKTREE_REV
    for branch in branches:
        b_indices = indices_by_name[branch.name]
        is_default = branch.name == resolved_default_branch
        unique_count = (
            0 if is_default else sum(1 for idx in b_indices if idx not in default_index_set)
        )
        if is_default and branch.tip_sha:
            head_sha = branch.tip_sha

        # Resolve tip commit timestamp from full_tip_sha or newest non-worktree commit.
        tip_index = sha_to_index.get(branch.full_tip_sha)
        if tip_index is not None:
            tip_ts = commits[tip_index].file_ts
        else:
            non_wt_indices = [idx for idx in b_indices if commits[idx].sha != WORKTREE_REV]
            if non_wt_indices:
                tip_ts = commits[non_wt_indices[-1]].file_ts
            elif b_indices:
                tip_ts = commits[b_indices[-1]].file_ts
            else:
                tip_ts = 0

        branches_payload.append(
            {
                "name": branch.name,
                "tip_sha": branch.tip_sha,
                "full_tip_sha": branch.full_tip_sha,
                "is_default": is_default,
                "is_current": branch.is_current,
                "commit_indices": b_indices,
                "commit_count": len(b_indices),
                "unique_commit_count": unique_count,
                "tip_ts": tip_ts,
            }
        )

    # Order branches newest tip first, breaking ties by default status then name.
    branches_payload.sort(
        key=lambda b: (-int(b["tip_ts"]), not bool(b["is_default"]), str(b["name"]))
    )

    # Assign contiguous 1-based branch numbers and canonical "#bN" codes.
    for branch_number, branch_entry in enumerate(branches_payload, start=1):
        branch_entry["branch_number"] = branch_number
        branch_entry["branch_code"] = f"#b{branch_number}"

    return branches_payload, branch_names_by_index, head_sha


def _build_context_doc_payload(
    *,
    ctx_name: str,
    root_pkg: str,
    ctx_modules: Sequence[ModuleSnapshot],
    modules_by_name: dict[str, ModuleSnapshot],
    class_targets: dict[str, str],
    function_targets: dict[str, str],
) -> dict[str, Any]:
    """Build deterministic provenance-backed context documentation payload."""

    # Resolve the canonical package module or sole module for this context.
    pkg_mod: ModuleSnapshot | None = None
    if root_pkg in ("", "."):
        pkg_mod = modules_by_name.get(ctx_name)
    elif ctx_name == root_pkg:
        pkg_mod = modules_by_name.get(root_pkg)
    else:
        pkg_mod = modules_by_name.get(f"{root_pkg}.{ctx_name}")
    if pkg_mod is None and len(ctx_modules) == 1:
        pkg_mod = ctx_modules[0]

    # Return explicit undeclared status when no package module or docstring exists.
    if pkg_mod is None or not pkg_mod.doc.summary:
        return {
            "status": "undeclared",
            "summary": "",
            "responsibility": "",
            "start_here_if": "",
            "entry_points": [],
            "inputs": "",
            "outputs": "",
            "non_responsibilities": "",
            "see_also": [],
            "source_path": pkg_mod.path if pkg_mod is not None else "",
            "source_line": 0,
        }

    # Validate each declared entry point against snapshot modules, classes, and functions.
    doc = pkg_mod.doc
    validated_entry_points: list[dict[str, str]] = []
    for ep in doc.entry_points:
        if ep in modules_by_name:
            validated_entry_points.append(
                {
                    "ref": ep,
                    "status": "valid",
                    "target_id": f"mod:{ep}",
                    "target_kind": "module",
                }
            )
        elif ep in class_targets:
            validated_entry_points.append(
                {
                    "ref": ep,
                    "status": "valid",
                    "target_id": class_targets[ep],
                    "target_kind": "class",
                }
            )
        elif ep in function_targets:
            validated_entry_points.append(
                {
                    "ref": ep,
                    "status": "valid",
                    "target_id": function_targets[ep],
                    "target_kind": "function",
                }
            )
        else:
            validated_entry_points.append(
                {
                    "ref": ep,
                    "status": "broken",
                    "target_id": "",
                    "target_kind": "",
                }
            )

    has_structured = bool(
        doc.responsibility or doc.start_here_if or doc.entry_points or doc.inputs or doc.outputs
    )
    return {
        "status": "structured" if has_structured else "summary_only",
        "summary": doc.summary,
        "responsibility": doc.responsibility,
        "start_here_if": doc.start_here_if,
        "entry_points": validated_entry_points,
        "inputs": doc.inputs,
        "outputs": doc.outputs,
        "non_responsibilities": doc.non_responsibilities,
        "see_also": list(doc.see_also),
        "source_path": pkg_mod.path,
        "source_line": 1,
    }


def _build_commit_entry(
    *,
    index: int,
    commit: CommitRecord,
    snapshot: RepoSnapshot,
    deltas: Sequence[SymbolDelta],
    state: CumulativeState,
    commit_history_meta: dict[str, dict[str, Any]],
    discovered_workflow_paths: Sequence[str],
    root_pkg: str,
    zone_policy: ZonePolicy,
    source_lookup: SourceLookup | None,
    ancestor_shas: set[str] | None = None,
) -> dict[str, Any]:
    """Serialize one commit entry matching `schema_version: "1.1"`."""
    # Parse repository coverage and architecture rule artifacts when source_lookup exists.
    pyproject_text = source_lookup(snapshot.rev, "pyproject.toml") if source_lookup else None
    atl_rules_text = source_lookup(snapshot.rev, ".atl-rules.json") if source_lookup else None
    coverage_xml = source_lookup(snapshot.rev, "coverage.xml") if source_lookup else None
    coverage_json = source_lookup(snapshot.rev, "coverage.json") if source_lookup else None
    lcov_text = source_lookup(snapshot.rev, "lcov.info") if source_lookup else None
    rule_set = parse_architecture_rules(pyproject_text, atl_rules_text)
    coverage_report = parse_coverage_report(coverage_xml, coverage_json, lcov_text)

    modules_by_name = {mod.module: mod for mod in snapshot.modules}
    class_targets: dict[str, str] = {}
    function_targets: dict[str, str] = {}
    project_symbol_set: set[str] = set()
    ctx_modules_map: dict[str, list[ModuleSnapshot]] = {}
    for mod in snapshot.modules:
        ctx_key = mod.context or mod.module.split(".", 1)[0]
        ctx_modules_map.setdefault(ctx_key, []).append(mod)
        for cls in mod.classes:
            class_targets[f"{mod.module}.{cls.name}"] = f"cls:{mod.module}.{cls.name}"
            project_symbol_set.add(cls.name)
            for method in cls.methods:
                project_symbol_set.add(f"{cls.name}.{method.name}")
        for fn in mod.functions:
            function_targets[f"{mod.module}.{fn.name}"] = f"fn:{mod.module}.{fn.name}"
            project_symbol_set.add(fn.name)
    project_symbols = frozenset(project_symbol_set)
    tests_by_mod: dict[str, list[dict[str, Any]]] = {}
    test_files_by_ctx: dict[str, dict[str, int]] = {}
    for test_mod in snapshot.test_modules:
        test_count = len(test_mod.test_names)
        seen_ctx: set[str] = set()
        for imp_mod in test_mod.imported_modules:
            tests_by_mod.setdefault(imp_mod, []).append(
                {"path": test_mod.path, "count": test_count}
            )
            prod_mod = modules_by_name.get(imp_mod)
            if prod_mod is not None and prod_mod.context not in seen_ctx:
                seen_ctx.add(prod_mod.context)
                test_files_by_ctx.setdefault(prod_mod.context, {})[test_mod.path] = test_count

    modules_payload: list[dict[str, Any]] = []
    config_inputs: list[dict[str, Any]] = []
    sources_by_path: dict[str, str | None] = {}
    ctx_acc: dict[str, dict[str, int]] = {}
    ctx_cc_candidates: dict[str, list[dict[str, Any]]] = {}
    total_loc = 0
    total_classes = 0
    total_methods = 0
    total_functions = 0
    total_type_aliases = 0
    total_fields = 0
    total_constants = 0
    populated_modules = 0
    generated_modules = 0
    generated_loc = 0
    authored_modules = 0
    authored_loc = 0

    for mod in sorted(snapshot.modules, key=lambda m: m.module):
        zone = zone_policy.classify_zone(mod.module)
        all_fns = [*mod.functions]
        for cls in mod.classes:
            all_fns.extend(cls.methods)
        complexity_sum = sum(fn.complexity for fn in all_fns) if all_fns else 0
        complexity_max = max(fn.complexity for fn in all_fns) if all_fns else 0
        has_callables = bool(all_fns)

        # Build enriched Wave 35 complexity candidates for every callable in this module.
        mod_cc_candidates: list[dict[str, Any]] = []
        for fn in all_fns:
            qname = fn.qualified_name or fn.name
            fn_meta = state.fn_touch_meta.get((mod.module, qname))
            fn_temporal = compute_temporal_intervals(fn_meta, snapshot_ts=commit.file_ts)
            mod_cc_candidates.append(
                {
                    "module": mod.module,
                    "symbol": qname,
                    "file": mod.path,
                    "line": fn.lineno,
                    "end_line": fn.end_lineno,
                    "cc": fn.complexity,
                    "max_nesting_depth": fn.max_nesting_depth,
                    "loc": max(1, fn.end_lineno - fn.lineno + 1),
                    "churn": state.fn_churn.get((mod.module, qname), 0),
                    "last_touch_date": str(fn_temporal["last_touch_date"]),
                }
            )
        mod_cc_summary = _aggregate_complexity_summary(mod_cc_candidates)
        n_methods = sum(len(cls.methods) for cls in mod.classes)
        n_fields = sum(len(cls.fields) for cls in mod.classes)

        total_loc += mod.loc
        total_classes += len(mod.classes)
        total_methods += n_methods
        total_functions += len(mod.functions)
        total_type_aliases += len(mod.type_aliases)
        total_fields += n_fields
        total_constants += len(mod.constants)
        if mod.is_populated:
            populated_modules += 1

        # Partition module count and LOC between generated/asset and authored code.
        if mod.is_generated:
            generated_modules += 1
            generated_loc += mod.loc
        else:
            authored_modules += 1
            authored_loc += mod.loc

        ctx_name = mod.context or mod.module.split(".", 1)[0]
        acc = ctx_acc.setdefault(
            ctx_name,
            {
                "files": 0,
                "populated_files": 0,
                "loc": 0,
                "classes": 0,
                "methods": 0,
                "functions": 0,
                "type_aliases": 0,
                "complexity_sum": 0,
            },
        )
        acc["files"] += 1
        acc["populated_files"] += 1 if mod.is_populated else 0
        acc["loc"] += mod.loc
        acc["classes"] += len(mod.classes)
        acc["methods"] += n_methods
        acc["functions"] += len(mod.functions)
        acc["type_aliases"] += len(mod.type_aliases)
        acc["complexity_sum"] += complexity_sum

        # Accumulate Wave 35 callable complexity candidates across modules in this context.
        if mod_cc_candidates:
            ctx_cc_candidates.setdefault(ctx_name, []).extend(mod_cc_candidates)

        mod_source = (
            source_lookup(snapshot.rev, mod.path)
            if (source_lookup is not None and mod.path.endswith(".py"))
            else None
        )
        if mod_source is not None:
            sources_by_path[mod.path] = mod_source
        config_inputs.append(
            {
                "module_name": mod.module,
                "repo_path": mod.path,
                "source": mod_source,
            }
        )
        mod_effects = analyze_module_effects(mod_source, mod.path, mod.module)

        classes_payload = [
            _serialize_class(
                cls=cls,
                mod=mod,
                rev=snapshot.rev,
                churn=state.cls_churn.get((mod.module, cls.name), 0),
                source_lookup=source_lookup,
                mod_effects=mod_effects,
                mod_source=mod_source,
                cls_temporal=compute_temporal_intervals(
                    state.cls_touch_meta.get((mod.module, cls.name)),
                    snapshot_ts=commit.file_ts,
                ),
                fn_churn_map=state.fn_churn,
                fn_touch_meta_map=state.fn_touch_meta,
                snapshot_ts=commit.file_ts,
                project_symbols=project_symbols,
            )
            for cls in mod.classes
        ]
        functions_payload: list[dict[str, Any]] = []
        for fn in mod.functions:
            qname = fn.qualified_name or fn.name
            fn_key = (mod.module, qname)
            fn_temporal = compute_temporal_intervals(
                state.fn_touch_meta.get(fn_key),
                snapshot_ts=commit.file_ts,
            )
            fn_resolved, fn_occ, fn_distinct = _resolve_calls_for_function(
                fn, mod, project_symbols, owner_class=None
            )
            functions_payload.append(
                _serialize_callable(
                    fn=fn,
                    module_name=mod.module,
                    rev=snapshot.rev,
                    repo_path=mod.path,
                    source_lookup=source_lookup,
                    mod_effects=mod_effects,
                    fn_churn=state.fn_churn.get(fn_key, 0),
                    fn_temporal=fn_temporal,
                    calls_resolved=fn_resolved,
                    call_occurrences=fn_occ,
                    distinct_call_targets=fn_distinct,
                )
            )
        mapped_tests = sorted(
            tests_by_mod.get(mod.module, []),
            key=lambda item: str(item["path"]),
        )
        mod_recency = summarize_touch_window(
            state.mod_touch_meta.get(mod.path),
            current_index=index,
            current_ts=commit.file_ts,
        )
        mod_temporal = compute_temporal_intervals(
            state.mod_touch_meta.get(mod.path),
            snapshot_ts=commit.file_ts,
        )
        normalized_mod_path = mod.path.replace("\\", "/")
        while normalized_mod_path.startswith("./"):
            normalized_mod_path = normalized_mod_path[2:]
        normalized_mod_path = normalized_mod_path.lstrip("/")
        cov_entry = coverage_report.by_path.get(normalized_mod_path)
        coverage_pct = cov_entry.pct if cov_entry is not None else None
        doc_cov = compute_docstring_coverage(mod)
        quality_state = classify_module_quality(
            is_populated=mod.is_populated,
            is_generated=mod.is_generated,
            mapped_tests_count=len(mapped_tests),
            docstring_coverage=doc_cov,
            line_coverage_pct=coverage_pct,
        )
        modules_payload.append(
            {
                "id": f"mod:{mod.module}",
                "module_name": mod.module,
                "short_name": mod.module.removeprefix(f"{root_pkg}."),
                "repo_path": mod.path,
                "context": ctx_name,
                "layer": mod.layer,
                "zone": zone,
                "is_populated": mod.is_populated,
                "is_generated": mod.is_generated,
                "has_callables": has_callables,
                "loc": mod.loc,
                "doc": mod.doc.summary,
                "doc_responsibility": mod.doc.responsibility,
                "exports": list(mod.re_exports),
                "internal_imports": list(mod.internal_imports),
                "external_imports": list(mod.external_imports),
                "constants": [
                    {
                        "name": c.name,
                        "annotation": c.type_annotation,
                        "value": c.value,
                        "lineno": c.lineno,
                    }
                    for c in mod.constants
                ],
                "type_aliases": [
                    {"name": t.name, "value": t.value, "lineno": t.lineno} for t in mod.type_aliases
                ],
                "churn": state.mod_churn.get(mod.path, 0),
                **mod_recency,
                **mod_temporal,
                **_empty_fan_metrics(),
                "complexity_max": complexity_max,
                **mod_cc_summary,
                "complexity_sum": complexity_sum,
                "docstring_coverage": doc_cov,
                "coverage_pct": coverage_pct,
                "quality_state": quality_state,
                "quality_status": quality_state,
                "source_preview": _build_source_preview(source_lookup, snapshot.rev, mod.path),
                "effects": mod_effects,
                "mapped_tests": mapped_tests,
                "refs": sorted(state.mod_refs.get(mod.path, set())),
                "classes": classes_payload,
                "functions": functions_payload,
            }
        )

    contexts_payload: list[dict[str, Any]] = []
    for ctx_name, acc in sorted(ctx_acc.items()):
        ctx_cc_summary = _aggregate_complexity_summary(ctx_cc_candidates.get(ctx_name, ()))
        ctx_max_owner = ctx_cc_summary["max_cc_owner"]
        ctx_temporal = compute_temporal_intervals(
            state.ctx_touch_meta.get(ctx_name),
            snapshot_ts=commit.file_ts,
        )
        contexts_payload.append(
            {
                "id": f"ctx:{ctx_name}",
                "name": ctx_name,
                "zone": zone_policy.classify_zone(f"{root_pkg}.{ctx_name}"),
                "files": acc["files"],
                "populated_files": acc["populated_files"],
                "loc": acc["loc"],
                "classes": acc["classes"],
                "methods": acc["methods"],
                "functions": acc["functions"],
                "type_aliases": acc["type_aliases"],
                "complexity_max": int(ctx_max_owner["cc"]) if ctx_max_owner is not None else 0,
                **ctx_cc_summary,
                "complexity_sum": acc["complexity_sum"],
                "churn": state.ctx_churn.get(ctx_name, 0),
                **summarize_touch_window(
                    state.ctx_touch_meta.get(ctx_name),
                    current_index=index,
                    current_ts=commit.file_ts,
                ),
                **ctx_temporal,
                **_empty_fan_metrics(),
                "test_count": sum(test_files_by_ctx.get(ctx_name, {}).values()),
                "refs": sorted(state.ctx_refs.get(ctx_name, set())),
                "doc": _build_context_doc_payload(
                    ctx_name=ctx_name,
                    root_pkg=root_pkg,
                    ctx_modules=ctx_modules_map.get(ctx_name, ()),
                    modules_by_name=modules_by_name,
                    class_targets=class_targets,
                    function_targets=function_targets,
                ),
            }
        )

    added = sum(1 for d in deltas if d.change == "added")
    modified = sum(1 for d in deltas if d.change == "modified")
    removed = sum(1 for d in deltas if d.change == "removed")
    total_symbols = total_classes + total_methods + total_functions + total_type_aliases
    max_churn = max((int(m["churn"]) for m in modules_payload), default=0)

    edges_payload = build_edges(snapshot)

    # Compute collision-free direct/transitive fan and neutral instability across all levels.
    ctx_fan = _compute_fan_metrics(
        (str(c["id"]) for c in contexts_payload),
        [(str(e["source"]), str(e["target"])) for e in edges_payload["context_deps"]],
    )
    for ctx_dict in contexts_payload:
        ctx_dict.update(ctx_fan.get(str(ctx_dict["id"]), _empty_fan_metrics()))

    mod_fan = _compute_fan_metrics(
        (str(m["id"]) for m in modules_payload),
        [(str(e["source"]), str(e["target"])) for e in edges_payload["module_deps"]],
    )
    cls_ids: list[str] = []
    fn_ids: list[str] = []
    for mod_dict in modules_payload:
        mod_dict.update(mod_fan.get(str(mod_dict["id"]), _empty_fan_metrics()))
        for fn_dict in mod_dict["functions"]:
            fn_ids.append(str(fn_dict["id"]))
        for cls_dict in mod_dict["classes"]:
            cls_ids.append(str(cls_dict["id"]))
            for meth_dict in cls_dict["methods"]:
                fn_ids.append(str(meth_dict["id"]))

    cls_fan = _compute_fan_metrics(
        cls_ids,
        [(str(e["source"]), str(e["target"])) for e in edges_payload["class_relations"]],
    )
    fn_fan = _compute_fan_metrics(
        fn_ids,
        [(str(e["source"]), str(e["target"])) for e in edges_payload["call_edges"]],
    )
    for mod_dict in modules_payload:
        for fn_dict in mod_dict["functions"]:
            metrics_row = fn_fan.get(str(fn_dict["id"]), _empty_fan_metrics())
            fn_dict.update(metrics_row)
            fn_dict["fan_in_callers"] = int(metrics_row["fan_in_direct"] or 0)
        for cls_dict in mod_dict["classes"]:
            cls_dict.update(cls_fan.get(str(cls_dict["id"]), _empty_fan_metrics()))
            for meth_dict in cls_dict["methods"]:
                metrics_row = fn_fan.get(str(meth_dict["id"]), _empty_fan_metrics())
                meth_dict.update(metrics_row)
                meth_dict["fan_in_callers"] = int(metrics_row["fan_in_direct"] or 0)

    # Compute shortest boundary call paths to effectful callables and attach per function.
    func_effects_map: dict[str, list[dict[str, Any]]] = {}
    for mod_dict in modules_payload:
        for fn_dict in mod_dict["functions"]:
            if fn_dict["effects"]:
                func_effects_map[fn_dict["id"]] = fn_dict["effects"]
        for cls_dict in mod_dict["classes"]:
            for meth_dict in cls_dict["methods"]:
                if meth_dict["effects"]:
                    func_effects_map[meth_dict["id"]] = meth_dict["effects"]

    boundary_paths_map = compute_effect_boundary_paths(
        edges_payload["call_edges"],
        func_effects_map,
    )
    for mod_dict in modules_payload:
        for fn_dict in mod_dict["functions"]:
            fn_dict["boundary_paths"] = boundary_paths_map.get(fn_dict["id"], [])
        for cls_dict in mod_dict["classes"]:
            for meth_dict in cls_dict["methods"]:
                meth_dict["boundary_paths"] = boundary_paths_map.get(meth_dict["id"], [])

    effects_summary = summarize_commit_effects(modules_payload, edges_payload)
    empty_ctx_effects = {
        "table_version": EFFECTS_TABLE_VERSION,
        "total_modules": 0,
        "analyzed_modules": 0,
        "total_functions": 0,
        "analyzed_functions": 0,
        "category_counts": {cat: 0 for cat in EFFECT_CATEGORIES},
        "purity_counts": {st: 0 for st in PURITY_STATES},
    }
    for ctx_dict in contexts_payload:
        ctx_dict["effects"] = effects_summary["by_context"].get(ctx_dict["name"], empty_ctx_effects)

    config_analysis = analyze_commit_config(config_inputs, pyproject_text=pyproject_text)
    module_roles = config_analysis["module_roles"]
    module_refs = config_analysis["module_refs"]
    persistence_analysis = analyze_commit_persistence(config_inputs)
    persistence_roles = persistence_analysis["module_roles"]
    events_map_payload = analyze_commit_events(config_inputs)
    errors_analysis = analyze_commit_errors(config_inputs)
    error_summaries = errors_analysis["module_summaries"]
    concurrency_analysis = analyze_commit_concurrency(config_inputs)
    concurrency_summaries = concurrency_analysis["module_summaries"]
    default_error_summary: dict[str, int] = {
        "raises_count": 0,
        "catches_count": 0,
        "broad_catch_count": 0,
        "conversion_count": 0,
    }
    default_concurrency_summary: dict[str, Any] = {
        "has_async": False,
        "has_threads": False,
        "has_processes": False,
        "has_locks": False,
        "has_shared_mutable_state": False,
        "marker_count": 0,
        "shared_state_count": 0,
    }
    for mod_dict in modules_payload:
        mod_name = str(mod_dict["module_name"])
        mod_dict["config_role"] = module_roles.get(mod_name, "none")
        mod_dict["config_refs"] = module_refs.get(mod_name, [])
        mod_dict["persistence_role"] = persistence_roles.get(mod_name, "none")
        mod_dict["error_summary"] = error_summaries.get(mod_name, dict(default_error_summary))
        mod_dict["concurrency_summary"] = concurrency_summaries.get(
            mod_name, dict(default_concurrency_summary)
        )

    architecture_rules_payload = evaluate_architecture_rules(
        rule_set,
        contexts_payload,
        modules_payload,
        edges_payload,
    )

    public_surface_payload = extract_public_surface(
        modules_payload,
        sources_by_path,
        pyproject_text=pyproject_text,
    )

    uv_lock_text = source_lookup(snapshot.rev, "uv.lock") if source_lookup else None
    package_json_text = source_lookup(snapshot.rev, "package.json") if source_lookup else None
    package_lock_text = source_lookup(snapshot.rev, "package-lock.json") if source_lookup else None
    notices_text = source_lookup(snapshot.rev, "THIRD_PARTY_NOTICES.md") if source_lookup else None
    sbom_cdx_text = source_lookup(snapshot.rev, "sbom.cdx.json") if source_lookup else None
    sbom_spdx_text = source_lookup(snapshot.rev, "sbom.spdx.json") if source_lookup else None
    vuln_report_text = source_lookup(snapshot.rev, "vulns.json") if source_lookup else None
    external_deps_payload = analyze_external_dependencies(
        modules=modules_payload,
        pyproject_text=pyproject_text,
        uv_lock_text=uv_lock_text,
        package_json_text=package_json_text,
        package_lock_text=package_lock_text,
        notices_text=notices_text,
        sbom_text=sbom_cdx_text if sbom_cdx_text is not None else sbom_spdx_text,
        vuln_report_text=vuln_report_text,
    )

    codeowners_files: dict[str, str | None] = {
        path: (source_lookup(snapshot.rev, path) if source_lookup else None)
        for path in CODEOWNERS_CANDIDATE_PATHS
    }
    ownership_map_payload = analyze_commit_ownership(
        modules=modules_payload,
        contexts=contexts_payload,
        sources_by_path=sources_by_path,
        codeowners_files=codeowners_files,
        pyproject_text=pyproject_text,
        mod_touch_meta=state.mod_touch_meta,
        ctx_touch_meta=state.ctx_touch_meta,
        commit_history_meta=commit_history_meta,
        current_ts=commit.file_ts,
    )
    duplication_analysis = analyze_commit_duplication(
        modules=modules_payload,
        sources_by_path=sources_by_path,
    )
    clone_summaries = duplication_analysis["module_summaries"]
    commit_ref_evidences, ctx_ref_evidences, mod_ref_evidences = _build_ref_evidences(
        commit=commit,
        snapshot=snapshot,
        sources_by_path=sources_by_path,
    )
    for ctx_dict in contexts_payload:
        ctx_name = str(ctx_dict["name"])
        ctx_dict["ownership"] = ownership_map_payload["by_context"][ctx_name]
        ctx_dict["ref_evidences"] = ctx_ref_evidences.get(ctx_name, {})
    for mod_dict in modules_payload:
        mod_name = str(mod_dict["module_name"])
        mod_dict["ownership"] = ownership_map_payload["by_module"][mod_name]
        mod_dict["clone_summary"] = clone_summaries.get(
            mod_name,
            {"group_count": 0, "occurrence_count": 0, "max_lines": 0},
        )
        mod_dict["ref_evidences"] = mod_ref_evidences.get(mod_name, {})

    # Compute Wave 36 test adequacy denominators, branch freshness, and live risk rows.
    test_double_modules = detect_test_double_modules(
        snapshot.test_modules,
        source_lookup,
        snapshot.rev,
    )
    coverage_artifact: dict[str, Any] | None = (
        {
            "artifact_commit": "",
            "artifact_date": coverage_report.measured_at or "",
            "artifact_tool": coverage_report.source or "",
            "by_path": {
                path: {
                    "covered": None,
                    "total": None,
                    "line_covered": entry.covered_lines,
                    "line_total": entry.total_lines,
                    "uncovered_branches": [],
                }
                for path, entry in coverage_report.by_path.items()
            },
        }
        if coverage_report.available
        else None
    )
    errors_by_function = errors_analysis["errors_map"]["by_function"]
    modules_by_ctx: dict[str, list[dict[str, Any]]] = {}
    for mod_dict in modules_payload:
        mod_dict["test_adequacy"] = build_module_test_adequacy(
            mod_dict,
            errors_by_function=errors_by_function,
            coverage_artifact=coverage_artifact,
            commit_sha=commit.sha,
            test_double_modules=test_double_modules,
        )
        modules_by_ctx.setdefault(str(mod_dict["context"]), []).append(mod_dict)
    for ctx_dict in contexts_payload:
        ctx_name = str(ctx_dict["name"])
        ctx_dict["test_adequacy"] = build_context_test_adequacy(
            modules_by_ctx.get(ctx_name, ()),
        )
    live_risk_rows = build_live_risk_rows(modules_payload)

    # Read optional Wave 37 mutation and suite execution artifacts offline.
    mutation_raw: dict[str, Any] | None = None
    suite_raw: dict[str, Any] | None = None
    if source_lookup is not None:
        for candidate in MUTATION_ARTIFACT_PATHS:
            raw_text = source_lookup(snapshot.rev, candidate)
            if raw_text is not None:
                mutation_raw = parse_json_artifact(raw_text)
                if mutation_raw is not None:
                    break
        for candidate in SUITE_ARTIFACT_PATHS:
            raw_text = source_lookup(snapshot.rev, candidate)
            if raw_text is not None:
                suite_raw = parse_json_artifact(raw_text)
                if suite_raw is not None:
                    break

    mutation_by_module = build_mutation_adequacy_by_module(
        modules_payload,
        mutation_raw,
        commit.sha,
        ancestor_shas=ancestor_shas,
    )
    for mod_dict in modules_payload:
        mod_dict["mutation_adequacy"] = mutation_by_module[str(mod_dict["module_name"])]
    for ctx_dict in contexts_payload:
        ctx_name = str(ctx_dict["name"])
        ctx_dict["mutation_adequacy"] = aggregate_context_mutation_adequacy(
            [m["mutation_adequacy"] for m in modules_by_ctx.get(ctx_name, ())]
        )
    suite_execution_payload = build_suite_execution(
        suite_raw,
        commit.sha,
        ancestor_shas=ancestor_shas,
    )

    # Probe static delivery pipeline manifests, workflows, and optional runtime/CI artifacts.
    workflow_files: dict[str, str | None] = {
        path: (source_lookup(snapshot.rev, path) if source_lookup else None)
        for path in discovered_workflow_paths
    }
    makefile_text = source_lookup(snapshot.rev, "Makefile") if source_lookup else None
    ci_results_text = source_lookup(snapshot.rev, "ci_results.json") if source_lookup else None
    runtime_overlay_text = (
        source_lookup(snapshot.rev, "runtime_overlay.json") if source_lookup else None
    )
    delivery_map_payload = analyze_commit_delivery(
        workflow_files=workflow_files,
        pyproject_text=pyproject_text,
        package_json_text=package_json_text,
        makefile_text=makefile_text,
        ci_results_text=ci_results_text,
    )
    runtime_overlay_payload = analyze_runtime_overlay(
        runtime_overlay_text=runtime_overlay_text,
        edges_payload=edges_payload,
        modules_payload=modules_payload,
        commit_sha=commit.sha,
        short_sha=commit.short_sha,
    )

    # Extract commit-scoped project documentation snapshots for Project Home.
    project_docs_payload = {
        "readme": _extract_project_doc(
            source_lookup,
            snapshot.rev,
            commit.short_sha,
            ("README.md",),
        ),
        "context_map": _extract_project_doc(
            source_lookup,
            snapshot.rev,
            commit.short_sha,
            ("CONTEXT-MAP.md", "docs/CONTEXT-MAP.md"),
        ),
        "glossary": _extract_project_doc(
            source_lookup,
            snapshot.rev,
            commit.short_sha,
            ("docs/GLOSSARY.md",),
        ),
    }

    return {
        "index": index,
        "sha": commit.sha,
        "short_sha": commit.short_sha,
        "parent": commit.parent,
        "parents": list(commit.parents),
        "iso_date": commit.iso_date,
        "file_ts": commit.file_ts,
        "ingestion_state": "ready",
        "author": commit.author,
        "subject": commit.subject,
        "body": commit.body,
        "category": classify_commit_category(commit.sha, commit.subject),
        "refs": list(commit.refs),
        "churn_available": max_churn > 0,
        "max_churn": max_churn,
        "asset_summary": {
            "generated_modules": generated_modules,
            "generated_loc": generated_loc,
            "authored_modules": authored_modules,
            "authored_loc": authored_loc,
        },
        "symbol_counts": {
            "snapshot_callables_types": total_symbols,
            "snapshot_classes": total_classes,
            "snapshot_methods": total_methods,
            "snapshot_functions": total_functions,
            "snapshot_type_aliases": total_type_aliases,
            "snapshot_fields": total_fields,
            "snapshot_constants": total_constants,
        },
        "changed_files": [
            {
                "status": ch.status,
                "path": ch.repo_path,
                **({"previous_path": ch.previous_path} if ch.previous_path is not None else {}),
            }
            for ch in commit.changed_files
        ],
        "metrics": {
            "total_modules": len(snapshot.modules),
            "populated_modules": populated_modules,
            "total_loc": total_loc,
            "total_classes": total_classes,
            "total_methods": total_methods,
            "total_functions": total_functions,
            "total_type_aliases": total_type_aliases,
            "total_symbols": total_symbols,
            "total_tests": sum(len(t.test_names) for t in snapshot.test_modules),
            "added": added,
            "modified": modified,
            "removed": removed,
        },
        "deltas": [
            {
                "change": d.change,
                "module": d.module,
                "kind": d.kind,
                "symbol": d.symbol,
                "summary": d.summary,
                "detail": d.detail,
            }
            for d in deltas
        ],
        "adrs": sorted(snapshot.adr_files),
        "specs": sorted(snapshot.spec_files),
        "ref_evidences": commit_ref_evidences,
        "contexts": contexts_payload,
        "modules": modules_payload,
        "edges": edges_payload,
        "architecture_rules": architecture_rules_payload,
        "coverage_status": coverage_report.to_dict(),
        "quality_rules": {
            "docstring_threshold": QUALITY_DOCSTRING_THRESHOLD,
            "coverage_threshold_pct": QUALITY_COVERAGE_THRESHOLD_PCT,
            "coverage_field": "coverage_pct",
            "complete_rule": (
                "mapped_tests > 0 AND docstring_coverage >= 80% "
                "(or coverage_pct >= 80% when artifact supplied)"
            ),
        },
        "effects_summary": effects_summary,
        "config_map": config_analysis["config_map"],
        "persistence_map": persistence_analysis["persistence_map"],
        "events_map": events_map_payload,
        "errors_map": errors_analysis["errors_map"],
        "concurrency_map": concurrency_analysis["concurrency_map"],
        "public_surface": public_surface_payload,
        "external_deps": external_deps_payload,
        "ownership_map": ownership_map_payload,
        "duplication_map": duplication_analysis["duplication_map"],
        "delivery_map": delivery_map_payload,
        "runtime_overlay": runtime_overlay_payload,
        "live_risk_rows": live_risk_rows,
        "suite_execution": suite_execution_payload,
        "project_docs": project_docs_payload,
    }


def build_atlas_payload(
    commits: Sequence[CommitRecord],
    snapshots: Sequence[RepoSnapshot],
    deltas_list: Sequence[Sequence[SymbolDelta]],
    external_lineage: dict[tuple[str, str, str], dict[str, str]] | None = None,
    *,
    branches: Sequence[BranchRecord] | None = None,
    default_branch: str | None = None,
    repo_name: str = "ATL",
    brand_mark: str | None = None,
    repo_root: str = "",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
    source_lookup: SourceLookup | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the complete `schema_version: "1.1"` temporal Atlas JSON payload."""

    # Enforce strict 1:1 alignment across commits, snapshots, and deltas.
    if not (len(commits) == len(snapshots) == len(deltas_list)):
        raise SnapshotMismatchError(
            "commits, snapshots, and deltas_list must have equal length; got "
            f"{len(commits)}, {len(snapshots)}, {len(deltas_list)}"
        )

    policy = zone_policy or ZonePolicy.default_hexagonal(root_pkg)
    mark = brand_mark if brand_mark is not None else derive_brand_mark(repo_name)
    timestamp = generated_at if generated_at is not None else datetime.now(UTC).isoformat()

    # Resolve baseline default branch and active target branch for WORKTREE attachment.
    if default_branch is not None:
        resolved_default_branch = default_branch
    elif branches:
        default_obj = next((b for b in branches if b.is_default), branches[0])
        resolved_default_branch = default_obj.name
    else:
        resolved_default_branch = "main"

    if branches:
        current_obj = next(
            (b for b in branches if b.is_current),
            next((b for b in branches if b.is_default), branches[0]),
        )
        target_branch_name = current_obj.name
    else:
        target_branch_name = resolved_default_branch

    branches_payload, branch_names_by_index, head_sha = _build_branches_payload(
        commits=commits,
        branches=branches,
        resolved_default_branch=resolved_default_branch,
        target_branch_name=target_branch_name,
    )

    # Walk timeline unioning all parent states while keeping sibling branches isolated.
    state_by_sha: dict[str, CumulativeState] = {}
    ancestors_by_sha: dict[str, set[str]] = {}
    public_surface_by_sha: dict[str, dict[str, Any]] = {}
    external_deps_by_sha: dict[str, dict[str, Any]] = {}
    persistence_map_by_sha: dict[str, dict[str, Any]] = {}
    lineage_records: dict[str, dict[str, Any]] = {}
    commit_history_meta: dict[str, dict[str, Any]] = {}
    discovered_workflows: set[str] = set(DEFAULT_WORKFLOW_PATHS)
    doc_latest_path_rev: dict[str, tuple[str, str]] = {}
    commits_payload: list[dict[str, Any]] = []

    for index, (commit, snapshot, deltas) in enumerate(
        zip(commits, snapshots, deltas_list, strict=True)
    ):
        for changed in commit.changed_files:
            rel_path = changed.repo_path
            if rel_path.startswith(".github/workflows/") and rel_path.endswith((".yml", ".yaml")):
                discovered_workflows.add(rel_path)
        commit_history_meta[commit.sha] = {
            "author": commit.author,
            "subject": commit.subject,
            "file_ts": commit.file_ts,
            "short_sha": commit.short_sha,
            "index": index,
        }
        parent_shas = (
            commit.parents if commit.parents else ((commit.parent,) if commit.parent else ())
        )
        ancestors: set[str] = set()
        for p_sha in parent_shas:
            ancestors.add(p_sha)
            ancestors.update(ancestors_by_sha.get(p_sha, ()))
        ancestors_by_sha[commit.sha] = ancestors
        parent_states = [state_by_sha[p] for p in parent_shas if p in state_by_sha]
        state = (
            CumulativeState.merge_from(parent_states) if parent_states else CumulativeState.empty()
        )
        update_cumulative_metrics(state, commit, snapshot, deltas, commit_index=index)
        state_by_sha[commit.sha] = state
        _update_lineage_history(lineage_records, index, commit, deltas)

        # Record latest path and revision per canonical ADR/SPEC ID for single fetch.
        for doc_path in (*snapshot.adr_files, *snapshot.spec_files):
            doc_id = extract_doc_id_from_path(doc_path)
            doc_latest_path_rev[doc_id] = (doc_path, commit.sha)

        entry = _build_commit_entry(
            index=index,
            commit=commit,
            snapshot=snapshot,
            deltas=deltas,
            state=state,
            commit_history_meta=commit_history_meta,
            discovered_workflow_paths=sorted(discovered_workflows),
            root_pkg=root_pkg,
            zone_policy=policy,
            source_lookup=source_lookup,
            ancestor_shas=ancestors,
        )
        parent_surface = public_surface_by_sha.get(parent_shas[0]) if parent_shas else None
        entry["public_surface_diff"] = (
            diff_public_surfaces(parent_surface, entry["public_surface"])
            if parent_surface is not None
            else empty_public_surface_diff(entry["public_surface"])
        )
        public_surface_by_sha[commit.sha] = entry["public_surface"]
        parent_deps = external_deps_by_sha.get(parent_shas[0]) if parent_shas else None
        version_diff = (
            diff_external_dependencies(parent_deps, entry["external_deps"])
            if parent_deps is not None
            else []
        )
        entry["external_deps"]["version_diff_vs_parent"] = version_diff
        entry["external_deps"]["summary"]["version_change_count"] = len(version_diff)
        external_deps_by_sha[commit.sha] = entry["external_deps"]
        parent_persistence = persistence_map_by_sha.get(parent_shas[0]) if parent_shas else None
        entry["persistence_map"]["schema_diffs"] = diff_persistence_maps(
            parent_persistence,
            entry["persistence_map"],
        )
        persistence_map_by_sha[commit.sha] = entry["persistence_map"]
        entry["branches"] = sorted(branch_names_by_index.get(index, []))
        commits_payload.append(entry)

    # Fetch and parse each recognized ADR/SPEC document once at its latest commit.
    documents: dict[str, dict[str, str]] = {}
    if source_lookup is not None:
        for doc_id, (doc_path, rev) in sorted(doc_latest_path_rev.items()):
            raw = source_lookup(rev, doc_path)
            if raw is not None:
                documents[doc_id] = parse_adr_spec_document(doc_path, raw)

    if external_lineage:
        _merge_external_lineage(lineage_records, external_lineage)

    # Summarize all-branches lineage record counts grouped by symbol kind.
    lineage_by_kind: dict[str, int] = {}
    for item in lineage_records.values():
        kind = str(item.get("kind", ""))
        lineage_by_kind[kind] = lineage_by_kind.get(kind, 0) + 1

    detected_languages = _detect_languages(
        commits_payload[-1]["modules"] if commits_payload else ()
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "repo_name": repo_name,
        "languages": detected_languages,
        "brand_mark": mark,
        "root_pkg": root_pkg,
        "repo_root": repo_root,
        "generated_at": timestamp,
        "head_sha": head_sha,
        "default_branch": resolved_default_branch,
        "branches": branches_payload,
        "provisional_metrics": any(c.get("ingestion_state") != "ready" for c in commits_payload),
        "commits": commits_payload,
        "lineage": dict(sorted(lineage_records.items())),
        "lineage_summary": {
            "all_branches_total": len(lineage_records),
            "by_kind": dict(sorted(lineage_by_kind.items())),
        },
        "documents": documents,
    }


__all__: list[str] = ["SourceLookup", "build_atlas_payload"]
