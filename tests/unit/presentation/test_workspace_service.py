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


def test_synthesize_payload_emits_staged_progress_callbacks() -> None:
    """AtlasOrchestrator.synthesize_payload reports ordered stages with monotonic percent."""
    sha1 = "a" * 40
    sha2 = "b" * 40
    c1 = CommitRecord(
        sha=sha1,
        short_sha=sha1[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1767225600,
        author="Dev",
        subject="feat: one",
        body="",
        refs=(),
        changed_files=(),
    )
    c2 = CommitRecord(
        sha=sha2,
        short_sha=sha2[:7],
        parent=sha1,
        parents=(sha1,),
        iso_date="2026-01-02T00:00:00Z",
        file_ts=1767312000,
        author="Dev",
        subject="feat: two",
        body="",
        refs=(),
        changed_files=(),
    )
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (c1, c2)},
        current_branch="main",
        files_by_rev={
            sha1: {"src/demo/__init__.py": "", "src/demo/a.py": "def a() -> int:\n    return 1\n"},
            sha2: {"src/demo/__init__.py": "", "src/demo/a.py": "def a() -> int:\n    return 2\n"},
        },
        head_sha=sha2,
        is_dirty=False,
    )
    events: list[tuple[str, str, int, int, int]] = []

    def _on_progress(stage: str, label: str, current: int, total: int, percent: int) -> None:
        events.append((stage, label, current, total, percent))

    from atl.presentation.composition import RepoLayout

    layout = RepoLayout(
        repo_root=Path("/tmp/demo"),
        repo_name="demo",
        brand_mark="DM",
        src_root="src",
        root_pkg="demo",
        tests_root=".",
    )
    AtlasOrchestrator(Path("/tmp/demo")).synthesize_payload(
        git_repo_override=adapter,
        layout_override=layout,
        progress_callback=_on_progress,
    )

    stages = [e[0] for e in events]
    assert "discover" in stages
    assert "git_history" in stages
    assert "extract_ast" in stages
    assert "synthesize" in stages
    assert stages[-1] == "done"

    percents = [e[4] for e in events]
    assert percents == sorted(percents)
    assert percents[-1] == 100
    for _stage, _label, current, total, percent in events:
        assert 0 <= current <= max(1, total)
        assert 0 <= percent <= 100


def test_synthesize_payload_raises_on_cancel_event() -> None:
    """Setting cancel_event causes SynthesisCancelledError cooperatively."""
    import threading

    import pytest

    from atl.atlas_synthesis.domain.errors import SynthesisCancelledError
    from atl.presentation.composition import RepoLayout

    sha1 = "a" * 40
    c1 = CommitRecord(
        sha=sha1,
        short_sha=sha1[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1767225600,
        author="Dev",
        subject="feat: one",
        body="",
        refs=(),
        changed_files=(),
    )
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (c1,)},
        current_branch="main",
        files_by_rev={sha1: {"src/demo/__init__.py": ""}},
        head_sha=sha1,
        is_dirty=False,
    )
    cancel_event = threading.Event()
    cancel_event.set()
    layout = RepoLayout(
        repo_root=Path("/tmp/demo"),
        repo_name="demo",
        brand_mark="DM",
        src_root="src",
        root_pkg="demo",
        tests_root=".",
    )

    with pytest.raises(SynthesisCancelledError):
        AtlasOrchestrator(Path("/tmp/demo")).synthesize_payload(
            git_repo_override=adapter,
            layout_override=layout,
            cancel_event=cancel_event,
        )


def test_workspace_service_cancel_preserves_cached_payload_and_reports_progress(
    tmp_path: Path,
) -> None:
    """Cancelling rebuild raises InterruptedError and leaves cached atlas_data.json intact."""
    import pytest

    from atl.atlas_synthesis.domain.errors import SynthesisCancelledError
    from atl.publishing.domain.errors import InvalidSlugError

    repo = _init_sample_repo(tmp_path / "cancel_repo", "cancel_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    initial = service.load_project(str(repo))
    slug = initial["metadata"]["slug"]
    payload_file = data_dir / "projects" / slug / "atlas_data.json"
    original_bytes = payload_file.read_bytes()

    # Verify idle status includes progress dict and cancel returns was_running=False.
    status = service.get_project_status(slug)
    assert "progress" in status
    assert status["progress"]["stage"] == "done"
    assert status["progress"]["active"] is False

    idle_cancel = service.cancel_project_refresh(slug)
    assert idle_cancel == {"slug": slug, "cancelled": False, "was_running": False}

    with pytest.raises(InvalidSlugError):
        service.cancel_project_refresh("UPPER")

    # Simulate SynthesisCancelledError during force rebuild and confirm cache stays intact.
    def _cancelled_synthesize(*_args: Any, **_kwargs: Any) -> Any:
        cancel_ev = _kwargs.get("cancel_event")
        if cancel_ev is not None:
            res = service.cancel_project_refresh(slug)
            assert res == {"slug": slug, "cancelled": True, "was_running": True}
            assert cancel_ev.is_set()
        raise SynthesisCancelledError("Synthesis cancelled by user")

    with (
        patch.object(
            AtlasOrchestrator,
            "synthesize_head_fast_path",
            side_effect=_cancelled_synthesize,
        ),
        pytest.raises(InterruptedError, match="cancelled"),
    ):
        service.load_project(str(repo), force_rebuild=True)

    assert payload_file.read_bytes() == original_bytes
    cancelled_status = service.get_project_status(slug)
    assert cancelled_status["progress"]["cancelled"] is True
    assert cancelled_status["progress"]["stage"] == "cancelled"
    assert cancelled_status["progress"]["active"] is False
    assert service.get_active_progress()["active"] is False


def test_workspace_service_rename_metadata_and_non_destructive_remove(tmp_path: Path) -> None:
    """rename_project persists alias; remove hides/deletes cache and preserves repo."""
    import pytest

    from atl.publishing.domain.errors import InvalidSlugError

    repo = _init_sample_repo(tmp_path / "repertoire_repo", "repertoire_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    loaded = service.load_project(str(repo))
    slug = loaded["metadata"]["slug"]
    assert loaded["metadata"]["last_accessed_at"] != ""
    assert loaded["metadata"]["payload_size_bytes"] > 0

    renamed = service.rename_project(slug, "  My Atlas Project  ")
    assert renamed.display_name == "My Atlas Project"
    assert renamed.slug == slug

    listed = service.list_projects()
    assert len(listed) == 1
    assert listed[0].display_name == "My Atlas Project"
    assert listed[0].payload_size_bytes > 0
    assert listed[0].last_accessed_at != ""

    # Validation rejects empty, oversized, and control-character names.
    for bad_name in ("", "   ", "x" * 81, "bad\nname", "bad\tname"):
        with pytest.raises(ValueError, match="display_name"):
            service.rename_project(slug, bad_name)

    with pytest.raises(InvalidSlugError):
        service.rename_project("UPPER", "Valid Name")

    with pytest.raises(LookupError):
        service.rename_project("missing-12345678", "Valid Name")

    # Default non-destructive remove hides repo while preserving cache and target git repo.
    removed_list_only = service.remove_project_from_list(slug)
    assert removed_list_only["removed"] is True
    assert removed_list_only["deleted_cache"] is False
    assert removed_list_only["slug"] == slug
    assert removed_list_only["repo_deleted"] is False
    assert removed_list_only["projects"] == []
    assert (data_dir / "projects" / slug).exists()
    assert repo.is_dir()
    assert (repo / ".git").exists()
    assert (repo / "src" / "repertoire_repo" / "core.py").is_file()

    # Force scan does not resurrect hidden repo.
    assert service.list_projects(force_scan=True) == []

    # Explicit remove with delete_cache=True removes cache dir while preserving git repo.
    service.load_project(str(repo))
    removed_with_cache = service.remove_project_from_list(slug, delete_cache=True)
    assert removed_with_cache["removed"] is True
    assert removed_with_cache["deleted_cache"] is True
    assert removed_with_cache["slug"] == slug
    assert removed_with_cache["repo_deleted"] is False
    assert removed_with_cache["projects"] == []
    assert not (data_dir / "projects" / slug).exists()
    assert repo.is_dir()
    assert (repo / ".git").exists()
    assert (repo / "src" / "repertoire_repo" / "core.py").is_file()

    # Explicit load (Add Repo flow) unhides the repo and restores its listing.
    reloaded = service.load_project(str(repo))
    assert reloaded["cache_hit"] is False
    assert any(p.slug == slug for p in service.list_projects())


def test_workspace_service_wave28_enrichment_prioritize_and_multiphase_status(
    tmp_path: Path,
) -> None:
    """Verify Wave 28 project enrichment, commit prioritization, and 4-phase status."""
    import pytest

    repo = _init_sample_repo(tmp_path / "parent_box" / "w28_repo", "w28_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    loaded = service.load_project(str(repo))
    slug = loaded["metadata"]["slug"]

    listed = service.list_projects()
    enriched = service.enrich_project_entry(listed[0])
    assert enriched["cache_state"] == "ready"
    assert enriched["parent_dir"] == "parent_box"
    assert enriched["payload_size_bytes"] > 0
    assert enriched["last_error"] == ""
    assert enriched["last_checked_at"] != ""

    # Multiphase status exposes all 4 stages and honest defaults.
    status = service.get_project_status(slug)
    stage_ids = [stage["id"] for stage in status["stages"]]
    assert stage_ids == ["skeleton", "head_ast", "parent_diff", "backfill"]
    assert status["eta_label"] == "ETA unknown"
    assert status["errors"] == []
    assert status["skipped"] == []
    assert status["provisional_metrics"] is False
    assert isinstance(status["elapsed_s"], float)

    # Prioritize promotes commit SHAs to the front of the queue and rejects bad inputs.
    res_a = service.prioritize_commit(slug, "abcdef1234")
    assert res_a == {"ok": True, "slug": slug, "sha": "abcdef1234"}
    res_b = service.prioritize_commit(slug, "1234567")
    assert res_b == {"ok": True, "slug": slug, "sha": "1234567"}

    with pytest.raises(ValueError, match="hexadecimal"):
        service.prioritize_commit(slug, "not-a-sha")


def test_workspace_service_wave30_priority_backfill_and_previous_project(
    tmp_path: Path,
) -> None:
    """Verify consume_priority_backfill ordering, previous_project tracking, and monotonicity."""
    repo_a = _init_sample_repo(tmp_path / "repo_a", "repo_a")
    repo_b = _init_sample_repo(tmp_path / "repo_b", "repo_b")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    loaded_a = service.load_project(str(repo_a))
    slug_a = loaded_a["metadata"]["slug"]
    status_a = service.get_project_status(slug_a)
    assert status_a["provisional_metrics"] is False
    assert status_a["previous_project"] == ""

    loaded_b = service.load_project(str(repo_b))
    slug_b = loaded_b["metadata"]["slug"]
    status_b = service.get_project_status(slug_b)
    assert status_b["provisional_metrics"] is False
    assert status_b["previous_project"] == slug_a

    # Queue priority commit and verify target + immediate neighbors drain first.
    s0 = "0" * 10
    s1 = "1" * 10
    s2 = "2" * 10
    s3 = "3" * 10
    s4 = "4" * 10
    unknown = "f" * 10
    service.prioritize_commit(slug_b, unknown)
    service.prioritize_commit(slug_b, s2)
    ordered = service.consume_priority_backfill(slug_b, [s0, s1, s2, s3, s4])
    assert ordered == [s2, s1, s3, s0, s4]

    # Queue is drained after consume_priority_backfill returns.
    assert service.consume_priority_backfill(slug_b, [s0, s1, s2, s3, s4]) == [s0, s1, s2, s3, s4]

    # Stage current counters must never regress across status polls.
    with service._bg_lock:
        service._progress_by_slug[slug_b] = {
            "slug": slug_b,
            "active": True,
            "stage": "backfill",
            "label": "Backfilling",
            "current": 4,
            "total": 10,
            "percent": 40,
            "elapsed_s": 1.0,
            "cancelled": False,
        }
    poll_1 = service.get_project_status(slug_b)
    backfill_1 = next(s for s in poll_1["stages"] if s["id"] == "backfill")
    assert backfill_1["current"] == 4
    assert poll_1["provisional_metrics"] is True

    with service._bg_lock:
        service._progress_by_slug[slug_b]["current"] = 2
    poll_2 = service.get_project_status(slug_b)
    backfill_2 = next(s for s in poll_2["stages"] if s["id"] == "backfill")
    assert backfill_2["current"] == 4
