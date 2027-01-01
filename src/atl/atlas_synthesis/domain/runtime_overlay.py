"""Pure stdlib optional runtime artifact overlay reconciler (A8).

Reconciles an optional user-supplied ``runtime_overlay.json`` artifact against
static snapshot modules and dependency/call edges without ever estimating
execution from static graphs or labeling unobserved items as dead code.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"

_ABSENT_REASON = (
    "No structured runtime artifact supplied (runtime_overlay.json). "
    "Static dependencies alone never estimate runtime execution or identify dead code."
)

_DEFAULT_CAVEATS: tuple[str, ...] = (
    "Unobserved in this runtime artifact does not mean dead, unused, or safe to remove.",
    "Without a supplied structured runtime artifact, execution is never estimated from static "
    "graphs.",
)


def _normalize_node_id(raw: str) -> str:
    """Strip canonical graph prefixes (``mod:``, ``fn:``) for cross-source matching."""
    if raw.startswith("mod:"):
        return raw[4:]
    if raw.startswith("fn:"):
        return raw[3:]
    return raw


def _compute_commit_match(artifact_sha: str, commit_sha: str, short_sha: str) -> str:
    """Classify provenance alignment between runtime artifact SHA and snapshot SHA."""
    normalized_artifact = artifact_sha.strip().lower()
    if not normalized_artifact:
        return "undeclared"
    candidates = {commit_sha.strip().lower(), short_sha.strip().lower()}
    candidates.discard("")
    if normalized_artifact in candidates:
        return "exact"
    return "mismatch"


def _unavailable_payload(reason: str) -> dict[str, Any]:
    """Return an honest unavailable ``runtime_overlay`` payload."""
    return {
        "available": False,
        "schema_version": RUNTIME_OVERLAY_SCHEMA_VERSION,
        "reason": reason,
        "provenance": None,
        "commit_match": "none",
        "edges": [],
        "modules": [],
        "summary": {
            "static_edge_count": 0,
            "static_and_observed_count": 0,
            "static_only_unobserved_count": 0,
            "observed_only_count": 0,
            "observed_module_count": 0,
        },
        "caveats": list(_DEFAULT_CAVEATS),
    }


def _collect_static_edges(edges_payload: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    """Collect normalized ``(source, target, kind)`` static edges from Atlas graph payload."""
    static_edges: set[tuple[str, str, str]] = set()

    # Read module import edges from either `module_edges` or `module_deps`.
    raw_module_edges = edges_payload.get("module_edges")
    if not isinstance(raw_module_edges, list):
        raw_module_edges = edges_payload.get("module_deps")
    if isinstance(raw_module_edges, list):
        for edge in raw_module_edges:
            if not isinstance(edge, Mapping):
                continue
            src = edge.get("source")
            dst = edge.get("target")
            if isinstance(src, str) and isinstance(dst, str):
                static_edges.add((_normalize_node_id(src), _normalize_node_id(dst), "import"))

    # Read static callable edges.
    raw_call_edges = edges_payload.get("call_edges")
    if isinstance(raw_call_edges, list):
        for edge in raw_call_edges:
            if not isinstance(edge, Mapping):
                continue
            src = edge.get("source")
            dst = edge.get("target")
            if isinstance(src, str) and isinstance(dst, str):
                static_edges.add((_normalize_node_id(src), _normalize_node_id(dst), "call"))

    return static_edges


def analyze_runtime_overlay(
    *,
    runtime_overlay_text: str | None,
    edges_payload: Mapping[str, Any],
    modules_payload: Sequence[Mapping[str, Any]],
    commit_sha: str,
    short_sha: str,
) -> dict[str, Any]:
    """Reconcile an optional ``runtime_overlay.json`` artifact against static snapshot data.

    Args:
        runtime_overlay_text: Raw ``runtime_overlay.json`` content, or ``None`` when absent.
        edges_payload: Serialized commit ``edges`` dictionary.
        modules_payload: Serialized commit ``modules`` sequence.
        commit_sha: Full SHA of the current snapshot commit.
        short_sha: Short SHA of the current snapshot commit.

    Returns:
        Deterministic JSON-serializable ``runtime_overlay`` payload dictionary.
    """
    if runtime_overlay_text is None or not runtime_overlay_text.strip():
        return _unavailable_payload(_ABSENT_REASON)

    try:
        parsed = json.loads(runtime_overlay_text)
    except json.JSONDecodeError as exc:
        return _unavailable_payload(f"Malformed runtime_overlay.json artifact ({exc.msg}).")

    if not isinstance(parsed, dict):
        return _unavailable_payload(
            "Malformed runtime_overlay.json artifact (root JSON value must be an object)."
        )

    raw_observed_modules = parsed.get("observed_modules", [])
    raw_observed_edges = parsed.get("observed_edges", [])
    if not isinstance(raw_observed_modules, list) or not isinstance(raw_observed_edges, list):
        return _unavailable_payload(
            "Malformed runtime_overlay.json artifact "
            "(observed_modules and observed_edges must be JSON arrays)."
        )

    # Extract provenance fields with explicit string defaults.
    source = str(parsed.get("source") or "runtime_overlay.json")
    artifact_sha = str(parsed.get("commit_sha") or "")
    collected_at = str(parsed.get("collected_at") or "")
    command_or_env = str(parsed.get("command_or_env") or "")
    schema_version = str(parsed.get("schema_version") or RUNTIME_OVERLAY_SCHEMA_VERSION)
    commit_match = _compute_commit_match(artifact_sha, commit_sha, short_sha)

    # Aggregate observed runtime edge counts keyed by normalized (source, target, kind).
    observed_edges: dict[tuple[str, str, str], int] = {}
    for item in raw_observed_edges:
        if not isinstance(item, Mapping):
            continue
        src = item.get("source")
        dst = item.get("target")
        kind = str(item.get("kind") or "import")
        if kind not in ("import", "call"):
            kind = "import"
        if not (isinstance(src, str) and isinstance(dst, str)):
            continue
        raw_count = item.get("count", 0)
        count = int(raw_count) if isinstance(raw_count, (int, float)) else 0
        key = (_normalize_node_id(src), _normalize_node_id(dst), kind)
        observed_edges[key] = observed_edges.get(key, 0) + count

    # Reconcile static and observed edges into three disjoint buckets.
    static_edges = _collect_static_edges(edges_payload)
    all_edge_keys = sorted(static_edges | set(observed_edges.keys()))
    reconciled_edges: list[dict[str, Any]] = []
    static_and_observed_count = 0
    static_only_unobserved_count = 0
    observed_only_count = 0

    for src, dst, kind in all_edge_keys:
        in_static = (src, dst, kind) in static_edges
        obs_count = observed_edges.get((src, dst, kind), 0)
        in_observed = (src, dst, kind) in observed_edges
        if in_static and in_observed:
            status = "static_and_observed"
            static_and_observed_count += 1
        elif in_static:
            status = "static_only_unobserved"
            static_only_unobserved_count += 1
        else:
            status = "observed_only_unmatched"
            observed_only_count += 1
        reconciled_edges.append(
            {
                "source": src,
                "target": dst,
                "kind": kind,
                "status": status,
                "observed_count": obs_count,
            }
        )

    # Aggregate observed runtime module counts and reconcile against static modules.
    static_modules = {
        str(mod.get("module_name", "")) for mod in modules_payload if mod.get("module_name")
    }
    observed_modules: dict[str, int] = {}
    for item in raw_observed_modules:
        if not isinstance(item, Mapping):
            continue
        mod_name = item.get("module")
        if not isinstance(mod_name, str) or not mod_name:
            continue
        raw_count = item.get("call_count", 0)
        count = int(raw_count) if isinstance(raw_count, (int, float)) else 0
        norm_mod = _normalize_node_id(mod_name)
        observed_modules[norm_mod] = observed_modules.get(norm_mod, 0) + count

    all_modules = sorted(static_modules | set(observed_modules.keys()))
    reconciled_modules: list[dict[str, Any]] = []
    for mod_name in all_modules:
        in_static = mod_name in static_modules
        in_observed = mod_name in observed_modules
        obs_count = observed_modules.get(mod_name, 0)
        if in_static and in_observed:
            status = "static_and_observed"
        elif in_static:
            status = "static_only_unobserved"
        else:
            status = "observed_only_unmatched"
        reconciled_modules.append(
            {
                "module": mod_name,
                "status": status,
                "observed_count": obs_count,
            }
        )

    return {
        "available": True,
        "schema_version": schema_version,
        "reason": None,
        "provenance": {
            "source": source,
            "commit_sha": artifact_sha,
            "collected_at": collected_at,
            "command_or_env": command_or_env,
        },
        "commit_match": commit_match,
        "edges": reconciled_edges,
        "modules": reconciled_modules,
        "summary": {
            "static_edge_count": len(static_edges),
            "static_and_observed_count": static_and_observed_count,
            "static_only_unobserved_count": static_only_unobserved_count,
            "observed_only_count": observed_only_count,
            "observed_module_count": len(observed_modules),
        },
        "caveats": list(_DEFAULT_CAVEATS),
    }


__all__: list[str] = ["RUNTIME_OVERLAY_SCHEMA_VERSION", "analyze_runtime_overlay"]
