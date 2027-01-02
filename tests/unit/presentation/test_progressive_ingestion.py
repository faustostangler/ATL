"""Unit tests for Wave 30b HEAD-first progressive ingestion and live backfill."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from atl.code_analysis.application.use_cases import BlobAstCache, BuildRepoSnapshotUseCase
from atl.contracts.ast_types import (
    ClassInfo,
    DocInfo,
    FunctionInfo,
    ImportEvidence,
    ModuleSnapshot,
    RepoSnapshot,
    TestModuleInfo,
)
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import BranchRecord, CommitRecord
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter
from atl.presentation.composition import (
    COMPLETE_METRICS,
    PROVISIONAL_METRICS,
    AtlasOrchestrator,
    RepoLayout,
)
from atl.presentation.workspace_service import WorkspaceProjectService
from tests.unit.git_history.in_memory_adapter import InMemoryGitRepositoryAdapter


class _RecordingExtractor:
    """Stub extractor recording every parse call and supporting per-source failures."""

    def __init__(self, version: str = "1.0") -> None:
        self.extractor_version = version
        self.calls: list[str] = []

    @property
    def language_name(self) -> str:
        return "python"

    @property
    def supported_extensions(self) -> frozenset[str]:
        return frozenset({".py"})

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        self.calls.append(repo_path)
        if "RAISE_ERROR" in source:
            raise RuntimeError(f"boom parsing {repo_path}")
        return ModuleSnapshot(
            module=repo_path.replace("/", ".").removesuffix(".py"),
            path=repo_path,
            doc=DocInfo(summary="Demo module."),
            classes=(
                ClassInfo(
                    name="Demo",
                    lineno=1,
                    end_lineno=5,
                    methods=(
                        FunctionInfo(
                            name="run",
                            signature="run(self) -> int",
                            lineno=2,
                            end_lineno=4,
                            is_method=True,
                        ),
                    ),
                ),
            ),
            import_evidences=(ImportEvidence(target_module="os", lineno=1, resolution="external"),),
            context="core",
            layer="domain",
            loc=5,
        )

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        return None


def _make_chain(count: int) -> tuple[list[CommitRecord], tuple[BranchRecord, ...]]:
    """Build a linear commit chain of length `count` oldest-to-newest."""
    commits: list[CommitRecord] = []
    prev_sha: str | None = None
    for idx in range(count):
        sha = f"{idx + 1:040x}"
        commits.append(
            CommitRecord(
                sha=sha,
                short_sha=sha[:7],
                parent=prev_sha,
                parents=(prev_sha,) if prev_sha else (),
                iso_date=f"2026-01-{(idx % 28) + 1:02d}T00:00:00Z",
                file_ts=1767225600 + idx * 60,
                author="Dev",
                subject=f"feat: commit {idx}",
                body="",
                refs=(),
                changed_files=(),
            )
        )
        prev_sha = sha
    branch = BranchRecord(
        name="main",
        tip_sha=commits[-1].short_sha,
        full_tip_sha=commits[-1].sha,
        is_default=True,
        is_current=True,
        commit_shas=tuple(c.sha for c in commits),
    )
    return commits, (branch,)


def test_blob_ast_cache_persists_to_disk_and_tracks_exact_counters(tmp_path: Path) -> None:
    """Disk-backed BlobAstCache avoids re-parsing across restarts and keeps exact counters."""
    cache_path = tmp_path / "blob_ast_cache.json"
    source = "class Demo:\n    pass\n"
    c1_rec, c2_rec = _make_chain(2)[0]
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (c1_rec, c2_rec)},
        current_branch="main",
        files_by_rev={
            c1_rec.sha: {"src/app/a.py": source, "src/app/b.py": source},
            c2_rec.sha: {"src/app/a.py": source, "src/app/b.py": source},
        },
        head_sha=c2_rec.sha,
    )

    # First run populates cache and flushes to disk.
    ext1 = _RecordingExtractor()
    cache1 = BlobAstCache(persist_path=cache_path)
    uc1 = BuildRepoSnapshotUseCase(adapter, (ext1,), blob_cache=cache1)
    uc1.execute(rev=c1_rec.sha, src_root="src", tests_root="tests", root_pkg="app")
    cache1.save_to_disk()

    assert cache_path.is_file()
    assert cache1.stats() == {
        "hits": 0,
        "misses": 2,
        "blobs_read": 2,
        "files_parsed": 2,
    }

    # Second instance warms from disk and serves unchanged files with zero parses.
    ext2 = _RecordingExtractor()
    cache2 = BlobAstCache(persist_path=cache_path)
    uc2 = BuildRepoSnapshotUseCase(adapter, (ext2,), blob_cache=cache2)
    snap = uc2.execute(rev=c2_rec.sha, src_root="src", tests_root="tests", root_pkg="app")

    assert len(snap.modules) == 2
    assert ext2.calls == []
    assert cache2.stats() == {
        "hits": 2,
        "misses": 0,
        "blobs_read": 2,
        "files_parsed": 0,
    }


def test_blob_ast_cache_ignores_corrupt_disk_file(tmp_path: Path) -> None:
    """Corrupt JSON cache file is safely ignored instead of crashing ingestion."""
    cache_path = tmp_path / "blob_ast_cache.json"
    cache_path.write_text("{not valid json", encoding="utf-8")

    cache = BlobAstCache(persist_path=cache_path)
    assert cache.load_from_disk() == 0
    assert cache.stats() == {"hits": 0, "misses": 0, "blobs_read": 0, "files_parsed": 0}


def test_synthesize_head_fast_path_emits_gen1_without_parsing_history(tmp_path: Path) -> None:
    """Fast-path parses only target commit and queues every other commit in DAG."""
    commits, _branches = _make_chain(6)
    files_by_rev = {
        c.sha: {"src/app/__init__.py": "", "src/app/mod.py": f"X = {i}\n"}
        for i, c in enumerate(commits)
    }
    git_repo = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": tuple(commits)},
        current_branch="main",
        files_by_rev=files_by_rev,
        head_sha=commits[-1].sha,
    )
    layout = RepoLayout(
        repo_root=tmp_path,
        repo_name="demo",
        brand_mark="DEM",
        src_root="src",
        root_pkg="app",
        tests_root="tests",
    )

    (
        payload,
        _layout,
        _zone_policy,
        _commits,
        _branches,
        snapshot_by_sha,
        _deltas,
        _builder,
        _git,
        timings,
    ) = AtlasOrchestrator(tmp_path).synthesize_head_fast_path(
        git_repo_override=git_repo,
        layout_override=layout,
    )

    # Exactly one snapshot (target HEAD) is parsed during fast-path.
    assert list(snapshot_by_sha.keys()) == [commits[-1].sha]
    assert payload["payload_generation"] == 1
    assert payload["provisional_metrics"] is True
    summary = payload["ingestion_summary"]
    assert summary["known_commits"] == 6
    assert summary["ready_commits"] == 1
    assert summary["queued_commits"] == 5
    assert summary["partial_commits"] == 0
    assert summary["failed_commits"] == 0
    assert summary["target_sha"] == commits[-1].sha
    assert summary["complete_metrics"] == list(COMPLETE_METRICS)
    assert summary["provisional_metrics"] == list(PROVISIONAL_METRICS)
    assert set(summary["phase_timings_ms"]) == {
        "discover",
        "git_history",
        "head_ast",
        "synthesize_head",
        "backfill",
    }
    assert timings["discover"] >= 0

    states = [c["ingestion_state"] for c in payload["commits"]]
    assert states == ["queued", "queued", "queued", "queued", "queued", "ready"]
    assert all(c["ingestion_error"] == "" for c in payload["commits"])
    assert all(c["skipped_files"] == [] for c in payload["commits"])


def test_run_incremental_backfill_honors_priority_and_isolates_failures(tmp_path: Path) -> None:
    """Backfill preempts to selected SHA and isolates per-commit parse errors."""
    commits, branches = _make_chain(5)
    bad_sha = commits[1].sha
    prio_sha = commits[0].sha
    files_by_rev = {
        c.sha: {
            "src/app/mod.py": "RAISE_ERROR\n" if c.sha == bad_sha else f"VAL = {i}\n",
        }
        for i, c in enumerate(commits)
    }
    git_repo = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": tuple(commits)},
        current_branch="main",
        files_by_rev=files_by_rev,
        head_sha=commits[-1].sha,
    )
    layout = RepoLayout(
        repo_root=tmp_path,
        repo_name="demo",
        brand_mark="DEM",
        src_root="src",
        root_pkg="app",
        tests_root="tests",
    )
    zone_policy = ZonePolicy.default_hexagonal("app")
    builder = BuildRepoSnapshotUseCase(git_repo, (_RecordingExtractor(),), zone_policy=zone_policy)
    head_snap = builder.execute(
        rev=commits[-1].sha,
        src_root="src",
        tests_root="tests",
        root_pkg="app",
    )
    snapshot_by_sha: dict[str, RepoSnapshot] = {commits[-1].sha: head_snap}
    deltas_by_sha: dict[str, list[Any]] = {commits[-1].sha: []}

    order_seen: list[str] = []
    generations_seen: list[int] = []

    def _selector(remaining: list[str]) -> str | None:
        if prio_sha in remaining:
            return prio_sha
        return remaining[0] if remaining else None

    def _on_ready(gen: int, _payload: dict[str, Any], entry: dict[str, Any]) -> None:
        generations_seen.append(gen)
        order_seen.append(str(entry["sha"]))

    final_payload = AtlasOrchestrator(tmp_path).run_incremental_backfill(
        commits=commits,
        branches=branches,
        layout=layout,
        zone_policy=zone_policy,
        snapshot_by_sha=snapshot_by_sha,
        deltas_by_sha=deltas_by_sha,
        git_repo=git_repo,
        snapshot_builder=builder,
        next_commit_selector=_selector,
        on_commit_ready=_on_ready,
        cancel_event=threading.Event(),
        start_generation=1,
        target_sha=commits[-1].sha,
    )

    assert order_seen[0] == prio_sha
    assert generations_seen == [2, 3, 4, 5]
    assert final_payload["provisional_metrics"] is False
    assert final_payload["ingestion_summary"]["ready_commits"] == 4
    assert final_payload["ingestion_summary"]["failed_commits"] == 1
    assert final_payload["ingestion_summary"]["queued_commits"] == 0

    by_sha = {c["sha"]: c for c in final_payload["commits"]}
    assert by_sha[commits[-1].sha]["ingestion_state"] == "ready"
    assert by_sha[bad_sha]["ingestion_state"] == "failed"
    assert "boom parsing" in by_sha[bad_sha]["ingestion_error"]


def test_get_project_status_keeps_eta_seconds_none_before_two_measured_commits(
    tmp_path: Path,
) -> None:
    """Status endpoint never invents eta_seconds before >= 2 backfill commits finish."""
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir)
    slug = "demo-12345678"

    # Simulate an active backfill with only 1 completed commit measured.
    with service._bg_lock:
        service._refreshing_slugs.add(slug)
        service._backfill_started_at[slug] = time.monotonic() - 1.5
        service._backfill_completed_count[slug] = 1
        service._payload_generation_by_slug[slug] = 2
        service._ingestion_summary_by_slug[slug] = {
            "known_commits": 10,
            "ready_commits": 2,
            "queued_commits": 8,
            "partial_commits": 0,
            "failed_commits": 0,
            "target_sha": "a" * 40,
            "complete_metrics": list(COMPLETE_METRICS),
            "provisional_metrics": list(PROVISIONAL_METRICS),
            "cache_stats": {"hits": 1, "misses": 2, "blobs_read": 3, "files_parsed": 2},
            "phase_timings_ms": {
                "discover": 1,
                "git_history": 2,
                "head_ast": 3,
                "synthesize_head": 4,
                "backfill": 5,
            },
        }
        service._cache_stats_by_slug[slug] = {
            "hits": 1,
            "misses": 2,
            "blobs_read": 3,
            "files_parsed": 2,
        }

    status_one = service.get_project_status(slug)
    assert status_one["payload_generation"] == 2
    assert status_one["eta_seconds"] is None
    assert status_one["rate_commits_per_sec"] is not None

    # Once >= 2 commits are measured, honest eta_seconds is computed from measured rate.
    with service._bg_lock:
        service._backfill_completed_count[slug] = 3
    status_three = service.get_project_status(slug)
    assert isinstance(status_three["eta_seconds"], float)
    assert status_three["eta_seconds"] >= 0.0


def test_head_fast_path_skips_upfront_diff_tree_and_hydrates_lazily(tmp_path: Path) -> None:
    """Verify fast-path passes include_changed_files=False and hydrates changed_files lazily."""
    repo_root = tmp_path / "repo"
    (repo_root / "src" / "demo").mkdir(parents=True)
    (repo_root / "src" / "demo" / "__init__.py").write_text("", encoding="utf-8")
    (repo_root / "src" / "demo" / "app.py").write_text("def run() -> int:\n    return 1\n")

    import subprocess

    def _git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo_root), *args], check=True, capture_output=True)

    _git("init", "-b", "main")
    _git("config", "user.email", "test@example.com")
    _git("config", "user.name", "Test")
    _git("add", ".")
    _git("commit", "-m", "initial")
    (repo_root / "src" / "demo" / "app.py").write_text("def run() -> int:\n    return 2\n")
    _git("add", ".")
    _git("commit", "-m", "second")

    adapter = SubprocessGitAdapter(repo_root)
    calls: list[str] = []
    original_list = adapter.list_commit_changed_files

    def _spy(sha: str, *, is_merge: bool = False) -> tuple[Any, ...]:
        calls.append(sha)
        return original_list(sha, is_merge=is_merge)

    adapter.list_commit_changed_files = _spy  # type: ignore[method-assign]
    orch = AtlasOrchestrator(repo_root)
    (
        payload,
        layout,
        zone_policy,
        commits,
        branches,
        snaps,
        deltas,
        builder,
        git_repo,
        timings,
    ) = orch.synthesize_head_fast_path(target="main", all_branches=True, git_repo_override=adapter)
    assert payload["payload_generation"] == 1
    assert len(calls) == 1, f"Expected only HEAD diff-tree hydrated, got {len(calls)}"
    assert payload["branches"], "Expected non-empty branches metadata"
    assert (len(commits) - 1) in payload["branches"][0]["commit_indices"], (
        "Active branch commit_indices must reference full DAG positions, not [0]"
    )

    orch.run_incremental_backfill(
        commits=commits,
        branches=branches,
        layout=layout,
        zone_policy=zone_policy,
        snapshot_by_sha=snaps,
        deltas_by_sha=deltas,
        git_repo=git_repo,
        snapshot_builder=builder,
        base_payload=payload,
        phase_timings_ms=timings,
    )
    assert len(calls) == 2, f"Expected lazy hydration during backfill, got {len(calls)}"
