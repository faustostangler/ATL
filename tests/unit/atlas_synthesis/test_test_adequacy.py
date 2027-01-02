"""Unit tests for Wave 36 test adequacy denominators, branch freshness, and live risk."""

from __future__ import annotations

from typing import Any

from atl.atlas_synthesis.domain.payload_builder import build_atlas_payload
from atl.atlas_synthesis.domain.test_adequacy import (
    HIGH_CC_UNTESTED_THRESHOLD,
    MAPPING_RULE_VERSION,
    build_context_test_adequacy,
    build_live_risk_rows,
    build_module_test_adequacy,
    detect_test_double_modules,
    resolve_branch_freshness,
)
from atl.contracts.ast_types import (
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    TestModuleInfo,
)
from atl.contracts.git_types import CommitRecord, FileChange

EXPECTED_TEST_ADEQUACY_KEYS = frozenset(
    {
        "mapping_rule_version",
        "cc_sum",
        "callable_count",
        "mapped_test_cases",
        "cases_per_path",
        "high_cc_untested",
        "public_functions_tested",
        "public_functions_total",
        "public_functions_missing",
        "public_entrypoints_tested",
        "public_entrypoints_total",
        "declared_errors_proven",
        "declared_errors_total",
        "declared_errors_missing",
        "effects_proven",
        "effects_total",
        "effects_with_doubles",
        "effects_missing",
        "branch_coverage",
    }
)

EXPECTED_BRANCH_COVERAGE_KEYS = frozenset(
    {
        "status",
        "covered",
        "total",
        "line_covered",
        "line_total",
        "freshness",
        "artifact_commit",
        "artifact_date",
        "artifact_tool",
        "uncovered_branches",
    }
)

EXPECTED_LIVE_RISK_KEYS = frozenset(
    {
        "id",
        "kind",
        "module",
        "symbol",
        "file",
        "line",
        "cc",
        "max_nesting_depth",
        "recent_churn_20",
        "last_touch_days",
        "fan_in_direct",
        "fan_out_direct",
        "errors_missing_count",
        "effects_missing_count",
        "branch_status",
        "uncovered_branch_count",
        "missing_proof_reasons",
    }
)


def _commit(sha: str, ts: int, files: tuple[str, ...] = ()) -> CommitRecord:
    """Build a deterministic `CommitRecord` fixture."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=None,
        parents=(),
        iso_date="2027-01-02T00:00:00+00:00",
        file_ts=ts,
        author="dev",
        subject="feat: wave36",
        body="",
        refs=(),
        changed_files=tuple(FileChange(status="M", repo_path=path) for path in files),
    )


def test_cases_per_path_and_empty_module_denominator() -> None:
    """Return rounded ratio when `cc_sum > 0` and `None` when `cc_sum == 0`."""
    empty_mod = {
        "module_name": "pkg.empty",
        "repo_path": "src/pkg/empty.py",
        "is_generated": False,
        "functions": [],
        "classes": [],
        "mapped_tests": [],
    }
    ad_empty = build_module_test_adequacy(empty_mod)
    assert set(ad_empty.keys()) == EXPECTED_TEST_ADEQUACY_KEYS
    assert set(ad_empty["branch_coverage"].keys()) == EXPECTED_BRANCH_COVERAGE_KEYS
    assert ad_empty["mapping_rule_version"] == MAPPING_RULE_VERSION == "static-v2"
    assert ad_empty["cc_sum"] == 0
    assert ad_empty["cases_per_path"] is None

    tested_mod = {
        "module_name": "pkg.svc",
        "repo_path": "src/pkg/svc.py",
        "is_generated": False,
        "functions": [
            {"id": "fn:pkg.svc.run", "name": "run", "qualified_name": "run", "complexity": 3},
            {"id": "fn:pkg.svc.stop", "name": "stop", "qualified_name": "stop", "complexity": 4},
        ],
        "classes": [],
        "mapped_tests": [{"path": "tests/test_svc.py", "count": 5}],
    }
    ad_tested = build_module_test_adequacy(tested_mod)
    assert ad_tested["cc_sum"] == 7
    assert ad_tested["mapped_test_cases"] == 5
    assert ad_tested["cases_per_path"] == round(5 / 7, 2)


def test_high_cc_untested_sorting_and_public_surface_exclusions() -> None:
    """Flag callables with `cc >= 6` in untested modules and exclude private/stub/generated."""
    mod = {
        "module_name": "pkg.core",
        "repo_path": "src/pkg/core.py",
        "is_generated": False,
        "recent_churn_20": 3,
        "functions": [
            {
                "id": "fn:pkg.core._helper",
                "name": "_helper",
                "qualified_name": "_helper",
                "lineno": 1,
                "complexity": 9,
                "fan_in_direct": 1,
            },
            {
                "id": "fn:pkg.core.alpha",
                "name": "alpha",
                "qualified_name": "alpha",
                "lineno": 20,
                "complexity": HIGH_CC_UNTESTED_THRESHOLD,
                "fan_in_direct": 2,
            },
            {
                "id": "fn:pkg.core.main",
                "name": "main",
                "qualified_name": "main",
                "lineno": 50,
                "complexity": 8,
                "fan_in_direct": 0,
                "decorators": [],
            },
            {
                "id": "fn:pkg.core.tiny",
                "name": "tiny",
                "qualified_name": "tiny",
                "lineno": 80,
                "complexity": 2,
                "fan_in_direct": 0,
            },
        ],
        "classes": [],
        "mapped_tests": [],
    }
    ad = build_module_test_adequacy(mod)
    assert [row["symbol"] for row in ad["high_cc_untested"]] == ["_helper", "main", "alpha"]
    assert ad["public_functions_total"] == 3
    assert ad["public_functions_tested"] == 0
    assert [row["symbol"] for row in ad["public_functions_missing"]] == ["main", "alpha", "tiny"]
    assert ad["public_entrypoints_total"] == 1
    assert ad["public_entrypoints_tested"] == 0

    stub_mod = {**mod, "repo_path": "src/pkg/core.pyi"}
    ad_stub = build_module_test_adequacy(stub_mod)
    assert ad_stub["high_cc_untested"] == []
    assert ad_stub["public_functions_total"] == 0

    gen_mod = {**mod, "is_generated": True}
    ad_gen = build_module_test_adequacy(gen_mod)
    assert ad_gen["high_cc_untested"] == []
    assert ad_gen["public_functions_total"] == 0


def test_declared_errors_and_effects_with_doubles_vs_missing() -> None:
    """Reconcile declared errors and effects with static test-double markers."""
    untested_mod = {
        "module_name": "pkg.io",
        "repo_path": "src/pkg/io.py",
        "is_generated": False,
        "functions": [
            {
                "id": "fn:pkg.io.save",
                "name": "save",
                "qualified_name": "save",
                "lineno": 10,
                "complexity": 4,
                "effects": [{"category": "write", "file": "src/pkg/io.py", "line": 12}],
            }
        ],
        "classes": [],
        "mapped_tests": [],
    }
    errors_by_fn = {
        "fn:pkg.io.save": {
            "path": "src/pkg/io.py",
            "ast_raises": [{"exc_type": "OSError", "lineno": 14}],
            "docstring_raises": [],
        }
    }
    ad_untested = build_module_test_adequacy(untested_mod, errors_by_function=errors_by_fn)
    assert ad_untested["declared_errors_total"] == 1
    assert ad_untested["declared_errors_proven"] == 0
    assert ad_untested["declared_errors_missing"][0]["error_type"] == "OSError"
    assert ad_untested["effects_total"] == 1
    assert ad_untested["effects_proven"] == 0
    assert ad_untested["effects_with_doubles"] == 0
    assert ad_untested["effects_missing"][0]["category"] == "write"

    tested_mod = {
        **untested_mod,
        "mapped_tests": [{"path": "tests/test_io.py", "count": 2}],
    }
    test_info = TestModuleInfo(
        module="tests.test_io",
        path="tests/test_io.py",
        test_names=("test_save", "test_save_err"),
        imported_modules=("pkg.io",),
    )
    double_mods = detect_test_double_modules(
        [test_info],
        lambda _rev, path: "def test_save(tmp_path, monkeypatch): pass" if path else None,
        "rev1",
    )
    assert double_mods == {"pkg.io"}

    ad_tested = build_module_test_adequacy(
        tested_mod,
        errors_by_function=errors_by_fn,
        test_double_modules=double_mods,
    )
    assert ad_tested["declared_errors_proven"] == 1
    assert ad_tested["declared_errors_missing"] == []
    assert ad_tested["effects_proven"] == 1
    assert ad_tested["effects_with_doubles"] == 1
    assert ad_tested["effects_missing"] == []


def test_branch_coverage_not_measured_same_commit_and_stale() -> None:
    """Emit `not_measured` without artifact, `measured` on same commit, and `stale` otherwise."""
    base_mod = {
        "module_name": "pkg.calc",
        "repo_path": "src/pkg/calc.py",
        "is_generated": False,
        "functions": [
            {"id": "fn:pkg.calc.add", "name": "add", "qualified_name": "add", "complexity": 2}
        ],
        "classes": [],
        "mapped_tests": [{"path": "tests/test_calc.py", "count": 10}],
    }

    ad_none = build_module_test_adequacy(base_mod, commit_sha="aaaaaaa1111111")
    bc_none = ad_none["branch_coverage"]
    assert bc_none["status"] == "not_measured"
    assert bc_none["covered"] is None
    assert bc_none["total"] is None
    assert bc_none["line_covered"] is None
    assert bc_none["line_total"] is None
    assert bc_none["freshness"] == "none"
    assert bc_none["uncovered_branches"] == []

    fresh_artifact = {
        "artifact_commit": "aaaaaaa1111111",
        "artifact_date": "2027-01-02T00:00:00+00:00",
        "artifact_tool": "coverage.py",
        "by_path": {
            "src/pkg/calc.py": {
                "covered": 7,
                "total": 8,
                "line_covered": 18,
                "line_total": 20,
                "uncovered_branches": [
                    {
                        "file": "src/pkg/calc.py",
                        "line": 12,
                        "symbol": "add",
                        "condition": "x < 0",
                        "cc": 2,
                    }
                ],
            }
        },
    }
    ad_fresh = build_module_test_adequacy(
        base_mod,
        coverage_artifact=fresh_artifact,
        commit_sha="aaaaaaa1111111",
    )
    bc_fresh = ad_fresh["branch_coverage"]
    assert bc_fresh["status"] == "measured"
    assert bc_fresh["freshness"] == "same_commit"
    assert bc_fresh["covered"] == 7
    assert bc_fresh["total"] == 8
    assert bc_fresh["line_covered"] == 18
    assert bc_fresh["line_total"] == 20
    assert len(bc_fresh["uncovered_branches"]) == 1

    stale_artifact = {**fresh_artifact, "artifact_commit": "bbbbbbb2222222"}
    ad_stale = build_module_test_adequacy(
        base_mod,
        coverage_artifact=stale_artifact,
        commit_sha="aaaaaaa1111111",
        ancestor_shas={"bbbbbbb2222222"},
    )
    assert ad_stale["branch_coverage"]["status"] == "stale"
    assert ad_stale["branch_coverage"]["freshness"] == "ancestor"
    assert resolve_branch_freshness("ccccccc", "aaaaaaa", {"bbbbbbb"}) == "divergent"
    assert resolve_branch_freshness("", "aaaaaaa", None) == "unknown"


def test_context_rollup_unions_shared_tests_and_propagates_stale() -> None:
    """Count shared test files once per context and propagate worst-case freshness."""
    m1: dict[str, Any] = {
        "module_name": "pkg.a.one",
        "repo_path": "src/pkg/a/one.py",
        "is_generated": False,
        "functions": [{"id": "fn:1", "name": "f1", "qualified_name": "f1", "complexity": 4}],
        "classes": [],
        "mapped_tests": [{"path": "tests/test_shared.py", "count": 3}],
    }
    m2: dict[str, Any] = {
        "module_name": "pkg.a.two",
        "repo_path": "src/pkg/a/two.py",
        "is_generated": False,
        "functions": [{"id": "fn:2", "name": "f2", "qualified_name": "f2", "complexity": 6}],
        "classes": [],
        "mapped_tests": [{"path": "tests/test_shared.py", "count": 3}],
    }
    m1["test_adequacy"] = build_module_test_adequacy(
        m1,
        coverage_artifact={"artifact_commit": "aaaaaaa1", "covered": 4, "total": 4},
        commit_sha="aaaaaaa1",
    )
    m2["test_adequacy"] = build_module_test_adequacy(
        m2,
        coverage_artifact={"artifact_commit": "bbbbbbb2", "covered": 2, "total": 4},
        commit_sha="aaaaaaa1",
        ancestor_shas={"bbbbbbb2"},
    )
    ctx_ad = build_context_test_adequacy([m1, m2])
    assert ctx_ad["cc_sum"] == 10
    assert ctx_ad["mapped_test_cases"] == 3
    assert ctx_ad["cases_per_path"] == 0.3
    assert ctx_ad["branch_coverage"]["status"] == "stale"
    assert ctx_ad["branch_coverage"]["freshness"] == "ancestor"


def test_live_risk_rows_deterministic_without_composite_score() -> None:
    """Emit raw orthogonal axes sorted lexicographically without any composite score."""
    mod_source = (
        "def risky(x):\n"
        "    if x < 0:\n"
        "        raise ValueError('bad')\n"
        "    open('f.txt')\n"
        "    return x\n"
    )
    mod_a = ModuleSnapshot(
        module="pkg.alpha.risk",
        path="src/pkg/alpha/risk.py",
        context="alpha",
        functions=(
            FunctionInfo(
                "risky",
                "def risky(x)",
                lineno=1,
                end_lineno=5,
                complexity=8,
                max_nesting_depth=2,
            ),
        ),
    )
    c1 = _commit("aaaaaaa1111111", 1_700_000_000, files=("src/pkg/alpha/risk.py",))
    snap = RepoSnapshot(rev=c1.sha, commit_sha=c1.sha, modules=(mod_a,))
    payload = build_atlas_payload(
        commits=[c1],
        snapshots=[snap],
        deltas_list=[[]],
        root_pkg="pkg",
        source_lookup=lambda _rev, path: mod_source if path == "src/pkg/alpha/risk.py" else None,
    )
    commit_entry = payload["commits"][0]
    mod_entry = commit_entry["modules"][0]
    ctx_entry = commit_entry["contexts"][0]
    assert set(mod_entry["test_adequacy"].keys()) == EXPECTED_TEST_ADEQUACY_KEYS
    assert set(ctx_entry["test_adequacy"].keys()) == EXPECTED_TEST_ADEQUACY_KEYS
    assert mod_entry["test_adequacy"]["declared_errors_total"] == 1
    assert mod_entry["test_adequacy"]["effects_total"] == 1

    rows = commit_entry["live_risk_rows"]
    assert len(rows) == 2
    for row in rows:
        assert set(row.keys()) == EXPECTED_LIVE_RISK_KEYS
        assert "score" not in row
        assert "risk_score" not in row
    assert rows[0]["kind"] == "module"
    assert rows[1]["kind"] == "function"
    assert rows[1]["symbol"] == "risky"
    assert "high_cc_untested" in rows[1]["missing_proof_reasons"]
    assert "declared_errors_missing" in rows[1]["missing_proof_reasons"]
    assert "effects_missing" in rows[1]["missing_proof_reasons"]
    assert "branch_not_measured" in rows[1]["missing_proof_reasons"]
    assert build_live_risk_rows(commit_entry["modules"]) == rows
