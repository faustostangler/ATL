"""Unit tests for `atl.atlas_synthesis.domain.delivery_analyzer`."""

import json
from pathlib import Path

from atl.atlas_synthesis.domain.delivery_analyzer import (
    DELIVERY_RULES_VERSION,
    DELIVERY_STAGE_ORDER,
    analyze_commit_delivery,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_analyze_delivery_real_atl_workflows_and_pyproject() -> None:
    """Verify real ATL ci/pages/release workflows and pyproject parse with exact line numbers."""
    ci_text = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    pages_text = (REPO_ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    release_text = (REPO_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")

    result = analyze_commit_delivery(
        workflow_files={
            ".github/workflows/ci.yml": ci_text,
            ".github/workflows/pages.yml": pages_text,
            ".github/workflows/release.yml": release_text,
        },
        pyproject_text=pyproject_text,
    )

    assert result["rules_version"] == DELIVERY_RULES_VERSION == "1.0.0"
    assert tuple(result["stage_order"]) == DELIVERY_STAGE_ORDER
    assert [wf["name"] for wf in result["workflows"]] == ["CI", "Pages", "Release"]

    ci_wf = result["workflows"][0]
    assert ci_wf["triggers"] == ["push", "pull_request"]
    verify_job = ci_wf["jobs"][0]
    assert verify_job["job_id"] == "verify"
    assert verify_job["runs_on"] == "ubuntu-latest"
    assert verify_job["needs"] == []
    assert verify_job["line"] == 16

    pytest_step = next(s for s in verify_job["steps"] if "Pytest" in s["name"])
    assert pytest_step["stage"] == "test"
    assert pytest_step["command"] == "uv run pytest --cov=atl --cov-report=term-missing"
    assert pytest_step["line"] == 47

    smoke_step = next(s for s in verify_job["steps"] if "smoke test" in s["name"].lower())
    assert smoke_step["stage"] == "test"
    assert "set -euo pipefail" in smoke_step["command"]
    assert "zipfile.ZipFile" in smoke_step["command"]
    assert smoke_step["line"] == 57

    release_wf = result["workflows"][2]
    publish_job = next(j for j in release_wf["jobs"] if j["job_id"] == "publish-pypi")
    assert publish_job["needs"] == ["build-and-release"]
    assert publish_job["environment"] == "pypi"

    pages_wf = result["workflows"][1]
    assert pages_wf["jobs"][0]["environment"] == "github-pages"
    assert pages_wf["triggers"] == ["push", "workflow_dispatch"]

    artifact_names = {a["name"] for a in result["artifacts"]}
    assert "dist" in artifact_names
    assert "_site" in artifact_names
    assert "github-pages" in artifact_names

    release_dist = next(
        a
        for a in result["artifacts"]
        if a["producer_workflow"] == "Release"
        and a["producer_step"] == "Upload distribution artifacts"
    )
    assert release_dist["name"] == "dist"
    assert release_dist["path"] == "dist/"
    assert release_dist["producer_job"] == "build-and-release"
    assert release_dist["file"] == ".github/workflows/release.yml"

    scripts = {t["name"]: t for t in result["manifest_targets"] if t["kind"] == "script"}
    assert scripts["atl"]["value"] == "atl.presentation.cli.app:main"
    assert scripts["atl"]["line"] == 26
    assert any(t["kind"] == "build_backend" for t in result["manifest_targets"])
    assert any(t["kind"] == "test_config" for t in result["manifest_targets"])
    assert any(t["kind"] == "lint_config" for t in result["manifest_targets"])

    assert result["execution_results"]["available"] is False
    assert "ci_results.json" in result["execution_results"]["reason"]
    assert result["execution_results"]["runs"] == []

    summary = result["summary"]
    assert summary["workflow_count"] == 3
    assert summary["job_count"] == 4
    assert summary["step_count"] > 0
    assert summary["command_count"] > 0
    assert summary["artifact_count"] == len(result["artifacts"])
    assert summary["manifest_target_count"] == len(result["manifest_targets"])
    assert any("never executes" in c for c in result["caveats"])
    assert any("logical name" in c for c in result["caveats"])


def test_analyze_delivery_extracts_secret_names_only_makefile_and_ci_results() -> None:
    """Verify logical secret extraction, block needs, Makefile targets, and ci_results.json."""
    wf_yaml = (
        "name: Deploy\n"
        "on: [push]\n"
        "jobs:\n"
        "  lint:\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - name: Check\n"
        "        run: echo ok\n"
        "  publish:\n"
        "    needs:\n"
        "      - lint\n"
        "    runs-on: ubuntu-latest\n"
        "    steps:\n"
        "      - name: Publish\n"
        "        uses: pypa/gh-action-pypi-publish@v1\n"
        "        env:\n"
        "          TOKEN: ${{ secrets.PYPI_TOKEN }}\n"
        "          KEY: ${{ secrets.SIGNING_KEY }}\n"
    )
    makefile = (
        ".PHONY: test build\n"
        "test: install\n"
        "\tpytest -q\n"
        "build: test\n"
        "\tuv build\n"
        "# comment line\n"
        "VAR := value\n"
    )
    pkg_json = json.dumps({"scripts": {"build": "vite build", "test": "vitest run"}})
    ci_results = json.dumps(
        {
            "source": "github-actions",
            "commit_sha": "abc1234",
            "collected_at": "2027-01-01T00:00:00Z",
            "runs": [{"workflow": "Deploy", "job_id": "publish", "status": "passed"}],
        }
    )

    result = analyze_commit_delivery(
        workflow_files={".github/workflows/deploy.yml": wf_yaml},
        package_json_text=pkg_json,
        makefile_text=makefile,
        ci_results_text=ci_results,
    )

    deploy_job = result["workflows"][0]["jobs"][1]
    assert deploy_job["needs"] == ["lint"]

    secret_names = [s["secret_name"] for s in result["ci_secret_refs"]]
    assert secret_names == ["PYPI_TOKEN", "SIGNING_KEY"]
    assert all(
        set(s.keys()) == {"secret_name", "workflow", "job_id", "step", "file", "line"}
        for s in result["ci_secret_refs"]
    )

    make_targets = [t for t in result["manifest_targets"] if t["kind"] == "makefile_target"]
    assert [(t["name"], t["value"], t["line"]) for t in make_targets] == [
        ("test", "install", 2),
        ("build", "test", 4),
    ]

    pkg_scripts = [t for t in result["manifest_targets"] if t["source"] == "package.json"]
    assert {t["name"]: t["value"] for t in pkg_scripts} == {
        "build": "vite build",
        "test": "vitest run",
    }

    assert result["execution_results"]["available"] is True
    assert result["execution_results"]["source"] == "github-actions"
    assert result["execution_results"]["commit_sha"] == "abc1234"
    assert result["execution_results"]["collected_at"] == "2027-01-01T00:00:00Z"
    assert len(result["execution_results"]["runs"]) == 1
