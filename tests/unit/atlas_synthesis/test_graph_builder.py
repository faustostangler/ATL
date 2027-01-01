"""Unit and property tests for `atl.atlas_synthesis.domain.graph_builder`."""

from hypothesis import given
from hypothesis import strategies as st

from atl.atlas_synthesis.domain.graph_builder import build_edges, detect_cycles, slice_snippet
from atl.contracts.ast_types import (
    ClassInfo,
    FunctionInfo,
    ImportEvidence,
    ModuleSnapshot,
    RepoSnapshot,
)


def test_build_edges_produces_all_five_cockpit_edge_groups() -> None:
    """Verify enriched context_deps/module_deps evidences, cycles, and symbol edge groups."""
    mod_a = ModuleSnapshot(
        module="acme.orders.service",
        path="src/acme/orders/service.py",
        context="orders",
        internal_imports=("acme.billing.models",),
        import_evidences=(
            ImportEvidence(
                target_module="acme.billing.models",
                symbols=("BaseService", "Invoice"),
                lineno=7,
                kind="import_from",
                resolution="resolved",
            ),
        ),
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

    expected_evidence = [
        {
            "source_module": "acme.orders.service",
            "source_path": "src/acme/orders/service.py",
            "target_module": "acme.billing.models",
            "target_path": "src/acme/billing/models.py",
            "symbols": ["BaseService", "Invoice"],
            "lineno": 7,
            "kind": "import_from",
            "resolution": "resolved",
        }
    ]
    assert edges["context_deps"] == [
        {
            "source": "ctx:orders",
            "target": "ctx:billing",
            "weight": 1,
            "module_pairs": 1,
            "evidences": expected_evidence,
        }
    ]
    assert edges["module_deps"] == [
        {
            "source": "mod:acme.orders.service",
            "target": "mod:acme.billing.models",
            "weight": 1,
            "evidences": expected_evidence,
        }
    ]
    assert edges["cycles"] == {"contexts": [], "modules": []}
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
    """Verify empty snapshot emits all edge lists and empty cycles."""
    snap = RepoSnapshot(rev="r", commit_sha="r", modules=())
    assert build_edges(snap) == {
        "context_deps": [],
        "module_deps": [],
        "class_relations": [],
        "call_edges": [],
        "raise_edges": [],
        "cycles": {"contexts": [], "modules": []},
    }


def test_build_edges_synthesizes_fallback_evidence_for_bare_internal_imports() -> None:
    """Verify modules lacking import_evidences emit lineno=0 synthetic evidence."""
    mod_a = ModuleSnapshot(
        module="acme.a",
        path="src/acme/a.py",
        context="alpha",
        internal_imports=("acme.b",),
    )
    mod_b = ModuleSnapshot(
        module="acme.b",
        path="src/acme/b.py",
        context="beta",
    )
    edges = build_edges(RepoSnapshot(rev="r", commit_sha="r", modules=(mod_a, mod_b)))
    assert edges["module_deps"][0]["weight"] == 1
    assert edges["module_deps"][0]["evidences"][0]["lineno"] == 0
    assert edges["module_deps"][0]["evidences"][0]["symbols"] == []


def test_detect_cycles_acyclic_and_multi_node_cycles() -> None:
    """Verify Tarjan SCC cycle detection on DAG, 2-node, and 3-node cycles."""
    assert detect_cycles([]) == []
    assert detect_cycles([("a", "b"), ("b", "c"), ("a", "c")]) == []
    assert detect_cycles([("b", "a"), ("a", "b")]) == [["a", "b", "a"]]
    assert detect_cycles([("a", "b"), ("b", "c"), ("c", "a")]) == [["a", "b", "c", "a"]]
    assert detect_cycles([("x", "x")]) == [["x", "x"]]


def test_build_edges_reports_context_and_module_cycles() -> None:
    """Verify build_edges populates cycles.contexts and cycles.modules."""
    mod_a = ModuleSnapshot(
        module="acme.alpha.a",
        path="src/acme/alpha/a.py",
        context="alpha",
        internal_imports=("acme.beta.b",),
    )
    mod_b = ModuleSnapshot(
        module="acme.beta.b",
        path="src/acme/beta/b.py",
        context="beta",
        internal_imports=("acme.alpha.a",),
    )
    edges = build_edges(RepoSnapshot(rev="r", commit_sha="r", modules=(mod_a, mod_b)))
    assert edges["cycles"] == {
        "contexts": [["ctx:alpha", "ctx:beta", "ctx:alpha"]],
        "modules": [["mod:acme.alpha.a", "mod:acme.beta.b", "mod:acme.alpha.a"]],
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
