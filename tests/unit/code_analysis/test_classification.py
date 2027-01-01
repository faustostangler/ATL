"""Unit tests for `atl.code_analysis.domain.classification`."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.code_analysis.domain.classification import (
    classify_context_and_layer,
    is_generated_or_asset_path,
)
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


@pytest.mark.parametrize("root_pkg", ["", "."])
@pytest.mark.parametrize(
    ("module_name", "expected_context", "expected_layer"),
    [
        ("services.billing.domain.invoice", "services", "domain"),
        ("services.domain.invoice", "services", "domain"),
        ("services.auth.application.login", "services", "application"),
        ("services.mail.infrastructure.smtp", "services", "infrastructure"),
        ("services.api.presentation.routes", "services", "presentation"),
        ("pages.home", "pages", "module"),
        ("lib.utils", "lib", "module"),
        ("cmd.server.main", "cmd", "module"),
        ("internal.store.repo", "internal", "module"),
        ("crates.core.lib", "crates", "module"),
        ("shared_kernel.result", "shared_kernel", "shared_kernel"),
        ("contracts.ast_types", "contracts", "contracts"),
    ],
)
def test_classify_context_and_layer_polyglot_root_pkg(
    root_pkg: str,
    module_name: str,
    expected_context: str,
    expected_layer: str,
) -> None:
    """Verify empty and dot `root_pkg` classify top-level polyglot segments cleanly."""
    context, layer = classify_context_and_layer(module_name, root_pkg)
    assert (context, layer) == (expected_context, expected_layer)


def test_classify_context_and_layer_polyglot_empty_module() -> None:
    """Verify empty module name falls back to `root_pkg` and `'module'`."""
    assert classify_context_and_layer("", ".") == (".", "module")
    assert classify_context_and_layer("...", "") == ("", "module")


def test_classify_context_and_layer_uses_zone_policy_override() -> None:
    """Verify explicit ZonePolicy classifies custom context zones cleanly."""
    policy = ZonePolicy(
        rules=(ZoneRule(pattern="acme.exporters", zone="Exporters", match_kind="prefix"),),
        default_zone="Bounded Contexts",
    )
    context, layer = classify_context_and_layer("acme.exporters.pdf", "acme", zone_policy=policy)
    assert context == "exporters"
    assert layer == "Exporters"


@given(
    segments=st.lists(
        st.text(
            alphabet=st.characters(
                whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters="_"
            ),
            min_size=1,
            max_size=12,
        ),
        min_size=1,
        max_size=5,
    ),
    root_pkg=st.sampled_from(["", ".", "acme"]),
)
def test_classify_context_and_layer_property_non_empty(
    segments: list[str],
    root_pkg: str,
) -> None:
    """Property: valid dotted identifiers always return non-empty `(context, layer)`."""
    module_name = ".".join(segments)
    context, layer = classify_context_and_layer(module_name, root_pkg)
    assert context
    assert layer


@pytest.mark.parametrize(
    ("repo_path", "expected"),
    [
        ("src/atl/publishing/infrastructure/web_assets/atlas.js", True),
        ("web_assets/atlas.js", True),
        ("vendor/cytoscape.min.js", True),
        ("dist/app.js", True),
        ("build/output.py", True),
        ("generated/schema.ts", True),
        ("__generated__/types.ts", True),
        ("db/migrations/0001_init.py", True),
        ("static/app.min.css", True),
        ("static/app.bundle.js", True),
        ("src/api/client.generated.py", True),
        ("src/api/client.generated.ts", True),
        ("proto/foo_pb2.py", True),
        ("proto/foo_pb2_grpc.py", True),
        ("lib/models/user.g.dart", True),
        ("WINDOWS\\Web_Assets\\atlas.js", True),
        ("src/atl/config.py", False),
        ("src/app/main.ts", False),
        ("cmd/server.go", False),
        ("crates/core/lib.rs", False),
    ],
)
def test_is_generated_or_asset_path_classifies_paths(repo_path: str, expected: bool) -> None:
    """Verify generated, vendor, migration, and web asset path detection."""
    assert is_generated_or_asset_path(repo_path) is expected
