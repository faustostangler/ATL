"""Intended vs Actual architecture rules parser and evaluator.

Responsibility:
    Parse declared architectural contracts from `pyproject.toml` Import Linter
    tables and `.atl-rules.json`, then classify observed dependency edges into
    `allowed`, `forbidden`, `expected_present`, `expected_missing`, or
    `undeclared` without inferring missing intent.

Key dependencies:
    Standard library only (`dataclasses`, `json`, `tomllib`, `typing`).

Public exports:
    `ArchitectureRule`, `ArchitectureRuleSet`, `parse_architecture_rules`,
    `evaluate_architecture_rules`.

Import side effects:
    None.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ArchitectureRule:
    """Single directional architecture rule extracted from configuration.

    Object invariant:
        `source`, `target`, `rule_name`, `rule_type`, and `rule_source` are
        non-empty strings. `rule_type` is one of `"forbidden"`, `"allowed"`, or
        `"expected"`.

    Attributes:
        source: Source module or context selector.
        target: Target module or context selector.
        rule_name: Human-readable contract or rule name.
        rule_type: Rule classification (`"forbidden"`, `"allowed"`, `"expected"`).
        rule_source: Origin file path (`"pyproject.toml"` or `".atl-rules.json"`).
    """

    source: str
    target: str
    rule_name: str
    rule_type: str
    rule_source: str


@dataclass(frozen=True, slots=True)
class ArchitectureRuleSet:
    """Parsed collection of architectural rules and diagnostic errors.

    Object invariant:
        Malformed sources record explicit entries in `parse_errors` instead of
        raising exceptions during synthesis.

    Attributes:
        rules: Tuple of normalized `ArchitectureRule` records.
        sources: Tuple of rule source filenames that parsed without syntax error.
        parse_errors: Tuple of human-readable parse error messages.
    """

    rules: tuple[ArchitectureRule, ...]
    sources: tuple[str, ...]
    parse_errors: tuple[str, ...]

    @property
    def available(self) -> bool:
        """Return whether at least one rule or valid rule source is present."""
        return bool(self.rules) or bool(self.sources)


def _expand_layer_rules(
    *,
    layers: Sequence[Any],
    containers: Sequence[Any],
    rule_name: str,
    rule_source: str,
) -> list[ArchitectureRule]:
    """Expand top-to-bottom layer declarations into forbidden and allowed pairs."""
    cleaned_layers = [item.strip() for item in layers if isinstance(item, str) and item.strip()]
    if len(cleaned_layers) < 2:
        return []

    prefixes = [item.strip() for item in containers if isinstance(item, str) and item.strip()] or [
        ""
    ]
    expanded: list[ArchitectureRule] = []

    # Emit forbidden lower->higher and allowed higher->lower rules per container.
    for prefix in prefixes:
        qualified = [f"{prefix}.{layer}" if prefix else layer for layer in cleaned_layers]
        for high_idx in range(len(qualified)):
            for low_idx in range(high_idx + 1, len(qualified)):
                higher = qualified[high_idx]
                lower = qualified[low_idx]
                expanded.append(
                    ArchitectureRule(
                        source=lower,
                        target=higher,
                        rule_name=rule_name,
                        rule_type="forbidden",
                        rule_source=rule_source,
                    )
                )
                expanded.append(
                    ArchitectureRule(
                        source=higher,
                        target=lower,
                        rule_name=rule_name,
                        rule_type="allowed",
                        rule_source=rule_source,
                    )
                )
    return expanded


def _expand_independence_rules(
    *,
    modules: Sequence[Any],
    rule_name: str,
    rule_source: str,
) -> list[ArchitectureRule]:
    """Expand an independence contract into ordered forbidden module pairs."""
    cleaned = [item.strip() for item in modules if isinstance(item, str) and item.strip()]
    expanded: list[ArchitectureRule] = []
    for src in cleaned:
        for dst in cleaned:
            if src != dst:
                expanded.append(
                    ArchitectureRule(
                        source=src,
                        target=dst,
                        rule_name=rule_name,
                        rule_type="forbidden",
                        rule_source=rule_source,
                    )
                )
    return expanded


def _parse_pyproject_rules(
    pyproject_text: str,
) -> tuple[list[ArchitectureRule], bool, list[str]]:
    """Parse `[[tool.importlinter.contracts]]` entries from `pyproject.toml` text."""
    try:
        data = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError as exc:
        return [], False, [f"pyproject.toml: {exc}"]

    tool_section = data.get("tool")
    if not isinstance(tool_section, dict):
        return [], False, []
    importlinter = tool_section.get("importlinter")
    if not isinstance(importlinter, dict):
        return [], False, []
    contracts = importlinter.get("contracts")
    if not isinstance(contracts, list):
        return [], False, []

    rules: list[ArchitectureRule] = []

    # Translate supported Import Linter contract types into normalized rules.
    for idx, contract in enumerate(contracts):
        if not isinstance(contract, dict):
            continue
        contract_type = str(contract.get("type", "")).strip()
        name = str(contract.get("name", f"contract-{idx}")).strip() or f"contract-{idx}"
        if contract_type == "forbidden":
            sources = contract.get("source_modules", [])
            targets = contract.get("forbidden_modules", [])
            if isinstance(sources, list) and isinstance(targets, list):
                for src in sources:
                    for dst in targets:
                        if isinstance(src, str) and isinstance(dst, str) and src and dst:
                            rules.append(
                                ArchitectureRule(
                                    source=src.strip(),
                                    target=dst.strip(),
                                    rule_name=name,
                                    rule_type="forbidden",
                                    rule_source="pyproject.toml",
                                )
                            )
        elif contract_type == "independence":
            modules = contract.get("modules", [])
            if isinstance(modules, list):
                rules.extend(
                    _expand_independence_rules(
                        modules=modules,
                        rule_name=name,
                        rule_source="pyproject.toml",
                    )
                )
        elif contract_type == "layers":
            layers = contract.get("layers", [])
            containers = contract.get("containers", [])
            if isinstance(layers, list):
                rules.extend(
                    _expand_layer_rules(
                        layers=layers,
                        containers=containers if isinstance(containers, list) else [],
                        rule_name=name,
                        rule_source="pyproject.toml",
                    )
                )

    return rules, True, []


def _parse_pair_section(
    raw_items: Any,
    *,
    rule_type: str,
    default_name: str,
) -> list[ArchitectureRule]:
    """Parse list of `{source, target, name}` dictionaries from `.atl-rules.json`."""
    if not isinstance(raw_items, list):
        return []
    rules: list[ArchitectureRule] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        raw_src = item.get("source") or item.get("from")
        raw_dst = item.get("target") or item.get("to")
        if not isinstance(raw_src, str) or not isinstance(raw_dst, str):
            continue
        src = raw_src.strip()
        dst = raw_dst.strip()
        if not src or not dst:
            continue
        raw_name = item.get("name")
        name = (
            raw_name.strip()
            if isinstance(raw_name, str) and raw_name.strip()
            else f"{default_name}-{idx}"
        )
        rules.append(
            ArchitectureRule(
                source=src,
                target=dst,
                rule_name=name,
                rule_type=rule_type,
                rule_source=".atl-rules.json",
            )
        )
    return rules


def _parse_atl_rules_json(
    atl_rules_text: str,
) -> tuple[list[ArchitectureRule], bool, list[str]]:
    """Parse declarative architecture rules from `.atl-rules.json` text."""
    try:
        data = json.loads(atl_rules_text)
    except json.JSONDecodeError as exc:
        return [], False, [f".atl-rules.json: {exc}"]

    if not isinstance(data, dict):
        return [], False, [".atl-rules.json: root value must be a JSON object"]

    rules: list[ArchitectureRule] = []

    # Collect explicit directional pair sections.
    rules.extend(
        _parse_pair_section(data.get("forbidden"), rule_type="forbidden", default_name="forbidden")
    )
    rules.extend(
        _parse_pair_section(data.get("allowed"), rule_type="allowed", default_name="allowed")
    )
    rules.extend(
        _parse_pair_section(data.get("expected"), rule_type="expected", default_name="expected")
    )

    # Expand optional independence declarations.
    independence = data.get("independence")
    if isinstance(independence, list):
        for idx, item in enumerate(independence):
            if isinstance(item, dict) and isinstance(item.get("modules"), list):
                name = str(item.get("name", f"independence-{idx}")).strip() or f"independence-{idx}"
                rules.extend(
                    _expand_independence_rules(
                        modules=item["modules"],
                        rule_name=name,
                        rule_source=".atl-rules.json",
                    )
                )

    # Expand optional layers declarations.
    layers_section = data.get("layers")
    if isinstance(layers_section, list):
        for idx, item in enumerate(layers_section):
            if isinstance(item, dict) and isinstance(item.get("layers"), list):
                name = str(item.get("name", f"layers-{idx}")).strip() or f"layers-{idx}"
                containers = item.get("containers", [])
                rules.extend(
                    _expand_layer_rules(
                        layers=item["layers"],
                        containers=containers if isinstance(containers, list) else [],
                        rule_name=name,
                        rule_source=".atl-rules.json",
                    )
                )

    return rules, True, []


def parse_architecture_rules(
    pyproject_text: str | None,
    atl_rules_text: str | None,
) -> ArchitectureRuleSet:
    """Parse architectural rules from `pyproject.toml` and `.atl-rules.json`.

    Args:
        pyproject_text: Optional raw contents of `pyproject.toml`.
        atl_rules_text: Optional raw contents of `.atl-rules.json`.

    Returns:
        `ArchitectureRuleSet` containing normalized rules, active source names,
        and any non-fatal parse errors.
    """
    rules: list[ArchitectureRule] = []
    sources: list[str] = []
    parse_errors: list[str] = []

    if pyproject_text is not None:
        parsed_rules, has_source, errors = _parse_pyproject_rules(pyproject_text)
        rules.extend(parsed_rules)
        if has_source:
            sources.append("pyproject.toml")
        parse_errors.extend(errors)

    if atl_rules_text is not None:
        parsed_rules, has_source, errors = _parse_atl_rules_json(atl_rules_text)
        rules.extend(parsed_rules)
        if has_source:
            sources.append(".atl-rules.json")
        parse_errors.extend(errors)

    return ArchitectureRuleSet(
        rules=tuple(rules),
        sources=tuple(sources),
        parse_errors=tuple(parse_errors),
    )


def _strip_node_prefix(node_id: str) -> str:
    """Strip canonical `ctx:` or `mod:` prefix from an edge endpoint ID."""
    if node_id.startswith("ctx:"):
        return node_id[4:]
    if node_id.startswith("mod:"):
        return node_id[4:]
    return node_id


def _selector_matches_module(candidate: str, selector: str) -> bool:
    """Return True when dotted module name matches selector exactly or as prefix."""
    return candidate == selector or candidate.startswith(f"{selector}.")


def _selector_matches_context(
    context_name: str,
    selector: str,
    context_modules: dict[str, set[str]],
) -> bool:
    """Return True when a context name or any owned module matches selector."""
    if context_name == selector or context_name.startswith(f"{selector}."):
        return True
    owned = context_modules.get(context_name, set())
    return any(_selector_matches_module(mod_name, selector) for mod_name in owned)


def _edge_matches_rule(
    *,
    source: str,
    target: str,
    scope: str,
    rule: ArchitectureRule,
    context_modules: dict[str, set[str]],
) -> bool:
    """Check whether a single context or module edge matches a rule pair."""
    if scope == "context":
        return _selector_matches_context(
            source, rule.source, context_modules
        ) and _selector_matches_context(target, rule.target, context_modules)
    return _selector_matches_module(source, rule.source) and _selector_matches_module(
        target, rule.target
    )


def evaluate_architecture_rules(
    rule_set: ArchitectureRuleSet,
    contexts_payload: Sequence[dict[str, Any]],
    modules_payload: Sequence[dict[str, Any]],
    edges_payload: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate observed context and module edges against declared rules.

    Args:
        rule_set: Parsed `ArchitectureRuleSet` from repository configuration.
        contexts_payload: Serialized context dictionaries from the snapshot.
        modules_payload: Serialized module dictionaries from the snapshot.
        edges_payload: Edge payload containing `context_deps` and `module_deps`.

    Returns:
        Dictionary summarizing edge classifications, violations, missing
        expected dependencies, undeclared contexts, and summary counts.
    """

    # Build context-to-module ownership map for dotted selector matching.
    context_modules: dict[str, set[str]] = {
        str(ctx.get("name", "")): set() for ctx in contexts_payload if ctx.get("name")
    }
    for mod in modules_payload:
        ctx_name = str(mod.get("context", ""))
        mod_name = str(mod.get("module_name", ""))
        if ctx_name and mod_name:
            context_modules.setdefault(ctx_name, set()).add(mod_name)

    summary = {
        "allowed": 0,
        "forbidden": 0,
        "expected_present": 0,
        "expected_missing": 0,
        "undeclared": 0,
    }
    evaluated_edges: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    undeclared_contexts: set[str] = set()
    matched_expected_indices: set[int] = set()

    expected_rules = [
        (idx, rule) for idx, rule in enumerate(rule_set.rules) if rule.rule_type == "expected"
    ]

    # Classify every edge with strict precedence: forbidden > expected > allowed > undeclared.
    for scope, key in (("context", "context_deps"), ("module", "module_deps")):
        raw_edges = edges_payload.get(key, [])
        if not isinstance(raw_edges, list):
            continue
        for edge in raw_edges:
            if not isinstance(edge, dict):
                continue
            raw_src = str(edge.get("source", ""))
            raw_dst = str(edge.get("target", ""))
            src = _strip_node_prefix(raw_src)
            dst = _strip_node_prefix(raw_dst)
            weight = int(edge.get("weight", 1))
            evidences = edge.get("evidences", [])

            matched_forbidden = [
                r
                for r in rule_set.rules
                if r.rule_type == "forbidden"
                and _edge_matches_rule(
                    source=src,
                    target=dst,
                    scope=scope,
                    rule=r,
                    context_modules=context_modules,
                )
            ]
            matched_expected = [
                (idx, r)
                for idx, r in expected_rules
                if _edge_matches_rule(
                    source=src,
                    target=dst,
                    scope=scope,
                    rule=r,
                    context_modules=context_modules,
                )
            ]
            matched_allowed = [
                r
                for r in rule_set.rules
                if r.rule_type == "allowed"
                and _edge_matches_rule(
                    source=src,
                    target=dst,
                    scope=scope,
                    rule=r,
                    context_modules=context_modules,
                )
            ]

            for exp_idx, _exp_rule in matched_expected:
                matched_expected_indices.add(exp_idx)

            if matched_forbidden:
                state = "forbidden"
                primary = matched_forbidden[0]
                label = primary.rule_name
                violations.append(
                    {
                        "source": raw_src,
                        "target": raw_dst,
                        "scope": scope,
                        "rule_name": primary.rule_name,
                        "rule_type": primary.rule_type,
                        "rule_source": primary.rule_source,
                        "weight": weight,
                        "evidences": evidences if isinstance(evidences, list) else [],
                    }
                )
            elif matched_expected:
                state = "expected_present"
                label = matched_expected[0][1].rule_name
            elif matched_allowed:
                state = "allowed"
                label = matched_allowed[0].rule_name
            else:
                state = "undeclared"
                label = "No rule declared"
                if scope == "context":
                    undeclared_contexts.add(src)
                    undeclared_contexts.add(dst)

            summary[state] += 1
            evaluated_edges.append(
                {
                    "source": raw_src,
                    "target": raw_dst,
                    "scope": scope,
                    "state": state,
                    "label": label,
                    "weight": weight,
                }
            )

    # Report declared expected rules that had zero matching actual edges.
    missing_expected: list[dict[str, str]] = []
    for idx, rule in expected_rules:
        if idx in matched_expected_indices:
            continue
        scope = "module" if ("." in rule.source or "." in rule.target) else "context"
        missing_expected.append(
            {
                "source": rule.source,
                "target": rule.target,
                "scope": scope,
                "rule_name": rule.rule_name,
                "rule_source": rule.rule_source,
            }
        )
        summary["expected_missing"] += 1

    return {
        "available": rule_set.available,
        "sources": list(rule_set.sources),
        "parse_errors": list(rule_set.parse_errors),
        "rule_count": len(rule_set.rules),
        "edges": evaluated_edges,
        "violations": violations,
        "missing_expected": missing_expected,
        "undeclared_contexts": sorted(undeclared_contexts),
        "summary": summary,
    }


__all__: list[str] = [
    "ArchitectureRule",
    "ArchitectureRuleSet",
    "evaluate_architecture_rules",
    "parse_architecture_rules",
]
