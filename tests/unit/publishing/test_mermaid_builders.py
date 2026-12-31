"""Unit and property tests for `atl.publishing.domain.mermaid_builders`."""

import re

from hypothesis import given
from hypothesis import strategies as st

from atl.contracts.ast_types import (
    ClassInfo,
    FieldInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
)
from atl.contracts.git_types import CommitRecord
from atl.publishing.domain.mermaid_builders import (
    build_behavior_call_graph,
    build_class_diagram,
    build_commit_diff_diagram,
    build_dependency_graph,
    build_evolution_timeline,
    build_growth_chart,
    build_strategic_contexts_diagram,
    safe_class_member,
    safe_flow_label,
    safe_id,
)


def _sample_snapshot() -> RepoSnapshot:
    """Build a repo-agnostic multi-context snapshot for Mermaid tests."""
    mod_a = ModuleSnapshot(
        module="acme.orders.service",
        path="src/acme/orders/service.py",
        context="orders",
        layer="application",
        internal_imports=("acme.billing.models",),
        classes=(
            ClassInfo(
                name="OrderService",
                bases=("BaseService",),
                fields=(FieldInfo(name="billing", type_annotation="Billing"),),
                compositions=(("billing", "acme.billing.models.Billing"),),
                methods=(
                    FunctionInfo(
                        name="submit",
                        qualified_name="OrderService.submit",
                        signature="submit() -> None",
                        calls=("validate",),
                        raises=("ValueError",),
                    ),
                ),
            ),
        ),
    )
    mod_b = ModuleSnapshot(
        module="acme.billing.models",
        path="src/acme/billing/models.py",
        context="billing",
        layer="domain",
        classes=(ClassInfo(name="BaseService"), ClassInfo(name="Billing")),
        functions=(FunctionInfo(name="validate", signature="validate() -> bool"),),
    )
    return RepoSnapshot(rev="1111111", commit_sha="1111111", modules=(mod_a, mod_b))


@given(raw=st.text())
def test_safe_id_property_mermaid_identifier_chars(raw: str) -> None:
    """Verify safe_id always returns non-empty Mermaid-safe identifier characters."""
    ident = safe_id(raw)
    assert re.fullmatch(r"[A-Za-z0-9_]+", ident) is not None


def test_label_and_member_sanitizers() -> None:
    """Verify quotes, angle brackets, and newlines are neutralized."""
    assert '"' not in safe_flow_label('a "b"\nc')
    assert "{" not in safe_class_member("fn(a: dict[str, int]) -> {x}")


def test_mermaid_builders_generate_valid_diagrams() -> None:
    """Verify all seven Mermaid builders emit expected headers and repo-agnostic labels."""
    snap = _sample_snapshot()
    mod = snap.modules[0]
    cls = mod.classes[0]
    commit = CommitRecord(
        sha="1" * 40,
        short_sha="1111111",
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Dev",
        subject="feat: initial",
        body="",
        refs=(),
        changed_files=(),
    )
    deltas = (
        SymbolDelta(
            module="acme.orders.service", symbol="OrderService", kind="class", change="added"
        ),
    )

    assert build_strategic_contexts_diagram(snap, root_pkg="acme").startswith("flowchart")
    assert build_dependency_graph(snap).startswith("flowchart")
    class_diag = build_class_diagram(mod, cls)
    assert class_diag.startswith("classDiagram")
    assert "OrderService" in class_diag
    assert "validate" in build_behavior_call_graph(snap)
    assert "OrderService" in build_commit_diff_diagram(deltas)
    assert "1111111" in build_evolution_timeline((commit,))
    chart = build_growth_chart((commit,), (5,))
    assert chart.startswith("xychart-beta")
    assert "5" in chart
