"""Unit and property tests for `atl.contracts.atlas_types`."""

from __future__ import annotations

import re
from dataclasses import FrozenInstanceError

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.contracts.atlas_types import (
    SCHEMA_VERSION,
    AtlasStats,
    ProjectMetadata,
    RenderJob,
    ZonePolicy,
    ZoneRule,
)
from atl.contracts.git_types import WORKTREE_REV


def test_schema_version_constant() -> None:
    """SCHEMA_VERSION is initialized to 1.1."""
    assert SCHEMA_VERSION == "1.1"


@pytest.mark.parametrize(
    ("pattern", "zone", "match_kind", "expected_field"),
    [
        ("", "Core", "exact", "pattern"),
        ("   ", "Core", "exact", "pattern"),
        ("pkg", "", "exact", "zone"),
        ("pkg", "  ", "exact", "zone"),
        ("pkg", "Core", "regex", "match_kind"),
    ],
)
def test_zone_rule_rejects_invalid_inputs(
    pattern: str, zone: str, match_kind: str, expected_field: str
) -> None:
    """ZoneRule raises ValueError for blank fields or unsupported match kinds."""
    expected_msg = (
        "match_kind must be one of ('exact', 'prefix', 'suffix'), got 'regex'"
        if expected_field == "match_kind"
        else f"{expected_field} must be a non-empty string"
    )
    with pytest.raises(ValueError, match=f"\\A{re.escape(expected_msg)}\\Z"):
        ZoneRule(pattern=pattern, zone=zone, match_kind=match_kind)  # type: ignore[arg-type]


def test_zone_policy_evaluates_exact_prefix_suffix_in_order() -> None:
    """classify_zone evaluates rules in declared order with default fallback."""
    policy = ZonePolicy(
        rules=(
            ZoneRule(pattern="app.special", zone="Exact Zone", match_kind="exact"),
            ZoneRule(pattern="app.shared", zone="Prefix Zone", match_kind="prefix"),
            ZoneRule(pattern=".domain", zone="Suffix Zone", match_kind="suffix"),
        ),
        default_zone="Fallback Zone",
    )

    assert policy.classify_zone("app.special") == "Exact Zone"
    assert policy.classify_zone("app.special.sub") == "Fallback Zone"
    assert policy.classify_zone("app.shared.util") == "Prefix Zone"
    assert policy.classify_zone("app.billing.domain") == "Suffix Zone"
    assert policy.classify_zone("app.other") == "Fallback Zone"


def test_zone_policy_default_hexagonal_classifies_standard_layers() -> None:
    """default_hexagonal classifies Hexagonal layers parametrized by root_pkg."""
    policy = ZonePolicy.default_hexagonal("  sample_pkg  ")

    assert policy.classify_zone("sample_pkg.shared_kernel.result") == "Shared Kernel"
    assert policy.classify_zone("sample_pkg.contracts.git_types") == "Published Language"
    assert policy.classify_zone("sample_pkg.presentation.cli") == "Presentation"
    assert policy.classify_zone("sample_pkg.config.settings") == "Configuration"
    assert policy.classify_zone("sample_pkg.orders.domain") == "Domain Core"
    assert policy.classify_zone("sample_pkg.orders.application") == "Application"
    assert policy.classify_zone("sample_pkg.orders.infrastructure") == "Infrastructure"
    assert policy.classify_zone("sample_pkg.orders") == "Bounded Contexts"


@pytest.mark.parametrize("bad_pkg", ["", "   "])
def test_zone_policy_rejects_blank_default_zone_and_root_pkg(bad_pkg: str) -> None:
    """ZonePolicy rejects blank default_zone and blank default_hexagonal root_pkg."""
    with pytest.raises(ValueError, match=r"\Adefault_zone must be a non-empty string\Z"):
        ZonePolicy(rules=(), default_zone=bad_pkg)

    with pytest.raises(ValueError, match=r"\Aroot_pkg must be a non-empty string\Z"):
        ZonePolicy.default_hexagonal(bad_pkg)


@given(context=st.text())
def test_zone_policy_empty_rules_always_returns_default_zone(context: str) -> None:
    """Empty ZonePolicy always returns its declared default_zone."""
    policy = ZonePolicy(rules=(), default_zone="Custom Default")
    assert policy.classify_zone(context) == "Custom Default"


def test_atlas_stats_valid_and_frozen() -> None:
    """AtlasStats accepts zero and positive integers and rejects mutation."""
    stats = AtlasStats(
        commit_count=0,
        branch_count=1,
        module_count=2,
        class_count=3,
        function_count=4,
        test_count=5,
    )

    assert stats.commit_count == 0
    assert stats.test_count == 5
    with pytest.raises(FrozenInstanceError):
        stats.commit_count = 99  # type: ignore[misc]


@pytest.mark.parametrize(
    "field_name",
    [
        "commit_count",
        "branch_count",
        "module_count",
        "class_count",
        "function_count",
        "test_count",
    ],
)
@pytest.mark.parametrize("bad_value", [-1, True, False])
def test_atlas_stats_rejects_negative_and_bool_counts(field_name: str, bad_value: int) -> None:
    """AtlasStats raises ValueError naming any negative or boolean counter."""
    kwargs = {
        "commit_count": 0,
        "branch_count": 0,
        "module_count": 0,
        "class_count": 0,
        "function_count": 0,
        "test_count": 0,
    }
    kwargs[field_name] = bad_value

    with pytest.raises(ValueError, match=f"\\A{field_name} must be a non-negative integer\\Z"):
        AtlasStats(**kwargs)


def test_render_job_defaults_and_frozen() -> None:
    """RenderJob defaults schema_version and rev and rejects mutation."""
    job = RenderJob(output_dir="site", title="ATL Atlas")

    assert job.schema_version == SCHEMA_VERSION
    assert job.rev == WORKTREE_REV
    with pytest.raises(FrozenInstanceError):
        job.title = "Other"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("output_dir", ""),
        ("output_dir", "  "),
        ("title", ""),
        ("title", "  "),
        ("schema_version", ""),
        ("schema_version", "  "),
        ("rev", ""),
        ("rev", "  "),
    ],
)
def test_render_job_rejects_blank_fields(field_name: str, bad_value: str) -> None:
    """RenderJob raises ValueError naming any blank required field."""
    kwargs = {
        "output_dir": "site",
        "title": "ATL Atlas",
        "schema_version": SCHEMA_VERSION,
        "rev": WORKTREE_REV,
    }
    kwargs[field_name] = bad_value

    with pytest.raises(ValueError, match=f"\\A{field_name} must be a non-empty string\\Z"):
        RenderJob(**kwargs)


def test_project_metadata_defaults_and_frozen() -> None:
    """ProjectMetadata provides defaults and enforces immutability."""
    meta = ProjectMetadata(
        slug="demo-a1b2c3d4",
        repo_path="/repos/demo",
        repo_name="demo",
        brand_mark="DM",
        branch_tips_fingerprint="abc123",
        updated_at="2026-12-31T00:00:00+00:00",
    )

    assert meta.status == "cached"
    assert meta.has_offline_html is False
    with pytest.raises(FrozenInstanceError):
        meta.slug = "other"  # type: ignore[misc]
