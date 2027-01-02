"""Pure Wave 36 test adequacy, branch coverage freshness, and live risk axes.

Responsibility:
    Compute deterministic per-module and per-context `test_adequacy` records
    using explicit denominators (`mapping_rule_version = "static-v2"`), verify
    structured coverage artifact freshness strictly against git commit ancestry,
    and build composite-free `commit["live_risk_rows"]` sorted lexicographically
    across raw orthogonal risk axes.

Key dependencies:
    Standard library only (`collections.abc`, `re`, `typing`) plus
    `atl.contracts.ast_types.TestModuleInfo`.

Public exports:
    `HIGH_CC_UNTESTED_THRESHOLD`, `MAPPING_RULE_VERSION`,
    `TEST_DOUBLE_MARKERS`, `build_context_test_adequacy`,
    `build_live_risk_rows`, `build_module_test_adequacy`,
    `detect_test_double_modules`, `resolve_branch_freshness`.

Import side effects:
    None.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any, Final

from atl.contracts.ast_types import TestModuleInfo

MAPPING_RULE_VERSION: Final[str] = "static-v2"
HIGH_CC_UNTESTED_THRESHOLD: Final[int] = 6
TEST_DOUBLE_MARKERS: Final[tuple[str, ...]] = (
    "monkeypatch",
    "mock",
    "MagicMock",
    "patch",
    "tmp_path",
    "Fake",
    "Stub",
)

_TEST_DOUBLE_RE = re.compile(
    r"\b(?:monkeypatch|mock|MagicMock|patch|tmp_path)\b|\b(?:Fake|Stub)[A-Za-z0-9_]*",
)

_ENTRYPOINT_DECORATOR_TOKENS: Final[tuple[str, ...]] = (
    "command",
    "route",
    "entrypoint",
    ".get(",
    ".post(",
    ".put(",
    ".delete(",
    ".patch(",
)

_FRESHNESS_PRECEDENCE: Final[dict[str, int]] = {
    "none": 0,
    "unknown": 1,
    "divergent": 2,
    "ancestor": 3,
    "same_commit": 4,
}


def _normalize_posix_path(raw_path: str) -> str:
    """Normalize a repository-relative path to clean POSIX form."""
    normalized = raw_path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _iter_module_callables(mod: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
    """Return `(callable_dict, qualified_symbol)` pairs for all module callables."""
    items: list[tuple[dict[str, Any], str]] = []
    for fn in mod.get("functions", ()):
        qname = str(fn.get("qualified_name") or fn.get("name") or "")
        items.append((fn, qname))
    for cls in mod.get("classes", ()):
        cls_name = str(cls.get("name") or "")
        for method in cls.get("methods", ()):
            raw_qname = str(method.get("qualified_name") or "")
            if raw_qname:
                qname = raw_qname
            else:
                method_name = str(method.get("name") or "")
                qname = f"{cls_name}.{method_name}" if cls_name else method_name
            items.append((method, qname))
    return items


def _is_entrypoint_callable(fn: dict[str, Any], symbol: str) -> bool:
    """Return True when a public callable looks like an external entrypoint."""
    leaf_name = symbol.rsplit(".", 1)[-1]
    if leaf_name == "main":
        return True
    for dec in fn.get("decorators", ()):
        dec_text = str(dec).lower()
        if any(token in dec_text for token in _ENTRYPOINT_DECORATOR_TOKENS):
            return True
    return False


def _empty_branch_coverage() -> dict[str, Any]:
    """Return honest `not_measured` branch coverage payload without estimates."""
    return {
        "status": "not_measured",
        "covered": None,
        "total": None,
        "line_covered": None,
        "line_total": None,
        "freshness": "none",
        "artifact_commit": "",
        "artifact_date": "",
        "artifact_tool": "",
        "uncovered_branches": [],
    }


def _to_optional_int(value: Any) -> int | None:
    """Convert numeric artifact fields to `int`, preserving `None` absence."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def resolve_branch_freshness(
    artifact_commit: str,
    commit_sha: str,
    ancestor_shas: set[str] | None = None,
) -> str:
    """Resolve branch coverage artifact freshness against snapshot commit ancestry.

    Args:
        artifact_commit: Commit SHA recorded inside the coverage artifact metadata.
        commit_sha: Active snapshot commit SHA.
        ancestor_shas: Optional set of strict ancestor SHAs for `commit_sha`.

    Returns:
        One of `"same_commit"`, `"ancestor"`, `"divergent"`, or `"unknown"`.
    """
    art = artifact_commit.strip()
    cur = commit_sha.strip()
    if not art or not cur:
        return "unknown"

    # Match exact SHAs or unambiguous hex prefixes of at least 7 characters.
    if art == cur:
        return "same_commit"
    if len(art) >= 7 and cur.startswith(art):
        return "same_commit"
    if len(cur) >= 7 and art.startswith(cur):
        return "same_commit"

    # Compare against the known strict ancestor set when available.
    if ancestor_shas:
        for anc in ancestor_shas:
            anc_clean = anc.strip()
            if not anc_clean:
                continue
            if art == anc_clean:
                return "ancestor"
            if len(art) >= 7 and anc_clean.startswith(art):
                return "ancestor"
            if len(anc_clean) >= 7 and art.startswith(anc_clean):
                return "ancestor"

    return "divergent"


def detect_test_double_modules(
    test_modules: Sequence[TestModuleInfo],
    source_lookup: Callable[[str, str], str | None] | None,
    rev: str,
) -> set[str]:
    """Identify production modules mapped by tests containing static double markers.

    Args:
        test_modules: Parsed test module descriptors for the snapshot.
        source_lookup: Optional callable reading file text at `(rev, repo_path)`.
        rev: Revision identifier passed to `source_lookup`.

    Returns:
        Set of dotted production module names whose mapped test files match
        at least one static test-double marker (`TEST_DOUBLE_MARKERS`).
    """
    if source_lookup is None:
        return set()

    double_modules: set[str] = set()
    for test_mod in test_modules:
        if not test_mod.imported_modules:
            continue
        source = source_lookup(rev, test_mod.path)
        if not source:
            continue
        if _TEST_DOUBLE_RE.search(source):
            double_modules.update(test_mod.imported_modules)
    return double_modules


def _build_branch_coverage(
    repo_path: str,
    coverage_artifact: dict[str, Any] | None,
    commit_sha: str,
    ancestor_shas: set[str] | None,
) -> dict[str, Any]:
    """Build normalized `branch_coverage` record for a single module."""
    if not coverage_artifact:
        return _empty_branch_coverage()

    norm_path = _normalize_posix_path(repo_path)
    artifact_commit = str(coverage_artifact.get("artifact_commit") or "").strip()
    artifact_date = str(coverage_artifact.get("artifact_date") or "").strip()
    artifact_tool = str(coverage_artifact.get("artifact_tool") or "").strip()
    freshness = resolve_branch_freshness(artifact_commit, commit_sha, ancestor_shas)

    # Prefer per-file artifact entry when `by_path` is provided.
    by_path = coverage_artifact.get("by_path")
    file_entry: dict[str, Any] | None = None
    if isinstance(by_path, dict):
        raw_entry = by_path.get(norm_path)
        if isinstance(raw_entry, dict):
            file_entry = raw_entry

    source_dict = file_entry if file_entry is not None else coverage_artifact
    covered = _to_optional_int(source_dict.get("covered"))
    total = _to_optional_int(source_dict.get("total"))
    line_covered = _to_optional_int(
        source_dict.get("line_covered", source_dict.get("covered_lines"))
    )
    line_total = _to_optional_int(source_dict.get("line_total", source_dict.get("total_lines")))

    # Filter uncovered branches to the target module path when present.
    raw_uncovered = source_dict.get("uncovered_branches")
    if not isinstance(raw_uncovered, list):
        raw_uncovered = coverage_artifact.get("uncovered_branches")
    uncovered: list[dict[str, Any]] = []
    if isinstance(raw_uncovered, list):
        for item in raw_uncovered:
            if not isinstance(item, dict):
                continue
            item_file = _normalize_posix_path(str(item.get("file") or ""))
            if file_entry is None and isinstance(by_path, dict) and item_file != norm_path:
                continue
            if item_file and item_file != norm_path:
                continue
            uncovered.append(
                {
                    "file": item_file or norm_path,
                    "line": int(item.get("line") or 0),
                    "symbol": str(item.get("symbol") or ""),
                    "condition": str(item.get("condition") or ""),
                    "cc": int(item.get("cc") or 0),
                }
            )
    uncovered.sort(
        key=lambda u: (-u["cc"], u["file"], u["line"], u["symbol"], u["condition"]),
    )

    # Resolve status strictly from freshness and presence of branch denominators.
    if freshness != "same_commit":
        status = "stale"
    elif covered is not None and total is not None:
        status = "measured"
    else:
        status = "partial"

    return {
        "status": status,
        "covered": covered,
        "total": total,
        "line_covered": line_covered,
        "line_total": line_total,
        "freshness": freshness,
        "artifact_commit": artifact_commit,
        "artifact_date": artifact_date,
        "artifact_tool": artifact_tool,
        "uncovered_branches": uncovered,
    }


def _collect_declared_errors(
    mod_name: str,
    repo_path: str,
    callables: Sequence[tuple[dict[str, Any], str]],
    errors_by_function: dict[str, dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Collect distinct declared error entries for a module."""
    seen: set[tuple[str, str, str]] = set()
    entries: list[dict[str, Any]] = []

    for fn, symbol in callables:
        fn_id = str(fn.get("id") or f"fn:{mod_name}.{symbol}")
        fn_line = int(fn.get("lineno") or 1)
        err_record = errors_by_function.get(fn_id) if errors_by_function else None

        # Prefer structured analyzer records when available.
        if err_record is not None:
            for item in err_record.get("ast_raises", ()):
                exc_type = str(item.get("exc_type") or "").strip()
                if not exc_type:
                    continue
                key = (mod_name, symbol, exc_type)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    {
                        "module": mod_name,
                        "symbol": symbol,
                        "error_type": exc_type,
                        "file": str(err_record.get("path") or repo_path),
                        "line": int(item.get("lineno") or fn_line),
                    }
                )
            for item in err_record.get("docstring_raises", ()):
                exc_type = str(item.get("exc_type") or "").strip()
                if not exc_type:
                    continue
                key = (mod_name, symbol, exc_type)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    {
                        "module": mod_name,
                        "symbol": symbol,
                        "error_type": exc_type,
                        "file": str(err_record.get("path") or repo_path),
                        "line": fn_line,
                    }
                )
            continue

        # Fall back to serialized callable `raises` and `doc_raises`.
        for exc_raw in fn.get("raises", ()):
            exc_type = str(exc_raw).strip()
            if not exc_type:
                continue
            key = (mod_name, symbol, exc_type)
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                {
                    "module": mod_name,
                    "symbol": symbol,
                    "error_type": exc_type,
                    "file": repo_path,
                    "line": fn_line,
                }
            )
        doc_raises = fn.get("doc_raises")
        if isinstance(doc_raises, dict):
            for exc_raw in doc_raises:
                exc_type = str(exc_raw).strip()
                if not exc_type:
                    continue
                key = (mod_name, symbol, exc_type)
                if key in seen:
                    continue
                seen.add(key)
                entries.append(
                    {
                        "module": mod_name,
                        "symbol": symbol,
                        "error_type": exc_type,
                        "file": repo_path,
                        "line": fn_line,
                    }
                )

    return entries


def _collect_effects(
    mod: dict[str, Any],
    callables: Sequence[tuple[dict[str, Any], str]],
) -> list[dict[str, Any]]:
    """Collect distinct side-effect entries emitted on a module."""
    mod_name = str(mod.get("module_name") or "")
    repo_path = str(mod.get("repo_path") or "")
    seen: set[tuple[str, str, str]] = set()
    entries: list[dict[str, Any]] = []

    for fn, symbol in callables:
        fn_line = int(fn.get("lineno") or 1)
        for ev in fn.get("effects", ()):
            if not isinstance(ev, dict):
                continue
            category = str(ev.get("category") or "").strip()
            if not category:
                continue
            key = (mod_name, symbol, category)
            if key in seen:
                continue
            seen.add(key)
            entries.append(
                {
                    "module": mod_name,
                    "symbol": symbol,
                    "category": category,
                    "file": str(ev.get("file") or repo_path),
                    "line": int(ev.get("line") or fn_line),
                }
            )

    return entries


def build_module_test_adequacy(
    mod: dict[str, Any],
    *,
    errors_by_function: dict[str, dict[str, Any]] | None = None,
    coverage_artifact: dict[str, Any] | None = None,
    commit_sha: str = "",
    ancestor_shas: set[str] | None = None,
    test_double_modules: set[str] | None = None,
) -> dict[str, Any]:
    """Build deterministic `test_adequacy` dictionary for one module payload.

    Args:
        mod: Already-assembled module payload dict.
        errors_by_function: Optional `errors_map["by_function"]` dict.
        coverage_artifact: Optional structured coverage artifact dict.
        commit_sha: Active snapshot commit SHA for freshness checks.
        ancestor_shas: Optional strict ancestor SHA set for `commit_sha`.
        test_double_modules: Optional set of module names whose mapped tests
            contain static test-double markers.

    Returns:
        Dictionary matching the Wave 36 shared `test_adequacy` JSON contract.
    """
    mod_name = str(mod.get("module_name") or "")
    repo_path = str(mod.get("repo_path") or "")
    is_stub = bool(mod.get("is_stub", False)) or repo_path.endswith(".pyi")
    is_generated = bool(mod.get("is_generated", False))
    eligible = not (is_stub or is_generated)

    callables = _iter_module_callables(mod)
    callable_count = len(callables)
    cc_sum = sum(int(fn.get("complexity") or 0) for fn, _sym in callables)

    mapped_tests = mod.get("mapped_tests", ())
    mapped_test_cases = sum(int(item.get("count") or 0) for item in mapped_tests)
    cases_per_path: float | None = round(mapped_test_cases / cc_sum, 2) if cc_sum > 0 else None

    branch_coverage = _build_branch_coverage(
        repo_path=repo_path,
        coverage_artifact=coverage_artifact,
        commit_sha=commit_sha,
        ancestor_shas=ancestor_shas,
    )
    has_artifact_coverage = bool(
        (branch_coverage["covered"] is not None and branch_coverage["covered"] > 0)
        or (branch_coverage["line_covered"] is not None and branch_coverage["line_covered"] > 0)
    )
    is_tested_module = mapped_test_cases > 0 or has_artifact_coverage

    # Collect high-CC untested callables when eligible module has zero mapped tests.
    high_cc_untested: list[dict[str, Any]] = []
    if eligible and mapped_test_cases == 0:
        for fn, symbol in callables:
            cc = int(fn.get("complexity") or 0)
            if cc >= HIGH_CC_UNTESTED_THRESHOLD:
                high_cc_untested.append(
                    {
                        "module": mod_name,
                        "symbol": symbol,
                        "file": repo_path,
                        "line": int(fn.get("lineno") or 1),
                        "cc": cc,
                    }
                )
        high_cc_untested.sort(
            key=lambda row: (-row["cc"], row["module"], row["symbol"], row["line"]),
        )

    # Evaluate public functions and entrypoints excluding private `_` names.
    public_functions_total = 0
    public_functions_tested = 0
    public_functions_missing: list[dict[str, Any]] = []
    public_entrypoints_total = 0
    public_entrypoints_tested = 0
    if eligible:
        for fn, symbol in callables:
            leaf_name = symbol.rsplit(".", 1)[-1]
            if leaf_name.startswith("_"):
                continue
            public_functions_total += 1
            is_entry = _is_entrypoint_callable(fn, symbol)
            if is_entry:
                public_entrypoints_total += 1
            if is_tested_module:
                public_functions_tested += 1
                if is_entry:
                    public_entrypoints_tested += 1
            else:
                public_functions_missing.append(
                    {
                        "module": mod_name,
                        "symbol": symbol,
                        "file": repo_path,
                        "line": int(fn.get("lineno") or 1),
                        "cc": int(fn.get("complexity") or 0),
                        "recent_churn_20": int(mod.get("recent_churn_20") or 0),
                        "fan_in": int(fn.get("fan_in_direct") or 0),
                    }
                )
        public_functions_missing.sort(
            key=lambda row: (
                -row["recent_churn_20"],
                -row["cc"],
                -row["fan_in"],
                row["module"],
                row["symbol"],
                row["line"],
            ),
        )

    # Reconcile declared errors against mapped tests.
    declared_errors = _collect_declared_errors(mod_name, repo_path, callables, errors_by_function)
    declared_errors_total = len(declared_errors)
    if mapped_test_cases > 0:
        declared_errors_proven = declared_errors_total
        declared_errors_missing: list[dict[str, Any]] = []
    else:
        declared_errors_proven = 0
        declared_errors_missing = sorted(
            declared_errors,
            key=lambda row: (row["module"], row["symbol"], row["error_type"], row["line"]),
        )

    # Reconcile emitted side effects against mapped tests and static double markers.
    effects = _collect_effects(mod, callables)
    effects_total = len(effects)
    has_doubles = bool(test_double_modules and mod_name in test_double_modules)
    if mapped_test_cases > 0:
        effects_proven = effects_total
        effects_with_doubles = effects_total if has_doubles else 0
        effects_missing: list[dict[str, Any]] = []
    else:
        effects_proven = 0
        effects_with_doubles = 0
        effects_missing = sorted(
            effects,
            key=lambda row: (row["module"], row["symbol"], row["category"], row["line"]),
        )

    return {
        "mapping_rule_version": MAPPING_RULE_VERSION,
        "cc_sum": cc_sum,
        "callable_count": callable_count,
        "mapped_test_cases": mapped_test_cases,
        "cases_per_path": cases_per_path,
        "high_cc_untested": high_cc_untested,
        "public_functions_tested": public_functions_tested,
        "public_functions_total": public_functions_total,
        "public_functions_missing": public_functions_missing,
        "public_entrypoints_tested": public_entrypoints_tested,
        "public_entrypoints_total": public_entrypoints_total,
        "declared_errors_proven": declared_errors_proven,
        "declared_errors_total": declared_errors_total,
        "declared_errors_missing": declared_errors_missing,
        "effects_proven": effects_proven,
        "effects_total": effects_total,
        "effects_with_doubles": effects_with_doubles,
        "effects_missing": effects_missing,
        "branch_coverage": branch_coverage,
    }


def _aggregate_branch_coverage(
    member_branch_records: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate member module `branch_coverage` records using worst-case freshness."""
    if not member_branch_records:
        return _empty_branch_coverage()

    # Determine worst-case freshness across member modules.
    worst = min(
        member_branch_records,
        key=lambda rec: _FRESHNESS_PRECEDENCE.get(str(rec.get("freshness") or "none"), 0),
    )
    freshness = str(worst.get("freshness") or "none")
    if freshness == "none":
        return _empty_branch_coverage()

    # Sum numeric fields when at least one member supplies a measurement.
    def _sum_opt(field: str) -> int | None:
        values = [rec[field] for rec in member_branch_records if rec.get(field) is not None]
        if not values:
            return None
        return sum(int(v) for v in values)

    covered = _sum_opt("covered")
    total = _sum_opt("total")
    line_covered = _sum_opt("line_covered")
    line_total = _sum_opt("line_total")

    uncovered: list[dict[str, Any]] = []
    for rec in member_branch_records:
        uncovered.extend(dict(item) for item in rec.get("uncovered_branches", ()))
    uncovered.sort(
        key=lambda u: (-u["cc"], u["file"], u["line"], u["symbol"], u["condition"]),
    )

    if freshness != "same_commit":
        status = "stale"
    elif covered is not None and total is not None:
        status = "measured"
    else:
        status = "partial"

    return {
        "status": status,
        "covered": covered,
        "total": total,
        "line_covered": line_covered,
        "line_total": line_total,
        "freshness": freshness,
        "artifact_commit": str(worst.get("artifact_commit") or ""),
        "artifact_date": str(worst.get("artifact_date") or ""),
        "artifact_tool": str(worst.get("artifact_tool") or ""),
        "uncovered_branches": uncovered,
    }


def build_context_test_adequacy(
    member_modules: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate deterministic `test_adequacy` across modules in a Bounded Context.

    Unions distinct mapped test file paths across member modules so a shared
    test file is counted once per context rather than double-counted.

    Args:
        member_modules: Sequence of module payload dicts belonging to the context.

    Returns:
        Aggregated `test_adequacy` dict matching the Wave 36 JSON contract.
    """
    adequacies = [
        mod["test_adequacy"] for mod in member_modules if isinstance(mod.get("test_adequacy"), dict)
    ]

    # Union distinct mapped test files by path to prevent double-counting.
    distinct_tests: dict[str, int] = {}
    for mod in member_modules:
        for item in mod.get("mapped_tests", ()):
            path = str(item.get("path") or "")
            count = int(item.get("count") or 0)
            if not path:
                continue
            existing = distinct_tests.get(path)
            if existing is None or count > existing:
                distinct_tests[path] = count
    mapped_test_cases = sum(distinct_tests.values())

    cc_sum = sum(int(ad["cc_sum"]) for ad in adequacies)
    callable_count = sum(int(ad["callable_count"]) for ad in adequacies)
    cases_per_path: float | None = round(mapped_test_cases / cc_sum, 2) if cc_sum > 0 else None

    high_cc_untested = sorted(
        (dict(row) for ad in adequacies for row in ad["high_cc_untested"]),
        key=lambda row: (-row["cc"], row["module"], row["symbol"], row["line"]),
    )
    public_functions_missing = sorted(
        (dict(row) for ad in adequacies for row in ad["public_functions_missing"]),
        key=lambda row: (
            -row["recent_churn_20"],
            -row["cc"],
            -row["fan_in"],
            row["module"],
            row["symbol"],
            row["line"],
        ),
    )
    declared_errors_missing = sorted(
        (dict(row) for ad in adequacies for row in ad["declared_errors_missing"]),
        key=lambda row: (row["module"], row["symbol"], row["error_type"], row["line"]),
    )
    effects_missing = sorted(
        (dict(row) for ad in adequacies for row in ad["effects_missing"]),
        key=lambda row: (row["module"], row["symbol"], row["category"], row["line"]),
    )

    branch_coverage = _aggregate_branch_coverage([ad["branch_coverage"] for ad in adequacies])

    return {
        "mapping_rule_version": MAPPING_RULE_VERSION,
        "cc_sum": cc_sum,
        "callable_count": callable_count,
        "mapped_test_cases": mapped_test_cases,
        "cases_per_path": cases_per_path,
        "high_cc_untested": high_cc_untested,
        "public_functions_tested": sum(int(ad["public_functions_tested"]) for ad in adequacies),
        "public_functions_total": sum(int(ad["public_functions_total"]) for ad in adequacies),
        "public_functions_missing": public_functions_missing,
        "public_entrypoints_tested": sum(int(ad["public_entrypoints_tested"]) for ad in adequacies),
        "public_entrypoints_total": sum(int(ad["public_entrypoints_total"]) for ad in adequacies),
        "declared_errors_proven": sum(int(ad["declared_errors_proven"]) for ad in adequacies),
        "declared_errors_total": sum(int(ad["declared_errors_total"]) for ad in adequacies),
        "declared_errors_missing": declared_errors_missing,
        "effects_proven": sum(int(ad["effects_proven"]) for ad in adequacies),
        "effects_total": sum(int(ad["effects_total"]) for ad in adequacies),
        "effects_with_doubles": sum(int(ad["effects_with_doubles"]) for ad in adequacies),
        "effects_missing": effects_missing,
        "branch_coverage": branch_coverage,
    }


def build_live_risk_rows(modules_payload: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build deterministically sorted `commit["live_risk_rows"]` without composite scores.

    Args:
        modules_payload: List of assembled module dicts already carrying
            `test_adequacy`.

    Returns:
        List of flat orthogonal risk axis dicts sorted strictly lexicographically
        by `(-len(missing_proof_reasons), -cc, -recent_churn_20, -fan_in_direct,
        module, symbol, line)`.
    """
    rows: list[dict[str, Any]] = []

    for mod in modules_payload:
        mod_name = str(mod.get("module_name") or "")
        repo_path = str(mod.get("repo_path") or "")
        is_stub = bool(mod.get("is_stub", False)) or repo_path.endswith(".pyi")
        if is_stub or bool(mod.get("is_generated", False)):
            continue

        adequacy = mod.get("test_adequacy") or {}
        branch_cov = adequacy.get("branch_coverage") or _empty_branch_coverage()
        branch_status = str(branch_cov.get("status") or "not_measured")
        uncovered_list = branch_cov.get("uncovered_branches") or []
        uncovered_by_symbol: dict[str, int] = {}
        for item in uncovered_list:
            sym = str(item.get("symbol") or "")
            uncovered_by_symbol[sym] = uncovered_by_symbol.get(sym, 0) + 1

        high_cc_syms = {str(r["symbol"]) for r in adequacy.get("high_cc_untested", ())}
        missing_pub_syms = {str(r["symbol"]) for r in adequacy.get("public_functions_missing", ())}
        err_missing_by_sym: dict[str, int] = {}
        for r in adequacy.get("declared_errors_missing", ()):
            sym = str(r["symbol"])
            err_missing_by_sym[sym] = err_missing_by_sym.get(sym, 0) + 1
        eff_missing_by_sym: dict[str, int] = {}
        for r in adequacy.get("effects_missing", ()):
            sym = str(r["symbol"])
            eff_missing_by_sym[sym] = eff_missing_by_sym.get(sym, 0) + 1

        mod_recent_churn = int(mod.get("recent_churn_20") or 0)
        mod_last_touch = mod.get("last_touch_days_at_snapshot")
        mod_fan_in = int(mod.get("fan_in_direct") or 0)
        mod_fan_out = int(mod.get("fan_out_direct") or 0)

        callables = _iter_module_callables(mod)
        mod_max_nesting = 0
        for fn, symbol in callables:
            is_method = "." in symbol
            fn_cc = int(fn.get("complexity") or 0)
            fn_nesting = int(fn.get("max_nesting_depth") or 0)
            if fn_nesting > mod_max_nesting:
                mod_max_nesting = fn_nesting
            fn_err_missing = err_missing_by_sym.get(symbol, 0)
            fn_eff_missing = eff_missing_by_sym.get(symbol, 0)
            fn_uncovered = uncovered_by_symbol.get(symbol, 0)

            reasons: set[str] = set()
            if symbol in high_cc_syms:
                reasons.add("high_cc_untested")
            if symbol in missing_pub_syms:
                reasons.add("public_function_missing")
            if fn_err_missing > 0:
                reasons.add("declared_errors_missing")
            if fn_eff_missing > 0:
                reasons.add("effects_missing")
            if branch_status == "not_measured":
                reasons.add("branch_not_measured")
            elif branch_status == "stale":
                reasons.add("branch_stale")
            if fn_uncovered > 0:
                reasons.add("branch_uncovered")

            rows.append(
                {
                    "id": f"fn:{mod_name}::{symbol}",
                    "kind": "method" if is_method else "function",
                    "module": mod_name,
                    "symbol": symbol,
                    "file": repo_path,
                    "line": int(fn.get("lineno") or 1),
                    "cc": fn_cc,
                    "max_nesting_depth": fn_nesting,
                    "recent_churn_20": mod_recent_churn,
                    "last_touch_days": fn.get("last_touch_days_at_snapshot", mod_last_touch),
                    "fan_in_direct": int(fn.get("fan_in_direct") or 0),
                    "fan_out_direct": int(fn.get("fan_out_direct") or 0),
                    "errors_missing_count": fn_err_missing,
                    "effects_missing_count": fn_eff_missing,
                    "branch_status": branch_status,
                    "uncovered_branch_count": fn_uncovered,
                    "missing_proof_reasons": sorted(reasons),
                }
            )

        # Emit a module-level row aggregating raw orthogonal risk axes.
        mod_err_missing = len(adequacy.get("declared_errors_missing", ()))
        mod_eff_missing = len(adequacy.get("effects_missing", ()))
        mod_uncovered = len(uncovered_list)
        mod_reasons: set[str] = set()
        if high_cc_syms:
            mod_reasons.add("high_cc_untested")
        if missing_pub_syms:
            mod_reasons.add("public_function_missing")
        if mod_err_missing > 0:
            mod_reasons.add("declared_errors_missing")
        if mod_eff_missing > 0:
            mod_reasons.add("effects_missing")
        if branch_status == "not_measured":
            mod_reasons.add("branch_not_measured")
        elif branch_status == "stale":
            mod_reasons.add("branch_stale")
        if mod_uncovered > 0:
            mod_reasons.add("branch_uncovered")

        rows.append(
            {
                "id": f"mod:{mod_name}",
                "kind": "module",
                "module": mod_name,
                "symbol": "",
                "file": repo_path,
                "line": 1,
                "cc": int(mod.get("complexity_max") or 0),
                "max_nesting_depth": mod_max_nesting,
                "recent_churn_20": mod_recent_churn,
                "last_touch_days": mod_last_touch,
                "fan_in_direct": mod_fan_in,
                "fan_out_direct": mod_fan_out,
                "errors_missing_count": mod_err_missing,
                "effects_missing_count": mod_eff_missing,
                "branch_status": branch_status,
                "uncovered_branch_count": mod_uncovered,
                "missing_proof_reasons": sorted(mod_reasons),
            }
        )

    rows.sort(
        key=lambda row: (
            -len(row["missing_proof_reasons"]),
            -int(row["cc"]),
            -int(row["recent_churn_20"]),
            -int(row["fan_in_direct"]),
            str(row["module"]),
            str(row["symbol"]),
            int(row["line"]),
        )
    )
    return rows


__all__: list[str] = [
    "HIGH_CC_UNTESTED_THRESHOLD",
    "MAPPING_RULE_VERSION",
    "TEST_DOUBLE_MARKERS",
    "build_context_test_adequacy",
    "build_live_risk_rows",
    "build_module_test_adequacy",
    "detect_test_double_modules",
    "resolve_branch_freshness",
]
