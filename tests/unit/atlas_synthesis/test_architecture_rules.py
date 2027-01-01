"""Unit tests for `atl.atlas_synthesis.domain.architecture_rules`."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.architecture_rules import (
    ArchitectureRuleSet,
    evaluate_architecture_rules,
    parse_architecture_rules,
)


def _edge(
    source: str,
    target: str,
    *,
    weight: int = 1,
    evidences: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a minimal edge dictionary for rule evaluation tests."""
    return {
        "source": source,
        "target": target,
        "weight": weight,
        "evidences": evidences if evidences is not None else [],
    }


def test_parse_absent_sources_returns_unavailable_ruleset() -> None:
    """Absent rule files yield an unavailable, error-free rule set."""
    ruleset = parse_architecture_rules(None, None)

    assert isinstance(ruleset, ArchitectureRuleSet)
    assert ruleset.available is False
    assert ruleset.sources == ()
    assert ruleset.rules == ()
    assert ruleset.parse_errors == ()


def test_parse_pyproject_importlinter_contracts() -> None:
    """Parses forbidden, independence, and layers contracts via stdlib tomllib."""
    pyproject = """
[tool.importlinter]
root_package = "atl"

[[tool.importlinter.contracts]]
name = "Domain excludes presentation"
type = "forbidden"
source_modules = ["atl.billing.domain"]
forbidden_modules = ["atl.presentation"]

[[tool.importlinter.contracts]]
name = "Contexts independent"
type = "independence"
modules = ["atl.alpha", "atl.beta"]

[[tool.importlinter.contracts]]
name = "Hexagonal layers"
type = "layers"
layers = ["infrastructure", "application", "domain"]
containers = ["atl.billing"]
"""
    ruleset = parse_architecture_rules(pyproject, None)

    assert ruleset.available is True
    assert ruleset.sources == ("pyproject.toml",)
    assert ruleset.parse_errors == ()

    forbidden_pairs = {(r.source, r.target) for r in ruleset.rules if r.rule_type == "forbidden"}
    allowed_pairs = {(r.source, r.target) for r in ruleset.rules if r.rule_type == "allowed"}

    assert ("atl.billing.domain", "atl.presentation") in forbidden_pairs
    assert ("atl.alpha", "atl.beta") in forbidden_pairs
    assert ("atl.beta", "atl.alpha") in forbidden_pairs
    assert ("atl.billing.domain", "atl.billing.application") in forbidden_pairs
    assert ("atl.billing.domain", "atl.billing.infrastructure") in forbidden_pairs
    assert ("atl.billing.application", "atl.billing.infrastructure") in forbidden_pairs
    assert ("atl.billing.infrastructure", "atl.billing.application") in allowed_pairs
    assert ("atl.billing.infrastructure", "atl.billing.domain") in allowed_pairs
    assert ("atl.billing.application", "atl.billing.domain") in allowed_pairs


def test_parse_atl_rules_json_all_sections() -> None:
    """Parses forbidden, allowed, expected, layers, and independence from .atl-rules.json."""
    raw = json.dumps(
        {
            "forbidden": [{"source": "api", "target": "infra", "name": "No direct infra"}],
            "allowed": [{"source": "api", "target": "core", "name": "API calls core"}],
            "expected": [{"source": "app", "target": "domain", "name": "App uses domain"}],
            "independence": [{"modules": ["ctx_a", "ctx_b"], "name": "Indep"}],
            "layers": [{"layers": ["ui", "service", "repo"], "name": "UI layers"}],
        }
    )

    ruleset = parse_architecture_rules(None, raw)

    assert ruleset.available is True
    assert ruleset.sources == (".atl-rules.json",)
    assert ruleset.parse_errors == ()
    assert any(
        r.rule_type == "forbidden" and r.source == "api" and r.target == "infra"
        for r in ruleset.rules
    )
    assert any(
        r.rule_type == "allowed" and r.source == "api" and r.target == "core" for r in ruleset.rules
    )
    assert any(
        r.rule_type == "expected" and r.source == "app" and r.target == "domain"
        for r in ruleset.rules
    )
    assert any(
        r.rule_type == "forbidden" and r.source == "ctx_a" and r.target == "ctx_b"
        for r in ruleset.rules
    )
    assert any(
        r.rule_type == "forbidden" and r.source == "repo" and r.target == "ui"
        for r in ruleset.rules
    )


def test_parse_malformed_toml_and_json_records_parse_errors() -> None:
    """Malformed TOML or JSON never raises and reports explicit parse_errors."""
    ruleset = parse_architecture_rules("[tool.importlinter\nnot valid", "{broken json")

    assert ruleset.parse_errors
    assert len(ruleset.parse_errors) == 2
    assert ruleset.rules == ()


def test_evaluate_architecture_rules_classifies_five_states() -> None:
    """Classifies allowed, forbidden, expected_present, expected_missing, and undeclared."""
    atl_rules = json.dumps(
        {
            "forbidden": [
                {"source": "atl.domain", "target": "atl.infra", "name": "Domain forbids infra"}
            ],
            "allowed": [{"source": "atl.api", "target": "atl.domain", "name": "API uses domain"}],
            "expected": [
                {"source": "atl.app", "target": "atl.domain", "name": "App uses domain"},
                {"source": "atl.app", "target": "atl.ports", "name": "App uses ports"},
            ],
        }
    )
    ruleset = parse_architecture_rules(None, atl_rules)

    evidence = [
        {
            "source_module": "atl.domain.model",
            "source_path": "src/atl/domain/model.py",
            "target_module": "atl.infra.db",
            "target_path": "src/atl/infra/db.py",
            "symbols": ["connect"],
            "lineno": 12,
            "kind": "import",
            "resolution": "resolved",
        }
    ]
    modules_payload = [
        {"id": "mod:atl.domain.model", "module_name": "atl.domain.model", "context": "domain"},
        {"id": "mod:atl.infra.db", "module_name": "atl.infra.db", "context": "infra"},
        {"id": "mod:atl.api.routes", "module_name": "atl.api.routes", "context": "api"},
        {"id": "mod:atl.app.service", "module_name": "atl.app.service", "context": "app"},
        {"id": "mod:atl.utils.text", "module_name": "atl.utils.text", "context": "utils"},
    ]
    contexts_payload = [
        {"id": f"ctx:{name}", "name": name} for name in ("domain", "infra", "api", "app", "utils")
    ]
    edges_payload = {
        "context_deps": [
            _edge("ctx:domain", "ctx:infra", evidences=evidence),
            _edge("ctx:api", "ctx:domain"),
            _edge("ctx:app", "ctx:domain"),
            _edge("ctx:api", "ctx:utils"),
        ],
        "module_deps": [
            _edge("mod:atl.domain.model", "mod:atl.infra.db", evidences=evidence),
        ],
    }

    report = evaluate_architecture_rules(ruleset, contexts_payload, modules_payload, edges_payload)

    assert report["available"] is True
    assert report["summary"]["forbidden"] == 2
    assert report["summary"]["allowed"] == 1
    assert report["summary"]["expected_present"] == 1
    assert report["summary"]["expected_missing"] == 1
    assert report["summary"]["undeclared"] == 1

    assert len(report["violations"]) == 2
    ctx_violation = next(v for v in report["violations"] if v["scope"] == "context")
    assert ctx_violation["rule_name"] == "Domain forbids infra"
    assert ctx_violation["rule_source"] == ".atl-rules.json"
    assert ctx_violation["evidences"] == evidence

    assert len(report["missing_expected"]) == 1
    assert report["missing_expected"][0]["source"] == "atl.app"
    assert report["missing_expected"][0]["target"] == "atl.ports"
    assert report["missing_expected"][0]["rule_name"] == "App uses ports"

    assert "utils" in report["undeclared_contexts"]
    undeclared_edges = [e for e in report["edges"] if e["state"] == "undeclared"]
    assert len(undeclared_edges) == 1
    assert undeclared_edges[0]["label"] == "No rule declared"


def test_evaluate_without_rules_never_marks_edges_compliant() -> None:
    """When no rule file is declared, every actual edge is classified undeclared."""
    ruleset = parse_architecture_rules(None, None)
    edges_payload = {
        "context_deps": [_edge("ctx:a", "ctx:b")],
        "module_deps": [_edge("mod:a.one", "mod:b.two")],
    }
    report = evaluate_architecture_rules(
        ruleset,
        [{"id": "ctx:a", "name": "a"}, {"id": "ctx:b", "name": "b"}],
        [
            {"id": "mod:a.one", "module_name": "a.one", "context": "a"},
            {"id": "mod:b.two", "module_name": "b.two", "context": "b"},
        ],
        edges_payload,
    )

    assert report["available"] is False
    assert report["summary"]["allowed"] == 0
    assert report["summary"]["forbidden"] == 0
    assert report["summary"]["undeclared"] == 2
