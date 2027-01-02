"""Unit tests for Wave 35 backend payload metrics and Z2 class cohesion."""

from __future__ import annotations

from atl.atlas_synthesis.domain.class_cohesion import (
    compute_class_cohesion,
    find_dynamic_self_attr_methods,
)
from atl.atlas_synthesis.domain.payload_builder import build_atlas_payload
from atl.contracts.ast_types import (
    ClassInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
)
from atl.contracts.git_types import CommitRecord, FileChange


def _commit(
    sha: str,
    ts: int,
    parent: str | None = None,
    files: tuple[str, ...] = (),
) -> CommitRecord:
    """Create a deterministic `CommitRecord` with Unix timestamp `ts`."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parent,
        parents=(parent,) if parent else (),
        iso_date="2026-01-01T00:00:00+00:00",
        file_ts=ts,
        author="dev",
        subject="feat: wave35",
        body="",
        refs=(),
        changed_files=tuple(FileChange(status="M", repo_path=path) for path in files),
    )


def test_complexity_aggregates_buckets_top5_and_owners() -> None:
    """Module and context emit `cc_mean`, `cc_buckets`, top-5 functions, and owners."""
    fns = (
        FunctionInfo("f1", "def f1()", lineno=1, end_lineno=10, complexity=2, max_nesting_depth=1),
        FunctionInfo("f2", "def f2()", lineno=12, end_lineno=30, complexity=8, max_nesting_depth=2),
        FunctionInfo(
            "f3", "def f3()", lineno=32, end_lineno=60, complexity=15, max_nesting_depth=2
        ),
        FunctionInfo(
            "f4", "def f4()", lineno=62, end_lineno=90, complexity=25, max_nesting_depth=4
        ),
        FunctionInfo(
            "f5", "def f5()", lineno=92, end_lineno=140, complexity=35, max_nesting_depth=3
        ),
        FunctionInfo(
            "f6", "def f6()", lineno=142, end_lineno=150, complexity=35, max_nesting_depth=5
        ),
    )
    mod_a = ModuleSnapshot(
        module="pkg.alpha.mod_a",
        path="src/pkg/alpha/mod_a.py",
        context="alpha",
        functions=fns,
    )
    mod_empty = ModuleSnapshot(
        module="pkg.beta.empty",
        path="src/pkg/beta/empty.py",
        context="beta",
    )
    c1 = _commit("aaaaaaa1111111", 1_700_000_000, files=("src/pkg/alpha/mod_a.py",))
    snap = RepoSnapshot(rev=c1.sha, commit_sha=c1.sha, modules=(mod_a, mod_empty))
    deltas = [
        SymbolDelta(
            module="pkg.alpha.mod_a",
            symbol="f6",
            kind="function",
            change="added",
        )
    ]

    payload = build_atlas_payload(
        commits=[c1],
        snapshots=[snap],
        deltas_list=[deltas],
        root_pkg="pkg",
    )
    entry = payload["commits"][0]
    mods = {m["module_name"]: m for m in entry["modules"]}
    ctxs = {c["name"]: c for c in entry["contexts"]}

    alpha_mod = mods["pkg.alpha.mod_a"]
    beta_mod = mods["pkg.beta.empty"]

    # Verify bucket conservation and empty-module None semantics.
    assert alpha_mod["callable_count"] == 6
    assert alpha_mod["cc_buckets"] == {"1_5": 1, "6_10": 1, "11_20": 1, "21_30": 1, "gt_30": 2}
    assert sum(alpha_mod["cc_buckets"].values()) == alpha_mod["callable_count"]
    assert alpha_mod["cc_mean"] == 20.0
    assert beta_mod["callable_count"] == 0
    assert beta_mod["cc_mean"] is None
    assert beta_mod["max_cc_owner"] is None
    assert beta_mod["max_nesting_owner"] is None

    # Verify deterministic top-5 ranking breaks CC ties by max_nesting_depth descending.
    top5 = alpha_mod["top_cc_functions"]
    assert len(top5) == 5
    assert [item["symbol"] for item in top5] == ["f6", "f5", "f4", "f3", "f2"]

    owner = alpha_mod["max_cc_owner"]
    assert owner["symbol"] == "f6"
    assert owner["end_line"] == 150
    assert owner["max_nesting_depth"] == 5
    assert owner["loc"] == 9
    assert owner["churn"] == 1
    assert owner["last_touch_date"] != ""

    alpha_ctx = ctxs["alpha"]
    assert alpha_ctx["complexity_max"] == alpha_ctx["max_cc_owner"]["cc"]
    assert alpha_ctx["max_nesting_owner"]["symbol"] == "f6"


def test_temporal_intervals_snapshot_anchored_and_single_touch_none() -> None:
    """Ages anchor strictly to `commit.file_ts`; `< 2` touches emit `None` intervals."""
    t0 = 1_700_000_000
    day = 86_400
    mod = ModuleSnapshot(
        module="pkg.alpha.core",
        path="src/pkg/alpha/core.py",
        context="alpha",
        functions=(FunctionInfo("run", "def run()", lineno=1, end_lineno=5),),
    )
    c1 = _commit("1111111aaaaaaa", t0, files=("src/pkg/alpha/core.py",))
    c2 = _commit("2222222bbbbbbb", t0 + 10 * day, parent=c1.sha, files=("src/pkg/alpha/core.py",))
    c3 = _commit("3333333ccccccc", t0 + 40 * day, parent=c2.sha, files=("src/pkg/alpha/core.py",))

    snap = RepoSnapshot(rev=c1.sha, commit_sha=c1.sha, modules=(mod,))
    d_add = [SymbolDelta(module="pkg.alpha.core", symbol="run", kind="function", change="added")]
    d_mod = [SymbolDelta(module="pkg.alpha.core", symbol="run", kind="function", change="modified")]

    payload = build_atlas_payload(
        commits=[c1, c2, c3],
        snapshots=[snap, snap, snap],
        deltas_list=[d_add, d_mod, d_mod],
        root_pkg="pkg",
    )

    # First commit has only one touch, so interval stats must remain None.
    m0 = payload["commits"][0]["modules"][0]
    assert m0["age_days_at_snapshot"] == 0
    assert m0["last_touch_days_at_snapshot"] == 0
    assert m0["median_days_between_changes"] is None
    assert m0["mean_days_between_changes"] is None
    assert m0["max_silence_days"] is None
    assert m0["change_interval_count"] == 0
    assert m0["history_completeness"] == "complete"

    # Third commit has intervals [10.0, 30.0] days anchored strictly to t0 + 40d.
    m2 = payload["commits"][2]["modules"][0]
    assert m2["birth_sha"] == c1.short_sha
    assert m2["age_days_at_snapshot"] == 40
    assert m2["last_touch_days_at_snapshot"] == 0
    assert m2["change_interval_count"] == 2
    assert m2["median_days_between_changes"] == 20.0
    assert m2["mean_days_between_changes"] == 20.0
    assert m2["max_silence_days"] == 30


def test_class_cohesion_components_and_na_guards() -> None:
    """Z2 cohesion detects 1-component cohesive, 2-component split, dynamic, and `na_*` classes."""
    cohesive_cls = ClassInfo(
        name="Cohesive",
        methods=(
            FunctionInfo("__init__", "def __init__(self)", is_method=True, self_attrs=("x", "y")),
            FunctionInfo("read", "def read(self)", is_method=True, self_attrs=("x",)),
            FunctionInfo("write", "def write(self)", is_method=True, self_attrs=("y",)),
        ),
    )
    res_cohesive = compute_class_cohesion(cohesive_cls)
    assert res_cohesive["status"] == "measured"
    assert res_cohesive["component_count"] == 1
    assert res_cohesive["largest_component_size"] == 3
    assert res_cohesive["components"][0]["shared_attributes"] == ["x", "y"]

    split_cls = ClassInfo(
        name="Split",
        methods=(
            FunctionInfo("a1", "def a1(self)", is_method=True, self_attrs=("a",)),
            FunctionInfo("a2", "def a2(self)", is_method=True, self_attrs=("a",)),
            FunctionInfo("b1", "def b1(self)", is_method=True, self_attrs=("b",)),
            FunctionInfo("b2", "def b2(self)", is_method=True, self_calls=("b1",)),
        ),
    )
    res_split = compute_class_cohesion(split_cls)
    assert res_split["status"] == "measured"
    assert res_split["component_count"] == 2
    assert res_split["methods_without_attributes"] == 1
    assert res_split["largest_component_size"] == 2

    repo_rel_path = ClassInfo(name="RepoRelPath", is_dataclass=True)
    res_dc = compute_class_cohesion(repo_rel_path)
    assert res_dc["status"] == "na_dataclass"
    assert res_dc["component_count"] is None
    assert res_dc["largest_component_size"] is None

    res_stub = compute_class_cohesion(cohesive_cls, is_stub=True)
    assert res_stub["status"] == "na_stub_or_generated"

    res_small = compute_class_cohesion(
        ClassInfo(
            name="Tiny",
            methods=(FunctionInfo("only", "def only(self)", is_method=True, self_attrs=("x",)),),
        )
    )
    assert res_small["status"] == "na_insufficient_methods"
    assert res_small["component_count"] is None

    dynamic_src = """
class Dyn:
    def get_it(self, name):
        return getattr(self, name)
    def use_x(self):
        return self.x
"""
    dyn_methods = find_dynamic_self_attr_methods(dynamic_src, "Dyn")
    assert dyn_methods == frozenset({"get_it"})
    res_dyn = compute_class_cohesion(
        ClassInfo(
            name="Dyn",
            methods=(
                FunctionInfo("get_it", "def get_it(self, name)", is_method=True),
                FunctionInfo("use_x", "def use_x(self)", is_method=True, self_attrs=("x",)),
            ),
        ),
        dynamic_self_methods=dyn_methods,
    )
    assert res_dyn["status"] == "partial_dynamic"


def test_instability_none_at_zero_and_calls_resolved_buckets() -> None:
    """Isolated modules emit `instability is None` and functions partition `calls_resolved`."""
    isolated = ModuleSnapshot(
        module="pkg.iso.lonely",
        path="src/pkg/iso/lonely.py",
        context="iso",
        internal_imports=(),
        external_imports=("json",),
        functions=(
            FunctionInfo(
                "compute",
                "def compute()",
                lineno=1,
                end_lineno=8,
                calls=("len", "json.dumps", "helper", "getattr"),
            ),
            FunctionInfo("helper", "def helper()", lineno=10, end_lineno=12),
        ),
    )
    c1 = _commit("deadbeef1234567", 1_700_000_000, files=("src/pkg/iso/lonely.py",))
    snap = RepoSnapshot(rev=c1.sha, commit_sha=c1.sha, modules=(isolated,))

    payload = build_atlas_payload(
        commits=[c1],
        snapshots=[snap],
        deltas_list=[[]],
        root_pkg="pkg",
    )
    mod = payload["commits"][0]["modules"][0]
    assert mod["fan_in_direct"] == 0
    assert mod["fan_out_direct"] == 0
    assert mod["instability"] is None

    fn_map = {fn["name"]: fn for fn in mod["functions"]}
    compute_fn = fn_map["compute"]
    assert compute_fn["calls_resolved"] == {
        "project": ["helper"],
        "external": ["json.dumps"],
        "builtin": ["len"],
        "dynamic": ["getattr"],
    }
    assert compute_fn["call_occurrences"] == 4
    assert compute_fn["distinct_call_targets"] == 4
    assert fn_map["helper"]["fan_in_callers"] == 1
