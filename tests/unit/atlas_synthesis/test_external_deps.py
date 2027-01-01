"""Unit, property, and offline-safety tests for external dependency analysis (`N6`)."""

from __future__ import annotations

import json
import socket
import subprocess
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.atlas_synthesis.domain.external_deps import (
    IMPORT_TO_PACKAGE_TABLE,
    LICENSE_MISSING_LABEL,
    NO_VULN_ASSESSMENT_LABEL,
    analyze_external_dependencies,
    diff_external_dependencies,
)

_SAMPLE_PYPROJECT = """
[project]
name = "demo-app"
version = "0.1.0"
dependencies = [
    "pydantic>=2.10.0",
    "pydantic-settings>=2.7.0",
    "pyyaml>=6.0",
]

[project.optional-dependencies]
vision = ["pillow>=10.0"]

[dependency-groups]
dev = [
    "pytest>=8.3.0",
    {include-group = "lint"},
]
lint = ["ruff>=0.9.0"]
"""

_SAMPLE_UV_LOCK = """
version = 1

[[package]]
name = "demo-app"
version = "0.1.0"
source = { virtual = "." }
dependencies = [
    { name = "pydantic" },
    { name = "pydantic-settings" },
    { name = "pyyaml" },
]

[[package]]
name = "pydantic"
version = "2.10.3"
dependencies = [
    { name = "pydantic-core" },
    { name = "annotated-types" },
]

[[package]]
name = "pydantic-core"
version = "2.27.2"
dependencies = [
    { name = "typing-extensions" },
]

[[package]]
name = "annotated-types"
version = "0.7.0"

[[package]]
name = "typing-extensions"
version = "4.12.2"

[[package]]
name = "pydantic-settings"
version = "2.7.1"
dependencies = [
    { name = "pydantic" },
]

[[package]]
name = "pyyaml"
version = "6.0.2"

[[package]]
name = "pillow"
version = "11.0.0"

[[package]]
name = "pytest"
version = "8.3.4"

[[package]]
name = "ruff"
version = "0.9.2"
"""

_SAMPLE_NOTICES = """
# Third-Party Notices

| Library | Version | License | Copyright Holder |
| :--- | :--- | :--- | :--- |
| `cytoscape` | `3.35.1` | MIT | The Cytoscape Consortium |
| `d3` | `7.9.2` | ISC | Mike Bostock |
"""


def test_import_to_package_table_contains_required_entries() -> None:
    """Verify auditable mapping table includes required import-to-distribution mappings."""
    expected = {
        "pydantic_settings": "pydantic-settings",
        "tree_sitter": "tree-sitter",
        "tree_sitter_go": "tree-sitter-go",
        "tree_sitter_javascript": "tree-sitter-javascript",
        "tree_sitter_rust": "tree-sitter-rust",
        "tree_sitter_typescript": "tree-sitter-typescript",
        "yaml": "pyyaml",
        "PIL": "pillow",
        "bs4": "beautifulsoup4",
        "sklearn": "scikit-learn",
        "cv2": "opencv-python",
        "dotenv": "python-dotenv",
        "dateutil": "python-dateutil",
    }
    for imp, pkg in expected.items():
        assert IMPORT_TO_PACKAGE_TABLE[imp] == pkg


def test_analyze_pyproject_and_uv_lock_with_bfs_transitive_paths() -> None:
    """Parse pyproject + uv.lock, classify direct/transitive, and build BFS shortest paths."""
    result = analyze_external_dependencies(
        modules=[
            {
                "module_name": "demo.config",
                "repo_path": "src/demo/config.py",
                "external_imports": ["pydantic_settings", "yaml", "json", "sys", "mystery_pkg"],
            },
            {
                "module_name": "demo.img",
                "repo_path": "src/demo/img.py",
                "external_imports": ["PIL.Image", "pydantic"],
            },
        ],
        pyproject_text=_SAMPLE_PYPROJECT,
        uv_lock_text=_SAMPLE_UV_LOCK,
    )

    by_name = {pkg["name"]: pkg for pkg in result["packages"]}

    # Direct production dependencies
    assert by_name["pydantic"]["direct"] is True
    assert by_name["pydantic"]["scope"] == "production"
    assert by_name["pydantic"]["resolved_version"] == "2.10.3"
    assert by_name["pydantic"]["dependency_path"] == ["pydantic"]
    assert by_name["pydantic"]["depth"] == 0
    assert by_name["pydantic"]["license"] == LICENSE_MISSING_LABEL
    assert by_name["pydantic"]["license_missing"] is True
    assert by_name["pydantic"]["consumers"] == [
        {"module": "demo.img", "path": "src/demo/img.py"}
    ]

    assert by_name["pydantic-settings"]["consumers"] == [
        {"module": "demo.config", "path": "src/demo/config.py"}
    ]
    assert by_name["pyyaml"]["consumers"] == [
        {"module": "demo.config", "path": "src/demo/config.py"}
    ]

    # Optional and dev dependencies
    assert by_name["pillow"]["direct"] is True
    assert by_name["pillow"]["scope"] == "optional"
    assert by_name["pillow"]["consumers"] == [{"module": "demo.img", "path": "src/demo/img.py"}]
    assert by_name["pytest"]["direct"] is True
    assert by_name["pytest"]["scope"] == "dev"
    assert by_name["ruff"]["direct"] is True
    assert by_name["ruff"]["scope"] == "dev"

    # Transitive dependencies with shortest BFS paths
    assert by_name["pydantic-core"]["direct"] is False
    assert by_name["pydantic-core"]["scope"] == "transitive"
    assert by_name["pydantic-core"]["dependency_path"] == ["pydantic", "pydantic-core"]
    assert by_name["pydantic-core"]["depth"] == 1

    assert by_name["typing-extensions"]["direct"] is False
    assert by_name["typing-extensions"]["dependency_path"] == [
        "pydantic",
        "pydantic-core",
        "typing-extensions",
    ]
    assert by_name["typing-extensions"]["depth"] == 2

    # Unresolved external imports exclude stdlib (`json`, `sys`)
    assert result["unresolved_imports"] == [
        {
            "import_name": "mystery_pkg",
            "modules": [{"module": "demo.config", "path": "src/demo/config.py"}],
        }
    ]

    # Explicit no-vulnerability-assessment honesty state
    vstat = result["vulnerability_status"]
    assert vstat["assessed"] is False
    assert vstat["label"] == NO_VULN_ASSESSMENT_LABEL
    assert vstat["source"] is None
    assert vstat["updated_at"] is None
    assert "does not prove safety" in vstat["reason"]
    assert "safe" not in vstat["label"].lower()
    assert "clean" not in vstat["label"].lower()

    summary = result["summary"]
    assert summary["total_packages"] == 10
    assert summary["direct_count"] == 6
    assert summary["transitive_count"] == 4
    assert summary["production_count"] == 3
    assert summary["dev_count"] == 2
    assert summary["optional_count"] == 1
    assert summary["missing_license_count"] == 10
    assert summary["unresolved_import_count"] == 1


def test_parse_package_json_and_lock_and_notices() -> None:
    """Parse npm package.json/package-lock.json and THIRD_PARTY_NOTICES.md entries."""
    pkg_json = json.dumps(
        {
            "name": "web-ui",
            "dependencies": {"cytoscape": "^3.35.0"},
            "devDependencies": {"vitest": "^2.0.0"},
        }
    )
    pkg_lock = json.dumps(
        {
            "lockfileVersion": 3,
            "packages": {
                "": {"name": "web-ui"},
                "node_modules/cytoscape": {
                    "version": "3.35.1",
                    "license": "MIT",
                    "dependencies": {"heap": "^0.2.7"},
                },
                "node_modules/heap": {
                    "version": "0.2.7",
                    "license": "MIT",
                },
                "node_modules/vitest": {
                    "version": "2.1.0",
                    "dev": True,
                },
            },
        }
    )

    result = analyze_external_dependencies(
        modules=[],
        package_json_text=pkg_json,
        package_lock_text=pkg_lock,
        notices_text=_SAMPLE_NOTICES,
    )

    by_key = {(pkg["ecosystem"], pkg["name"]): pkg for pkg in result["packages"]}
    assert by_key[("npm", "cytoscape")]["resolved_version"] == "3.35.1"
    assert by_key[("npm", "cytoscape")]["license"] == "MIT"
    assert by_key[("npm", "cytoscape")]["license_missing"] is False
    assert by_key[("npm", "heap")]["direct"] is False
    assert by_key[("npm", "heap")]["dependency_path"] == ["cytoscape", "heap"]
    assert by_key[("npm", "vitest")]["scope"] == "dev"
    assert by_key[("npm", "vitest")]["license_missing"] is True
    assert by_key[("vendored", "d3")]["resolved_version"] == "7.9.2"
    assert by_key[("vendored", "d3")]["license"] == "ISC"
    assert by_key[("vendored", "d3")]["scope"] == "vendored"


def test_parse_cyclonedx_and_spdx_sbom_licenses_and_vuln_report() -> None:
    """Enrich licenses from CycloneDX/SPDX SBOMs and attach structured vulnerability findings."""
    cdx = json.dumps(
        {
            "bomFormat": "CycloneDX",
            "components": [
                {
                    "name": "pydantic",
                    "version": "2.10.3",
                    "licenses": [{"license": {"id": "MIT"}}],
                }
            ],
        }
    )
    vuln = json.dumps(
        {
            "source": "osv-scanner",
            "updated_at": "2027-01-01T00:00:00Z",
            "findings": [
                {
                    "package": "pyyaml",
                    "id": "GHSA-0000-1111",
                    "severity": "HIGH",
                    "summary": "Example finding",
                }
            ],
        }
    )
    result_cdx = analyze_external_dependencies(
        modules=[],
        pyproject_text=_SAMPLE_PYPROJECT,
        uv_lock_text=_SAMPLE_UV_LOCK,
        sbom_text=cdx,
        vuln_report_text=vuln,
    )
    by_name = {pkg["name"]: pkg for pkg in result_cdx["packages"]}
    assert by_name["pydantic"]["license"] == "MIT"
    assert by_name["pydantic"]["license_missing"] is False
    assert by_name["pyyaml"]["vulnerabilities"] == [
        {
            "package": "pyyaml",
            "id": "GHSA-0000-1111",
            "severity": "HIGH",
            "summary": "Example finding",
        }
    ]
    assert result_cdx["vulnerability_status"]["assessed"] is True
    assert result_cdx["vulnerability_status"]["source"] == "osv-scanner"
    assert result_cdx["vulnerability_status"]["updated_at"] == "2027-01-01T00:00:00Z"
    assert result_cdx["vulnerability_status"]["finding_count"] == 1

    spdx = json.dumps(
        {
            "spdxVersion": "SPDX-2.3",
            "packages": [
                {
                    "name": "pyyaml",
                    "versionInfo": "6.0.2",
                    "licenseConcluded": "MIT",
                },
                {
                    "name": "pydantic",
                    "versionInfo": "2.10.3",
                    "licenseConcluded": "NOASSERTION",
                    "licenseDeclared": "NOASSERTION",
                },
            ],
        }
    )
    result_spdx = analyze_external_dependencies(
        modules=[],
        pyproject_text=_SAMPLE_PYPROJECT,
        uv_lock_text=_SAMPLE_UV_LOCK,
        sbom_text=spdx,
    )
    by_spdx = {pkg["name"]: pkg for pkg in result_spdx["packages"]}
    assert by_spdx["pyyaml"]["license"] == "MIT"
    assert by_spdx["pyyaml"]["license_missing"] is False
    assert by_spdx["pydantic"]["license"] == LICENSE_MISSING_LABEL
    assert by_spdx["pydantic"]["license_missing"] is True


def test_cyclic_uv_lock_terminates_cleanly() -> None:
    """Verify BFS path computation terminates safely on cyclic lockfile graphs."""
    cyclic_lock = """
[[package]]
name = "alpha"
version = "1.0.0"
dependencies = [{ name = "beta" }]

[[package]]
name = "beta"
version = "1.0.0"
dependencies = [{ name = "alpha" }, { name = "gamma" }]

[[package]]
name = "gamma"
version = "1.0.0"
dependencies = [{ name = "alpha" }]
"""
    pyproject = """
[project]
name = "app"
dependencies = ["alpha>=1.0"]
"""
    result = analyze_external_dependencies(
        modules=[],
        pyproject_text=pyproject,
        uv_lock_text=cyclic_lock,
    )
    by_name = {pkg["name"]: pkg for pkg in result["packages"]}
    assert by_name["alpha"]["dependency_path"] == ["alpha"]
    assert by_name["beta"]["dependency_path"] == ["alpha", "beta"]
    assert by_name["gamma"]["dependency_path"] == ["alpha", "beta", "gamma"]
    for pkg in result["packages"]:
        path = pkg["dependency_path"]
        assert len(path) == len(set(path))


def test_malformed_artifacts_emit_parse_errors_without_crashing() -> None:
    """Malformed TOML/JSON inputs record explicit parse_errors without raising."""
    result = analyze_external_dependencies(
        modules=[],
        pyproject_text="[project\nbroken",
        uv_lock_text="[[package\nbroken",
        package_json_text="{bad json",
        package_lock_text="{bad json",
        sbom_text="{bad json",
        vuln_report_text="{bad json",
    )
    sources = {err["source"] for err in result["parse_errors"]}
    assert {
        "pyproject.toml",
        "uv.lock",
        "package.json",
        "package-lock.json",
        "sbom",
        "vulns.json",
    }.issubset(sources)
    assert result["vulnerability_status"]["assessed"] is False
    assert result["vulnerability_status"]["label"] == NO_VULN_ASSESSMENT_LABEL


def test_offline_no_subprocess_or_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hard Offline Invariant: zero subprocess installer execution and zero network calls."""

    def _forbid(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Offline invariant violated: external execution/network attempted")

    monkeypatch.setattr(subprocess, "run", _forbid)
    monkeypatch.setattr(subprocess, "Popen", _forbid)
    monkeypatch.setattr(socket, "create_connection", _forbid)

    result = analyze_external_dependencies(
        modules=[],
        pyproject_text=_SAMPLE_PYPROJECT,
        uv_lock_text=_SAMPLE_UV_LOCK,
        notices_text=_SAMPLE_NOTICES,
    )
    assert result["summary"]["total_packages"] > 0


def test_diff_external_dependencies_reports_added_removed_changed() -> None:
    """Verify deterministic package version diffs across snapshots."""
    base = {
        "packages": [
            {"name": "pydantic", "ecosystem": "python", "resolved_version": "2.10.0"},
            {"name": "oldpkg", "ecosystem": "python", "resolved_version": "1.0.0"},
            {"name": "samepkg", "ecosystem": "python", "resolved_version": "3.0.0"},
        ]
    }
    target = {
        "packages": [
            {"name": "pydantic", "ecosystem": "python", "resolved_version": "2.10.3"},
            {"name": "newpkg", "ecosystem": "python", "resolved_version": "0.5.0"},
            {"name": "samepkg", "ecosystem": "python", "resolved_version": "3.0.0"},
        ]
    }
    diffs = diff_external_dependencies(base, target)
    assert diffs == [
        {
            "name": "newpkg",
            "ecosystem": "python",
            "change": "added",
            "before_version": None,
            "after_version": "0.5.0",
        },
        {
            "name": "oldpkg",
            "ecosystem": "python",
            "change": "removed",
            "before_version": "1.0.0",
            "after_version": None,
        },
        {
            "name": "pydantic",
            "ecosystem": "python",
            "change": "changed",
            "before_version": "2.10.0",
            "after_version": "2.10.3",
        },
    ]


@given(
    packages=st.lists(
        st.tuples(
            st.sampled_from(["alpha", "beta", "gamma", "delta"]),
            st.sampled_from(["1.0.0", "1.1.0", "2.0.0"]),
        ),
        unique_by=lambda item: item[0],
        max_size=4,
    )
)
def test_diff_external_dependencies_identical_is_empty(
    packages: list[tuple[str, str]],
) -> None:
    """Property: diffing identical dependency snapshots always yields an empty list."""
    snapshot = {
        "packages": [
            {"name": name, "ecosystem": "python", "resolved_version": version}
            for name, version in packages
        ]
    }
    assert diff_external_dependencies(snapshot, snapshot) == []
