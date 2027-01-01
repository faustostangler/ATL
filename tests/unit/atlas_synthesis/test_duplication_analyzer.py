"""Unit tests for `atl.atlas_synthesis.domain.duplication_analyzer`."""

from atl.atlas_synthesis.domain.duplication_analyzer import (
    CLONE_RULES_VERSION,
    DEFAULT_APPROX_THRESHOLD,
    DEFAULT_MIN_AST_NODES,
    DEFAULT_MIN_LINES,
    analyze_commit_duplication,
)

_EXACT_A = '''
def compute_alpha(items):
    """First docstring."""
    total = 0
    for item in items:
        if item > 0:
            total += item * 2
        else:
            total += 1
    return total
'''.strip()

_EXACT_B = '''
def compute_beta(items):
    """Completely different docstring."""
    total = 0
    for item in items:
        if item > 0:
            total += item * 2
        else:
            total += 1
    return total
'''.strip()

_RENAMED_C = '''
def aggregate_gamma(values):
    """Renamed variables and literal values."""
    acc = 10
    for val in values:
        if val > 5:
            acc += val * 3
        else:
            acc += 7
    return acc
'''.strip()


def test_duplication_analyzer_detects_exact_and_renamed_with_tags() -> None:
    """Verify exact AST clones, alpha-renamed clones, exclusion tags, and module rollups."""
    modules = [
        {
            "module_name": "app.a",
            "context": "core",
            "repo_path": "src/app/a.py",
            "layer": "domain",
            "is_generated": False,
        },
        {
            "module_name": "app.b",
            "context": "billing",
            "repo_path": "src/app/adapters/b.py",
            "layer": "infrastructure",
            "is_generated": False,
        },
        {
            "module_name": "tests.test_c",
            "context": "tests",
            "repo_path": "tests/test_c.py",
            "layer": "module",
            "is_generated": False,
        },
        {
            "module_name": "app.web",
            "context": "web",
            "repo_path": "src/app/web.js",
            "layer": "module",
            "is_generated": False,
        },
    ]
    sources_by_path: dict[str, str | None] = {
        "src/app/a.py": _EXACT_A,
        "src/app/adapters/b.py": _EXACT_B,
        "tests/test_c.py": _RENAMED_C,
    }

    result = analyze_commit_duplication(modules=modules, sources_by_path=sources_by_path)
    dup_map = result["duplication_map"]

    assert dup_map["rules_version"] == CLONE_RULES_VERSION
    assert dup_map["thresholds"] == {
        "min_lines": DEFAULT_MIN_LINES,
        "min_ast_nodes": DEFAULT_MIN_AST_NODES,
        "approx_similarity_threshold": DEFAULT_APPROX_THRESHOLD,
    }
    assert len(dup_map["normalization_rules"]) == 3

    kinds = {g["clone_kind"] for g in dup_map["groups"]}
    assert "exact" in kinds
    assert "renamed_identifiers" in kinds

    exact_group = next(g for g in dup_map["groups"] if g["clone_kind"] == "exact")
    assert exact_group["normalization_rule"] == "ast_exact_no_docstring"
    assert exact_group["similarity"] == 1.0
    assert exact_group["contexts"] == ["billing", "core"]
    assert exact_group["exclusion_tags"] == ["adapter"]
    assert len(exact_group["occurrences"]) == 2
    assert "compute_alpha" in exact_group["occurrences"][0]["snippet"]

    renamed_group = next(g for g in dup_map["groups"] if g["clone_kind"] == "renamed_identifiers")
    assert renamed_group["normalization_rule"] == "ast_alpha_renamed_literals_typed"
    assert "test" in renamed_group["exclusion_tags"]

    summary = dup_map["summary"]
    assert summary["analyzed_modules"] == 3
    assert summary["unsupported_language_modules"] == 1
    assert summary["candidate_units"] == 3
    assert summary["exact_groups"] == 1
    assert summary["renamed_groups"] == 1
    assert summary["excluded_tag_counts"]["adapter"] >= 1
    assert summary["excluded_tag_counts"]["test"] >= 1

    rollups = result["module_summaries"]
    assert rollups["app.a"]["group_count"] == 2
    assert rollups["app.web"] == {"group_count": 0, "occurrence_count": 0, "max_lines": 0}
    assert dup_map["caveats"] == [
        "Structural duplication is an AST fact and never an automatic defect label.",
        "Semantic similarity without structural AST similarity is not detected.",
        "Threshold and normalization rule choices directly affect reported clone groups.",
    ]


def test_duplication_analyzer_detects_structural_approx_clone() -> None:
    """Verify AST node 3-gram Jaccard detects near-identical structural clones."""
    fn_a = """
def validate_order(order):
    errors = []
    if order is None:
        errors.append("missing")
        return errors
    if order.total < 0:
        errors.append("negative")
    if order.count <= 0:
        errors.append("empty")
    if not order.customer:
        errors.append("customer")
    if not order.currency:
        errors.append("currency")
    return errors
""".strip()
    fn_b = """
def validate_invoice(invoice):
    issues = []
    if invoice is None:
        issues.append("missing")
        return issues
    if invoice.amount < 0:
        issues.append("negative")
    if invoice.lines <= 0:
        issues.append("empty")
    if not invoice.buyer:
        issues.append("buyer")
    if not invoice.unit:
        issues.append("unit")
    if invoice.expired:
        issues.append("expired")
    return issues
""".strip()
    modules = [
        {"module_name": "app.a", "context": "a", "repo_path": "src/a.py", "layer": "domain"},
        {"module_name": "app.b", "context": "b", "repo_path": "src/b.py", "layer": "domain"},
    ]
    result = analyze_commit_duplication(
        modules=modules,
        sources_by_path={"src/a.py": fn_a, "src/b.py": fn_b},
    )
    groups = result["duplication_map"]["groups"]
    assert len(groups) == 1
    assert groups[0]["clone_kind"] == "structural_approx"
    assert groups[0]["normalization_rule"] == "ast_node_3gram_jaccard>=0.85"
    assert groups[0]["similarity"] >= 0.85


def test_duplication_analyzer_ignores_small_functions_and_syntax_errors() -> None:
    """Verify short functions below thresholds and unparseable files are skipped cleanly."""
    modules = [
        {
            "module_name": "app.small",
            "context": "a",
            "repo_path": "src/small.py",
            "layer": "domain",
        },
        {"module_name": "app.bad", "context": "a", "repo_path": "src/bad.py", "layer": "domain"},
    ]
    sources_by_path: dict[str, str | None] = {
        "src/small.py": "def f(x):\n    return x + 1\n",
        "src/bad.py": "def broken(:\n",
    }
    result = analyze_commit_duplication(modules=modules, sources_by_path=sources_by_path)
    assert result["duplication_map"]["groups"] == []
    assert result["duplication_map"]["summary"]["candidate_units"] == 0
