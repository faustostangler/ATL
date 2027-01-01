"""Unit tests for repository discovery and WorkspaceProjectService."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

from atl.presentation.composition import AtlasOrchestrator, detect_repo_layout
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


def test_detect_repo_layout_tolerates_corrupt_pyproject(tmp_path: Path) -> None:
    """Corrupt pyproject.toml in a sibling repo falls back cleanly without raising."""
    repo = tmp_path / "broken_toml_repo"
    (repo / "src" / "broken_pkg").mkdir(parents=True)
    (repo / "src" / "broken_pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project\ninvalid = ", encoding="utf-8")

    layout = detect_repo_layout(repo)

    assert layout.repo_name == "broken_toml_repo"
    assert layout.src_root == "src"
    assert layout.root_pkg == "broken_pkg"


def test_run_workspace_serve_defaults_workspace_to_repo_parent(tmp_path: Path) -> None:
    """When workspace_dir is None inside a git repo, default to repo_root.parent."""
    repo_a = _init_sample_repo(tmp_path / "repo_a", "repo_a")
    _init_sample_repo(tmp_path / "repo_b", "repo_b")
    data_dir = tmp_path / "cache"
    captured: dict[str, object] = {}

    class _FakeServer:
        server_address = ("127.0.0.1", 8765)

        def serve_forever(self) -> None:
            return None

        def server_close(self) -> None:
            return None

    def _fake_create_server(**kwargs: object) -> _FakeServer:
        captured.update(kwargs)
        return _FakeServer()

    with patch(
        "atl.presentation.composition.create_workspace_server",
        side_effect=_fake_create_server,
    ):
        AtlasOrchestrator(repo_a).run_workspace_serve(
            data_dir=data_dir,
            workspace_dir=None,
            open_browser=False,
        )

    service = captured["workspace_service"]
    assert isinstance(service, WorkspaceProjectService)
    names = [item.repo_name for item in service.list_projects()]
    assert names == ["repo_a", "repo_b"]


def test_workspace_project_service_clones_remote_url_into_cache(tmp_path: Path) -> None:
    """Remote Git URLs clone into data_dir/clones/<slug>/ without touching ATL or workspace."""
    upstream = _init_sample_repo(tmp_path / "upstream_repo", "upstream_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir)
    remote_url = "https://github.com/example/upstream_repo.git"

    real_run = subprocess.run

    def _clone_local_upstream(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        rewritten = [str(upstream) if arg == remote_url else arg for arg in cmd]
        return real_run(rewritten, **kwargs)

    with (
        patch(
            "atl.presentation.workspace_service.is_remote_git_url",
            return_value=True,
        ),
        patch(
            "atl.presentation.workspace_service.subprocess.run",
            side_effect=_clone_local_upstream,
        ),
    ):
        loaded = service.load_project(remote_url)

    assert loaded["cache_hit"] is False
    assert loaded["payload"]["repo_name"] == "upstream_repo"
    assert loaded["metadata"]["source_kind"] == "remote"
    assert loaded["metadata"]["source_url"] == remote_url
    clones_dir = data_dir.resolve() / "clones"
    assert clones_dir.is_dir()
    assert any((p / "upstream_repo" / ".git").exists() for p in clones_dir.iterdir() if p.is_dir())


def test_workspace_project_service_persists_multiple_workspace_roots(tmp_path: Path) -> None:
    """Added workspace roots persist across fresh service instances."""
    ws_one = tmp_path / "ws_one"
    ws_two = tmp_path / "ws_two"
    _init_sample_repo(ws_one / "alpha", "alpha")
    _init_sample_repo(ws_two / "beta", "beta")
    data_dir = tmp_path / "cache"

    svc_first = WorkspaceProjectService(data_dir=data_dir, workspace_dir=ws_one)
    assert [p.repo_name for p in svc_first.list_projects()] == ["alpha"]

    updated = svc_first.add_workspace_root(str(ws_two))
    assert [p.repo_name for p in updated] == ["alpha", "beta"]

    svc_second = WorkspaceProjectService(data_dir=data_dir)
    assert [p.repo_name for p in svc_second.list_projects()] == ["alpha", "beta"]
    assert ws_one.resolve().as_posix() in svc_second.list_workspace_roots()
    assert ws_two.resolve().as_posix() in svc_second.list_workspace_roots()
