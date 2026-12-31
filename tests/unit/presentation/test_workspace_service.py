"""Unit tests for repository discovery and WorkspaceProjectService."""

from __future__ import annotations

import subprocess
from pathlib import Path

from atl.presentation.workspace_service import (
    WorkspaceProjectService,
    discover_git_repositories,
)


def _init_sample_repo(repo_dir: Path, name: str) -> Path:
    """Create a minimal git repository with one Python module and commit."""
    pkg = repo_dir / "src" / name
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""Sample package."""\n', encoding="utf-8")
    (pkg / "core.py").write_text("def greet() -> str:\n    return 'hi'\n", encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: initial commit"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    return repo_dir


def test_discover_git_repositories_finds_repos_and_skips_plain_dirs(tmp_path: Path) -> None:
    """discover_git_repositories returns only directories containing .git."""
    repo_a = _init_sample_repo(tmp_path / "alpha", "alpha")
    (tmp_path / "not_a_repo").mkdir()

    found = discover_git_repositories(tmp_path)

    assert found == [repo_a.resolve()]


def test_workspace_project_service_caches_without_writing_into_target_repo(tmp_path: Path) -> None:
    """load_project and export_project keep target repo clean and reuse cache."""
    repo = _init_sample_repo(tmp_path / "sample_repo", "sample_repo")
    data_dir = tmp_path / "atl-cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    listed = service.list_projects()
    assert len(listed) == 1
    assert listed[0].status == "not_built"

    first = service.load_project(str(repo))
    assert first["cache_hit"] is False
    assert first["metadata"]["status"] == "cached"
    assert first["payload"]["repo_name"] == "sample_repo"

    second = service.load_project(str(repo))
    assert second["cache_hit"] is True

    rebuilt = service.load_project(str(repo), force_rebuild=True)
    assert rebuilt["cache_hit"] is False

    slug = first["metadata"]["slug"]
    exported = service.export_project(slug)
    exported_path = Path(exported["path"])
    assert exported_path.is_file()
    assert exported_path.is_relative_to(data_dir.resolve())
    assert not (repo / "_site").exists()
    assert not (repo / ".atlas_state.json").exists()
