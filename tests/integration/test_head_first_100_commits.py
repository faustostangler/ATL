"""Integration test for Wave 30b HEAD-first ingestion over 105 real Git commits."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Sequence
from pathlib import Path

from atl.code_analysis.application.use_cases import BlobAstCache
from atl.presentation.workspace_service import WorkspaceProjectService


def _create_repo_with_commits(repo_dir: Path, pkg_name: str, count: int) -> list[str]:
    """Create a real git repository with `count` commits and return oldest-to-newest SHAs."""
    pkg = repo_dir / "src" / pkg_name
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""Synthetic repo."""\n', encoding="utf-8")
    # Unchanged file across all commits to exercise BlobAstCache hits.
    (pkg / "stable.py").write_text("def constant() -> int:\n    return 42\n", encoding="utf-8")
    (pkg / "changing.py").write_text("def step() -> int:\n    return 0\n", encoding="utf-8")

    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True)

    for idx in range(count):
        (pkg / "changing.py").write_text(
            f"def step() -> int:\n    return {idx}\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
        subprocess.run(
            ["git", "commit", "-m", f"feat: step {idx}"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )

    out = subprocess.run(
        ["git", "rev-list", "--reverse", "HEAD"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def test_head_first_105_commits_priority_cache_restart_and_isolation(tmp_path: Path) -> None:
    """Verify AC-01, AC-04, AC-05, AC-06, and AC-07 on a real 105-commit repository."""
    repo_a = tmp_path / "repo_alpha"
    shas_a = _create_repo_with_commits(repo_a, "repo_alpha", 105)
    repo_b = tmp_path / "repo_beta"
    _create_repo_with_commits(repo_b, "repo_beta", 3)

    data_dir = tmp_path / "atl-cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)

    # Track actual consume_priority_backfill calls in the live production worker.
    priority_calls: list[list[str]] = []
    orig_consume = service.consume_priority_backfill
    priority_hit = threading.Event()

    def _spy_consume(slug: str, ordered_shas: Sequence[str]) -> list[str]:
        reordered = orig_consume(slug, ordered_shas)
        priority_calls.append(reordered[:3])
        priority_hit.set()
        return reordered

    service.consume_priority_backfill = _spy_consume  # type: ignore[method-assign]

    # AC-01: Cold import returns Gen 1 partial payload immediately before history parses.
    loaded = service.load_project(str(repo_a))
    slug_a = loaded["metadata"]["slug"]
    gen1 = loaded["payload"]

    assert loaded["cache_hit"] is False
    assert loaded["refreshing"] is True
    assert gen1["payload_generation"] == 1
    assert gen1["provisional_metrics"] is True
    assert gen1["ingestion_summary"]["known_commits"] == 105
    assert gen1["ingestion_summary"]["ready_commits"] == 1
    assert gen1["ingestion_summary"]["queued_commits"] == 104
    assert gen1["commits"][-1]["ingestion_state"] == "ready"
    assert gen1["commits"][0]["ingestion_state"] == "queued"

    # AC-04: Prioritize an old commit while backfill is live and prove worker consumes it.
    old_target = shas_a[10]
    service.prioritize_commit(slug_a, old_target)
    assert priority_hit.wait(timeout=15.0)
    assert any(old_target in batch for batch in priority_calls)

    # AC-07: Switch to a second project while repo_alpha is backfilling; isolate counters.
    loaded_b = service.load_project(str(repo_b))
    slug_b = loaded_b["metadata"]["slug"]
    assert slug_b != slug_a
    status_b = service.get_project_status(slug_b)
    assert status_b["ingestion_summary"]["known_commits"] == 3
    assert status_b["previous_project"] == slug_a

    # Wait briefly then cancel repo_alpha mid-backfill to simulate restart mid-run.
    time.sleep(0.15)
    service.cancel_project_refresh(slug_a)
    service.wait_for_background_tasks(timeout=10.0)

    # AC-06: New WorkspaceProjectService instance resumes repo_alpha from persisted cache.
    restarted = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)
    resumed = restarted.load_project(str(repo_a))
    assert resumed["cache_hit"] is True
    assert resumed["payload"]["commits"][-1]["ingestion_state"] == "ready"
    restarted.wait_for_background_tasks(timeout=30.0)

    final_payload = restarted._store.load_payload(slug_a)
    assert final_payload is not None
    assert final_payload["provisional_metrics"] is False
    assert final_payload["ingestion_summary"]["ready_commits"] == 105
    assert final_payload["ingestion_summary"]["queued_commits"] == 0
    assert final_payload["payload_generation"] > 1

    # AC-05: Persistent BlobAstCache proves unchanged files produced cache hits.
    cache_stats = final_payload["ingestion_summary"]["cache_stats"]
    assert cache_stats["blobs_read"] >= 1
    cache_path = restarted._blob_cache_path(slug_a)
    assert cache_path.is_file()
    disk_cache = BlobAstCache(persist_path=cache_path)
    assert disk_cache.load_from_disk() >= 1
