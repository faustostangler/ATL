"""Unit tests for Wave 37 mutation adequacy and suite execution artifacts."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.execution_artifacts import (
    MAX_SKIPPED_REASONS,
    MAX_SLOWEST_TESTS,
    aggregate_context_mutation_adequacy,
    build_mutation_adequacy_by_module,
    build_suite_execution,
    classify_artifact_freshness,
    parse_json_artifact,
)
from atl.atlas_synthesis.domain.payload_builder import build_atlas_payload
from atl.contracts.ast_types import (
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    TestModuleInfo,
)
from atl.contracts.git_types import CommitRecord

MUTATION_KEYS: frozenset[str] = frozenset(
    {
        "status",
        "killed",
        "generated",
        "survived",
        "equivalent_or_ignored",
        "timeout_or_error",
        "uncovered_mutants",
        "freshness",
        "artifact_tool",
        "artifact_version",
        "artifact_commit",
        "artifact_date",
        "scope_files_included",
        "scope_files_total",
        "survivors",
    }
)

SUITE_KEYS: frozenset[str] = frozenset(
    {
        "status",
        "total",
        "passed",
        "failed",
        "skipped",
        "collection_errors",
        "duration_seconds",
        "freshness",
        "artifact_commit",
        "artifact_branch",
        "artifact_date",
        "artifact_origin",
        "command",
        "slowest_tests",
        "flaky_tests",
        "skipped_with_reason",
    }
)


def _make_commit(sha: str, parent: str | None = None, ts: int = 1700000000) -> CommitRecord:
    """Create a minimal immutable commit record for payload builder tests."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parent,
        parents=(parent,) if parent else (),
        iso_date="2027-01-02T12:00:00Z",
        file_ts=ts,
        author="Tester",
        subject="feat: add sample module",
        body="",
        refs=(),
        changed_files=(),
    )


def _make_module(module_name: str, repo_path: str, context: str) -> ModuleSnapshot:
    """Create a minimal populated module snapshot with one function."""
    return ModuleSnapshot(
        path=repo_path,
        module=module_name,
        context=context,
        layer="domain",
        loc=10,
        functions=(
            FunctionInfo(
                name="compute",
                qualified_name="compute",
                signature="def compute()",
                lineno=1,
                end_lineno=8,
                complexity=2,
            ),
        ),
    )


def test_classify_artifact_freshness_all_states() -> None:
    """Freshness classifier returns all five canonical git-ancestry states."""
    assert classify_artifact_freshness(None, "abc1234567890") == "none"
    assert classify_artifact_freshness("", "abc1234567890") == "unknown"
    assert classify_artifact_freshness("abc1234567890", "abc1234567890") == "same_commit"
    assert classify_artifact_freshness("abc1234", "abc1234567890") == "same_commit"
    assert (
        classify_artifact_freshness(
            "1111111222222",
            "abc1234567890",
            ancestor_shas={"1111111222222"},
        )
        == "ancestor"
    )
    assert (
        classify_artifact_freshness(
            "9999999888888",
            "abc1234567890",
            ancestor_shas={"1111111222222"},
        )
        == "divergent"
    )


def test_parse_json_artifact_tolerates_absent_and_malformed() -> None:
    """Malformed JSON or non-dict payloads return None without raising."""
    assert parse_json_artifact(None) is None
    assert parse_json_artifact("") is None
    assert parse_json_artifact("{not-json") is None
    assert parse_json_artifact("[1, 2, 3]") is None
    assert parse_json_artifact('{"ok": true}') == {"ok": True}


def test_absent_mutation_and_suite_artifacts_are_not_measured() -> None:
    """Missing artifacts emit not_measured with None counts and freshness='none'."""
    modules = [{"module_name": "atl.core.math", "repo_path": "src/atl/core/math.py"}]
    mut_map = build_mutation_adequacy_by_module(modules, None, "abc1234567890")
    mut = mut_map["atl.core.math"]
    assert set(mut.keys()) == MUTATION_KEYS
    assert mut["status"] == "not_measured"
    assert mut["freshness"] == "none"
    assert mut["killed"] is None
    assert mut["generated"] is None
    assert mut["survived"] is None
    assert mut["equivalent_or_ignored"] == 0
    assert mut["timeout_or_error"] == 0
    assert mut["uncovered_mutants"] == 0
    assert mut["scope_files_included"] == 0
    assert mut["scope_files_total"] == 1
    assert mut["survivors"] == []

    ctx_mut = aggregate_context_mutation_adequacy([mut])
    assert ctx_mut["status"] == "not_measured"
    assert ctx_mut["freshness"] == "none"
    assert ctx_mut["killed"] is None

    suite = build_suite_execution(None, "abc1234567890")
    assert set(suite.keys()) == SUITE_KEYS
    assert suite["status"] == "not_measured"
    assert suite["freshness"] == "none"
    assert suite["total"] is None
    assert suite["passed"] is None
    assert suite["failed"] is None
    assert suite["skipped"] is None
    assert suite["collection_errors"] is None
    assert suite["duration_seconds"] is None
    assert suite["slowest_tests"] == []
    assert suite["flaky_tests"] == []
    assert suite["skipped_with_reason"] == []


def test_same_commit_mutation_artifact_separates_non_scoring_buckets() -> None:
    """Same-commit mutation artifact separates equivalents, timeouts, and uncovered."""
    modules = [
        {"module_name": "atl.core.math", "repo_path": "src/atl/core/math.py"},
        {"module_name": "atl.core.text", "repo_path": "src/atl/core/text.py"},
    ]
    artifact: dict[str, Any] = {
        "tool": "mutmut",
        "version": "3.2.0",
        "commit": "abc1234567890",
        "date": "2027-01-02",
        "scope_files": ["src/atl/core/math.py", "src/atl/core/text.py"],
        "mutants": [
            {"id": "m1", "file": "src/atl/core/math.py", "line": 4, "status": "killed"},
            {
                "id": "m3",
                "file": "src/atl/core/math.py",
                "line": 12,
                "operator": "NumberReplacer",
                "symbol": "compute",
                "status": "survived",
                "diff_hint": "1 -> 2",
            },
            {
                "id": "m2",
                "file": "src/atl/core/math.py",
                "line": 7,
                "operator": "BinOp",
                "symbol": "compute",
                "status": "survived",
                "diff_hint": "+ -> -",
            },
            {"id": "m4", "file": "src/atl/core/math.py", "line": 9, "status": "equivalent"},
            {"id": "m5", "file": "src/atl/core/math.py", "line": 10, "status": "timeout"},
            {"id": "m6", "file": "src/atl/core/math.py", "line": 11, "status": "uncovered"},
            {"id": "m7", "file": "src/atl/core/text.py", "line": 3, "status": "caught"},
        ],
    }

    by_mod = build_mutation_adequacy_by_module(modules, artifact, "abc1234567890")
    math_mut = by_mod["atl.core.math"]
    assert math_mut["status"] == "measured"
    assert math_mut["freshness"] == "same_commit"
    assert math_mut["killed"] == 1
    assert math_mut["survived"] == 2
    assert math_mut["generated"] == 3
    assert math_mut["equivalent_or_ignored"] == 1
    assert math_mut["timeout_or_error"] == 1
    assert math_mut["uncovered_mutants"] == 1
    assert [s["id"] for s in math_mut["survivors"]] == ["m2", "m3"]

    ctx_mut = aggregate_context_mutation_adequacy(list(by_mod.values()))
    assert ctx_mut["status"] == "measured"
    assert ctx_mut["killed"] == 2
    assert ctx_mut["survived"] == 2
    assert ctx_mut["generated"] == 4
    assert ctx_mut["scope_files_included"] == 2
    assert ctx_mut["scope_files_total"] == 2
    assert len(ctx_mut["survivors"]) == 2


def test_ancestor_and_divergent_mutation_artifacts_are_stale() -> None:
    """Ancestor and divergent artifacts preserve counts and report status='stale'."""
    modules = [{"module_name": "atl.core.math", "repo_path": "src/atl/core/math.py"}]
    artifact = {
        "tool": "mutmut",
        "commit": "1111111222222",
        "mutants": [
            {"id": "m1", "file": "src/atl/core/math.py", "line": 2, "status": "killed"},
        ],
    }
    anc_map = build_mutation_adequacy_by_module(
        modules, artifact, "abc1234567890", ancestor_shas={"1111111222222"}
    )
    assert anc_map["atl.core.math"]["freshness"] == "ancestor"
    assert anc_map["atl.core.math"]["status"] == "stale"
    assert anc_map["atl.core.math"]["killed"] == 1

    div_map = build_mutation_adequacy_by_module(
        modules, artifact, "abc1234567890", ancestor_shas={"deadbeef00000"}
    )
    assert div_map["atl.core.math"]["freshness"] == "divergent"
    assert div_map["atl.core.math"]["status"] == "stale"


def test_partial_scope_sets_context_status_partial() -> None:
    """When only a subset of context files is mutated, context status is partial."""
    modules = [
        {"module_name": "atl.core.math", "repo_path": "src/atl/core/math.py"},
        {"module_name": "atl.core.text", "repo_path": "src/atl/core/text.py"},
    ]
    artifact = {
        "tool": "stryker",
        "commit": "abc1234567890",
        "scope_files": ["src/atl/core/math.py"],
        "mutants": [
            {"id": "m1", "file": "src/atl/core/math.py", "line": 2, "status": "killed"},
        ],
    }
    by_mod = build_mutation_adequacy_by_module(modules, artifact, "abc1234567890")
    assert by_mod["atl.core.math"]["status"] == "measured"
    assert by_mod["atl.core.text"]["status"] == "not_measured"

    ctx_mut = aggregate_context_mutation_adequacy(list(by_mod.values()))
    assert ctx_mut["status"] == "partial"
    assert ctx_mut["scope_files_included"] == 1
    assert ctx_mut["scope_files_total"] == 2


def test_suite_execution_normalized_and_flakiness_window() -> None:
    """Suite artifact populates counts, slowest cap, skip reasons, and valid flakiness."""
    artifact: dict[str, Any] = {
        "commit": "abc1234567890",
        "branch": "main",
        "date": "2027-01-02T12:00:00Z",
        "origin": "github-actions",
        "command": "pytest -q",
        "total": 40,
        "passed": 37,
        "failed": 1,
        "skipped": 2,
        "collection_errors": 0,
        "duration_seconds": 12.34567,
        "slowest_tests": [
            {
                "name": f"tests/test_x.py::test_{i:02d}",
                "file": "tests/test_x.py",
                "duration_seconds": float(i) / 10.0,
                "outcome": "passed",
            }
            for i in range(MAX_SLOWEST_TESTS + 5)
        ],
        "skipped_with_reason": [
            {"name": f"tests/test_skip.py::test_{i:02d}", "reason": "optional dep"}
            for i in range(MAX_SKIPPED_REASONS + 5)
        ],
        "flaky_tests": [
            {
                "name": "tests/test_net.py::test_retry",
                "divergent_runs": 2,
                "window_runs": 10,
                "window_label": "last 10 CI runs",
            },
            {
                "name": "tests/test_bad.py::test_invalid_window",
                "divergent_runs": 1,
                "window_runs": 1,
                "window_label": "single run",
            },
            {
                "name": "tests/test_bad.py::test_over_window",
                "divergent_runs": 5,
                "window_runs": 3,
                "window_label": "last 3 runs",
            },
        ],
    }

    suite = build_suite_execution(artifact, "abc1234567890")
    assert set(suite.keys()) == SUITE_KEYS
    assert suite["status"] == "measured"
    assert suite["freshness"] == "same_commit"
    assert suite["duration_seconds"] == 12.3457
    assert len(suite["slowest_tests"]) == MAX_SLOWEST_TESTS
    assert (
        suite["slowest_tests"][0]["duration_seconds"]
        >= suite["slowest_tests"][-1]["duration_seconds"]
    )
    assert len(suite["skipped_with_reason"]) == MAX_SKIPPED_REASONS
    assert suite["flaky_tests"] == [
        {
            "name": "tests/test_net.py::test_retry",
            "divergent_runs": 2,
            "window_runs": 10,
            "window_label": "last 10 CI runs",
        }
    ]


def test_suite_execution_pytest_json_report_format() -> None:
    """pytest-json-report payloads map summary, duration, slowest, and skip reasons."""
    report = {
        "commit": "abc1234567890",
        "created": "2027-01-02T12:00:00Z",
        "duration": 2.5,
        "summary": {"total": 2, "passed": 1, "failed": 0, "skipped": 1, "error": 0},
        "tests": [
            {
                "nodeid": "tests/test_a.py::test_fast",
                "outcome": "passed",
                "call": {"duration": 0.4},
            },
            {
                "nodeid": "tests/test_a.py::test_skipped",
                "outcome": "skipped",
                "setup": {"longrepr": ["tests/test_a.py", 12, "Skipped: platform guard"]},
            },
        ],
    }
    suite = build_suite_execution(report, "abc1234567890")
    assert suite["status"] == "measured"
    assert suite["total"] == 2
    assert suite["passed"] == 1
    assert suite["skipped"] == 1
    assert suite["collection_errors"] == 0
    assert suite["flaky_tests"] == []
    assert suite["slowest_tests"][0]["name"] == "tests/test_a.py::test_fast"
    assert suite["skipped_with_reason"] == [
        {"name": "tests/test_a.py::test_skipped", "reason": "Skipped: platform guard"}
    ]


def test_payload_builder_wires_artifacts_and_ancestry() -> None:
    """build_atlas_payload attaches mutation_adequacy and suite_execution per commit."""
    c1 = _make_commit("1111111111111111111111111111111111111111", parent=None, ts=1700000000)
    c2 = _make_commit("2222222222222222222222222222222222222222", parent=c1.sha, ts=1700000100)
    mod = _make_module("atl.core.math", "src/atl/core/math.py", "core")
    snap1 = RepoSnapshot(
        commit_sha=c1.sha,
        rev=c1.sha,
        modules=(mod,),
        test_modules=(
            TestModuleInfo(
                path="tests/test_math.py",
                module="tests.test_math",
                test_names=("test_compute",),
                imported_modules=("atl.core.math",),
            ),
        ),
    )
    snap2 = RepoSnapshot(
        commit_sha=c2.sha,
        rev=c2.sha,
        modules=(mod,),
        test_modules=snap1.test_modules,
    )

    c1_mutation = json.dumps(
        {
            "tool": "mutmut",
            "version": "3.0",
            "commit": c1.sha,
            "mutants": [
                {"id": "m1", "file": "src/atl/core/math.py", "line": 2, "status": "killed"},
            ],
        }
    )
    c2_suite = json.dumps(
        {
            "commit": c1.sha,
            "total": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "collection_errors": 0,
            "duration_seconds": 0.12,
        }
    )

    def _lookup(rev: str, path: str) -> str | None:
        if rev == c1.sha and path == ".atl/mutation.json":
            return c1_mutation
        if rev == c2.sha and path == ".atl/mutation.json":
            return c1_mutation
        if rev == c2.sha and path == ".atl/suite.json":
            return c2_suite
        return None

    payload = build_atlas_payload(
        commits=[c1, c2],
        snapshots=[snap1, snap2],
        deltas_list=[[], []],
        source_lookup=_lookup,
        generated_at="2027-01-02T12:00:00Z",
    )

    commit1, commit2 = payload["commits"]
    assert commit1["modules"][0]["mutation_adequacy"]["status"] == "measured"
    assert commit1["contexts"][0]["mutation_adequacy"]["status"] == "measured"
    assert commit1["suite_execution"]["status"] == "not_measured"
    assert commit1["suite_execution"]["freshness"] == "none"

    assert commit2["modules"][0]["mutation_adequacy"]["freshness"] == "ancestor"
    assert commit2["modules"][0]["mutation_adequacy"]["status"] == "stale"
    assert commit2["suite_execution"]["freshness"] == "ancestor"
    assert commit2["suite_execution"]["status"] == "stale"
