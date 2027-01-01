"""Unit tests for `atl.atlas_synthesis.domain.runtime_overlay`."""

import json

import pytest

from atl.atlas_synthesis.domain.runtime_overlay import (
    RUNTIME_OVERLAY_SCHEMA_VERSION,
    analyze_runtime_overlay,
)


def _sample_edges_and_modules() -> tuple[dict[str, object], list[dict[str, object]]]:
    """Return representative static edges and modules for reconciliation tests."""
    edges_payload: dict[str, object] = {
        "module_edges": [
            {"source": "mod:atl.a", "target": "mod:atl.b"},
            {"source": "mod:atl.b", "target": "mod:atl.c"},
        ],
        "call_edges": [
            {"source": "fn:atl.a.run", "target": "fn:atl.b.exec", "kind": "calls"},
        ],
    }
    modules_payload: list[dict[str, object]] = [
        {"module_name": "atl.a"},
        {"module_name": "atl.b"},
        {"module_name": "atl.c"},
    ]
    return edges_payload, modules_payload


def test_runtime_overlay_absent_returns_honest_unavailable_state() -> None:
    """Verify absent artifact sets available=False with no estimation caveat."""
    edges, modules = _sample_edges_and_modules()
    result = analyze_runtime_overlay(
        runtime_overlay_text=None,
        edges_payload=edges,
        modules_payload=modules,
        commit_sha="a" * 40,
        short_sha="aaaaaaa",
    )

    assert result["available"] is False
    assert result["schema_version"] == RUNTIME_OVERLAY_SCHEMA_VERSION == "1.0"
    assert result["provenance"] is None
    assert result["commit_match"] == "none"
    assert result["edges"] == []
    assert result["modules"] == []
    assert result["summary"] == {
        "static_edge_count": 0,
        "static_and_observed_count": 0,
        "static_only_unobserved_count": 0,
        "observed_only_count": 0,
        "observed_module_count": 0,
    }
    assert any("does not mean dead" in c for c in result["caveats"])
    assert any("never estimated" in c for c in result["caveats"])


def test_runtime_overlay_malformed_json_returns_graceful_unavailable() -> None:
    """Verify invalid JSON or wrong root type never raises."""
    edges, modules = _sample_edges_and_modules()
    bad_json = analyze_runtime_overlay(
        runtime_overlay_text="{invalid",
        edges_payload=edges,
        modules_payload=modules,
        commit_sha="a" * 40,
        short_sha="aaaaaaa",
    )
    assert bad_json["available"] is False
    assert "Malformed runtime_overlay.json" in bad_json["reason"]

    bad_root = analyze_runtime_overlay(
        runtime_overlay_text="[]",
        edges_payload=edges,
        modules_payload=modules,
        commit_sha="a" * 40,
        short_sha="aaaaaaa",
    )
    assert bad_root["available"] is False
    assert "root JSON value must be an object" in bad_root["reason"]


def test_runtime_overlay_reconciles_all_three_buckets() -> None:
    """Verify static_and_observed, static_only_unobserved, and observed_only_unmatched."""
    edges, modules = _sample_edges_and_modules()
    artifact = json.dumps(
        {
            "schema_version": "1.0",
            "source": "pytest-trace",
            "commit_sha": "aaaaaaa",
            "collected_at": "2027-01-01T12:00:00Z",
            "command_or_env": "pytest tests/",
            "observed_modules": [
                {"module": "atl.a", "call_count": 10},
                {"module": "atl.dynamic_plugin", "call_count": 2},
            ],
            "observed_edges": [
                {"source": "atl.a", "target": "atl.b", "kind": "import", "count": 5},
                {"source": "atl.a", "target": "atl.dynamic_plugin", "kind": "import", "count": 1},
            ],
        }
    )

    result = analyze_runtime_overlay(
        runtime_overlay_text=artifact,
        edges_payload=edges,
        modules_payload=modules,
        commit_sha="a" * 40,
        short_sha="aaaaaaa",
    )

    assert result["available"] is True
    assert result["commit_match"] == "exact"
    assert result["provenance"] == {
        "source": "pytest-trace",
        "commit_sha": "aaaaaaa",
        "collected_at": "2027-01-01T12:00:00Z",
        "command_or_env": "pytest tests/",
    }

    by_edge = {(e["source"], e["target"], e["kind"]): e for e in result["edges"]}
    assert by_edge[("atl.a", "atl.b", "import")]["status"] == "static_and_observed"
    assert by_edge[("atl.a", "atl.b", "import")]["observed_count"] == 5
    assert by_edge[("atl.b", "atl.c", "import")]["status"] == "static_only_unobserved"
    assert by_edge[("atl.a.run", "atl.b.exec", "call")]["status"] == "static_only_unobserved"
    assert by_edge[("atl.a", "atl.dynamic_plugin", "import")]["status"] == "observed_only_unmatched"

    by_mod = {m["module"]: m for m in result["modules"]}
    assert by_mod["atl.a"]["status"] == "static_and_observed"
    assert by_mod["atl.a"]["observed_count"] == 10
    assert by_mod["atl.b"]["status"] == "static_only_unobserved"
    assert by_mod["atl.dynamic_plugin"]["status"] == "observed_only_unmatched"

    assert result["summary"] == {
        "static_edge_count": 3,
        "static_and_observed_count": 1,
        "static_only_unobserved_count": 2,
        "observed_only_count": 1,
        "observed_module_count": 2,
    }


@pytest.mark.parametrize(
    ("artifact_sha", "expected"),
    [
        ("a" * 40, "exact"),
        ("aaaaaaa", "exact"),
        ("bbbbbbb", "mismatch"),
        ("", "undeclared"),
    ],
)
def test_runtime_overlay_commit_match_classification(artifact_sha: str, expected: str) -> None:
    """Verify commit_match classifies exact, mismatch, and undeclared accurately."""
    edges, modules = _sample_edges_and_modules()
    artifact = json.dumps(
        {
            "schema_version": "1.0",
            "source": "trace",
            "commit_sha": artifact_sha,
            "collected_at": "2027-01-01T00:00:00Z",
            "command_or_env": "ci",
            "observed_modules": [],
            "observed_edges": [],
        }
    )
    result = analyze_runtime_overlay(
        runtime_overlay_text=artifact,
        edges_payload=edges,
        modules_payload=modules,
        commit_sha="a" * 40,
        short_sha="aaaaaaa",
    )
    assert result["commit_match"] == expected
