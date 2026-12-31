"""Unit tests for `atl.code_analysis.domain.classification`."""

import pytest

from atl.code_analysis.domain.classification import classify_context_and_layer
from atl.contracts.atlas_types import ZonePolicy, ZoneRule


@pytest.mark.parametrize(
    ("module_name", "expected_context", "expected_layer"),
    [
        ("acme.shared_kernel.result", "shared_kernel", "shared_kernel"),
        ("acme.contracts.git_types", "contracts", "contracts"),
        ("acme.presentation.cli.app", "presentation", "presentation"),
        ("acme.config", "config", "config"),
        ("acme.orders.domain", "orders", "domain"),
        ("acme.orders.domain.entities", "orders", "domain"),
        ("acme.orders.application.use_cases", "orders", "application"),
        ("acme.orders.infrastructure.repo", "orders", "infrastructure"),
        ("acme.orders.presentation.api", "orders", "presentation"),
        ("acme.orders", "orders", "module"),
        ("acme.", "acme", "module"),
        ("standalone.helper", "standalone", "module"),
    ],
)
def test_classify_context_and_layer_hexagonal_and_generic(
    module_name: str,
    expected_context: str,
    expected_layer: str,
) -> None:
    """Verify repo-agnostic classification across Hexagonal and root packages."""
    context, layer = classify_context_and_layer(module_name, "acme")
    assert (context, layer) == (expected_context, expected_layer)


def test_classify_context_and_layer_uses_zone_policy_override() -> None:
    """Verify explicit ZonePolicy classifies custom context zones cleanly."""
    policy = ZonePolicy(
        rules=(ZoneRule(pattern="acme.exporters", zone="Exporters", match_kind="prefix"),),
        default_zone="Bounded Contexts",
    )
    context, layer = classify_context_and_layer("acme.exporters.pdf", "acme", zone_policy=policy)
    assert context == "exporters"
    assert layer == "Exporters"
