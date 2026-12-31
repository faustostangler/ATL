"""End-to-end integration tests for `AtlasOrchestrator` and the `atl` CLI."""

import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from atl.presentation.cli.app import app
from atl.presentation.composition import AtlasOrchestrator

runner = CliRunner()


def _git(repo: Path, *args: str) -> None:
    """Run a git command inside temporary repository."""
    subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _create_sample_repo(tmp_path: Path, default_branch: str = "main") -> Path:
    """Create a real multi-branch git repo containing a --no-ff merge commit."""
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init", "-b", default_branch)
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")

    (repo / "pyproject.toml").write_text(
        '[project]\nname = "sample-app"\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/sample"]\n',
        encoding="utf-8",
    )
    (repo / "src" / "sample" / "orders" / "domain").mkdir(parents=True)
    (repo / "src" / "sample" / "__init__.py").write_text('"""Sample root."""\n', encoding="utf-8")
    (repo / "src" / "sample" / "orders" / "domain" / "order.py").write_text(
        '"""Order domain module."""\n\n'
        "class Order:\n"
        '    """Order aggregate."""\n\n'
        "    def total(self) -> int:\n"
        '        """Compute order total."""\n'
        "        return 1\n",
        encoding="utf-8",
    )
    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "docs" / "adr" / "ADR-0001-init.md").write_text("# ADR-0001\n", encoding="utf-8")
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / "docs" / "specs" / "SPEC-0001-init.md").write_text("# SPEC-0001\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_order.py").write_text(
        "from sample.orders.domain.order import Order\n\n"
        "def test_total() -> None:\n"
        "    assert Order().total() == 1\n",
        encoding="utf-8",
    )

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "feat: initial order model (ADR-0001, SPEC-0001)")

    _git(repo, "checkout", "-b", "feature/pricing")
    (repo / "src" / "sample" / "orders" / "domain" / "pricing.py").write_text(
        '"""Pricing helper."""\n\ndef discount(value: int) -> int:\n    return value\n',
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "feat: add pricing helper")

    _git(repo, "checkout", default_branch)
    _git(repo, "merge", "--no-ff", "feature/pricing", "-m", "merge: feature/pricing")
    return repo


def test_end_to_end_pipeline_produces_cockpit_json_and_dossiers(tmp_path: Path) -> None:
    """Verify full rebuild generates schema v1.1 JSON, offline HTML, and dossiers."""
    repo = _create_sample_repo(tmp_path, default_branch="main")
    out_dir = tmp_path / "site"

    result = runner.invoke(
        app,
        [
            "rebuild",
            "--repo",
            str(repo),
            "--out-dir",
            str(out_dir),
            "--all-branches",
            "--target",
            "HEAD",
            "--markdown",
        ],
    )
    assert result.exit_code == 0, result.output

    data_path = out_dir / "atlas_data.json"
    html_path = out_dir / "atlas.html"
    assert data_path.is_file()
    assert html_path.is_file()
    assert (out_dir / "README.md").is_file()
    assert (out_dir / "STRATEGIC_OVERVIEW.md").is_file()
    assert (out_dir / "LATEST_ATLAS.md").is_file()
    assert (out_dir / "history" / "INDEX.md").is_file()

    payload = json.loads(data_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "1.1"
    assert payload["repo_name"] == "sample-app"
    assert payload["brand_mark"] == "SA"
    assert len(payload["commits"]) == 3
    branch_names = {b["name"] for b in payload["branches"]}
    assert branch_names == {"main", "feature/pricing"}

    html = html_path.read_text(encoding="utf-8")
    assert "sample-app | ATL 5-Axis Code Atlas" in html
    assert "https://cdn." not in html


def test_orchestrator_falls_back_when_main_branch_missing(tmp_path: Path) -> None:
    """Verify default target='main' falls back cleanly on a 'master'-only repository."""
    repo = _create_sample_repo(tmp_path, default_branch="master")
    out_dir = tmp_path / "out_master"

    stats = AtlasOrchestrator(repo).run_sync(out_dir=out_dir, target="main", all_branches=True)
    assert stats.commit_count == 3
    assert (out_dir / "atlas.html").is_file()
    assert (out_dir / "atlas_data.json").is_file()
