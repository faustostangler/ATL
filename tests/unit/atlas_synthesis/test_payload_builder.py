"""Unit tests for `atl.atlas_synthesis.domain.payload_builder`."""

import pytest

from atl.atlas_synthesis.domain.errors import SnapshotMismatchError
from atl.atlas_synthesis.domain.payload_builder import build_atlas_payload
from atl.contracts.ast_types import (
    ClassInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
    TestModuleInfo,
)
from atl.contracts.git_types import WORKTREE_REV, BranchRecord, CommitRecord, FileChange


def _commit(
    sha: str,
    *,
    parent: str | None = None,
    parents: tuple[str, ...] = (),
    subject: str = "feat: change",
    paths: tuple[str, ...] = (),
    refs: tuple[str, ...] = (),
) -> CommitRecord:
    """Build a test CommitRecord helper."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parent,
        parents=parents,
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Author",
        subject=subject,
        body="",
        refs=refs,
        changed_files=tuple(FileChange(status="M", repo_path=p) for p in paths),
    )


def test_build_atlas_payload_isolates_sibling_branches_and_worktree() -> None:
    """Verify sibling branch metrics stay isolated and WORKTREE attaches only to active branch."""
    root = _commit("1" * 40, paths=("src/atl/root.py",))
    feat_a = _commit(
        "2" * 40,
        parent="1" * 40,
        parents=("1" * 40,),
        paths=("src/atl/a.py",),
        refs=("ADR-0001",),
    )
    feat_b = _commit(
        "3" * 40,
        parent="1" * 40,
        parents=("1" * 40,),
        paths=("src/atl/b.py",),
        refs=("ADR-0002",),
    )
    wt = _commit(WORKTREE_REV, parent="3" * 40, parents=("3" * 40,), subject="worktree")

    mod_root = ModuleSnapshot(
        module="atl.root",
        path="src/atl/root.py",
        context="root",
        layer="domain",
        loc=10,
        classes=(
            ClassInfo(
                name="Root",
                doc=DocInfo(summary="Root class."),
                fields=(FieldInfo(name="x", type_annotation="int", description="Coord"),),
                methods=(
                    FunctionInfo(
                        name="go",
                        qualified_name="Root.go",
                        signature="go() -> None",
                        doc=DocInfo(summary="Run.", args=(("a", "desc"),)),
                        lineno=1,
                        end_lineno=2,
                    ),
                ),
            ),
        ),
    )
    snap_r = RepoSnapshot(
        rev="1" * 40,
        commit_sha="1" * 40,
        modules=(mod_root,),
        test_modules=(
            TestModuleInfo(
                module="tests.test_root",
                path="tests/test_root.py",
                test_names=("test_go",),
                imported_modules=("atl.root",),
            ),
        ),
    )
    snap_a = RepoSnapshot(
        rev="2" * 40,
        commit_sha="2" * 40,
        modules=(
            mod_root,
            ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="ctx_a", loc=5),
        ),
    )
    snap_b = RepoSnapshot(
        rev="3" * 40,
        commit_sha="3" * 40,
        modules=(
            mod_root,
            ModuleSnapshot(module="atl.b", path="src/atl/b.py", context="ctx_b", loc=6),
        ),
    )
    snap_wt = snap_b

    branches = (
        BranchRecord(
            name="main",
            tip_sha=("1" * 40)[:7],
            full_tip_sha="1" * 40,
            is_default=True,
            is_current=False,
            commit_shas=("1" * 40,),
        ),
        BranchRecord(
            name="feat-a",
            tip_sha=("2" * 40)[:7],
            full_tip_sha="2" * 40,
            is_default=False,
            is_current=False,
            commit_shas=("1" * 40, "2" * 40),
        ),
        BranchRecord(
            name="feat-b",
            tip_sha=("3" * 40)[:7],
            full_tip_sha="3" * 40,
            is_default=False,
            is_current=True,
            commit_shas=("1" * 40, "3" * 40),
        ),
    )

    payload = build_atlas_payload(
        commits=(root, feat_a, feat_b, wt),
        snapshots=(snap_r, snap_a, snap_b, snap_wt),
        deltas_list=(
            (SymbolDelta(module="atl.root", symbol="Root", kind="class", change="added"),),
            (SymbolDelta(module="atl.a", symbol="atl.a", kind="module", change="added"),),
            (SymbolDelta(module="atl.b", symbol="atl.b", kind="module", change="added"),),
            (),
        ),
        branches=branches,
        repo_name="code-atlas",
        root_pkg="atl",
        generated_at="2026-12-31T00:00:00+00:00",
    )

    assert payload["schema_version"] == "1.1"
    assert payload["repo_name"] == "code-atlas"
    assert payload["brand_mark"] == "CA"
    assert payload["root_pkg"] == "atl"
    assert payload["generated_at"] == "2026-12-31T00:00:00+00:00"
    assert payload["default_branch"] == "main"

    # Verify sibling feat-b has ZERO leakage from feat-a.
    commit_b = payload["commits"][2]
    assert commit_b["parents"] == ["1" * 40]
    ctx_b = {c["name"]: c for c in commit_b["contexts"]}
    assert "ctx_a" not in ctx_b
    assert ctx_b["ctx_b"]["refs"] == ["ADR-0002"]
    assert ctx_b["root"]["refs"] == []

    # Verify WORKTREE (index 3) attached strictly to active branch feat-b.
    by_branch = {b["name"]: b for b in payload["branches"]}
    assert 3 in by_branch["feat-b"]["commit_indices"]
    assert 3 not in by_branch["main"]["commit_indices"]
    assert 3 not in by_branch["feat-a"]["commit_indices"]


def test_build_atlas_payload_raises_on_length_mismatch() -> None:
    """Verify misaligned commits/snapshots/deltas raise SnapshotMismatchError."""
    c = _commit("1" * 40)
    s = RepoSnapshot(rev="1" * 40, commit_sha="1" * 40)
    with pytest.raises(SnapshotMismatchError):
        build_atlas_payload((c,), (s,), ())
