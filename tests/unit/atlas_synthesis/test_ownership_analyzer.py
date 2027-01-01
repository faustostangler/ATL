"""Unit tests for `atl.atlas_synthesis.domain.ownership_analyzer`."""

from typing import Any

from atl.atlas_synthesis.domain.metrics import TouchMetaEntry
from atl.atlas_synthesis.domain.ownership_analyzer import (
    OWNERSHIP_RULES_VERSION,
    analyze_commit_ownership,
    is_bot_author,
    is_squash_or_import_subject,
    parse_codeowners,
    parse_docstring_owners,
    parse_pyproject_maintainers,
    resolve_codeowners,
)


def test_codeowners_last_match_wins_and_line_numbers() -> None:
    """Verify CODEOWNERS parsing preserves 1-based lines and uses last-matching-pattern-wins."""
    text = "\n".join(
        [
            "# Comment line",
            "*.py @core",
            "",
            "src/billing/ @billing-dir",
            "src/billing/*.py @billing-py",
        ]
    )
    rules = parse_codeowners(text, ".github/CODEOWNERS")
    assert len(rules) == 3

    matched_root = resolve_codeowners(rules, "src/atl/core.py")
    assert matched_root is not None
    assert matched_root.owners == ("@core",)
    assert matched_root.line == 2
    assert matched_root.pattern == "*.py"

    matched_billing = resolve_codeowners(rules, "src/billing/invoice.py")
    assert matched_billing is not None
    assert matched_billing.owners == ("@billing-py",)
    assert matched_billing.line == 5
    assert matched_billing.pattern == "src/billing/*.py"


def test_codeowners_double_star_and_unassign_rule() -> None:
    """Verify `**` glob matching and empty-owner unassign rules."""
    text = "\n".join(
        [
            "src/**/*.py @all-py",
            "src/legacy/drop.py",
        ]
    )
    rules = parse_codeowners(text, "CODEOWNERS")
    nested = resolve_codeowners(rules, "src/a/b/c.py")
    assert nested is not None
    assert nested.owners == ("@all-py",)

    unassigned = resolve_codeowners(rules, "src/legacy/drop.py")
    assert unassigned is not None
    assert unassigned.owners == ()


def test_parse_pyproject_maintainers_keeps_manifest_separate() -> None:
    """Verify pyproject authors/maintainers extract as `pyproject_manifest` entries."""
    pyproject = """
[project]
name = "demo"
authors = [{ name = "Alice", email = "alice@example.com" }, { name = "Org" }]
maintainers = [{ name = "Bob" }]
"""
    entries = parse_pyproject_maintainers(pyproject)
    assert entries == [
        {
            "source_kind": "pyproject_manifest",
            "role": "author",
            "name": "Alice <alice@example.com>",
            "file": "pyproject.toml",
        },
        {
            "source_kind": "pyproject_manifest",
            "role": "author",
            "name": "Org",
            "file": "pyproject.toml",
        },
        {
            "source_kind": "pyproject_manifest",
            "role": "maintainer",
            "name": "Bob",
            "file": "pyproject.toml",
        },
    ]
    assert parse_pyproject_maintainers("[invalid toml") == []


def test_parse_docstring_owners_preserves_line_numbers() -> None:
    """Verify module docstring Owner/Owners/Maintainer/Maintainers parsing with 1-based lines."""
    source = '"""Billing module.\n\nOwner: @billing-team\nMaintainers: @alice, @bob\n"""\n'
    decls = parse_docstring_owners(source, "src/billing/__init__.py")
    assert decls == [
        {
            "source_kind": "docstring",
            "file": "src/billing/__init__.py",
            "line": 3,
            "pattern": "Owner:",
            "owners": ["@billing-team"],
        },
        {
            "source_kind": "docstring",
            "file": "src/billing/__init__.py",
            "line": 4,
            "pattern": "Maintainers:",
            "owners": ["@alice", "@bob"],
        },
    ]
    assert parse_docstring_owners("def broken(:", "src/bad.py") == []


def test_bot_and_squash_detection() -> None:
    """Verify bot author and squash/import subject classifiers."""
    assert is_bot_author("dependabot[bot]") is True
    assert is_bot_author("renovate-bot") is True
    assert is_bot_author("github-actions[bot]") is True
    assert is_bot_author("pre-commit-ci[bot]") is True
    assert is_bot_author("Alice Dev") is False

    assert is_squash_or_import_subject("chore: initial import from mono") is True
    assert is_squash_or_import_subject("squash: merge branch") is True
    assert is_squash_or_import_subject("feat: import history") is True
    assert is_squash_or_import_subject("chore: subtree pull") is True
    assert is_squash_or_import_subject("feat: add invoice calculator") is False


def test_analyze_commit_ownership_windows_precedence_and_caveats() -> None:
    """Verify full ownership map contract, CODEOWNERS precedence, windows, and caveats."""
    day = 86_400
    base_ts = 1_700_000_000
    current_ts = base_ts + 120 * day

    modules: list[dict[str, Any]] = [
        {
            "module_name": "app.billing",
            "repo_path": "src/app/billing/__init__.py",
            "context": "billing",
        },
        {
            "module_name": "app.billing.inv",
            "repo_path": "src/app/billing/inv.py",
            "context": "billing",
        },
        {"module_name": "app.core", "repo_path": "src/app/core.py", "context": "core"},
    ]
    contexts: list[dict[str, Any]] = [{"name": "billing"}, {"name": "core"}]
    sources_by_path: dict[str, str | None] = {
        "src/app/billing/__init__.py": '"""Billing package.\n\nOwner: @billing-doc\n"""\n',
        "src/app/billing/inv.py": "def total(): return 1\n",
        "src/app/core.py": "def run(): return 2\n",
    }
    codeowners_files: dict[str, str | None] = {
        "CODEOWNERS": None,
        ".github/CODEOWNERS": "*.py @fallback\nsrc/app/billing/*.py @billing-co\n",
        "docs/CODEOWNERS": "src/app/core.py @ignored-docs\n",
    }
    pyproject_text = '[project]\nname = "app"\nauthors = [{ name = "Pkg Org" }]\n'

    commit_history_meta: dict[str, dict[str, Any]] = {}
    billing_inv_touch: dict[str, TouchMetaEntry] = {}
    for idx in range(25):
        sha = f"{idx:040x}"
        ts = base_ts + (idx * 5) * day
        author = "dependabot[bot]" if idx == 0 else ("Alice" if idx % 2 == 0 else "Bob")
        subject = "initial import" if idx == 0 else f"feat: step {idx}"
        commit_history_meta[sha] = {
            "author": author,
            "subject": subject,
            "file_ts": ts,
            "short_sha": sha[:7],
            "index": idx,
        }
        billing_inv_touch[sha] = (idx, sha[:7], ts)

    result = analyze_commit_ownership(
        modules=modules,
        contexts=contexts,
        sources_by_path=sources_by_path,
        codeowners_files=codeowners_files,
        pyproject_text=pyproject_text,
        mod_touch_meta={"src/app/billing/inv.py": billing_inv_touch},
        ctx_touch_meta={"billing": billing_inv_touch},
        commit_history_meta=commit_history_meta,
        current_ts=current_ts,
    )

    assert result["rules_version"] == OWNERSHIP_RULES_VERSION
    assert result["codeowners_file"] == ".github/CODEOWNERS"
    assert result["codeowners_rule_count"] == 2
    assert len(result["package_maintainers"]) == 1
    assert result["package_maintainers"][0]["name"] == "Pkg Org"

    # Package maintainer must never be conflated with module declared ownership.
    inv_own = result["by_module"]["app.billing.inv"]
    assert inv_own["has_declared_owner"] is True
    assert inv_own["declared_owners"] == ["@billing-co"]
    assert "Pkg Org" not in inv_own["declared_owners"]
    assert inv_own["authorship_all"]["denominator"] == 25
    assert inv_own["authorship_recent_20"]["period_label"] == "Last 20 commits"
    assert inv_own["authorship_recent_20"]["denominator"] == 20
    assert inv_own["authorship_recent_90d"]["period_label"] == "Last 90 days"
    assert 0 < inv_own["authorship_recent_90d"]["denominator"] < 25
    assert inv_own["last_author"] == "Alice"
    assert any("bot" in c.lower() for c in inv_own["caveats"])
    assert any("squash or import" in c.lower() for c in inv_own["caveats"])

    # Context ownership includes module declaration counts.
    billing_ctx = result["by_context"]["billing"]
    assert billing_ctx["has_declared_owner"] is True
    assert "@billing-co" in billing_ctx["declared_owners"]
    assert "@billing-doc" in billing_ctx["declared_owners"]
    assert billing_ctx["declared_modules_count"] == 2
    assert billing_ctx["total_modules_count"] == 2

    # First present CODEOWNERS wins, so docs/CODEOWNERS is ignored.
    core_own = result["by_module"]["app.core"]
    assert core_own["declared_owners"] == ["@fallback"]

    assert result["summary"] == {
        "total_contexts": 2,
        "declared_contexts": 1,
        "undeclared_contexts": 1,
        "total_modules": 3,
        "declared_modules": 3,
        "undeclared_modules": 0,
        "distinct_commit_authors": 3,
        "bot_commit_count": 1,
        "squash_or_import_commit_count": 1,
    }
    assert result["caveats"] == [
        "Commit authorship reflects historical repository edits and does not establish "
        "declared ownership.",
        "No competence, availability, or intent is inferred from author concentration.",
        "No external code review or approval artifact was supplied.",
    ]
