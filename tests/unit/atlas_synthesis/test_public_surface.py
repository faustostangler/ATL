"""Unit tests for `atl.atlas_synthesis.domain.public_surface` (`N5`)."""

from __future__ import annotations

import pytest

from atl.atlas_synthesis.domain.public_surface import (
    COMPAT_RULES,
    COMPAT_RULES_VERSION,
    diff_public_surfaces,
    empty_public_surface_diff,
    extract_public_surface,
)


def test_compat_rules_catalog_contains_ps001_through_ps010() -> None:
    """Verify COMPAT_RULES_VERSION is 1.0.0 and catalog defines PS001..PS010."""
    assert COMPAT_RULES_VERSION == "1.0.0"
    expected = {f"PS{idx:03d}" for idx in range(1, 11)}
    assert set(COMPAT_RULES.keys()) == expected


def test_extract_public_surface_extracts_all_exports_signatures_dtos_enums_cli_and_scripts() -> (
    None
):
    """Verify deterministic extraction across __all__, exports, DTOs, enums, CLI, and scripts."""
    pyproject = """
[project]
name = "demo"
version = "1.2.3"

[project.scripts]
demo-cli = "demo.cli:main"
"""
    sources = {
        "src/demo/__init__.py": (
            '__all__ = ["fetch", "UserDTO", "Status", "API_VERSION"]\n'
            "from demo.client import fetch\n"
            "from demo.models import Status, UserDTO\n"
            'API_VERSION: str = "v1"\n'
            "_INTERNAL = 42\n"
        ),
        "src/demo/client.py": (
            "def fetch(url: str, timeout: int = 30, *, strict: bool = False) -> str:\n"
            "    return url\n\n"
            "def _private_helper() -> None:\n"
            "    pass\n"
        ),
        "src/demo/models.py": (
            "from dataclasses import dataclass\n"
            "from enum import StrEnum\n\n"
            "@dataclass\n"
            "class UserDTO:\n"
            "    id: int\n"
            '    name: str = "anon"\n'
            "    _secret: str = ''\n\n"
            "class Status(StrEnum):\n"
            '    ACTIVE = "active"\n'
            '    INACTIVE = "inactive"\n'
        ),
        "src/demo/cli.py": (
            "import typer\n"
            "app = typer.Typer()\n\n"
            '@app.command("run-job")\n'
            "def run_job(target: str, dry_run: bool = False) -> None:\n"
            "    pass\n"
        ),
    }
    modules = [
        {"module_name": "demo", "repo_path": "src/demo/__init__.py"},
        {"module_name": "demo.client", "repo_path": "src/demo/client.py"},
        {"module_name": "demo.models", "repo_path": "src/demo/models.py"},
        {"module_name": "demo.cli", "repo_path": "src/demo/cli.py"},
    ]

    surface = extract_public_surface(modules, sources, pyproject_text=pyproject)

    assert surface["compat_rules_version"] == "1.0.0"
    assert surface["versioning_policy_declared"] is True
    assert surface["version_declared"] == "1.2.3"
    assert surface["diagnostics"] == []

    by_id = {sym["id"]: sym for sym in surface["symbols"]}
    assert "script:demo-cli" in by_id
    script = by_id["script:demo-cli"]
    assert script["kind"] == "project_script"
    assert script["export_source"] == "project.scripts"
    assert script["path"] == "pyproject.toml"
    assert script["lineno"] > 0

    assert "fn:demo.client.fetch" in by_id
    fetch = by_id["fn:demo.client.fetch"]
    assert fetch["export_source"] == "module_public"
    assert fetch["returns"] == "str"
    assert fetch["params"] == [
        {
            "name": "url",
            "annotation": "str",
            "has_default": False,
            "default_preview": None,
            "kind": "positional_or_keyword",
        },
        {
            "name": "timeout",
            "annotation": "int",
            "has_default": True,
            "default_preview": "30",
            "kind": "positional_or_keyword",
        },
        {
            "name": "strict",
            "annotation": "bool",
            "has_default": True,
            "default_preview": "False",
            "kind": "keyword_only",
        },
    ]
    assert "fn:demo.client._private_helper" not in by_id
    assert "const:demo._INTERNAL" not in by_id

    dto = by_id["cls:demo.models.UserDTO"]
    assert dto["kind"] == "dto"
    assert [f["name"] for f in dto["fields"]] == ["id", "name"]
    assert dto["fields"][0]["has_default"] is False
    assert dto["fields"][1]["default_preview"] == "'anon'"

    enum_sym = by_id["cls:demo.models.Status"]
    assert enum_sym["kind"] == "enum"
    assert enum_sym["enum_members"] == [
        {"name": "ACTIVE", "value": "'active'"},
        {"name": "INACTIVE", "value": "'inactive'"},
    ]

    cli_sym = by_id["cli:demo.cli.run-job"]
    assert cli_sym["kind"] == "cli_command"
    assert cli_sym["export_source"] == "cli_command"
    assert cli_sym["path"] == "src/demo/cli.py"
    assert cli_sym["lineno"] == 5

    # Re-exported symbol in __init__.py __all__ appears as package export.
    assert any(
        s["name"] == "fetch" and s["export_source"] == "__all__" and s["module"] == "demo"
        for s in surface["symbols"]
    )


def test_extract_public_surface_flags_dynamic_all_and_missing_version() -> None:
    """Verify dynamic __all__ emits diagnostic and missing version sets policy False."""
    modules = [{"module_name": "pkg", "repo_path": "src/pkg/__init__.py"}]
    sources = {
        "src/pkg/__init__.py": (
            'BASE = ["a"]\n__all__ = BASE + ["b"]\n\ndef a() -> int:\n    return 1\n'
        )
    }

    surface = extract_public_surface(modules, sources, pyproject_text="[project]\nname = 'pkg'\n")

    assert surface["versioning_policy_declared"] is False
    assert surface["version_declared"] is None
    assert surface["dynamic_all_modules"] == ["pkg"]
    assert any("dynamic __all__" in d["message"].lower() for d in surface["diagnostics"])


def test_diff_public_surfaces_declared_policy_triggers_ps001_through_ps009() -> None:
    """Verify declared versioning policy labels structural breaks as potentially incompatible."""
    pyproject = (
        '[project]\nname = "demo"\nversion = "1.0.0"\n\n'
        '[project.scripts]\nold-cli = "demo.cli:main"\n'
    )
    base_sources = {
        "src/demo/api.py": (
            "from dataclasses import dataclass\n"
            "from enum import Enum\n\n"
            "def removed_fn() -> None:\n"
            "    pass\n\n"
            "def fetch(url: str, timeout: int = 30, legacy: bool = False) -> str:\n"
            "    return url\n\n"
            "@dataclass\n"
            "class User:\n"
            "    id: int\n"
            "    email: str\n\n"
            "class Role(Enum):\n"
            "    ADMIN = 1\n"
            "    GUEST = 2\n"
        ),
        "src/demo/cli.py": (
            "import typer\n"
            "app = typer.Typer()\n\n"
            "@app.command()\n"
            "def old_cmd() -> None:\n"
            "    pass\n"
        ),
    }
    target_sources = {
        "src/demo/api.py": (
            "from dataclasses import dataclass\n"
            "from enum import Enum\n\n"
            "def fetch(url: bytes, retries: int, timeout: int = 10) -> bytes:\n"
            "    return url\n\n"
            "def added_fn() -> bool:\n"
            "    return True\n\n"
            "@dataclass\n"
            "class User:\n"
            "    id: int\n\n"
            "class Role(Enum):\n"
            "    ADMIN = 1\n"
        ),
        "src/demo/cli.py": ("import typer\napp = typer.Typer()\n"),
    }
    modules = [
        {"module_name": "demo.api", "repo_path": "src/demo/api.py"},
        {"module_name": "demo.cli", "repo_path": "src/demo/cli.py"},
    ]

    base = extract_public_surface(modules, base_sources, pyproject_text=pyproject)
    target = extract_public_surface(
        modules,
        target_sources,
        pyproject_text='[project]\nname = "demo"\nversion = "2.0.0"\n',
    )
    diff = diff_public_surfaces(base, target)

    assert diff["compat_rules_version"] == "1.0.0"
    assert diff["versioning_policy_declared"] is True
    assert diff["base_version"] == "1.0.0"
    assert diff["target_version"] == "2.0.0"

    rules = {c["rule_id"] for c in diff["changes"]}
    expected_rules = {f"PS{idx:03d}" for idx in range(1, 10)}
    assert expected_rules.issubset(rules)

    breaking = [c for c in diff["changes"] if c["rule_id"] == "PS002"]
    assert len(breaking) == 1
    assert breaking[0]["severity"] == "potentially_incompatible"
    assert breaking[0]["verdict_label"] == "potentially incompatible under rule PS002"
    assert breaking[0]["rule_version"] == "1.0.0"
    assert breaking[0]["before_location"].startswith("src/demo/api.py:")
    assert breaking[0]["after_location"].startswith("src/demo/api.py:")


def test_diff_public_surfaces_detects_rename_ps010_with_evidence() -> None:
    """Verify unambiguous 1-to-1 rename in same module and kind emits PS010."""
    pyproject = '[project]\nname = "demo"\nversion = "1.0.0"\n'
    modules = [{"module_name": "demo.math", "repo_path": "src/demo/math.py"}]
    base = extract_public_surface(
        modules,
        {
            "src/demo/math.py": (
                "def calc_total(price: float, qty: int = 1) -> float:\n    return price * qty\n"
            )
        },
        pyproject_text=pyproject,
    )
    target = extract_public_surface(
        modules,
        {
            "src/demo/math.py": (
                "def compute_total(price: float, qty: int = 1) -> float:\n    return price * qty\n"
            )
        },
        pyproject_text=pyproject,
    )

    diff = diff_public_surfaces(base, target)
    assert len(diff["changes"]) == 1
    change = diff["changes"][0]
    assert change["rule_id"] == "PS010"
    assert change["rule_version"] == "1.0.0"
    assert "calc_total" in change["summary"]
    assert "compute_total" in change["summary"]
    assert change["before_location"] == "src/demo/math.py:1"
    assert change["after_location"] == "src/demo/math.py:1"


def test_diff_public_surfaces_undeclared_policy_uses_neutral_structural_change() -> None:
    """Verify undeclared versioning policy avoids breaking-change verdict."""
    modules = [{"module_name": "demo.api", "repo_path": "src/demo/api.py"}]
    base = extract_public_surface(
        modules,
        {"src/demo/api.py": "def foo(a: int) -> int:\n    return a\n"},
        pyproject_text=None,
    )
    target = extract_public_surface(
        modules,
        {"src/demo/api.py": "def foo(a: int, b: str) -> int:\n    return a\n"},
        pyproject_text=None,
    )

    diff = diff_public_surfaces(base, target)
    assert diff["versioning_policy_declared"] is False
    assert len(diff["changes"]) == 1
    change = diff["changes"][0]
    assert change["rule_id"] == "PS002"
    assert change["rule_version"] == "1.0.0"
    assert change["severity"] == "structural_change"
    assert change["verdict_label"] == "Structural change (no versioning policy declared)"
    assert diff["summary"]["potentially_incompatible_count"] == 0
    assert diff["summary"]["structural_change_count"] == 1


def test_empty_public_surface_diff_and_determinism() -> None:
    """Verify empty initial diff shape and deterministic ordering."""
    modules = [{"module_name": "demo.api", "repo_path": "src/demo/api.py"}]
    surface = extract_public_surface(
        modules,
        {"src/demo/api.py": "def alpha() -> None:\n    pass\n"},
        pyproject_text='[project]\nversion = "0.1.0"\n',
    )
    empty = empty_public_surface_diff(surface)
    assert empty["compat_rules_version"] == "1.0.0"
    assert empty["versioning_policy_declared"] is True
    assert empty["target_version"] == "0.1.0"
    assert empty["changes"] == []
    assert empty["summary"]["total_changes"] == 0

    with pytest.raises(KeyError):
        _ = COMPAT_RULES["PS999"]
