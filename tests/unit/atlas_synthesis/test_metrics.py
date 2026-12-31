"""Unit and property tests for `atl.atlas_synthesis.domain.metrics`."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.atlas_synthesis.domain.metrics import (
    CumulativeState,
    classify_commit_category,
    compute_docstring_coverage,
    derive_brand_mark,
    update_cumulative_metrics,
)
from atl.contracts.ast_types import (
    ClassInfo,
    DocInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
)
from atl.contracts.git_types import WORKTREE_REV, CommitRecord, FileChange


def _commit(
    sha: str,
    paths: tuple[str, ...] = (),
    refs: tuple[str, ...] = (),
) -> CommitRecord:
    """Build a minimal CommitRecord for metric tests."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Author",
        subject=f"feat: {sha[:7]}",
        body="",
        refs=refs,
        changed_files=tuple(FileChange(status="M", repo_path=p) for p in paths),
    )


def test_cumulative_state_copy_is_independent() -> None:
    """Verify mutating a cloned CumulativeState never leaks into the parent."""
    base = CumulativeState.empty()
    base.path_to_context["src/a.py"] = "alpha"
    base.mod_churn["src/a.py"] = 1
    base.mod_refs["src/a.py"] = {"ADR-0001"}
    base.ctx_refs["alpha"] = {"ADR-0001"}

    branch_a = base.copy()
    branch_a.mod_churn["src/a.py"] = 9
    branch_a.mod_refs["src/a.py"].add("SPEC-0002")
    branch_a.ctx_refs["alpha"].add("SPEC-0002")

    assert base.mod_churn["src/a.py"] == 1
    assert base.mod_refs["src/a.py"] == {"ADR-0001"}
    assert base.ctx_refs["alpha"] == {"ADR-0001"}


def test_update_cumulative_metrics_tracks_module_context_and_class_churn() -> None:
    """Verify churn and refs update cleanly once per touched module/context/class."""
    state = CumulativeState.empty()
    mod = ModuleSnapshot(module="acme.orders", path="src/acme/orders.py", context="orders")
    snap = RepoSnapshot(rev="1111111", commit_sha="1111111", modules=(mod,))
    commit = _commit("1111111", paths=("src/acme/orders.py",), refs=("ADR-0001",))
    deltas = (
        SymbolDelta(module="acme.orders", symbol="Order", kind="class", change="added"),
        SymbolDelta(module="acme.orders", symbol="Order.total", kind="method", change="added"),
        SymbolDelta(module="acme.orders", symbol="Order.amount", kind="field", change="modified"),
    )

    updated = update_cumulative_metrics(state, commit, snap, deltas)
    assert updated.mod_churn == {"src/acme/orders.py": 1}
    assert updated.ctx_churn == {"orders": 1}
    assert updated.cls_churn == {("acme.orders", "Order"): 1}
    assert updated.mod_refs == {"src/acme/orders.py": {"ADR-0001"}}
    assert updated.ctx_refs == {"orders": {"ADR-0001"}}

    # Second commit increments churn cumulatively and tracks standalone field delta.
    commit2 = _commit("2222222", paths=("src/acme/orders.py",), refs=("SPEC-0002",))
    update_cumulative_metrics(
        updated,
        commit2,
        snap,
        (SymbolDelta(module="acme.orders", symbol="Order.amount", kind="field", change="added"),),
    )
    assert updated.mod_churn == {"src/acme/orders.py": 2}
    assert updated.ctx_churn == {"orders": 2}
    assert updated.cls_churn == {("acme.orders", "Order"): 2}
    assert updated.mod_refs == {"src/acme/orders.py": {"ADR-0001", "SPEC-0002"}}
    assert updated.ctx_refs == {"orders": {"ADR-0001", "SPEC-0002"}}


def test_compute_docstring_coverage_handles_populated_and_empty_modules() -> None:
    """Verify coverage counts classes, methods, and functions with empty fallback."""
    documented = ModuleSnapshot(
        module="acme.a",
        path="src/acme/a.py",
        classes=(
            ClassInfo(
                name="Order",
                doc=DocInfo(summary="Order entity."),
                methods=(
                    FunctionInfo(name="a", signature="a()", doc=DocInfo(summary="Do a.")),
                    FunctionInfo(name="b", signature="b()"),
                ),
            ),
        ),
        functions=(FunctionInfo(name="f", signature="f()"),),
    )
    assert compute_docstring_coverage(documented) == 0.5

    empty_doc = ModuleSnapshot(
        module="acme.b",
        path="src/acme/b.py",
        doc=DocInfo(summary="Module doc."),
    )
    assert compute_docstring_coverage(empty_doc) == 1.0

    empty_undoc = ModuleSnapshot(module="acme.c", path="src/acme/c.py")
    assert compute_docstring_coverage(empty_undoc) == 0.0


@given(
    has_mod_doc=st.booleans(),
    doc_flags=st.lists(st.booleans(), max_size=8),
)
def test_compute_docstring_coverage_property_bounds(
    has_mod_doc: bool,
    doc_flags: list[bool],
) -> None:
    """Verify docstring coverage always lies within [0.0, 1.0]."""
    funcs = tuple(
        FunctionInfo(
            name=f"f{i}",
            signature=f"f{i}()",
            doc=DocInfo(summary="Doc." if flag else ""),
        )
        for i, flag in enumerate(doc_flags)
    )
    mod = ModuleSnapshot(
        module="acme.prop",
        path="src/acme/prop.py",
        doc=DocInfo(summary="Doc." if has_mod_doc else ""),
        functions=funcs,
    )
    cov = compute_docstring_coverage(mod)
    assert 0.0 <= cov <= 1.0
    assert cov == round(cov, 3)


@pytest.mark.parametrize(
    ("sha", "subject", "expected"),
    [
        (WORKTREE_REV, "anything", "worktree"),
        ("abc1234", "feat(core): add feature", "feat"),
        ("abc1234", "DOCS: update readme", "docs"),
        ("abc1234", "test!: breaking test change", "test"),
        ("abc1234", "chore: cleanup", "chore"),
        ("abc1234", "refactor(dag): simplify", "refactor"),
        ("abc1234", "fix: crash", "fix"),
        ("abc1234", "merge branch into main", "other"),
    ],
)
def test_classify_commit_category_variants(sha: str, subject: str, expected: str) -> None:
    """Verify Conventional Commit prefix classification and WORKTREE sentinel."""
    assert classify_commit_category(sha, subject) == expected


@pytest.mark.parametrize(
    ("repo_name", "expected"),
    [
        ("atl", "ATL"),
        ("code-atlas", "CA"),
        ("my_awesome_repo", "MAR"),
        ("x", "X"),
        ("alpha-beta-gamma-delta-epsilon", "ABGD"),
    ],
)
def test_derive_brand_mark_examples(repo_name: str, expected: str) -> None:
    """Verify brand mark derivation produces concise uppercase identifiers."""
    assert derive_brand_mark(repo_name) == expected


@given(name=st.text(alphabet="abcdefghijklmnopqrstuvwxyz-_", min_size=2, max_size=24))
def test_derive_brand_mark_property_uppercase_bounds(name: str) -> None:
    """Verify any non-empty repo name produces an uppercase brand mark up to 4 chars."""
    mark = derive_brand_mark(name)
    assert 1 <= len(mark) <= 4
    assert mark == mark.upper()
