"""Unit and property tests for `atl.atlas_synthesis.domain.graph_builder`."""

from hypothesis import given
from hypothesis import strategies as st

from atl.atlas_synthesis.domain.graph_builder import build_edges, slice_snippet
from atl.contracts.ast_types import ClassInfo, FunctionInfo, ModuleSnapshot, RepoSnapshot


def test_build_edges_produces_all_five_cockpit_edge_groups() -> None:
    """Verify context_deps, module_deps, class_relations, call_edges, and raise_edges."""
    mod_a = ModuleSnapshot(
        module="acme.orders.service",
        path="src/acme/orders/service.py",
        context="orders",
        internal_imports=("acme.billing.models",),
        classes=(
            ClassInfo(
                name="OrderService",
                bases=("BaseService",),
                compositions=(("invoice", "Invoice"),),
                methods=(
                    FunctionInfo(
                        name="create",
                        qualified_name="OrderService.create",
                        signature="create() -> None",
                        calls=("helper",),
                        raises=("ValueError('bad')",),
                    ),
                ),
            ),
        ),
    )
    mod_b = ModuleSnapshot(
        module="acme.billing.models",
        path="src/acme/billing/models.py",
        context="billing",
        classes=(ClassInfo(name="BaseService"), ClassInfo(name="Invoice")),
        functions=(
            FunctionInfo(
                name="helper",
                qualified_name="helper",
                signature="helper() -> None",
            ),
        ),
    )
    snap = RepoSnapshot(rev="1111111", commit_sha="1111111", modules=(mod_a, mod_b))

    edges = build_edges(snap)

    assert edges["context_deps"] == [{"source": "ctx:orders", "target": "ctx:billing"}]
    assert edges["module_deps"] == [
        {"source": "mod:acme.orders.service", "target": "mod:acme.billing.models"}
    ]
    assert edges["class_relations"] == [
        {
            "source": "cls:acme.orders.service.OrderService",
            "target": "cls:acme.billing.models.BaseService",
            "kind": "inheritance",
            "label": "inherits",
        },
        {
            "source": "cls:acme.orders.service.OrderService",
            "target": "cls:acme.billing.models.Invoice",
            "kind": "composition",
            "label": "invoice",
        },
    ]
    assert edges["call_edges"] == [
        {
            "source": "fn:acme.orders.service.OrderService.create",
            "target": "fn:acme.billing.models.helper",
            "kind": "calls",
            "label": "calls",
        }
    ]
    assert edges["raise_edges"] == [
        {
            "source": "fn:acme.orders.service.OrderService.create",
            "target": "exc:ValueError",
            "kind": "raises",
            "label": "ValueError",
        }
    ]


def test_build_edges_empty_snapshot_returns_empty_groups() -> None:
    """Verify empty snapshot emits all five empty edge lists."""
    snap = RepoSnapshot(rev="r", commit_sha="r", modules=())
    assert build_edges(snap) == {
        "context_deps": [],
        "module_deps": [],
        "class_relations": [],
        "call_edges": [],
        "raise_edges": [],
    }


def test_slice_snippet_includes_decorators_truncates_and_handles_missing() -> None:
    """Verify decorator inclusion, truncation marker, and None source fallback."""
    source = "\n".join(f"line {i}" for i in range(1, 60))
    assert slice_snippet(None, 1, 5, 0) == ""
    assert slice_snippet(source, 3, 4, 1) == "line 2\nline 3\nline 4"

    truncated = slice_snippet(source, 1, 55, 0, max_lines=5)
    assert truncated == "line 1\nline 2\nline 3\nline 4\nline 5\n# ... (truncated)"


@given(line_count=st.integers(min_value=1, max_value=80))
def test_slice_snippet_property_respects_max_lines(line_count: int) -> None:
    """Verify sliced snippet never exceeds max_lines code lines plus optional marker."""
    source = "\n".join(f"x = {i}" for i in range(line_count))
    result = slice_snippet(source, 1, line_count, 0, max_lines=10)
    lines = result.splitlines()
    if line_count > 10:
        assert len(lines) == 11
        assert lines[-1] == "# ... (truncated)"
    else:
        assert len(lines) == line_count
