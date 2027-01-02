"""Pure Wave 37 mutation adequacy and suite execution artifact parsers.

Responsibility:
    Parse pre-generated offline mutation adequacy artifacts and suite execution
    artifacts without executing subprocesses or test runners. Classify artifact
    freshness strictly against git commit ancestry, enforce honest
    `not_measured` absence when no artifact is supplied, separate non-scoring
    mutants (`equivalent_or_ignored`, `timeout_or_error`, `uncovered_mutants`)
    from `killed`/`generated`, and aggregate per-module and per-context payloads.

Key dependencies:
    Standard library only (`collections.abc`, `json`, `typing`) plus
    `atl.atlas_synthesis.domain.test_adequacy.resolve_branch_freshness`.

Public exports:
    `MAX_SKIPPED_REASONS`, `MAX_SLOWEST_TESTS`, `MUTATION_ARTIFACT_PATHS`,
    `SUITE_ARTIFACT_PATHS`, `aggregate_context_mutation_adequacy`,
    `build_mutation_adequacy_by_module`, `build_suite_execution`,
    `classify_artifact_freshness`, `empty_mutation_adequacy`,
    `empty_suite_execution`, `parse_json_artifact`.

Import side effects:
    None.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Final

from atl.atlas_synthesis.domain.test_adequacy import resolve_branch_freshness

MUTATION_ARTIFACT_PATHS: Final[tuple[str, ...]] = (".atl/mutation.json",)
SUITE_ARTIFACT_PATHS: Final[tuple[str, ...]] = (".atl/suite.json",)
MAX_SLOWEST_TESTS: Final[int] = 25
MAX_SKIPPED_REASONS: Final[int] = 50

_FRESHNESS_PRECEDENCE: Final[dict[str, int]] = {
    "none": 0,
    "unknown": 1,
    "divergent": 2,
    "ancestor": 3,
    "same_commit": 4,
}

_KILLED_STATUSES: Final[frozenset[str]] = frozenset({"killed", "caught"})
_SURVIVED_STATUSES: Final[frozenset[str]] = frozenset({"survived", "missed"})
_EQUIVALENT_STATUSES: Final[frozenset[str]] = frozenset(
    {"equivalent", "ignored", "skipped", "unviable", "equivalent_or_ignored"}
)
_TIMEOUT_STATUSES: Final[frozenset[str]] = frozenset(
    {"timeout", "error", "suspicious", "runtimeerror", "timeout_or_error"}
)
_UNCOVERED_STATUSES: Final[frozenset[str]] = frozenset(
    {"uncovered", "nocoverage", "not_checked", "uncovered_mutants"}
)


def _normalize_posix_path(raw_path: str) -> str:
    """Normalize a repository-relative path to clean POSIX form."""
    normalized = raw_path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _to_optional_int(value: Any) -> int | None:
    """Convert numeric values to ``int`` while preserving ``None`` absence."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_non_neg_int(value: Any) -> int:
    """Convert numeric values to non-negative ``int``, defaulting to ``0``."""
    parsed = _to_optional_int(value)
    if parsed is None or parsed < 0:
        return 0
    return parsed


def _to_optional_float(value: Any) -> float | None:
    """Convert numeric values to rounded ``float`` while preserving ``None``."""
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed < 0.0:
        return None
    return round(parsed, 4)


def _survivor_sort_key(item: dict[str, Any]) -> tuple[str, int, str, str, str]:
    """Return deterministic sort key ``(file, line, symbol, operator, id)``."""
    return (
        str(item["file"]),
        int(item["line"]),
        str(item["symbol"]),
        str(item["operator"]),
        str(item["id"]),
    )


def parse_json_artifact(raw_text: str | None) -> dict[str, Any] | None:
    """Parse an optional JSON artifact string into a dictionary.

    Args:
        raw_text: Raw UTF-8 JSON content read from the repository, or ``None``.

    Returns:
        Parsed top-level dictionary, or ``None`` when absent, empty, malformed,
        or not a JSON object.
    """
    if not raw_text:
        return None
    try:
        parsed = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def classify_artifact_freshness(
    artifact_commit: str | None,
    snapshot_sha: str,
    ancestor_shas: set[str] | frozenset[str] | None = None,
) -> str:
    """Classify artifact commit freshness against snapshot git ancestry.

    Args:
        artifact_commit: Commit SHA recorded in artifact metadata, or ``None``
            when no artifact was supplied.
        snapshot_sha: Active snapshot commit SHA.
        ancestor_shas: Optional set of strict ancestor SHAs for ``snapshot_sha``.

    Returns:
        One of ``"same_commit"``, ``"ancestor"``, ``"divergent"``,
        ``"unknown"``, or ``"none"``.
    """
    if artifact_commit is None:
        return "none"
    anc_set = set(ancestor_shas) if ancestor_shas is not None else None
    return resolve_branch_freshness(artifact_commit, snapshot_sha, anc_set)


def empty_mutation_adequacy(scope_files_total: int = 0) -> dict[str, Any]:
    """Return strict ``not_measured`` mutation adequacy payload with no estimates."""
    return {
        "status": "not_measured",
        "killed": None,
        "generated": None,
        "survived": None,
        "equivalent_or_ignored": 0,
        "timeout_or_error": 0,
        "uncovered_mutants": 0,
        "freshness": "none",
        "artifact_tool": "",
        "artifact_version": "",
        "artifact_commit": "",
        "artifact_date": "",
        "scope_files_included": 0,
        "scope_files_total": max(0, scope_files_total),
        "survivors": [],
    }


def empty_suite_execution() -> dict[str, Any]:
    """Return strict ``not_measured`` suite execution payload with no estimates."""
    return {
        "status": "not_measured",
        "total": None,
        "passed": None,
        "failed": None,
        "skipped": None,
        "collection_errors": None,
        "duration_seconds": None,
        "freshness": "none",
        "artifact_commit": "",
        "artifact_branch": "",
        "artifact_date": "",
        "artifact_origin": "",
        "command": "",
        "slowest_tests": [],
        "flaky_tests": [],
        "skipped_with_reason": [],
    }


def _coerce_artifact_dict(artifact: dict[str, Any] | str | None) -> dict[str, Any] | None:
    """Normalize an artifact supplied as dict, JSON string, or ``None``."""
    if artifact is None:
        return None
    if isinstance(artifact, str):
        return parse_json_artifact(artifact)
    return artifact if isinstance(artifact, dict) else None


def _normalize_survivor(
    raw: dict[str, Any],
    default_file: str,
    default_module: str,
    fallback_index: int,
) -> dict[str, Any]:
    """Normalize one surviving mutant record into the shared JSON contract."""
    file_path = _normalize_posix_path(str(raw.get("file") or default_file))
    module_name = str(raw.get("module") or default_module)
    mutant_id = str(raw.get("id") or f"{module_name}:{fallback_index}")
    return {
        "id": mutant_id,
        "file": file_path,
        "line": _to_non_neg_int(raw.get("line")),
        "operator": str(raw.get("operator") or ""),
        "symbol": str(raw.get("symbol") or ""),
        "module": module_name,
        "diff_hint": str(raw.get("diff_hint") or ""),
    }


def _classify_mutant_status(raw_status: Any) -> str:
    """Map raw mutation outcome label to a canonical counter bucket."""
    token = str(raw_status or "").strip().lower()
    if token in _KILLED_STATUSES:
        return "killed"
    if token in _SURVIVED_STATUSES:
        return "survived"
    if token in _EQUIVALENT_STATUSES:
        return "equivalent_or_ignored"
    if token in _TIMEOUT_STATUSES:
        return "timeout_or_error"
    if token in _UNCOVERED_STATUSES:
        return "uncovered_mutants"
    return "ignored_unknown"


def _resolve_mutation_status(freshness: str, partial: bool) -> str:
    """Resolve mutation adequacy status from commit freshness and scope flag."""
    if freshness in ("ancestor", "divergent", "unknown"):
        return "stale"
    if partial:
        return "partial"
    return "measured"


def build_mutation_adequacy_by_module(
    modules: Sequence[dict[str, Any]],
    mutation_artifact: dict[str, Any] | str | None,
    snapshot_sha: str,
    ancestor_shas: set[str] | frozenset[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Build per-module ``mutation_adequacy`` dicts from an optional JSON artifact.

    Supports both normalized mutant-list artifacts (``mutants[]``) and
    pre-grouped module/path summaries (``by_module`` / ``by_path``). Never
    fabricates scores for absent modules or missing artifacts.

    Args:
        modules: Serialized module payload dicts containing ``module_name`` and
            ``repo_path``.
        mutation_artifact: Parsed artifact dict, raw JSON string, or ``None``.
        snapshot_sha: Active snapshot commit SHA.
        ancestor_shas: Optional set of strict ancestor SHAs for ``snapshot_sha``.

    Returns:
        Mapping from ``module_name`` to its ``mutation_adequacy`` contract dict.
    """
    module_entries: list[tuple[str, str]] = [
        (str(mod.get("module_name") or ""), _normalize_posix_path(str(mod.get("repo_path") or "")))
        for mod in modules
    ]
    parsed = _coerce_artifact_dict(mutation_artifact)

    # Emit strict not_measured records for every module when no artifact parses.
    if parsed is None:
        return {
            mod_name: empty_mutation_adequacy(scope_files_total=1) for mod_name, _ in module_entries
        }

    # Extract provenance metadata and classify commit-ancestry freshness.
    artifact_tool = str(parsed.get("artifact_tool") or parsed.get("tool") or "")
    artifact_version = str(parsed.get("artifact_version") or parsed.get("version") or "")
    artifact_commit = str(parsed.get("artifact_commit") or parsed.get("commit") or "").strip()
    artifact_date = str(parsed.get("artifact_date") or parsed.get("date") or "")
    freshness = classify_artifact_freshness(artifact_commit, snapshot_sha, ancestor_shas)

    # Index known module names and normalized repository paths for ownership matching.
    path_to_module: dict[str, str] = {}
    module_to_path: dict[str, str] = {}
    for mod_name, mod_path in module_entries:
        module_to_path[mod_name] = mod_path
        if mod_path:
            path_to_module[mod_path] = mod_name

    # Identify explicitly declared scope files included in this mutation run.
    declared_scope_modules: set[str] = set()
    raw_scope_files = parsed.get("scope_files")
    if isinstance(raw_scope_files, list):
        for raw_file in raw_scope_files:
            if not isinstance(raw_file, str):
                continue
            norm_file = _normalize_posix_path(raw_file)
            matched_mod = path_to_module.get(norm_file)
            if matched_mod is not None:
                declared_scope_modules.add(matched_mod)

    # Prepare per-module accumulators keeping non-scoring categories separate.
    buckets: dict[str, dict[str, Any]] = {}

    def _ensure_bucket(mod_name: str) -> dict[str, Any]:
        return buckets.setdefault(
            mod_name,
            {
                "killed": 0,
                "survived": 0,
                "generated_override": None,
                "equivalent_or_ignored": 0,
                "timeout_or_error": 0,
                "uncovered_mutants": 0,
                "survivors": [],
                "partial": False,
            },
        )

    for mod_name in declared_scope_modules:
        _ensure_bucket(mod_name)

    # Consume mutant-level records when supplied in ``mutants``.
    raw_mutants = parsed.get("mutants")
    if isinstance(raw_mutants, list):
        for idx, entry in enumerate(raw_mutants):
            if not isinstance(entry, dict):
                continue
            raw_mod = str(entry.get("module") or "")
            raw_file = _normalize_posix_path(str(entry.get("file") or ""))
            owner_mod = raw_mod if raw_mod in module_to_path else path_to_module.get(raw_file)
            if owner_mod is None:
                continue
            bucket = _ensure_bucket(owner_mod)
            outcome = _classify_mutant_status(entry.get("status"))
            if outcome == "killed":
                bucket["killed"] += 1
            elif outcome == "survived":
                bucket["survived"] += 1
                bucket["survivors"].append(
                    _normalize_survivor(
                        entry,
                        default_file=module_to_path[owner_mod],
                        default_module=owner_mod,
                        fallback_index=idx + 1,
                    )
                )
            elif outcome == "equivalent_or_ignored":
                bucket["equivalent_or_ignored"] += 1
            elif outcome == "timeout_or_error":
                bucket["timeout_or_error"] += 1
            elif outcome == "uncovered_mutants":
                bucket["uncovered_mutants"] += 1

    # Consume optional pre-aggregated per-module or per-path summaries.
    for mapping_key, is_path_keyed in (("by_module", False), ("by_path", True)):
        raw_map = parsed.get(mapping_key)
        if not isinstance(raw_map, dict):
            continue
        for raw_key, raw_summary in raw_map.items():
            if not isinstance(raw_summary, dict):
                continue
            if is_path_keyed:
                owner_mod = path_to_module.get(_normalize_posix_path(str(raw_key)))
            else:
                key_str = str(raw_key)
                owner_mod = key_str if key_str in module_to_path else None
            if owner_mod is None:
                continue
            bucket = _ensure_bucket(owner_mod)
            bucket["killed"] += _to_non_neg_int(raw_summary.get("killed"))
            bucket["survived"] += _to_non_neg_int(raw_summary.get("survived"))
            bucket["equivalent_or_ignored"] += _to_non_neg_int(
                raw_summary.get("equivalent_or_ignored")
            )
            bucket["timeout_or_error"] += _to_non_neg_int(raw_summary.get("timeout_or_error"))
            bucket["uncovered_mutants"] += _to_non_neg_int(raw_summary.get("uncovered_mutants"))
            explicit_gen = _to_optional_int(raw_summary.get("generated"))
            if explicit_gen is not None:
                bucket["generated_override"] = explicit_gen
            if bool(raw_summary.get("partial")):
                bucket["partial"] = True
            raw_survivors = raw_summary.get("survivors")
            if isinstance(raw_survivors, list):
                for s_idx, raw_surv in enumerate(raw_survivors):
                    if not isinstance(raw_surv, dict):
                        continue
                    bucket["survivors"].append(
                        _normalize_survivor(
                            raw_surv,
                            default_file=module_to_path[owner_mod],
                            default_module=owner_mod,
                            fallback_index=s_idx + 1,
                        )
                    )

    # Assemble contract-exact module payloads with deterministic survivor ordering.
    results: dict[str, dict[str, Any]] = {}
    for mod_name, _ in module_entries:
        mod_bucket = buckets.get(mod_name)
        if mod_bucket is None:
            results[mod_name] = empty_mutation_adequacy(scope_files_total=1)
            continue

        killed = int(mod_bucket["killed"])
        survived = int(mod_bucket["survived"])
        scored_total = killed + survived
        gen_override = mod_bucket["generated_override"]
        generated = (
            gen_override
            if (gen_override is not None and gen_override >= scored_total)
            else scored_total
        )
        survivors = sorted(mod_bucket["survivors"], key=_survivor_sort_key)

        results[mod_name] = {
            "status": _resolve_mutation_status(freshness, bool(mod_bucket["partial"])),
            "killed": killed,
            "generated": generated,
            "survived": survived,
            "equivalent_or_ignored": int(mod_bucket["equivalent_or_ignored"]),
            "timeout_or_error": int(mod_bucket["timeout_or_error"]),
            "uncovered_mutants": int(mod_bucket["uncovered_mutants"]),
            "freshness": freshness,
            "artifact_tool": artifact_tool,
            "artifact_version": artifact_version,
            "artifact_commit": artifact_commit,
            "artifact_date": artifact_date,
            "scope_files_included": 1,
            "scope_files_total": 1,
            "survivors": survivors,
        }
    return results


def aggregate_context_mutation_adequacy(
    module_adequacies: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate per-module ``mutation_adequacy`` payloads for a bounded context.

    Propagates worst-case freshness across measured members and emits strict
    ``not_measured`` when zero member modules carry an artifact.

    Args:
        module_adequacies: Sequence of module-level ``mutation_adequacy`` dicts.

    Returns:
        Context-level ``mutation_adequacy`` contract dict.
    """
    scope_files_total = sum(
        _to_non_neg_int(item.get("scope_files_total")) for item in module_adequacies
    )
    measured = [item for item in module_adequacies if item.get("status") != "not_measured"]

    # Preserve honest absence when no member module carries mutation data.
    if not measured:
        return empty_mutation_adequacy(scope_files_total=scope_files_total)

    # Sum scored and separated counters across measured member modules.
    scope_files_included = sum(
        _to_non_neg_int(item.get("scope_files_included")) for item in measured
    )
    killed = sum(_to_non_neg_int(item.get("killed")) for item in measured)
    generated = sum(_to_non_neg_int(item.get("generated")) for item in measured)
    survived = sum(_to_non_neg_int(item.get("survived")) for item in measured)
    equivalent_or_ignored = sum(
        _to_non_neg_int(item.get("equivalent_or_ignored")) for item in measured
    )
    timeout_or_error = sum(_to_non_neg_int(item.get("timeout_or_error")) for item in measured)
    uncovered_mutants = sum(_to_non_neg_int(item.get("uncovered_mutants")) for item in measured)

    # Concatenate and deterministically sort surviving mutant records.
    all_survivors: list[dict[str, Any]] = []
    for item in measured:
        raw_survivors = item.get("survivors")
        if isinstance(raw_survivors, list):
            for surv in raw_survivors:
                if isinstance(surv, dict):
                    all_survivors.append(dict(surv))
    all_survivors.sort(key=_survivor_sort_key)

    # Propagate worst-case commit freshness across all measured members.
    worst_freshness = min(
        (str(item.get("freshness") or "unknown") for item in measured),
        key=lambda val: _FRESHNESS_PRECEDENCE.get(val, 0),
    )

    artifact_tool = next(
        (str(item["artifact_tool"]) for item in measured if item.get("artifact_tool")),
        "",
    )
    artifact_version = next(
        (str(item["artifact_version"]) for item in measured if item.get("artifact_version")),
        "",
    )
    artifact_commit = next(
        (str(item["artifact_commit"]) for item in measured if item.get("artifact_commit")),
        "",
    )
    artifact_date = next(
        (str(item["artifact_date"]) for item in measured if item.get("artifact_date")),
        "",
    )

    # Determine aggregate status respecting freshness and partial file scope.
    if worst_freshness in ("ancestor", "divergent", "unknown") or any(
        item.get("status") == "stale" for item in measured
    ):
        status = "stale"
    elif (0 < scope_files_included < scope_files_total) or any(
        item.get("status") == "partial" for item in measured
    ):
        status = "partial"
    else:
        status = "measured"

    return {
        "status": status,
        "killed": killed,
        "generated": generated,
        "survived": survived,
        "equivalent_or_ignored": equivalent_or_ignored,
        "timeout_or_error": timeout_or_error,
        "uncovered_mutants": uncovered_mutants,
        "freshness": worst_freshness,
        "artifact_tool": artifact_tool,
        "artifact_version": artifact_version,
        "artifact_commit": artifact_commit,
        "artifact_date": artifact_date,
        "scope_files_included": scope_files_included,
        "scope_files_total": scope_files_total,
        "survivors": all_survivors,
    }


def _extract_test_records(
    parsed: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract normalized ``slowest_tests`` and ``skipped_with_reason`` lists."""
    slowest: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    raw_slowest = parsed.get("slowest_tests")
    if isinstance(raw_slowest, list):
        for entry in raw_slowest:
            if not isinstance(entry, dict):
                continue
            duration = _to_optional_float(entry.get("duration_seconds"))
            if duration is None:
                continue
            slowest.append(
                {
                    "name": str(entry.get("name") or ""),
                    "file": _normalize_posix_path(str(entry.get("file") or "")),
                    "duration_seconds": duration,
                    "outcome": str(entry.get("outcome") or ""),
                }
            )

    raw_skipped = parsed.get("skipped_with_reason")
    if isinstance(raw_skipped, list):
        for entry in raw_skipped:
            if not isinstance(entry, dict):
                continue
            skipped.append(
                {
                    "name": str(entry.get("name") or ""),
                    "reason": str(entry.get("reason") or ""),
                }
            )

    # Derive slowest and skipped lists from pytest-json-report ``tests[]`` when absent.
    raw_tests = parsed.get("tests")
    if isinstance(raw_tests, list) and (not slowest or not skipped):
        derived_slowest: list[dict[str, Any]] = []
        derived_skipped: list[dict[str, Any]] = []
        for test_entry in raw_tests:
            if not isinstance(test_entry, dict):
                continue
            nodeid = str(test_entry.get("nodeid") or test_entry.get("name") or "")
            file_part = (
                nodeid.split("::", 1)[0] if "::" in nodeid else str(test_entry.get("file") or "")
            )
            outcome = str(test_entry.get("outcome") or "")
            raw_call = test_entry.get("call")
            call_obj: dict[str, Any] = raw_call if isinstance(raw_call, dict) else {}
            raw_setup = test_entry.get("setup")
            setup_obj: dict[str, Any] = raw_setup if isinstance(raw_setup, dict) else {}
            duration = _to_optional_float(call_obj.get("duration"))
            if duration is None:
                duration = _to_optional_float(test_entry.get("duration_seconds"))
            if duration is not None:
                derived_slowest.append(
                    {
                        "name": nodeid,
                        "file": _normalize_posix_path(file_part),
                        "duration_seconds": duration,
                        "outcome": outcome,
                    }
                )
            if outcome == "skipped":
                reason = str(test_entry.get("reason") or "")
                if not reason:
                    longrepr = setup_obj.get("longrepr") or call_obj.get("longrepr")
                    if isinstance(longrepr, (list, tuple)) and len(longrepr) >= 3:
                        reason = str(longrepr[2])
                    elif isinstance(longrepr, str):
                        reason = longrepr
                derived_skipped.append({"name": nodeid, "reason": reason})
        if not slowest:
            slowest = derived_slowest
        if not skipped:
            skipped = derived_skipped

    slowest.sort(
        key=lambda item: (-float(item["duration_seconds"]), str(item["name"]), str(item["file"]))
    )
    skipped.sort(key=lambda item: (str(item["name"]), str(item["reason"])))
    return slowest[:MAX_SLOWEST_TESTS], skipped[:MAX_SKIPPED_REASONS]


def _extract_flaky_tests(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract validated ``flaky_tests`` bounded by a declared flakiness window."""
    raw_flaky = parsed.get("flaky_tests")
    if not isinstance(raw_flaky, list):
        return []

    flaky: list[dict[str, Any]] = []
    for entry in raw_flaky:
        if not isinstance(entry, dict):
            continue
        divergent_runs = _to_optional_int(entry.get("divergent_runs"))
        window_runs = _to_optional_int(entry.get("window_runs"))
        window_label = str(entry.get("window_label") or "").strip()
        if (
            divergent_runs is None
            or window_runs is None
            or window_runs < 2
            or not (1 <= divergent_runs <= window_runs)
            or not window_label
        ):
            continue
        flaky.append(
            {
                "name": str(entry.get("name") or ""),
                "divergent_runs": divergent_runs,
                "window_runs": window_runs,
                "window_label": window_label,
            }
        )

    flaky.sort(key=lambda item: (-int(item["divergent_runs"]), str(item["name"])))
    return flaky


def build_suite_execution(
    suite_artifact: dict[str, Any] | str | None,
    snapshot_sha: str,
    ancestor_shas: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Build top-level ``commit["suite_execution"]`` from an optional JSON artifact.

    Supports both normalized ATL suite JSON and ``pytest-json-report`` JSON.
    Never infers green test execution from static test mapping.

    Args:
        suite_artifact: Parsed artifact dict, raw JSON string, or ``None``.
        snapshot_sha: Active snapshot commit SHA.
        ancestor_shas: Optional set of strict ancestor SHAs for ``snapshot_sha``.

    Returns:
        Contract-exact ``suite_execution`` dict.
    """
    parsed = _coerce_artifact_dict(suite_artifact)
    if parsed is None:
        return empty_suite_execution()

    # Extract outcome counts from ``summary`` (pytest-json-report) or top level.
    raw_summary = parsed.get("summary")
    summary: dict[str, Any] = raw_summary if isinstance(raw_summary, dict) else {}
    total = _to_optional_int(parsed.get("total") if "total" in parsed else summary.get("total"))
    passed = _to_optional_int(parsed.get("passed") if "passed" in parsed else summary.get("passed"))
    failed = _to_optional_int(parsed.get("failed") if "failed" in parsed else summary.get("failed"))
    skipped = _to_optional_int(
        parsed.get("skipped") if "skipped" in parsed else summary.get("skipped")
    )
    if "collection_errors" in parsed:
        collection_errors = _to_optional_int(parsed.get("collection_errors"))
    elif "error" in summary:
        collection_errors = _to_optional_int(summary.get("error"))
    elif "errors" in summary:
        collection_errors = _to_optional_int(summary.get("errors"))
    else:
        collection_errors = None

    raw_duration = (
        parsed.get("duration_seconds") if "duration_seconds" in parsed else parsed.get("duration")
    )
    duration_seconds = _to_optional_float(raw_duration)

    # Extract provenance metadata and classify commit freshness.
    artifact_commit = str(parsed.get("artifact_commit") or parsed.get("commit") or "").strip()
    artifact_branch = str(parsed.get("artifact_branch") or parsed.get("branch") or "")
    artifact_date = str(
        parsed.get("artifact_date") or parsed.get("date") or parsed.get("created") or ""
    )
    artifact_origin = str(parsed.get("artifact_origin") or parsed.get("origin") or "")
    command = str(parsed.get("command") or "")
    freshness = classify_artifact_freshness(artifact_commit, snapshot_sha, ancestor_shas)

    # Extract deterministically ordered detail lists.
    slowest_tests, skipped_with_reason = _extract_test_records(parsed)
    flaky_tests = _extract_flaky_tests(parsed)

    # Resolve status from commit freshness and completeness of core outcome counts.
    all_counts_present = all(
        value is not None for value in (total, passed, failed, skipped, collection_errors)
    )
    if freshness in ("ancestor", "divergent", "unknown"):
        status = "stale"
    elif all_counts_present:
        status = "measured"
    else:
        status = "partial"

    return {
        "status": status,
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "collection_errors": collection_errors,
        "duration_seconds": duration_seconds,
        "freshness": freshness,
        "artifact_commit": artifact_commit,
        "artifact_branch": artifact_branch,
        "artifact_date": artifact_date,
        "artifact_origin": artifact_origin,
        "command": command,
        "slowest_tests": slowest_tests,
        "flaky_tests": flaky_tests,
        "skipped_with_reason": skipped_with_reason,
    }


__all__: list[str] = [
    "MAX_SKIPPED_REASONS",
    "MAX_SLOWEST_TESTS",
    "MUTATION_ARTIFACT_PATHS",
    "SUITE_ARTIFACT_PATHS",
    "aggregate_context_mutation_adequacy",
    "build_mutation_adequacy_by_module",
    "build_suite_execution",
    "classify_artifact_freshness",
    "empty_mutation_adequacy",
    "empty_suite_execution",
    "parse_json_artifact",
]
