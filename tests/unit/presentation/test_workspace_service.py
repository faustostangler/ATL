"""Unit tests for repository discovery and WorkspaceProjectService."""

from __future__ import annotations

import subprocess
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

from atl.contracts.git_types import CommitRecord
from atl.git_history.domain.errors import GitCommandError
from atl.presentation.composition import AtlasOrchestrator, detect_repo_layout
from atl.presentation.workspace_service import (
    WorkspaceProjectService,
    discover_git_repositories,
)
from tests.unit.git_history.in_memory_adapter import InMemoryGitRepositoryAdapter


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


def test_workspace_project_service_remote_ephemeral_clone_and_cache_hit(tmp_path: Path) -> None:
    """Remote URLs use ls-remote cache hit and delete ephemeral bare clone after synthesis."""
    upstream = _init_sample_repo(tmp_path / "upstream_repo", "upstream_repo")
    upstream_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=upstream,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir)
    remote_url = "https://github.com/example/upstream_repo.git"
    bare_dirs: list[Path] = []
    clone_calls = 0

    @contextmanager
    def _fake_ephemeral_clone(url: str, *, timeout_seconds: float = 120.0) -> Generator[Path]:
        nonlocal clone_calls
        clone_calls += 1
        assert url == remote_url
        bare_dir = tmp_path / f"ephemeral-{clone_calls}.git"
        subprocess.run(
            ["git", "clone", "--bare", str(upstream), str(bare_dir)],
            check=True,
            capture_output=True,
        )
        bare_dirs.append(bare_dir)
        try:
            yield bare_dir
        finally:
            import shutil

            shutil.rmtree(bare_dir, ignore_errors=True)

    with (
        patch(
            "atl.presentation.workspace_service.probe_remote_branch_tips",
            return_value={"main": upstream_sha},
        ) as mock_probe,
        patch(
            "atl.presentation.workspace_service.ephemeral_bare_clone",
            side_effect=_fake_ephemeral_clone,
        ),
    ):
        first = service.load_project(remote_url)
        second = service.load_project(remote_url)
        service.wait_for_background_tasks()

    assert first["cache_hit"] is False
    assert first["payload"]["repo_name"] == "upstream_repo"
    assert first["metadata"]["repo_path"] == remote_url
    assert first["metadata"]["source_kind"] == "remote"
    assert first["metadata"]["source_url"] == remote_url

    assert second["cache_hit"] is True
    assert second["metadata"]["source_kind"] == "remote"
    assert second["metadata"]["source_url"] == remote_url
    assert mock_probe.call_count == 2
    assert clone_calls == 1
    assert bare_dirs
    assert not bare_dirs[0].exists()
    assert not (data_dir.resolve() / "clones").exists()


def test_workspace_project_service_falls_back_to_github_api_on_clone_failure(
    tmp_path: Path,
) -> None:
    """When ephemeral_bare_clone fails on GitHub URL, fall back to GitHubApiRepositoryAdapter."""
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir)
    remote_url = "https://github.com/octo/demo.git"
    sha = "a" * 40
    commit = CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1767225600,
        author="Octo",
        subject="feat: initial",
        body="",
        refs=(),
        changed_files=(),
    )

    class _StubGitHubAdapter(InMemoryGitRepositoryAdapter):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(
                commits_by_ref={"main": (commit,)},
                current_branch="main",
                files_by_rev={
                    sha: {
                        "src/demo/__init__.py": '"""Demo."""\n',
                        "src/demo/app.py": "def run() -> int:\n    return 1\n",
                    }
                },
                head_sha=sha,
                is_dirty=False,
            )

        def list_branch_tips(self) -> dict[str, str]:
            return {"main": sha}

    with (
        patch(
            "atl.presentation.workspace_service.probe_remote_branch_tips",
            side_effect=GitCommandError("ls-remote failed"),
        ),
        patch(
            "atl.presentation.workspace_service.ephemeral_bare_clone",
            side_effect=GitCommandError("clone blocked"),
        ),
        patch(
            "atl.presentation.workspace_service.GitHubApiRepositoryAdapter",
            _StubGitHubAdapter,
        ),
    ):
        loaded = service.load_project(remote_url, force_rebuild=True)

    assert loaded["cache_hit"] is False
    assert loaded["metadata"]["repo_path"] == remote_url
    assert loaded["metadata"]["source_kind"] == "remote"
    assert loaded["metadata"]["source_url"] == remote_url
    assert loaded["payload"]["repo_name"] == "demo"
    assert not (data_dir.resolve() / "clones").exists()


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


def test_list_projects_returns_cached_index_immediately_and_rescans_in_background(
    tmp_path: Path,
) -> None:
    """Subsequent list_projects serves workspace_index.json and refreshes in background."""
    ws_dir = tmp_path / "ws"
    _init_sample_repo(ws_dir / "alpha", "alpha")
    data_dir = tmp_path / "cache"

    first_service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=ws_dir)
    initial = first_service.list_projects()
    assert [p.repo_name for p in initial] == ["alpha"]
    assert (data_dir / "workspace_index.json").is_file()

    # Add a second repository after the index file has already been populated.
    _init_sample_repo(ws_dir / "beta", "beta")

    second_service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=ws_dir)
    instant = second_service.list_projects()
    assert [p.repo_name for p in instant] == ["alpha"]

    second_service.wait_for_background_tasks()
    assert second_service.is_workspace_refreshing() is False

    refreshed = second_service.list_projects(force_scan=False)
    second_service.wait_for_background_tasks()
    assert [p.repo_name for p in refreshed] == ["alpha", "beta"]


def test_load_project_returns_cached_immediately_and_refreshes_stale_in_background(
    tmp_path: Path,
) -> None:
    """Cached project loads return immediately while stale commits refresh in background."""
    repo = _init_sample_repo(tmp_path / "swr_repo", "swr_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    first = service.load_project(str(repo))
    assert first["cache_hit"] is False
    assert first["refreshing"] is False
    assert len(first["payload"]["commits"]) == 1
    slug = first["metadata"]["slug"]
    initial_fp = first["metadata"]["branch_tips_fingerprint"]

    # Create a second commit so the cached payload becomes stale.
    (repo / "src" / "swr_repo" / "extra.py").write_text(
        "def helper() -> int:\n    return 42\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: add helper module"],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    second = service.load_project(str(repo))
    assert second["cache_hit"] is True
    assert second["refreshing"] is True
    assert len(second["payload"]["commits"]) == 1

    service.wait_for_background_tasks()
    status = service.get_project_status(slug)
    assert status["slug"] == slug
    assert status["refreshing"] is False
    assert status["error"] == ""
    assert status["branch_tips_fingerprint"] != initial_fp

    third = service.load_project(str(repo), background_refresh=False)
    assert third["cache_hit"] is True
    assert third["refreshing"] is False
    assert len(third["payload"]["commits"]) == 2
