"""Unit and property tests for `atl.code_analysis.domain.diff_engine`."""

from hypothesis import given
from hypothesis import strategies as st

from atl.code_analysis.domain.diff_engine import (
    attach_compositions,
    diff_snapshots,
    update_lineage,
)
from atl.contracts.ast_types import (
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
    TypeAliasInfo,
)
from atl.contracts.git_types import CommitRecord


def _commit(sha: str, iso_date: str) -> CommitRecord:
    """Build a minimal CommitRecord for lineage tests."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=None,
        parents=(),
        iso_date=iso_date,
        file_ts=1798718400,
        author="Author",
        subject=f"commit {sha[:7]}",
        body="",
        refs=(),
        changed_files=(),
    )


def _snapshot(
    *,
    rev: str = "rev1",
    classes: tuple[ClassInfo, ...] = (),
    functions: tuple[FunctionInfo, ...] = (),
    type_aliases: tuple[TypeAliasInfo, ...] = (),
    constants: tuple[ConstantInfo, ...] = (),
) -> RepoSnapshot:
    """Build a single-module RepoSnapshot helper."""
    module = ModuleSnapshot(
        module="acme.core",
        path="src/acme/core.py",
        classes=classes,
        functions=functions,
        type_aliases=type_aliases,
        constants=constants,
    )
    return RepoSnapshot(rev=rev, commit_sha="a" * 40, modules=(module,))


def test_diff_snapshots_initial_commit_marks_all_added() -> None:
    """Verify old_snap=None emits added deltas for every symbol kind."""
    snap = _snapshot(
        classes=(ClassInfo(name="Order"),),
        functions=(FunctionInfo(name="run", signature="run() -> None"),),
        type_aliases=(TypeAliasInfo(name="OrderId", value="str"),),
        constants=(ConstantInfo(name="MAX_ITEMS", value="10"),),
    )

    deltas = diff_snapshots(None, snap)
    assert [(d.kind, d.symbol, d.change) for d in deltas] == [
        ("class", "Order", "added"),
        ("constant", "MAX_ITEMS", "added"),
        ("function", "run", "added"),
        ("type_alias", "OrderId", "added"),
    ]


def test_diff_snapshots_detects_added_modified_removed() -> None:
    """Verify diff_snapshots detects added, modified, and removed symbols."""
    old_snap = _snapshot(
        rev="old",
        classes=(
            ClassInfo(name="Removed", bases=("BaseA", "BaseB"), doc=DocInfo(summary="gone")),
            ClassInfo(name="Changed", bases=("BaseA",)),
        ),
        functions=(FunctionInfo(name="same", signature="same() -> None"),),
    )
    new_snap = _snapshot(
        rev="new",
        classes=(
            ClassInfo(name="Added", bases=("BaseC", "BaseD"), doc=DocInfo(summary="new")),
            ClassInfo(name="Changed", bases=("BaseB",)),
        ),
        functions=(FunctionInfo(name="same", signature="same() -> None"),),
    )

    deltas = diff_snapshots(old_snap, new_snap)
    assert [(d.module, d.kind, d.symbol, d.change, d.detail, d.summary) for d in deltas] == [
        ("acme.core", "class", "Added", "added", "(BaseC, BaseD)", "new"),
        ("acme.core", "class", "Changed", "modified", "(BaseB)", ""),
        ("acme.core", "class", "Removed", "removed", "(BaseA, BaseB)", "gone"),
    ]


def test_diff_snapshots_detects_modifications_across_all_symbol_kinds() -> None:
    """Verify modifications are detected for functions, type aliases, and constants."""
    old_snap = _snapshot(
        rev="old",
        functions=(FunctionInfo(name="run", signature="run() -> int"),),
        type_aliases=(TypeAliasInfo(name="Id", value="int"),),
        constants=(
            ConstantInfo(name="LIMIT", value="1"),
            ConstantInfo(name="TYPED", value="1", type_annotation="int"),
        ),
    )
    new_snap = _snapshot(
        rev="new",
        functions=(FunctionInfo(name="run", signature="run() -> str"),),
        type_aliases=(TypeAliasInfo(name="Id", value="str"),),
        constants=(
            ConstantInfo(name="LIMIT", value="2"),
            ConstantInfo(name="TYPED", value="2", type_annotation="int"),
        ),
    )

    deltas = diff_snapshots(old_snap, new_snap)
    assert [(d.module, d.kind, d.symbol, d.change, d.detail) for d in deltas] == [
        ("acme.core", "constant", "LIMIT", "modified", "2"),
        ("acme.core", "constant", "TYPED", "modified", "int"),
        ("acme.core", "function", "run", "modified", "run() -> str"),
        ("acme.core", "type_alias", "Id", "modified", "str"),
    ]


def test_diff_snapshots_reflexive_and_symmetric() -> None:
    """Verify self-diff is empty and swapping snapshots flips added and removed."""
    snap_a = _snapshot(
        rev="a",
        functions=(FunctionInfo(name="only_a", signature="only_a() -> None"),),
    )
    snap_b = _snapshot(
        rev="b",
        functions=(FunctionInfo(name="only_b", signature="only_b() -> None"),),
    )

    assert diff_snapshots(snap_a, snap_a) == []
    fwd = diff_snapshots(snap_a, snap_b)
    rev = diff_snapshots(snap_b, snap_a)

    fwd_added = {(d.module, d.kind, d.symbol) for d in fwd if d.change == "added"}
    rev_removed = {(d.module, d.kind, d.symbol) for d in rev if d.change == "removed"}
    fwd_removed = {(d.module, d.kind, d.symbol) for d in fwd if d.change == "removed"}
    rev_added = {(d.module, d.kind, d.symbol) for d in rev if d.change == "added"}
    assert fwd_added == rev_removed
    assert fwd_removed == rev_added


@given(
    names_a=st.sets(st.text(alphabet="abcde", min_size=1, max_size=5), max_size=5),
    names_b=st.sets(st.text(alphabet="abcde", min_size=1, max_size=5), max_size=5),
)
def test_diff_snapshots_property_symmetry(names_a: set[str], names_b: set[str]) -> None:
    """Verify symmetry property across generated symbol sets."""
    snap_a = _snapshot(
        rev="a",
        functions=tuple(FunctionInfo(name=n, signature=f"{n}()") for n in sorted(names_a)),
    )
    snap_b = _snapshot(
        rev="b",
        functions=tuple(FunctionInfo(name=n, signature=f"{n}()") for n in sorted(names_b)),
    )

    assert diff_snapshots(snap_a, snap_a) == []
    fwd = diff_snapshots(snap_a, snap_b)
    rev = diff_snapshots(snap_b, snap_a)
    assert {d.symbol for d in fwd if d.change == "added"} == {
        d.symbol for d in rev if d.change == "removed"
    }
    assert {d.symbol for d in fwd if d.change == "removed"} == {
        d.symbol for d in rev if d.change == "added"
    }


def test_update_lineage_tracks_introduced_and_latest() -> None:
    """Verify first sighting sets introduced_* and subsequent deltas advance last_*."""
    lineage: dict[tuple[str, str, str], dict[str, str]] = {}
    first = _commit("1111111", "2026-01-01T00:00:00Z")
    second = _commit("2222222", "2026-01-02T00:00:00Z")
    delta_add = SymbolDelta(module="acme.core", symbol="Order", kind="class", change="added")
    delta_mod = SymbolDelta(module="acme.core", symbol="Order", kind="class", change="modified")

    update_lineage(lineage, first, (delta_add,))
    initial = lineage[("acme.core", "class", "Order")]
    assert initial == {
        "introduced_sha": "1111111",
        "introduced_date": "2026-01-01T00:00:00Z",
        "last_sha": "1111111",
        "last_date": "2026-01-01T00:00:00Z",
        "last_change": "added",
    }

    update_lineage(lineage, second, (delta_mod,))
    entry = lineage[("acme.core", "class", "Order")]
    assert entry == {
        "introduced_sha": "1111111",
        "introduced_date": "2026-01-01T00:00:00Z",
        "last_sha": "2222222",
        "last_date": "2026-01-02T00:00:00Z",
        "last_change": "modified",
    }


def test_attach_compositions_resolves_cross_module_field_types() -> None:
    """Verify attach_compositions resolves cross-module field types without mutating input."""
    mod_a = ModuleSnapshot(
        module="acme.models",
        path="src/acme/models.py",
        classes=(
            ClassInfo(
                name="Order",
                fields=(
                    FieldInfo(name="item", type_annotation="Item"),
                    FieldInfo(name="items", type_annotation="tuple[Item, Item] | None"),
                    FieldInfo(name="sibling", type_annotation="Note"),
                    FieldInfo(name="parent", type_annotation="Order | None"),
                ),
            ),
            ClassInfo(name="Note"),
        ),
    )
    mod_b = ModuleSnapshot(
        module="acme.items",
        path="src/acme/items.py",
        classes=(ClassInfo(name="Item"),),
    )
    original = {"acme.models": mod_a, "acme.items": mod_b}

    attached = attach_compositions(original)
    assert attached is not original
    assert original["acme.models"].classes[0].compositions == ()
    assert attached["acme.models"].classes[0].compositions == (
        ("item", "acme.items.Item"),
        ("items", "acme.items.Item"),
        ("sibling", "acme.models.Note"),
    )
    assert attached["acme.items"].classes[0].compositions == ()


def test_diff_snapshots_emits_module_stub_method_field_and_summary() -> None:
    """Verify diff_snapshots covers empty module stubs, methods, fields, and summaries."""
    empty_mod = ModuleSnapshot(module="acme.empty", path="src/acme/empty.py")
    populated_old = ModuleSnapshot(
        module="acme.core",
        path="src/acme/core.py",
        classes=(
            ClassInfo(
                name="Order",
                fields=(FieldInfo(name="qty", type_annotation="int", description="Quantity"),),
                methods=(FunctionInfo(name="total", signature="total() -> int"),),
            ),
        ),
    )
    populated_new = ModuleSnapshot(
        module="acme.core",
        path="src/acme/core.py",
        classes=(
            ClassInfo(
                name="Order",
                fields=(FieldInfo(name="qty", type_annotation="float", description="Quantity"),),
                methods=(FunctionInfo(name="total", signature="total() -> float"),),
            ),
        ),
    )

    old_snap = RepoSnapshot(rev="old", commit_sha="a" * 40, modules=(populated_old,))
    new_snap = RepoSnapshot(rev="new", commit_sha="b" * 40, modules=(empty_mod, populated_new))
    deltas = diff_snapshots(old_snap, new_snap)

    assert [(d.module, d.kind, d.symbol, d.change, d.detail) for d in deltas] == [
        ("acme.core", "class", "Order", "modified", ""),
        ("acme.core", "field", "Order.qty", "modified", "float"),
        ("acme.core", "method", "Order.total", "modified", "total() -> float"),
        ("acme.empty", "module", "acme.empty", "added", "src/acme/empty.py"),
    ]
    assert deltas[1].summary == "Quantity"
