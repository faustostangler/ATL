"""Unit tests for `atl.atlas_synthesis.domain.payload_builder`."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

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
    file_ts: int = 1798718400,
) -> CommitRecord:
    """Build a test CommitRecord helper."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parent,
        parents=parents,
        iso_date="2026-01-01T00:00:00Z",
        file_ts=file_ts,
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


def test_build_atlas_payload_full_schema_v1_1_keys_and_lineage() -> None:
    """Verify full schema v1.1 serialized shape, branches=None fallback, and lineage."""
    from atl.contracts.ast_types import ConstantInfo, TypeAliasInfo

    sha1 = "a" * 40
    sha2 = "b" * 40
    c1 = _commit(sha1, subject="feat: add core", paths=("src/atl/core.py",), refs=("ADR-0001",))
    c2 = _commit(
        sha2,
        parent=sha1,
        parents=(sha1,),
        subject="refactor: remove helper",
        paths=("src/atl/core.py",),
    )

    mod = ModuleSnapshot(
        module="atl.core",
        path="src/atl/core.py",
        context="core",
        layer="domain",
        loc=20,
        doc=DocInfo(summary="Core module."),
        re_exports=("Item",),
        internal_imports=(),
        external_imports=("dataclasses",),
        constants=(ConstantInfo(name="MAX_N", value="5", type_annotation="int", lineno=1),),
        type_aliases=(TypeAliasInfo(name="ItemId", value="str", lineno=2),),
        classes=(
            ClassInfo(
                name="Item",
                kind="enum",
                type_params="",
                bases=("Enum",),
                decorators=("@final",),
                lineno=3,
                end_lineno=8,
                doc=DocInfo(summary="Item enum.", attributes=(("A", "First"),)),
                fields=(
                    FieldInfo(
                        name="label",
                        type_annotation="str",
                        default="'x'",
                        description="Label",
                        lineno=4,
                    ),
                ),
                enum_members=(("A", "1"),),
                compositions=(("other", "atl.other.Other"),),
                methods=(
                    FunctionInfo(
                        name="show",
                        qualified_name="Item.show",
                        signature="show(self) -> str",
                        returns="str",
                        is_async=False,
                        decorators=("@property",),
                        lineno=5,
                        end_lineno=6,
                        doc=DocInfo(
                            summary="Show item.",
                            args=(("self", "Self"),),
                            returns="Text.",
                            raises=(("ValueError", "If empty"),),
                        ),
                        calls=("str",),
                        raises=("ValueError",),
                        comments=("Return label.",),
                        complexity=2,
                    ),
                ),
            ),
        ),
        functions=(
            FunctionInfo(
                name="helper",
                qualified_name="helper",
                signature="helper() -> None",
                lineno=10,
                end_lineno=11,
            ),
        ),
    )
    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(mod,),
        test_modules=(
            TestModuleInfo(
                module="tests.test_core",
                path="tests/test_core.py",
                test_names=("test_item",),
                imported_modules=("atl.core",),
            ),
        ),
        adr_files=("docs/adr/ADR-0001.md",),
        spec_files=("docs/specs/SPEC-0001.md",),
    )
    snap2 = RepoSnapshot(rev=sha2, commit_sha=sha2, modules=(mod,))

    deltas1 = (
        SymbolDelta(
            module="atl.core",
            symbol="Item",
            kind="class",
            change="added",
            detail="(Enum)",
            summary="Item enum.",
        ),
        SymbolDelta(module="atl.core", symbol="atl.core", kind="module", change="added"),
    )
    deltas2 = (
        SymbolDelta(
            module="atl.core",
            symbol="Item",
            kind="class",
            change="removed",
            detail="",
            summary="Removed item.",
        ),
    )

    payload = build_atlas_payload(
        (c1, c2),
        (snap1, snap2),
        (deltas1, deltas2),
        external_lineage={("atl.ext", "class", "Ext"): {"created_sha": "1234567"}},
        default_branch="trunk",
        repo_name="ATL",
        brand_mark="AT",
        repo_root="/repo",
        root_pkg="atl",
        source_lookup=lambda _r, _p: "line1\nline2\nline3\nline4\nline5\nline6\n",
        generated_at="2026-12-31T12:00:00Z",
    )

    assert payload["brand_mark"] == "AT"
    assert payload["repo_root"] == "/repo"
    assert payload["default_branch"] == "trunk"
    assert payload["head_sha"] == sha2[:7]
    assert len(payload["branches"]) == 1
    assert payload["branches"][0]["commit_indices"] == [0, 1]
    assert payload["branches"][0]["is_default"] is True
    assert payload["branches"][0]["is_current"] is True

    first = payload["commits"][0]
    assert first["adrs"] == ["docs/adr/ADR-0001.md"]
    assert first["specs"] == ["docs/specs/SPEC-0001.md"]
    assert first["changed_files"] == [{"status": "M", "path": "src/atl/core.py"}]
    assert first["metrics"] == {
        "total_modules": 1,
        "populated_modules": 1,
        "total_loc": 20,
        "total_classes": 1,
        "total_methods": 1,
        "total_functions": 1,
        "total_type_aliases": 1,
        "total_symbols": 4,
        "total_tests": 1,
        "added": 2,
        "modified": 0,
        "removed": 0,
    }
    mod_p = first["modules"][0]
    assert mod_p["short_name"] == "core"
    assert mod_p["exports"] == ["Item"]
    assert mod_p["external_imports"] == ["dataclasses"]
    assert mod_p["constants"] == [{"name": "MAX_N", "annotation": "int", "value": "5", "lineno": 1}]
    assert mod_p["type_aliases"] == [{"name": "ItemId", "value": "str", "lineno": 2}]
    assert mod_p["mapped_tests"] == [{"path": "tests/test_core.py", "count": 1}]
    cls_p = mod_p["classes"][0]
    assert cls_p["id"] == "cls:atl.core.Item"
    assert cls_p["kind"] == "enum"
    assert cls_p["doc_attributes"] == {"A": "First"}
    assert cls_p["enum_members"] == [{"name": "A", "value": "1"}]
    assert cls_p["compositions"] == [{"field": "other", "target": "atl.other.Other"}]
    assert cls_p["fields"] == [
        {"name": "label", "annotation": "str", "default": "'x'", "doc": "Label", "lineno": 4}
    ]
    meth_p = cls_p["methods"][0]
    assert meth_p["id"] == "fn:atl.core.Item.show"
    assert meth_p["doc_args"] == {"self": "Self"}
    assert meth_p["doc_raises"] == {"ValueError": "If empty"}
    assert meth_p["snippet"] == "line4\nline5\nline6"

    lineage_item = payload["lineage"]["atl.core::class::Item"]
    assert lineage_item["state"] == "removed"
    assert lineage_item["summary"] == "Removed item."
    assert len(lineage_item["history"]) == 2
    assert "atl.core::module::atl.core" not in payload["lineage"]
    assert payload["lineage"]["atl.ext::class::Ext"]["created_sha"] == "1234567"


def test_build_atlas_payload_merge_unions_ancestor_churn_and_refs() -> None:
    """Verify --no-ff merge inherits exact union of churn and refs without double-counting."""
    sha1 = "1" * 40
    sha2 = "2" * 40
    sha3 = "3" * 40
    sha_m = "4" * 40

    c1 = _commit(sha1, paths=("src/atl/a.py",), refs=("ADR-0001",))
    c2 = _commit(
        sha2,
        parent=sha1,
        parents=(sha1,),
        paths=("src/atl/a.py", "src/atl/b.py"),
        refs=("SPEC-0002",),
    )
    c3 = _commit(sha3, parent=sha1, parents=(sha1,), paths=("src/atl/c.py",))
    cm = _commit(
        sha_m,
        parent=sha3,
        parents=(sha3, sha2),
        subject="merge: feat into main",
    )

    mod_a = ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="alpha", loc=10)
    mod_b = ModuleSnapshot(
        module="atl.b",
        path="src/atl/b.py",
        context="beta",
        loc=10,
        classes=(ClassInfo(name="Beta", doc=DocInfo(summary="Beta class.")),),
    )
    mod_c = ModuleSnapshot(module="atl.c", path="src/atl/c.py", context="gamma", loc=10)

    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_a,))
    snap2 = RepoSnapshot(rev=sha2, commit_sha=sha2, modules=(mod_a, mod_b))
    snap3 = RepoSnapshot(rev=sha3, commit_sha=sha3, modules=(mod_a, mod_c))
    snap_m = RepoSnapshot(rev=sha_m, commit_sha=sha_m, modules=(mod_a, mod_b, mod_c))

    payload = build_atlas_payload(
        commits=(c1, c2, c3, cm),
        snapshots=(snap1, snap2, snap3, snap_m),
        deltas_list=(
            (),
            (SymbolDelta(module="atl.b", symbol="Beta", kind="class", change="added"),),
            (),
            (SymbolDelta(module="atl.b", symbol="Beta", kind="class", change="added"),),
        ),
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    merged_entry = payload["commits"][3]
    mods = {m["repo_path"]: m for m in merged_entry["modules"]}
    assert mods["src/atl/a.py"]["churn"] == 2
    assert mods["src/atl/a.py"]["refs"] == ["ADR-0001", "SPEC-0002"]
    assert mods["src/atl/b.py"]["churn"] == 1
    assert mods["src/atl/b.py"]["refs"] == ["SPEC-0002"]
    assert mods["src/atl/c.py"]["churn"] == 1
    assert mods["src/atl/b.py"]["classes"][0]["churn"] == 1
    assert merged_entry["max_churn"] == 2
    assert merged_entry["churn_available"] is True

    # Verify sibling commit c3 before merge stays isolated from feat branch c2.
    c3_mods = {m["repo_path"]: m for m in payload["commits"][2]["modules"]}
    assert c3_mods["src/atl/a.py"]["churn"] == 1
    assert c3_mods["src/atl/a.py"]["refs"] == ["ADR-0001"]


def test_build_atlas_payload_reports_churn_unavailable_when_max_churn_is_zero() -> None:
    """Verify commits with zero changed-file churn emit churn_available=False and max_churn=0."""
    sha1 = "a" * 40
    c1 = _commit(sha1, paths=())
    mod_a = ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="alpha", loc=5)
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_a,))

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    entry = payload["commits"][0]
    assert entry["max_churn"] == 0
    assert entry["churn_available"] is False


def test_build_atlas_payload_embeds_documents_from_latest_commit() -> None:
    """Verify payload['documents'] reads each ADR/SPEC once at its latest commit."""
    sha1 = "1" * 40
    sha2 = "2" * 40
    c1 = _commit(sha1, paths=("docs/adr/ADR-0001-init.md",))
    c2 = _commit(sha2, parent=sha1, parents=(sha1,), paths=("docs/adr/ADR-0001-init.md",))

    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        adr_files=("docs/adr/ADR-0001-init.md",),
        spec_files=("docs/specs/SPEC-0001-init.md", "docs/specs/SPEC-0002-missing.md"),
    )
    snap2 = RepoSnapshot(
        rev=sha2,
        commit_sha=sha2,
        adr_files=("docs/adr/ADR-0001-init.md",),
        spec_files=("docs/specs/SPEC-0001-init.md",),
    )

    calls: list[tuple[str, str]] = []

    def lookup(rev: str, path: str) -> str | None:
        calls.append((rev, path))
        if path == "docs/specs/SPEC-0002-missing.md":
            return None
        if path == "docs/adr/ADR-0001-init.md":
            return (
                "---\n"
                f'title: "ADR at {rev[:7]}"\n'
                "status: Accepted\n"
                "date: 2027-01-01\n"
                "---\n\n"
                "# ADR Body\n"
            )
        return "# SPEC-0001: Initial\n\n**Status:** Approved\n**Date:** 2027-01-01\n"

    payload = build_atlas_payload(
        commits=(c1, c2),
        snapshots=(snap1, snap2),
        deltas_list=((), ()),
        source_lookup=lookup,
        generated_at="2027-01-01T00:00:00Z",
    )

    docs = payload["documents"]
    assert set(docs.keys()) == {"ADR-0001", "SPEC-0001"}
    assert docs["ADR-0001"]["title"] == f"ADR at {sha2[:7]}"
    assert docs["ADR-0001"]["status"] == "Accepted"
    assert docs["ADR-0001"]["kind"] == "adr"
    assert "---" not in docs["ADR-0001"]["body"]
    assert docs["SPEC-0001"]["status"] == "Approved"
    assert docs["SPEC-0001"]["kind"] == "spec"
    doc_calls = [
        (rev, path) for rev, path in calls if path.startswith(("docs/adr/", "docs/specs/"))
    ]
    assert doc_calls == [
        (sha2, "docs/adr/ADR-0001-init.md"),
        (sha2, "docs/specs/SPEC-0001-init.md"),
        (sha1, "docs/specs/SPEC-0002-missing.md"),
    ]


def test_build_atlas_payload_documents_empty_when_no_source_lookup() -> None:
    """Verify payload['documents'] is an empty dict when source_lookup is None."""
    sha1 = "a" * 40
    c1 = _commit(sha1)
    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        adr_files=("docs/adr/ADR-0001-init.md",),
    )

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        source_lookup=None,
        generated_at="2027-01-01T00:00:00Z",
    )

    assert payload["documents"] == {}


def test_build_atlas_payload_emits_asset_summary_symbol_counts_and_lineage_summary() -> None:
    """Verify is_generated, has_callables, asset_summary, symbol_counts, and lineage_summary."""
    sha1 = "a" * 40
    c1 = _commit(sha1, paths=("src/atl/core.py", "src/atl/web_assets/atlas.js"))

    authored_mod = ModuleSnapshot(
        module="atl.core",
        path="src/atl/core.py",
        context="core",
        layer="domain",
        loc=40,
        is_generated=False,
        classes=(
            ClassInfo(
                name="Engine",
                fields=(
                    FieldInfo(name="mode", type_annotation="str"),
                    FieldInfo(name="limit", type_annotation="int"),
                ),
                methods=(
                    FunctionInfo(
                        name="run",
                        qualified_name="Engine.run",
                        signature="run() -> None",
                        complexity=3,
                    ),
                ),
            ),
        ),
        functions=(
            FunctionInfo(
                name="boot",
                qualified_name="boot",
                signature="boot() -> None",
                complexity=2,
            ),
        ),
    )
    generated_mod = ModuleSnapshot(
        module="atl.web_assets.atlas",
        path="src/atl/web_assets/atlas.js",
        context="web_assets",
        layer="module",
        loc=100,
        is_generated=True,
    )
    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(authored_mod, generated_mod),
    )
    deltas1 = (
        SymbolDelta(module="atl.core", symbol="Engine", kind="class", change="added"),
        SymbolDelta(module="atl.core", symbol="boot", kind="function", change="added"),
    )

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=(deltas1,),
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    entry = payload["commits"][0]
    mods = {m["repo_path"]: m for m in entry["modules"]}
    assert mods["src/atl/core.py"]["is_generated"] is False
    assert mods["src/atl/core.py"]["has_callables"] is True
    assert mods["src/atl/core.py"]["complexity_sum"] == 5
    assert mods["src/atl/core.py"]["complexity_max"] == 3

    assert mods["src/atl/web_assets/atlas.js"]["is_generated"] is True
    assert mods["src/atl/web_assets/atlas.js"]["has_callables"] is False
    assert mods["src/atl/web_assets/atlas.js"]["complexity_sum"] == 0
    assert mods["src/atl/web_assets/atlas.js"]["complexity_max"] == 0

    assert entry["asset_summary"] == {
        "generated_modules": 1,
        "generated_loc": 100,
        "authored_modules": 1,
        "authored_loc": 40,
    }
    assert entry["symbol_counts"] == {
        "snapshot_callables_types": 3,
        "snapshot_classes": 1,
        "snapshot_methods": 1,
        "snapshot_functions": 1,
        "snapshot_type_aliases": 0,
        "snapshot_fields": 2,
        "snapshot_constants": 0,
    }
    assert payload["lineage_summary"] == {
        "all_branches_total": 2,
        "by_kind": {"class": 1, "function": 1},
    }


@given(
    mod_specs=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=5000),
            st.booleans(),
        ),
        min_size=0,
        max_size=20,
    )
)
def test_asset_summary_loc_partition_property(mod_specs: list[tuple[int, bool]]) -> None:
    """Property: authored_loc + generated_loc always equals metrics.total_loc."""
    sha1 = "b" * 40
    c1 = _commit(sha1)
    modules = tuple(
        ModuleSnapshot(
            module=f"atl.mod_{idx}",
            path=f"src/atl/mod_{idx}.py",
            context="core",
            loc=loc,
            is_generated=is_gen,
        )
        for idx, (loc, is_gen) in enumerate(mod_specs)
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=modules)

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    entry = payload["commits"][0]
    asset_summary = entry["asset_summary"]
    assert (
        asset_summary["authored_loc"] + asset_summary["generated_loc"]
        == entry["metrics"]["total_loc"]
    )
    assert (
        asset_summary["authored_modules"] + asset_summary["generated_modules"]
        == entry["metrics"]["total_modules"]
    )


def test_build_atlas_payload_detects_languages_from_latest_commit_modules() -> None:
    """Verify top-level languages list orders detected languages by file count descending."""
    sha1 = "c" * 40
    c1 = _commit(sha1)
    modules = (
        ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="core", loc=10),
        ModuleSnapshot(module="atl.b", path="src/atl/b.py", context="core", loc=10),
        ModuleSnapshot(module="atl.c", path="src/atl/c.js", context="web", loc=10),
        ModuleSnapshot(module="atl.d", path="src/atl/d.tsx", context="web", loc=10),
        ModuleSnapshot(module="atl.e", path="src/atl/e.jsx", context="web", loc=10),
        ModuleSnapshot(module="atl.f", path="src/atl/f.go", context="svc", loc=10),
        ModuleSnapshot(module="atl.g", path="src/atl/g.rs", context="native", loc=10),
        ModuleSnapshot(module="atl.h", path="src/atl/h.unknown", context="misc", loc=10),
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=modules)

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        repo_name="ATL",
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    assert payload["languages"] == ["JavaScript", "Python", "Go", "Rust", "TypeScript"]
    assert "ATL" not in payload["languages"]


def test_build_atlas_payload_detects_single_python_language() -> None:
    """Verify Python-only repo emits ['Python'] and never invents 'ATL'."""
    sha1 = "d" * 40
    c1 = _commit(sha1)
    modules = (ModuleSnapshot(module="atl.core", path="src/atl/core.py", context="core", loc=5),)
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=modules)

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        repo_name="ATL",
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    assert payload["languages"] == ["Python"]
    assert "total_languages" not in payload["commits"][0]["metrics"]


def test_build_atlas_payload_emits_structured_and_undeclared_context_docs() -> None:
    """Verify structured doc validation, broken entry points, and undeclared absence."""
    sha1 = "e" * 40
    c1 = _commit(sha1)
    alpha_pkg = ModuleSnapshot(
        module="acme.alpha",
        path="src/acme/alpha/__init__.py",
        context="alpha",
        loc=12,
        doc=DocInfo(
            summary="Alpha bounded context.",
            responsibility="Manage alpha workflows.",
            start_here_if="Tracing alpha commands.",
            entry_points=(
                "acme.alpha.service",
                "acme.alpha.service.Runner",
                "acme.alpha.service.run",
                "acme.alpha.missing_symbol",
            ),
            inputs="AlphaCommand DTOs.",
            outputs="AlphaResult events.",
            non_responsibilities="No persistence.",
            see_also=("ADR-0013",),
        ),
    )
    alpha_svc = ModuleSnapshot(
        module="acme.alpha.service",
        path="src/acme/alpha/service.py",
        context="alpha",
        loc=20,
        classes=(ClassInfo(name="Runner"),),
        functions=(FunctionInfo(name="run", signature="def run() -> None"),),
    )
    beta_mod = ModuleSnapshot(
        module="acme.beta.worker",
        path="src/acme/beta/worker.py",
        context="beta",
        loc=8,
    )
    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(alpha_pkg, alpha_svc, beta_mod),
    )

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(snap1,),
        deltas_list=((),),
        repo_name="acme",
        root_pkg="acme",
        generated_at="2027-01-01T00:00:00Z",
    )

    contexts = {c["name"]: c for c in payload["commits"][0]["contexts"]}
    assert contexts["alpha"]["doc"] == {
        "status": "structured",
        "summary": "Alpha bounded context.",
        "responsibility": "Manage alpha workflows.",
        "start_here_if": "Tracing alpha commands.",
        "entry_points": [
            {
                "ref": "acme.alpha.service",
                "status": "valid",
                "target_id": "mod:acme.alpha.service",
                "target_kind": "module",
            },
            {
                "ref": "acme.alpha.service.Runner",
                "status": "valid",
                "target_id": "cls:acme.alpha.service.Runner",
                "target_kind": "class",
            },
            {
                "ref": "acme.alpha.service.run",
                "status": "valid",
                "target_id": "fn:acme.alpha.service.run",
                "target_kind": "function",
            },
            {
                "ref": "acme.alpha.missing_symbol",
                "status": "broken",
                "target_id": "",
                "target_kind": "",
            },
        ],
        "inputs": "AlphaCommand DTOs.",
        "outputs": "AlphaResult events.",
        "non_responsibilities": "No persistence.",
        "see_also": ["ADR-0013"],
        "source_path": "src/acme/alpha/__init__.py",
        "source_line": 1,
    }
    assert contexts["beta"]["doc"] == {
        "status": "undeclared",
        "summary": "",
        "responsibility": "",
        "start_here_if": "",
        "entry_points": [],
        "inputs": "",
        "outputs": "",
        "non_responsibilities": "",
        "see_also": [],
        "source_path": "src/acme/beta/worker.py",
        "source_line": 0,
    }
    modules = {m["module_name"]: m for m in payload["commits"][0]["modules"]}
    assert modules["acme.alpha"]["doc_responsibility"] == "Manage alpha workflows."
    assert modules["acme.beta.worker"]["doc_responsibility"] == ""


def test_atl_self_view_context_packages_are_structured_with_valid_entry_points() -> None:
    """Dogfood check: every ATL context package parses as structured with zero broken refs."""
    from pathlib import Path

    from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
    from atl.contracts.atlas_types import ZonePolicy

    repo_root = Path(__file__).resolve().parents[3]
    src_dir = repo_root / "src" / "atl"
    extractor = PythonAstExtractor()
    policy = ZonePolicy.default_hexagonal("atl")

    modules: list[ModuleSnapshot] = []
    for py_file in sorted(src_dir.rglob("*.py")):
        rel = py_file.relative_to(repo_root).as_posix()
        mod = extractor.extract_module(
            repo_path=rel,
            source=py_file.read_text(encoding="utf-8"),
            src_root="src",
            root_pkg="atl",
            zone_policy=policy,
        )
        if mod is not None:
            modules.append(mod)

    sha = "f" * 40
    payload = build_atlas_payload(
        commits=(_commit(sha),),
        snapshots=(RepoSnapshot(rev=sha, commit_sha=sha, modules=tuple(modules)),),
        deltas_list=((),),
        repo_name="ATL",
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    contexts = {c["name"]: c for c in payload["commits"][0]["contexts"]}
    expected_contexts = {
        "presentation",
        "publishing",
        "atlas_synthesis",
        "code_analysis",
        "git_history",
        "contracts",
        "shared_kernel",
        "config",
        "atl",
    }
    assert expected_contexts.issubset(contexts.keys())
    for ctx_name in sorted(expected_contexts):
        doc = contexts[ctx_name]["doc"]
        assert doc["status"] == "structured", f"{ctx_name} doc status is {doc['status']}"
        broken = [ep for ep in doc["entry_points"] if ep["status"] != "valid"]
        assert broken == [], f"{ctx_name} has broken entry points: {broken}"


def test_build_atlas_payload_emits_recency_fields_on_modules_and_contexts() -> None:
    """Verify modules and contexts carry complete merge-aware recency window fields."""
    day = 86_400
    base_ts = 1_700_000_000
    c0 = CommitRecord(
        sha="1" * 40,
        short_sha="1111111",
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=base_ts,
        author="Author",
        subject="feat: initial",
        body="",
        refs=(),
        changed_files=(FileChange(status="A", repo_path="src/atl/a.py"),),
    )
    c1 = CommitRecord(
        sha="2" * 40,
        short_sha="2222222",
        parent="1" * 40,
        parents=("1" * 40,),
        iso_date="2026-01-11T00:00:00Z",
        file_ts=base_ts + 10 * day,
        author="Author",
        subject="feat: second",
        body="",
        refs=(),
        changed_files=(FileChange(status="M", repo_path="src/atl/b.py"),),
    )
    mod_a = ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="alpha", loc=10)
    mod_b = ModuleSnapshot(module="atl.b", path="src/atl/b.py", context="beta", loc=12)

    payload = build_atlas_payload(
        commits=(c0, c1),
        snapshots=(
            RepoSnapshot(rev=c0.sha, commit_sha=c0.sha, modules=(mod_a,)),
            RepoSnapshot(rev=c1.sha, commit_sha=c1.sha, modules=(mod_a, mod_b)),
        ),
        deltas_list=((), ()),
        repo_name="ATL",
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    latest = payload["commits"][1]
    mods = {m["module_name"]: m for m in latest["modules"]}
    ctxs = {c["name"]: c for c in latest["contexts"]}

    expected_keys = {
        "first_seen_sha",
        "first_seen_ts",
        "first_seen_index",
        "last_touch_sha",
        "last_touch_ts",
        "last_touch_index",
        "age_commits",
        "age_days",
        "commits_since_last_touch",
        "days_since_last_touch",
        "recent_churn_20",
        "recent_churn_30d",
        "touch_indices",
        "touch_timestamps",
    }
    assert expected_keys.issubset(mods["atl.a"].keys())
    assert expected_keys.issubset(ctxs["alpha"].keys())

    assert mods["atl.a"]["first_seen_sha"] == "1111111"
    assert mods["atl.a"]["first_seen_index"] == 0
    assert mods["atl.a"]["last_touch_index"] == 0
    assert mods["atl.a"]["age_commits"] == 1
    assert mods["atl.a"]["age_days"] == 10
    assert mods["atl.a"]["commits_since_last_touch"] == 1
    assert mods["atl.a"]["days_since_last_touch"] == 10
    assert mods["atl.a"]["recent_churn_20"] == 1
    assert mods["atl.a"]["recent_churn_30d"] == 1
    assert mods["atl.a"]["touch_indices"] == [0]

    assert mods["atl.b"]["first_seen_sha"] == "2222222"
    assert mods["atl.b"]["first_seen_index"] == 1
    assert mods["atl.b"]["commits_since_last_touch"] == 0
    assert ctxs["alpha"]["first_seen_index"] == 0
    assert ctxs["beta"]["last_touch_index"] == 1


def test_build_atlas_payload_wave19_rules_coverage_preview_and_previous_path() -> None:
    """Attaches architecture_rules, coverage_status, source_preview, and previous_path."""
    c1 = CommitRecord(
        sha="a" * 40,
        short_sha="aaaaaaa",
        parent=None,
        parents=(),
        iso_date="2027-01-01T00:00:00Z",
        file_ts=1798761600,
        author="Author",
        subject="feat: wave19 payload",
        body="",
        refs=(),
        changed_files=(
            FileChange(
                status="R100",
                repo_path="src/atl/alpha/mod.py",
                previous_path="src/atl/alpha/old_mod.py",
            ),
        ),
    )
    snap = RepoSnapshot(
        rev="a" * 40,
        commit_sha="a" * 40,
        modules=(
            ModuleSnapshot(
                module="atl.alpha.mod",
                path="src/atl/alpha/mod.py",
                context="alpha",
                layer="domain",
                loc=120,
                doc=DocInfo(summary="Alpha module."),
                internal_imports=("atl.beta.mod",),
                functions=(
                    FunctionInfo(
                        name="run",
                        qualified_name="run",
                        signature="() -> None",
                        doc=DocInfo(summary="Run alpha."),
                        lineno=1,
                        end_lineno=2,
                    ),
                ),
            ),
            ModuleSnapshot(
                module="atl.beta.mod",
                path="src/atl/beta/mod.py",
                context="beta",
                layer="infrastructure",
                loc=20,
                functions=(
                    FunctionInfo(
                        name="helper",
                        qualified_name="helper",
                        signature="() -> None",
                        lineno=1,
                        end_lineno=2,
                    ),
                ),
            ),
        ),
    )
    long_source = "\n".join(f"line_{idx} = {idx}" for idx in range(1, 101))
    sources: dict[tuple[str, str], str] = {
        (
            "a" * 40,
            ".atl-rules.json",
        ): (
            '{"forbidden": [{"source": "atl.alpha", "target": "atl.beta", '
            '"name": "Alpha forbids beta"}]}'
        ),
        (
            "a" * 40,
            "coverage.json",
        ): (
            '{"meta": {"timestamp": "2027-01-01T00:00:00Z"}, '
            '"files": {"src/atl/alpha/mod.py": {"summary": '
            '{"percent_covered": 85.5, "covered_lines": 17, "num_statements": 20}}}}'
        ),
        ("a" * 40, "src/atl/alpha/mod.py"): long_source,
    }

    payload = build_atlas_payload(
        [c1],
        [snap],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    assert commit_entry["changed_files"] == [
        {
            "status": "R100",
            "path": "src/atl/alpha/mod.py",
            "previous_path": "src/atl/alpha/old_mod.py",
        }
    ]
    assert commit_entry["architecture_rules"]["available"] is True
    assert commit_entry["architecture_rules"]["summary"]["forbidden"] == 2
    assert commit_entry["coverage_status"]["available"] is True
    assert commit_entry["coverage_status"]["source"] == "coverage.json"

    mods = {m["module_name"]: m for m in commit_entry["modules"]}
    alpha = mods["atl.alpha.mod"]
    beta = mods["atl.beta.mod"]

    assert alpha["coverage_pct"] == 85.5
    assert alpha["quality_state"] == "complete"
    assert alpha["source_preview"]["truncated"] is True
    assert alpha["source_preview"]["total_lines"] == 100
    assert len(alpha["source_preview"]["lines"]) == 80
    assert alpha["source_preview"]["lines"][0] == "line_1 = 1"

    assert beta["coverage_pct"] is None
    assert beta["quality_state"] == "missing_both"
    assert beta["source_preview"] is None


def test_build_atlas_payload_wave21_effects_and_boundary_paths() -> None:
    """Attaches module effects, function purity/boundary_paths, context effects, and summary."""
    c1 = _commit("e" * 40, paths=("src/atl/alpha/svc.py", "src/atl/beta/io.py"))
    snap = RepoSnapshot(
        rev="e" * 40,
        commit_sha="e" * 40,
        modules=(
            ModuleSnapshot(
                module="atl.alpha.svc",
                path="src/atl/alpha/svc.py",
                context="alpha",
                layer="application",
                loc=12,
                functions=(
                    FunctionInfo(
                        name="handle",
                        qualified_name="handle",
                        signature="() -> str",
                        calls=("load_data",),
                        lineno=1,
                        end_lineno=3,
                    ),
                    FunctionInfo(
                        name="compute",
                        qualified_name="compute",
                        signature="(x: int) -> int",
                        lineno=5,
                        end_lineno=6,
                    ),
                ),
            ),
            ModuleSnapshot(
                module="atl.beta.io",
                path="src/atl/beta/io.py",
                context="beta",
                layer="infrastructure",
                loc=10,
                functions=(
                    FunctionInfo(
                        name="load_data",
                        qualified_name="load_data",
                        signature="() -> str",
                        lineno=1,
                        end_lineno=3,
                    ),
                ),
            ),
        ),
    )
    sources: dict[tuple[str, str], str] = {
        (
            "e" * 40,
            "src/atl/alpha/svc.py",
        ): (
            "def handle():\n    return load_data()\n\n\n@pure\ndef compute(x):\n    return x * 2\n"
        ),
        (
            "e" * 40,
            "src/atl/beta/io.py",
        ): (
            "import requests\n\n"
            "def load_data():\n"
            "    return requests.get('https://example.test').text\n"
        ),
    }

    payload = build_atlas_payload(
        [c1],
        [snap],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    summary = commit_entry["effects_summary"]
    assert summary["table_version"] == "1.0.0"
    assert summary["analyzed_modules"] == 2
    assert summary["total_modules"] == 2
    assert summary["analyzed_functions"] == 3
    assert summary["total_functions"] == 3
    assert summary["by_category"]["network"] == 1

    mods = {m["module_name"]: m for m in commit_entry["modules"]}
    alpha_mod = mods["atl.alpha.svc"]
    beta_mod = mods["atl.beta.io"]

    assert alpha_mod["effects"]["table_version"] == "1.0.0"
    assert alpha_mod["effects"]["analyzed"] is True
    assert beta_mod["effects"]["category_counts"]["network"] == 1

    alpha_fns = {fn["name"]: fn for fn in alpha_mod["functions"]}
    assert alpha_fns["handle"]["purity_state"] == "no_known_effect_collected"
    assert alpha_fns["handle"]["effects"] == []
    assert len(alpha_fns["handle"]["boundary_paths"]) == 1
    assert alpha_fns["handle"]["boundary_paths"][0]["target"] == "fn:atl.beta.io.load_data"
    assert alpha_fns["compute"]["purity_state"] == "declared_pure"

    beta_fns = {fn["name"]: fn for fn in beta_mod["functions"]}
    assert beta_fns["load_data"]["purity_state"] == "has_known_effects"
    assert beta_fns["load_data"]["effects"][0]["category"] == "network"

    ctxs = {c["name"]: c for c in commit_entry["contexts"]}
    assert ctxs["alpha"]["effects"]["analyzed_modules"] == 1
    assert ctxs["alpha"]["effects"]["analyzed_functions"] == 2
    assert ctxs["beta"]["effects"]["analyzed_modules"] == 1
    assert ctxs["beta"]["effects"]["analyzed_functions"] == 1
    assert ctxs["beta"]["effects"]["category_counts"]["network"] == 1


def test_build_atlas_payload_wave21b_config_map_and_module_roles() -> None:
    """Attaches config_map with redacted secrets, versioned pyproject sections, and module roles."""
    import json

    canary = "sk-live-secret-12345"
    c1 = _commit("f" * 40, paths=("src/atl/config.py", "src/atl/svc.py", "pyproject.toml"))
    snap = RepoSnapshot(
        rev="f" * 40,
        commit_sha="f" * 40,
        modules=(
            ModuleSnapshot(
                module="atl.config",
                path="src/atl/config.py",
                context="config",
                layer="domain",
                loc=8,
            ),
            ModuleSnapshot(
                module="atl.svc",
                path="src/atl/svc.py",
                context="svc",
                layer="application",
                loc=6,
            ),
        ),
    )
    sources: dict[tuple[str, str], str] = {
        ("f" * 40, "src/atl/config.py"): (
            "from pydantic_settings import BaseSettings\n\n"
            "class AtlasSettings(BaseSettings):\n"
            '    host: str = "localhost"\n'
            f'    api_token: str = "{canary}"\n'
        ),
        ("f" * 40, "src/atl/svc.py"): (
            "from atl.config import AtlasSettings\n\n"
            "def call_api(settings: AtlasSettings) -> str:\n"
            "    return settings.api_token\n"
        ),
        ("f" * 40, "pyproject.toml"): (
            "[tool.ruff]\nline-length = 100\n[tool.mypy]\nstrict = true\n"
        ),
    }

    payload = build_atlas_payload(
        [c1],
        [snap],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    cmap = commit_entry["config_map"]
    assert canary not in json.dumps(cmap)
    sanitized_commit = {
        **commit_entry,
        "modules": [
            {k: v for k, v in mod.items() if k != "source_preview"}
            for mod in commit_entry["modules"]
        ],
    }
    assert canary not in json.dumps(sanitized_commit)
    assert cmap["summary"]["total_entries"] == 2
    assert cmap["summary"]["secret_ref_count"] == 1
    assert cmap["summary"]["unresolved_dynamic_count"] == 0
    assert cmap["versioned_config_files"] == [
        {"path": "pyproject.toml", "format": "toml", "sections": ["tool.mypy", "tool.ruff"]}
    ]
    assert cmap["security_notice"] == (
        "Logical names and code locations only; zero secret values or unversioned "
        ".env files are ever collected."
    )
    assert cmap["secret_references"][0]["default_value"] == "[REDACTED_SECRET_DEFAULT]"

    mods = {m["module_name"]: m for m in commit_entry["modules"]}
    assert mods["atl.config"]["config_role"] == "definition"
    assert "api_token" in mods["atl.config"]["config_refs"]
    assert mods["atl.svc"]["config_role"] == "secret_reader"
    assert "api_token" in mods["atl.svc"]["config_refs"]


def test_build_atlas_payload_wave22a_public_surface_and_diff() -> None:
    """Attaches public_surface and public_surface_diff against parent[0] snapshot."""
    sha1 = "1" * 40
    sha2 = "2" * 40
    c1 = _commit(sha1, paths=("src/atl/api.py", "pyproject.toml"))
    c2 = _commit(
        sha2,
        parent=sha1,
        parents=(sha1,),
        paths=("src/atl/api.py",),
    )

    mod_api = ModuleSnapshot(
        module="atl.api",
        path="src/atl/api.py",
        context="api",
        layer="domain",
        loc=5,
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_api,))
    snap2 = RepoSnapshot(rev=sha2, commit_sha=sha2, modules=(mod_api,))

    sources: dict[tuple[str, str], str] = {
        (sha1, "pyproject.toml"): '[project]\nname = "atl"\nversion = "1.0.0"\n',
        (sha1, "src/atl/api.py"): "def fetch(url: str) -> str:\n    return url\n",
        (sha2, "pyproject.toml"): '[project]\nname = "atl"\nversion = "1.1.0"\n',
        (sha2, "src/atl/api.py"): "def fetch(url: str, timeout: int) -> str:\n    return url\n",
    }

    payload = build_atlas_payload(
        [c1, c2],
        [snap1, snap2],
        [[], []],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    first = payload["commits"][0]
    second = payload["commits"][1]

    assert first["public_surface"]["compat_rules_version"] == "1.0.0"
    assert first["public_surface"]["versioning_policy_declared"] is True
    assert first["public_surface_diff"]["changes"] == []
    assert first["public_surface_diff"]["summary"]["total_changes"] == 0

    diff2 = second["public_surface_diff"]
    assert diff2["compat_rules_version"] == "1.0.0"
    assert diff2["base_version"] == "1.0.0"
    assert diff2["target_version"] == "1.1.0"
    assert len(diff2["changes"]) == 1
    assert diff2["changes"][0]["rule_id"] == "PS002"
    assert diff2["changes"][0]["verdict_label"] == "potentially incompatible under rule PS002"


def test_build_atlas_payload_wave22b_external_deps_and_version_diff() -> None:
    """Attaches external_deps with lockfile resolution, licenses, and parent version diff."""
    sha1 = "a" * 40
    sha2 = "b" * 40
    c1 = _commit(sha1, paths=("pyproject.toml", "uv.lock", "src/atl/cfg.py"))
    c2 = _commit(
        sha2,
        parent=sha1,
        parents=(sha1,),
        paths=("uv.lock",),
    )

    mod_cfg = ModuleSnapshot(
        module="atl.cfg",
        path="src/atl/cfg.py",
        context="cfg",
        layer="domain",
        loc=5,
        external_imports=("pydantic_settings", "json", "unmapped_ext"),
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_cfg,))
    snap2 = RepoSnapshot(rev=sha2, commit_sha=sha2, modules=(mod_cfg,))

    pyproject = (
        '[project]\nname = "atl"\nversion = "1.0.0"\ndependencies = ["pydantic-settings>=2.7.0"]\n'
    )
    lock1 = (
        "version = 1\n\n"
        "[[package]]\n"
        'name = "pydantic-settings"\n'
        'version = "2.7.0"\n'
        'dependencies = [{ name = "python-dotenv" }]\n\n'
        "[[package]]\n"
        'name = "python-dotenv"\n'
        'version = "1.0.0"\n'
    )
    lock2 = (
        "version = 1\n\n"
        "[[package]]\n"
        'name = "pydantic-settings"\n'
        'version = "2.7.1"\n'
        'dependencies = [{ name = "python-dotenv" }]\n\n'
        "[[package]]\n"
        'name = "python-dotenv"\n'
        'version = "1.0.0"\n'
    )
    notices = "| Library | Version | License |\n| :--- | :--- | :--- |\n| `d3` | `7.9.2` | ISC |\n"
    sources: dict[tuple[str, str], str] = {
        (sha1, "pyproject.toml"): pyproject,
        (sha1, "uv.lock"): lock1,
        (sha1, "THIRD_PARTY_NOTICES.md"): notices,
        (sha2, "pyproject.toml"): pyproject,
        (sha2, "uv.lock"): lock2,
        (sha2, "THIRD_PARTY_NOTICES.md"): notices,
    }

    payload = build_atlas_payload(
        [c1, c2],
        [snap1, snap2],
        [[], []],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    deps1 = payload["commits"][0]["external_deps"]
    deps2 = payload["commits"][1]["external_deps"]

    assert deps1["vulnerability_status"]["assessed"] is False
    assert deps1["vulnerability_status"]["label"] == "No vulnerability assessment"
    assert deps1["version_diff_vs_parent"] == []
    assert deps1["summary"]["version_change_count"] == 0
    assert deps1["unresolved_imports"] == [
        {
            "import_name": "unmapped_ext",
            "modules": [{"module": "atl.cfg", "path": "src/atl/cfg.py"}],
        }
    ]
    by_name1 = {pkg["name"]: pkg for pkg in deps1["packages"]}
    assert by_name1["pydantic-settings"]["consumers"] == [
        {"module": "atl.cfg", "path": "src/atl/cfg.py"}
    ]
    assert by_name1["python-dotenv"]["dependency_path"] == [
        "pydantic-settings",
        "python-dotenv",
    ]
    assert by_name1["python-dotenv"]["license"] == "License missing"
    assert by_name1["d3"]["license"] == "ISC"

    assert deps2["summary"]["version_change_count"] == 1
    assert deps2["version_diff_vs_parent"] == [
        {
            "name": "pydantic-settings",
            "ecosystem": "python",
            "change": "changed",
            "before_version": "2.7.0",
            "after_version": "2.7.1",
        }
    ]


def test_build_atlas_payload_populates_persistence_and_events_maps() -> None:
    """Populate `persistence_map`, `events_map`, and `module.persistence_role` with parent diffs."""
    sha1 = "a" * 40
    sha2 = "b" * 40
    c1 = _commit(sha1, subject="feat: v1 store and events", paths=("src/atl/store.py",))
    c2 = _commit(
        sha2,
        parent=sha1,
        parents=(sha1,),
        subject="feat: v2 store schema",
        paths=("src/atl/store.py",),
    )

    mod_store = ModuleSnapshot(
        module="atl.store",
        path="src/atl/store.py",
        context="store",
        layer="domain",
        loc=20,
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_store,))
    snap2 = RepoSnapshot(rev=sha2, commit_sha=sha2, modules=(mod_store,))

    src_v1 = (
        "from pathlib import Path\n"
        "import json\n"
        '_METADATA_FILE = "project.json"\n'
        "\n"
        "class ProjectSavedEvent:\n"
        "    name: str\n"
        "\n"
        "def save(root: Path, bus) -> None:\n"
        '    (root / _METADATA_FILE).write_text(json.dumps({"name": "demo"}))\n'
        '    bus.publish("project.saved", ProjectSavedEvent())\n'
        "\n"
        "def load(root: Path) -> dict:\n"
        "    return json.loads((root / _METADATA_FILE).read_text())\n"
    )
    src_v2 = (
        "from pathlib import Path\n"
        "import json\n"
        '_METADATA_FILE = "project.json"\n'
        "\n"
        "class ProjectSavedEvent:\n"
        "    name: str\n"
        "\n"
        "def save(root: Path, bus) -> None:\n"
        '    (root / _METADATA_FILE).write_text(json.dumps({"name": "demo", "branch": "main"}))\n'
        '    bus.publish("project.saved", ProjectSavedEvent())\n'
        "\n"
        "def load(root: Path) -> dict:\n"
        "    return json.loads((root / _METADATA_FILE).read_text())\n"
    )
    sources: dict[tuple[str, str], str] = {
        (sha1, "src/atl/store.py"): src_v1,
        (sha2, "src/atl/store.py"): src_v2,
    }

    payload = build_atlas_payload(
        [c1, c2],
        [snap1, snap2],
        [[], []],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    pmap1 = payload["commits"][0]["persistence_map"]
    pmap2 = payload["commits"][1]["persistence_map"]
    assert (
        pmap1["security_notice"]
        == "Structural storage metadata only; zero persisted user data is read or displayed."
    )
    assert pmap1["schema_diffs"] == []
    assert payload["commits"][0]["modules"][0]["persistence_role"] == "read_write"
    assert pmap1["summary"]["total_stores"] == 1
    assert len(pmap2["schema_diffs"]) == 1
    assert pmap2["schema_diffs"][0]["store_name"] == "project.json"
    assert "branch" in pmap2["schema_diffs"][0]["added_fields"]

    emap1 = payload["commits"][0]["events_map"]
    assert emap1["delivery_notice"] == (
        "Delivery ordering, retry, and failure guarantees are shown only when explicitly declared."
    )
    assert emap1["summary"]["total_events"] == 1
    assert emap1["summary"]["orphan_published_count"] == 1
    assert emap1["events"][0]["name"] == "project.saved"
    assert emap1["events"][0]["delivery_guarantee"] == "undeclared"
    assert emap1["events"][0]["external_caveat"]


def test_build_atlas_payload_populates_errors_and_concurrency_maps() -> None:
    """Populate `errors_map`, `concurrency_map`, and per-module summaries."""
    sha1 = "c" * 40
    c1 = _commit(sha1, subject="feat: errors and concurrency", paths=("src/atl/worker.py",))
    mod_worker = ModuleSnapshot(
        module="atl.worker",
        path="src/atl/worker.py",
        context="worker",
        layer="domain",
        loc=20,
    )
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_worker,))
    src = (
        "import threading\n"
        "_CACHE: dict[str, str] = {}\n"
        "_LOCK = threading.Lock()\n"
        "\n"
        "class WorkerError(Exception):\n"
        "    pass\n"
        "\n"
        "def run(key: str) -> str | None:\n"
        "    try:\n"
        "        with _LOCK:\n"
        "            return _CACHE.get(key)\n"
        "    except Exception:\n"
        "        return None\n"
        "\n"
        "def put(key: str, val: str) -> None:\n"
        "    if not key:\n"
        '        raise WorkerError("empty")\n'
        "    with _LOCK:\n"
        "        _CACHE[key] = val\n"
    )
    sources: dict[tuple[str, str], str] = {
        (sha1, "src/atl/worker.py"): src,
    }

    payload = build_atlas_payload(
        [c1],
        [snap1],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    emap = commit_entry["errors_map"]
    assert emap["caveat"] == (
        "Static flow shows structural possibilities only; external library exceptions "
        "without declared contracts remain unknown."
    )
    assert emap["summary"]["total_raises"] == 1
    assert emap["summary"]["total_catches"] == 1
    assert emap["summary"]["broad_catch_count"] == 1
    assert emap["summary"]["exception_class_count"] == 1

    cmap = commit_entry["concurrency_map"]
    assert cmap["caveat"] == (
        "Presence of locks or absence of markers does not prove race-freedom; "
        "real execution order requires runtime artifacts."
    )
    assert cmap["summary"]["lock_modules"] == 1
    assert cmap["summary"]["shared_mutable_modules"] == 1

    mod = commit_entry["modules"][0]
    assert mod["error_summary"] == {
        "raises_count": 1,
        "catches_count": 1,
        "broad_catch_count": 1,
        "conversion_count": 0,
    }
    assert mod["concurrency_summary"]["has_locks"] is True
    assert mod["concurrency_summary"]["has_shared_mutable_state"] is True
    assert mod["concurrency_summary"]["shared_state_count"] == 1


def test_build_atlas_payload_emits_ownership_and_duplication_maps() -> None:
    """Verify commit, context, and module payloads expose N9 ownership and N12 duplication."""
    sha1 = "e" * 40
    c1 = _commit(sha1, paths=("src/atl/a.py", "src/atl/b.py"))
    mod_a = ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="core", loc=12)
    mod_b = ModuleSnapshot(module="atl.b", path="src/atl/b.py", context="core", loc=12)
    snap1 = RepoSnapshot(rev=sha1, commit_sha=sha1, modules=(mod_a, mod_b))

    clone_a = (
        '"""Module A.\n\nOwner: @team-a\n"""\n'
        "def alpha(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            total += item * 2\n"
        "        else:\n"
        "            total += 1\n"
        "    return total\n"
    )
    clone_b = (
        "def beta(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            total += item * 2\n"
        "        else:\n"
        "            total += 1\n"
        "    return total\n"
    )
    sources: dict[tuple[str, str], str] = {
        (sha1, ".github/CODEOWNERS"): "*.py @core\n",
        (sha1, "pyproject.toml"): '[project]\nname = "atl"\nauthors = [{ name = "Maintainer" }]\n',
        (sha1, "src/atl/a.py"): clone_a,
        (sha1, "src/atl/b.py"): clone_b,
    }

    payload = build_atlas_payload(
        [c1],
        [snap1],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    omap = commit_entry["ownership_map"]
    assert omap["rules_version"] == "1.0.0"
    assert omap["codeowners_file"] == ".github/CODEOWNERS"
    assert omap["codeowners_rule_count"] == 1
    assert omap["package_maintainers"] == [
        {
            "source_kind": "pyproject_manifest",
            "role": "author",
            "name": "Maintainer",
            "file": "pyproject.toml",
        }
    ]
    ctx_core = commit_entry["contexts"][0]
    assert ctx_core["ownership"]["declared_modules_count"] == 2
    assert ctx_core["ownership"]["total_modules_count"] == 2

    mods = {m["module_name"]: m for m in commit_entry["modules"]}
    assert mods["atl.a"]["ownership"]["has_declared_owner"] is True
    assert "@core" in mods["atl.a"]["ownership"]["declared_owners"]
    assert "@team-a" in mods["atl.a"]["ownership"]["declared_owners"]
    assert "Maintainer" not in mods["atl.a"]["ownership"]["declared_owners"]
    assert mods["atl.a"]["ownership"]["authorship_recent_20"]["period_label"] == "Last 20 commits"
    assert mods["atl.a"]["ownership"]["authorship_recent_90d"]["period_label"] == "Last 90 days"

    dmap = commit_entry["duplication_map"]
    assert dmap["rules_version"] == "1.0.0"
    assert dmap["summary"]["exact_groups"] == 1
    assert mods["atl.a"]["clone_summary"]["group_count"] == 1
    assert mods["atl.b"]["clone_summary"]["occurrence_count"] == 1


def test_build_atlas_payload_attaches_delivery_map_and_runtime_overlay() -> None:
    """Verify payload_builder wires delivery_map and runtime_overlay cleanly."""
    sha1 = "c" * 40
    c1 = _commit(sha1, paths=("src/atl/a.py", ".github/workflows/custom.yaml"))
    snap1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(ModuleSnapshot(module="atl.a", path="src/atl/a.py", context="core", loc=4),),
    )
    sources: dict[tuple[str, str], str] = {
        (sha1, ".github/workflows/custom.yaml"): (
            "name: Custom\n"
            "on: [push]\n"
            "jobs:\n"
            "  check:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "      - name: Run check\n"
            "        run: uv run ruff check .\n"
        ),
        (sha1, "Makefile"): "lint:\n\tuv run ruff check .\n",
        (sha1, "runtime_overlay.json"): (
            '{"schema_version":"1.0","source":"trace","commit_sha":"'
            + sha1[:7]
            + '","collected_at":"2027-01-01T00:00:00Z","command_or_env":"pytest",'
            '"observed_modules":[{"module":"atl.a","call_count":3}],"observed_edges":[]}'
        ),
    }

    payload = build_atlas_payload(
        [c1],
        [snap1],
        [[]],
        repo_name="ATL",
        root_pkg="atl",
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    delivery = commit_entry["delivery_map"]
    assert delivery["rules_version"] == "1.0.0"
    assert [wf["name"] for wf in delivery["workflows"]] == ["Custom"]
    assert any(
        t["kind"] == "makefile_target" and t["name"] == "lint" for t in delivery["manifest_targets"]
    )

    overlay = commit_entry["runtime_overlay"]
    assert overlay["available"] is True
    assert overlay["schema_version"] == "1.0"
    assert overlay["commit_match"] == "exact"
    assert overlay["summary"]["observed_module_count"] == 1


def test_build_atlas_payload_orders_branches_and_emits_ingestion_state() -> None:
    """Verify Wave 25 branch numbering, tie-breaking, tip_ts, and commit ingestion_state."""
    sha_main = "1" * 40
    sha_alpha = "2" * 40
    sha_new = "3" * 40
    c_main = _commit(sha_main, file_ts=100)
    c_alpha = _commit(sha_alpha, parent=sha_main, parents=(sha_main,), file_ts=100)
    c_new = _commit(sha_new, parent=sha_main, parents=(sha_main,), file_ts=200)
    s_main = RepoSnapshot(rev=sha_main, commit_sha=sha_main)
    s_alpha = RepoSnapshot(rev=sha_alpha, commit_sha=sha_alpha)
    s_new = RepoSnapshot(rev=sha_new, commit_sha=sha_new)

    branches = (
        BranchRecord(
            name="feat/alpha",
            tip_sha=sha_alpha[:7],
            full_tip_sha=sha_alpha,
            is_default=False,
            is_current=False,
            commit_shas=(sha_main, sha_alpha),
        ),
        BranchRecord(
            name="main",
            tip_sha=sha_main[:7],
            full_tip_sha=sha_main,
            is_default=True,
            is_current=False,
            commit_shas=(sha_main,),
        ),
        BranchRecord(
            name="feat/new",
            tip_sha=sha_new[:7],
            full_tip_sha=sha_new,
            is_default=False,
            is_current=True,
            commit_shas=(sha_main, sha_new),
        ),
    )

    payload = build_atlas_payload(
        commits=(c_main, c_alpha, c_new),
        snapshots=(s_main, s_alpha, s_new),
        deltas_list=((), (), ()),
        branches=branches,
        default_branch="main",
        generated_at="2027-01-01T00:00:00Z",
    )

    # Confirm newest tip is #b1 and tied timestamps break by is_default desc then name asc.
    assert [
        (b["name"], b["tip_ts"], b["branch_number"], b["branch_code"]) for b in payload["branches"]
    ] == [
        ("feat/new", 200, 1, "#b1"),
        ("main", 100, 2, "#b2"),
        ("feat/alpha", 100, 3, "#b3"),
    ]
    assert [c["ingestion_state"] for c in payload["commits"]] == ["ready", "ready", "ready"]


def test_build_atlas_payload_branch_numbering_fallback_and_empty_branch_tip_ts() -> None:
    """Verify fallback single branch numbering and tip_ts=0 when commits are absent."""
    sha1 = "a" * 40
    c1 = _commit(sha1, file_ts=1735771601)
    s1 = RepoSnapshot(rev=sha1, commit_sha=sha1)

    single_payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        default_branch="main",
        generated_at="2027-01-01T00:00:00Z",
    )
    branch = single_payload["branches"][0]
    assert branch["tip_ts"] == 1735771601
    assert branch["branch_number"] == 1
    assert branch["branch_code"] == "#b1"
    assert single_payload["commits"][0]["ingestion_state"] == "ready"

    empty_payload = build_atlas_payload(
        commits=(),
        snapshots=(),
        deltas_list=(),
        default_branch="main",
        generated_at="2027-01-01T00:00:00Z",
    )
    empty_branch = empty_payload["branches"][0]
    assert empty_branch["tip_ts"] == 0
    assert empty_branch["branch_number"] == 1
    assert empty_branch["branch_code"] == "#b1"


def test_build_atlas_payload_branch_tie_break_by_name_ascending() -> None:
    """Verify branches sharing tip_ts and is_default=False order lexicographically by name."""
    sha_z = "a" * 40
    sha_b = "b" * 40
    c_z = _commit(sha_z, file_ts=500)
    c_b = _commit(sha_b, file_ts=500)
    s_z = RepoSnapshot(rev=sha_z, commit_sha=sha_z)
    s_b = RepoSnapshot(rev=sha_b, commit_sha=sha_b)

    branches = (
        BranchRecord(
            name="feat/zeta",
            tip_sha=sha_z[:7],
            full_tip_sha=sha_z,
            is_default=False,
            is_current=False,
            commit_shas=(sha_z,),
        ),
        BranchRecord(
            name="feat/beta",
            tip_sha=sha_b[:7],
            full_tip_sha=sha_b,
            is_default=False,
            is_current=True,
            commit_shas=(sha_b,),
        ),
    )

    payload = build_atlas_payload(
        commits=(c_z, c_b),
        snapshots=(s_z, s_b),
        deltas_list=((), ()),
        branches=branches,
        default_branch="main",
        generated_at="2027-01-01T00:00:00Z",
    )

    assert [(b["name"], b["branch_number"], b["branch_code"]) for b in payload["branches"]] == [
        ("feat/beta", 1, "#b1"),
        ("feat/zeta", 2, "#b2"),
    ]


def test_build_atlas_payload_project_docs_available_fallback_and_truncation() -> None:
    """Verify project_docs extracts heading title, fallback path/name, and 12000-char cap."""
    sha1 = "a" * 40
    c1 = _commit(sha1)
    s1 = RepoSnapshot(rev=sha1, commit_sha=sha1)
    readme_text = "# Code Atlas (ATL)\n\nOverview body."
    context_map_text = "No heading here, plain overview."
    glossary_text = "# Glossary\n\n" + ("term " * 3000)
    sources: dict[tuple[str, str], str] = {
        (sha1, "README.md"): readme_text,
        (sha1, "docs/CONTEXT-MAP.md"): context_map_text,
        (sha1, "docs/GLOSSARY.md"): glossary_text,
    }

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    project_docs = payload["commits"][0]["project_docs"]
    assert project_docs["readme"] == {
        "status": "available",
        "path": "README.md",
        "commit_sha": sha1[:7],
        "title": "Code Atlas (ATL)",
        "body": readme_text,
        "truncated": False,
        "total_chars": len(readme_text),
    }
    assert project_docs["context_map"] == {
        "status": "available",
        "path": "docs/CONTEXT-MAP.md",
        "commit_sha": sha1[:7],
        "title": "CONTEXT-MAP.md",
        "body": context_map_text,
        "truncated": False,
        "total_chars": len(context_map_text),
    }
    assert project_docs["glossary"]["status"] == "available"
    assert project_docs["glossary"]["path"] == "docs/GLOSSARY.md"
    assert project_docs["glossary"]["commit_sha"] == sha1[:7]
    assert project_docs["glossary"]["title"] == "Glossary"
    assert project_docs["glossary"]["truncated"] is True
    assert project_docs["glossary"]["total_chars"] == len(glossary_text)
    assert len(project_docs["glossary"]["body"]) == 12000
    assert project_docs["glossary"]["body"] == glossary_text[:12000]


def test_build_atlas_payload_project_docs_absent_when_missing_or_no_lookup() -> None:
    """Verify project_docs emits explicit absent records when files or source_lookup are absent."""
    sha1 = "b" * 40
    c1 = _commit(sha1)
    s1 = RepoSnapshot(rev=sha1, commit_sha=sha1)
    expected_absent = {
        "status": "absent",
        "path": "",
        "commit_sha": sha1[:7],
        "title": "",
        "body": "",
        "truncated": False,
        "total_chars": 0,
    }

    payload_no_lookup = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        source_lookup=None,
        generated_at="2027-01-01T00:00:00Z",
    )
    assert payload_no_lookup["commits"][0]["project_docs"] == {
        "readme": expected_absent,
        "context_map": expected_absent,
        "glossary": expected_absent,
    }

    sources: dict[tuple[str, str], str] = {}
    payload_empty_repo = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )
    assert payload_empty_repo["commits"][0]["project_docs"] == {
        "readme": expected_absent,
        "context_map": expected_absent,
        "glossary": expected_absent,
    }


def test_build_atlas_payload_emits_deterministic_ref_evidences() -> None:
    """Emit ref_evidences on commit, context, and module from commits, docstrings, and docs."""
    sha1 = "c" * 40
    c1 = _commit(
        sha1,
        subject="feat: implement ADR-0023 lens truth",
        refs=("ADR-0023",),
    )
    mod_source = (
        '"""Module docstring.\n\n'
        "Implements ADR-0023 and SPEC-0023 contracts.\n"
        '"""\n\n'
        "def run() -> None:\n"
        '    """Execute ADR-0023 check."""\n'
        "    return None\n"
    )
    mod_a = ModuleSnapshot(
        module="atl.alpha.service",
        path="src/atl/alpha/service.py",
        context="alpha",
        layer="domain",
        loc=8,
    )
    mod_b = ModuleSnapshot(
        module="atl.beta.other",
        path="src/atl/beta/other.py",
        context="beta",
        layer="domain",
        loc=2,
    )
    s1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(mod_a, mod_b),
        adr_files=("docs/adr/ADR-0023-lens-truth.md",),
        spec_files=("docs/specs/SPEC-0023-lens-truth.md",),
    )
    sources: dict[tuple[str, str], str] = {
        (sha1, "src/atl/alpha/service.py"): mod_source,
        (sha1, "src/atl/beta/other.py"): "x = 1\n",
    }

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        source_lookup=lambda rev, path: sources.get((rev, path)),
        generated_at="2027-01-01T00:00:00Z",
    )

    commit_entry = payload["commits"][0]
    ref_evidences = commit_entry["ref_evidences"]
    assert set(ref_evidences.keys()) == {"ADR-0023", "SPEC-0023"}

    adr_records = ref_evidences["ADR-0023"]
    source_kinds = {r["source_kind"] for r in adr_records}
    assert source_kinds == {"commit_message", "document_index", "docstring"}
    assert any(
        r["entity_kind"] == "module"
        and r["entity_id"] == "mod:atl.alpha.service"
        and r["source_kind"] == "docstring"
        and r["file"] == "src/atl/alpha/service.py"
        and r["line"] == 3
        for r in adr_records
    )

    modules_by_name = {m["module_name"]: m for m in commit_entry["modules"]}
    contexts_by_name = {c["name"]: c for c in commit_entry["contexts"]}

    assert set(modules_by_name["atl.alpha.service"]["ref_evidences"].keys()) == {
        "ADR-0023",
        "SPEC-0023",
    }
    assert modules_by_name["atl.beta.other"]["ref_evidences"] == {}
    assert set(contexts_by_name["alpha"]["ref_evidences"].keys()) == {"ADR-0023", "SPEC-0023"}
    assert all(
        r["entity_kind"] == "context" and r["entity_id"] == "ctx:alpha"
        for r in contexts_by_name["alpha"]["ref_evidences"]["ADR-0023"]
    )
    assert contexts_by_name["beta"]["ref_evidences"] == {}


def test_build_atlas_payload_wave30_quality_rules_max_cc_owner_and_provisional() -> None:
    """Verify Wave 30 quality_rules, true context complexity_max, max_cc_owner, and provisional."""
    sha1 = "d" * 40
    c1 = _commit(sha1, paths=("src/atl/alpha/a.py", "src/atl/alpha/b.py", "src/atl/empty.py"))
    mod_a = ModuleSnapshot(
        module="atl.alpha.a",
        path="src/atl/alpha/a.py",
        context="alpha",
        layer="domain",
        loc=20,
        functions=(
            FunctionInfo(
                name="low_fn",
                qualified_name="low_fn",
                signature="() -> None",
                lineno=10,
                end_lineno=15,
                complexity=2,
            ),
            FunctionInfo(
                name="mid_fn",
                qualified_name="mid_fn",
                signature="() -> None",
                lineno=20,
                end_lineno=30,
                complexity=3,
            ),
        ),
    )
    mod_b = ModuleSnapshot(
        module="atl.alpha.b",
        path="src/atl/alpha/b.py",
        context="alpha",
        layer="domain",
        loc=30,
        functions=(
            FunctionInfo(
                name="peak_fn",
                qualified_name="peak_fn",
                signature="() -> None",
                lineno=42,
                end_lineno=60,
                complexity=9,
            ),
            FunctionInfo(
                name="zeta_tied",
                qualified_name="zeta_tied",
                signature="() -> None",
                lineno=5,
                end_lineno=10,
                complexity=9,
            ),
        ),
    )
    mod_empty = ModuleSnapshot(
        module="atl.empty",
        path="src/atl/empty.py",
        context="empty",
        layer="domain",
        loc=1,
    )
    s1 = RepoSnapshot(
        rev=sha1,
        commit_sha=sha1,
        modules=(mod_a, mod_b, mod_empty),
    )

    payload = build_atlas_payload(
        commits=(c1,),
        snapshots=(s1,),
        deltas_list=((),),
        repo_name="ATL",
        root_pkg="atl",
        generated_at="2027-01-01T00:00:00Z",
    )

    assert payload["provisional_metrics"] is False
    commit_entry = payload["commits"][0]
    assert commit_entry["quality_rules"] == {
        "docstring_threshold": 0.8,
        "coverage_threshold_pct": 80.0,
        "coverage_field": "coverage_pct",
        "complete_rule": (
            "mapped_tests > 0 AND docstring_coverage >= 80% "
            "(or coverage_pct >= 80% when artifact supplied)"
        ),
    }

    mods = {m["module_name"]: m for m in commit_entry["modules"]}
    assert mods["atl.alpha.a"]["quality_status"] == mods["atl.alpha.a"]["quality_state"]
    assert mods["atl.alpha.a"]["coverage_pct"] is None
    assert mods["atl.alpha.a"]["max_cc_owner"] == {
        "module": "atl.alpha.a",
        "symbol": "mid_fn",
        "file": "src/atl/alpha/a.py",
        "line": 20,
        "end_line": 30,
        "cc": 3,
        "max_nesting_depth": 0,
        "loc": 11,
        "churn": 0,
        "last_touch_date": "",
    }
    assert mods["atl.alpha.b"]["max_cc_owner"] == {
        "module": "atl.alpha.b",
        "symbol": "peak_fn",
        "file": "src/atl/alpha/b.py",
        "line": 42,
        "end_line": 60,
        "cc": 9,
        "max_nesting_depth": 0,
        "loc": 19,
        "churn": 0,
        "last_touch_date": "",
    }
    assert mods["atl.empty"]["complexity_max"] == 0
    assert mods["atl.empty"]["max_cc_owner"] is None

    ctxs = {c["name"]: c for c in commit_entry["contexts"]}
    alpha_ctx = ctxs["alpha"]
    assert alpha_ctx["complexity_sum"] == 23
    assert alpha_ctx["complexity_max"] == 9
    assert alpha_ctx["complexity_max"] < alpha_ctx["complexity_sum"]
    assert alpha_ctx["max_cc_owner"] == {
        "module": "atl.alpha.b",
        "symbol": "peak_fn",
        "file": "src/atl/alpha/b.py",
        "line": 42,
        "end_line": 60,
        "cc": 9,
        "max_nesting_depth": 0,
        "loc": 19,
        "churn": 0,
        "last_touch_date": "",
    }

    empty_ctx = ctxs["empty"]
    assert empty_ctx["complexity_max"] == 0
    assert empty_ctx["max_cc_owner"] is None
