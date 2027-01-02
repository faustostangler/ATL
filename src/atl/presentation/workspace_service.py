"""Workspace repository discovery and cache-backed project service.

Implements `WorkspaceServicePort` at the Composition Root so the Publishing
HTTP layer never imports sibling bounded contexts. Remote repositories use a
zero-clone `git ls-remote` freshness check, self-cleaning ephemeral bare clones,
and optional GitHub REST API fallback. All cached artifacts live under
`data_dir/projects/<slug>/` with zero persistent clones on disk.
"""

import re
import threading
import time
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.domain.errors import SynthesisCancelledError
from atl.code_analysis.application.use_cases import BlobAstCache, BuildRepoSnapshotUseCase
from atl.code_analysis.infrastructure.tree_sitter_extractor import default_language_extractors
from atl.config import AtlasSettings
from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ProjectMetadata, ZonePolicy
from atl.contracts.git_types import BranchRecord, CommitRecord
from atl.git_history.application.use_cases import CollectBranchGraphUseCase
from atl.git_history.domain.errors import GitCommandError
from atl.git_history.domain.remote import parse_github_owner_repo
from atl.git_history.infrastructure.github_api_git import GitHubApiRepositoryAdapter
from atl.git_history.infrastructure.remote_git import (
    ephemeral_bare_clone,
    probe_remote_branch_tips,
)
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter
from atl.presentation.composition import (
    AtlasOrchestrator,
    ProgressCallback,
    RepoLayout,
    build_ingestion_summary,
    detect_repo_layout,
    detect_repo_layout_from_git,
    empty_cache_stats,
    empty_phase_timings_ms,
)
from atl.publishing.domain.errors import InvalidSlugError, ProjectStoreError
from atl.publishing.domain.html_escaping import assemble_atlas_document
from atl.publishing.domain.project_store import (
    build_project_slug,
    compute_branch_tips_fingerprint,
    derive_repo_name_from_url,
    is_cache_fresh,
    is_remote_git_url,
    validate_project_slug,
)
from atl.publishing.infrastructure.assets import PackageAssetLoader
from atl.publishing.infrastructure.project_store import FilesystemProjectCacheStore

_SKIP_SCAN_DIRS = frozenset(
    {
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "env",
        "dist",
        "build",
        "_site",
        "mutants",
        "datasets",
        "datasets_original",
        "data",
    }
)


_MAX_DISPLAY_NAME_LENGTH = 80
_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
_MAX_DIAGNOSTIC_ITEMS = 50


def _derive_parent_dir(meta: ProjectMetadata) -> str:
    """Derive parent directory basename or remote owner for homonym disambiguation."""
    if meta.source_kind == "remote" and meta.source_url:
        gh_ref = parse_github_owner_repo(meta.source_url)
        if gh_ref is not None:
            return gh_ref[0]
        return Path(meta.source_url.rstrip("/")).parent.name
    if meta.repo_path:
        return Path(meta.repo_path).parent.name
    return ""


def _stage_pct(current: int, total: int | None) -> int | None:
    """Compute integer percentage strictly when `total` is a positive integer."""
    if total is None or total <= 0:
        return None
    return max(0, min(100, round((current / total) * 100)))


def _format_eta_label(elapsed_s: float, current: int, total: int | None, *, active: bool) -> str:
    """Return an explicit remaining time range estimate or `'ETA unknown'`."""
    if not active or elapsed_s <= 0.0 or total is None or total <= 0 or current <= 0:
        return "ETA unknown"
    if current >= total:
        return "ETA unknown"
    rate = current / elapsed_s
    if rate <= 0.0:
        return "ETA unknown"
    rem = (total - current) / rate
    low = max(1, int(rem * 0.8))
    high = max(low + 1, int(rem * 1.25))
    return f"~{low}-{high}s remaining"


def _build_multiphase_stages(
    *,
    meta: ProjectMetadata | None,
    progress: dict[str, Any],
    refreshing: bool,
    error: str,
) -> tuple[list[dict[str, Any]], bool]:
    """Map internal synthesis stage telemetry into the 4-phase Wave 28 contract."""
    raw_stage = str(progress.get("stage", "idle"))
    current = max(0, int(progress.get("current", 0) or 0))
    raw_total = progress.get("total", 0)
    total = raw_total if isinstance(raw_total, int) and raw_total > 0 else None
    is_cached = meta is not None and meta.status == "cached"

    # Populate terminal completed stages when cached and idle.
    if not refreshing and raw_stage in ("done", "idle") and is_cached and not error:
        stages = [
            {
                "id": "skeleton",
                "label": "Commit skeleton",
                "status": "done",
                "current": 1,
                "total": 1,
                "pct": 100,
            },
            {
                "id": "head_ast",
                "label": "HEAD AST",
                "status": "done",
                "current": 1,
                "total": 1,
                "pct": 100,
            },
            {
                "id": "parent_diff",
                "label": "Parent diff",
                "status": "done",
                "current": 1,
                "total": 1,
                "pct": 100,
            },
            {
                "id": "backfill",
                "label": "History backfill",
                "status": "done",
                "current": 1,
                "total": 1,
                "pct": 100,
            },
        ]
        return stages, False

    # Map active or failed stages sequentially across progressive phases.
    phase_order = ("skeleton", "head_ast", "parent_diff", "backfill")
    stage_to_phase = {
        "discover": "skeleton",
        "git_history": "skeleton",
        "extract_ast": "head_ast",
        "synthesize": "parent_diff",
        "backfill": "backfill",
    }
    labels = {
        "skeleton": "Commit skeleton",
        "head_ast": "HEAD AST",
        "parent_diff": "Parent diff",
        "backfill": "History backfill",
    }

    active_phase = stage_to_phase.get(raw_stage)
    active_idx = phase_order.index(active_phase) if active_phase is not None else -1

    stages = []
    for idx, phase_id in enumerate(phase_order):
        if raw_stage == "error" and (idx == active_idx or (active_idx == -1 and idx == 0)):
            stage_status = "failed"
            s_cur, s_tot = current, total
        elif active_idx >= 0 and idx < active_idx:
            stage_status = "done"
            s_cur, s_tot = 1, 1
        elif active_idx >= 0 and idx == active_idx:
            stage_status = "running" if refreshing else "pending"
            s_cur, s_tot = current, total
        else:
            stage_status = "pending"
            s_cur, s_tot = 0, None

        stages.append(
            {
                "id": phase_id,
                "label": labels[phase_id],
                "status": stage_status,
                "current": s_cur,
                "total": s_tot,
                "pct": _stage_pct(s_cur, s_tot),
            }
        )

    provisional_metrics = refreshing or (0 <= active_idx < 3)
    return stages, provisional_metrics


def _validate_display_name(display_name: str) -> str:
    """Validate and normalize a user-supplied repertoire display name."""
    if not isinstance(display_name, str):
        raise ValueError("display_name must be a string")
    cleaned = display_name.strip()
    if not cleaned:
        raise ValueError("display_name must not be empty")
    if len(cleaned) > _MAX_DISPLAY_NAME_LENGTH:
        raise ValueError(f"display_name must be <= {_MAX_DISPLAY_NAME_LENGTH} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("display_name must not contain control characters")
    return cleaned


def discover_git_repositories(workspace_dir: Path, *, max_depth: int = 2) -> list[Path]:
    """Locate valid git repositories beneath `workspace_dir` up to `max_depth`.

    Args:
        workspace_dir: Root directory to scan for git repositories.
        max_depth: Maximum subdirectory depth inspected below `workspace_dir`.

    Returns:
        Sorted list of resolved repository root paths containing `.git`.
    """
    root = workspace_dir.resolve()
    if not root.is_dir():
        return []

    found: dict[Path, None] = {}

    def _walk(current: Path, depth: int) -> None:
        if (current / ".git").exists():
            found[current.resolve()] = None
            return
        if depth >= max_depth:
            return
        try:
            children = sorted(current.iterdir())
        except OSError:
            return
        for child in children:
            if not child.is_dir() or child.name.startswith("."):
                continue
            if child.name in _SKIP_SCAN_DIRS:
                continue
            _walk(child, depth + 1)

    _walk(root, 0)
    return sorted(found)


class WorkspaceProjectService:
    """`WorkspaceServicePort` implementation backed by `FilesystemProjectCacheStore`."""

    def __init__(
        self,
        *,
        data_dir: Path,
        workspace_dir: Path | None = None,
        default_repo: Path | None = None,
        settings: AtlasSettings | None = None,
    ) -> None:
        """Initialize the workspace service with cache directory and optional scan root."""
        self._store = FilesystemProjectCacheStore(data_dir)
        self._settings = settings or AtlasSettings()
        self._workspace_dir = workspace_dir.resolve() if workspace_dir is not None else None
        self._default_repo = default_repo.resolve() if default_repo is not None else None
        self._asset_loader = PackageAssetLoader()
        self._bg_lock = threading.Lock()
        self._workspace_refreshing = False
        self._refreshing_slugs: set[str] = set()
        self._refresh_errors: dict[str, str] = {}
        self._last_checked_at: dict[str, str] = {}
        self._errors_by_slug: dict[str, list[str]] = {}
        self._skipped_by_slug: dict[str, list[str]] = {}
        self._priority_shas: dict[str, list[str]] = {}
        self._progress_by_slug: dict[str, dict[str, Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._active_build_slug: str = ""
        self._previous_project_slug: str = ""
        self._current_project_slug: str = ""
        self._last_stage_currents: dict[str, dict[str, int]] = {}
        self._writer_locks: dict[str, threading.Lock] = {}
        self._run_ids: dict[str, int] = {}
        self._backfill_started_at: dict[str, float] = {}
        self._backfill_completed_count: dict[str, int] = {}
        self._cache_stats_by_slug: dict[str, dict[str, int]] = {}
        self._ingestion_summary_by_slug: dict[str, dict[str, Any]] = {}
        self._payload_generation_by_slug: dict[str, int] = {}
        self._current_item_by_slug: dict[str, str] = {}
        self._bg_threads: list[threading.Thread] = []

        # Persist initial workspace directory so tracked roots survive restarts.
        if self._workspace_dir is not None and self._workspace_dir.is_dir():
            self._store.add_workspace_root(self._workspace_dir.as_posix())

    def _register_bg_thread(self, thread: threading.Thread) -> None:
        """Track a live background worker thread and prune finished handles."""
        with self._bg_lock:
            self._bg_threads = [t for t in self._bg_threads if t.is_alive()]
            self._bg_threads.append(thread)

    def wait_for_background_tasks(self, timeout: float = 5.0) -> None:
        """Join all currently running background scan and refresh threads."""
        while True:
            with self._bg_lock:
                active = [t for t in self._bg_threads if t.is_alive()]
                self._bg_threads = active
            if not active:
                return
            for thread in active:
                thread.join(timeout=timeout)
            with self._bg_lock:
                still_alive = [t for t in self._bg_threads if t.is_alive()]
                if not still_alive:
                    self._bg_threads = []
                    return

    def is_workspace_refreshing(self) -> bool:
        """Return `True` while a background workspace scan thread is active."""
        with self._bg_lock:
            return self._workspace_refreshing

    def _effective_remote_max_commits(self) -> int | None:
        """Convert configured `remote_max_commits` (0 = unlimited) into optional limit."""
        return self._settings.remote_max_commits if self._settings.remote_max_commits > 0 else None

    def _branch_tips(self, repo_path: Path) -> dict[str, str]:
        """Collect branch tip SHAs for fingerprint computation."""
        git_repo = SubprocessGitAdapter(repo_path)
        branches = git_repo.list_local_branches()
        tips: dict[str, str] = {}
        for branch in branches:
            head_sha = git_repo.resolve_ref(branch)
            tips[branch] = head_sha
        if not tips:
            short_head, is_dirty = git_repo.get_head_info()
            tips["HEAD"] = f"{short_head}:{'dirty' if is_dirty else 'clean'}"
        return tips

    def _probe_remote_tips(self, url: str) -> dict[str, str]:
        """Probe remote branch tips via `ls-remote`, falling back to GitHub API."""
        try:
            return probe_remote_branch_tips(url)
        except GitCommandError as probe_err:
            gh_ref = parse_github_owner_repo(url)
            if gh_ref is None:
                raise ValueError(f"Failed to probe remote repository {url}: {probe_err}") from (
                    probe_err
                )
            owner, repo = gh_ref
            adapter = GitHubApiRepositoryAdapter(
                owner,
                repo,
                token=self._settings.github_token,
                max_commits=self._effective_remote_max_commits() or 40,
            )
            return adapter.list_branch_tips()

    def _resolve_cached_remote_url(self, cleaned: str) -> str | None:
        """Return saved remote URL if `cleaned` matches a cached remote project slug."""
        try:
            valid_slug = validate_project_slug(cleaned)
        except InvalidSlugError:
            return None
        cached = self._store.load_metadata(valid_slug)
        if cached is not None and cached.source_kind == "remote" and cached.source_url:
            return cached.source_url
        return None

    def _begin_progress(self, slug: str) -> tuple[threading.Event, ProgressCallback, float]:
        """Initialize active progress state and cooperative cancel event for `slug`."""
        cancel_event = threading.Event()
        started_at = time.monotonic()

        # Record initial progress snapshot and cancellation handle under lock.
        with self._bg_lock:
            self._cancel_events[slug] = cancel_event
            self._active_build_slug = slug
            self._progress_by_slug[slug] = {
                "slug": slug,
                "active": True,
                "stage": "discover",
                "label": "Starting analysis...",
                "current": 0,
                "total": 1,
                "percent": 2,
                "elapsed_s": 0.0,
                "cancelled": False,
            }

        def _callback(stage: str, label: str, current: int, total: int, percent: int) -> None:
            elapsed_s = round(time.monotonic() - started_at, 1)

            # Update progress snapshot under lock while preserving any cancellation signal.
            with self._bg_lock:
                entry = self._progress_by_slug.get(slug)
                was_cancelled = bool(entry.get("cancelled", False)) if entry is not None else False
                self._progress_by_slug[slug] = {
                    "slug": slug,
                    "active": True,
                    "stage": stage,
                    "label": label,
                    "current": current,
                    "total": total,
                    "percent": max(0, min(100, percent)),
                    "elapsed_s": elapsed_s,
                    "cancelled": was_cancelled or cancel_event.is_set(),
                }

        return cancel_event, _callback, started_at

    def _finish_progress(
        self,
        slug: str,
        *,
        cancelled: bool = False,
        error: str = "",
    ) -> None:
        """Finalize active progress tracking and clear live cancellation handle for `slug`."""
        with self._bg_lock:
            entry = self._progress_by_slug.get(slug)
            if entry is not None:
                existing_percent = int(entry.get("percent", 0))
                entry["active"] = False
                entry["cancelled"] = cancelled
                if cancelled:
                    entry["stage"] = "cancelled"
                    entry["label"] = "Analysis cancelled"
                    entry["percent"] = existing_percent
                elif error:
                    entry["stage"] = "error"
                    entry["label"] = error
                    entry["percent"] = existing_percent
                else:
                    entry["stage"] = "done"
                    entry["label"] = "Atlas ready"
                    entry["percent"] = 100
            self._cancel_events.pop(slug, None)
            if self._active_build_slug == slug:
                self._active_build_slug = ""

    def _synthesize_remote_project(
        self,
        url: str,
        slug: str,
        repo_name: str,
        fingerprint: str,
        cached_meta: ProjectMetadata | None,
    ) -> dict[str, Any]:
        """Synthesize and persist a remote repository payload via bare clone or GitHub API."""
        max_commits = self._effective_remote_max_commits()
        cancel_event, progress_cb, _ = self._begin_progress(slug)

        # Prefer self-cleaning ephemeral bare clone; fall back to GitHub REST API if blocked.
        try:
            try:
                with ephemeral_bare_clone(url) as bare_dir:
                    git_repo = SubprocessGitAdapter(bare_dir)
                    rev = git_repo.get_current_branch() or "HEAD"
                    layout = detect_repo_layout_from_git(git_repo, rev, repo_name, Path(repo_name))
                    payload, _, _, _, _, _ = AtlasOrchestrator(bare_dir).synthesize_payload(
                        all_branches=True,
                        include_worktree=False,
                        git_repo_override=git_repo,
                        layout_override=layout,
                        max_commits=max_commits,
                        progress_callback=progress_cb,
                        cancel_event=cancel_event,
                    )
            except GitCommandError as clone_err:
                gh_ref = parse_github_owner_repo(url)
                if gh_ref is None:
                    raise ValueError(
                        f"Failed to analyze remote repository {url}: {clone_err}"
                    ) from clone_err
                owner, repo = gh_ref
                gh_adapter = GitHubApiRepositoryAdapter(
                    owner,
                    repo,
                    token=self._settings.github_token,
                    max_commits=max_commits or 40,
                )
                rev = gh_adapter.get_current_branch() or "HEAD"
                layout = detect_repo_layout_from_git(gh_adapter, rev, repo_name, Path(repo_name))
                payload, _, _, _, _, _ = AtlasOrchestrator(Path.cwd()).synthesize_payload(
                    all_branches=True,
                    include_worktree=False,
                    git_repo_override=gh_adapter,
                    layout_override=layout,
                    max_commits=max_commits,
                    progress_callback=progress_cb,
                    cancel_event=cancel_event,
                )
        except SynthesisCancelledError as exc:
            self._finish_progress(slug, cancelled=True)
            raise InterruptedError("Analysis cancelled by user") from exc
        except Exception as exc:
            self._finish_progress(slug, error=str(exc))
            raise

        now_iso = datetime.now(UTC).isoformat()
        aliases = self._store.load_project_aliases()
        metadata = ProjectMetadata(
            slug=slug,
            repo_path=url,
            repo_name=layout.repo_name,
            brand_mark=layout.brand_mark,
            branch_tips_fingerprint=fingerprint,
            updated_at=now_iso,
            status="cached",
            has_offline_html=cached_meta.has_offline_html if cached_meta is not None else False,
            source_kind="remote",
            source_url=url,
            display_name=aliases.get(slug, cached_meta.display_name if cached_meta else ""),
            last_accessed_at=now_iso,
        )
        self._store.save_project(metadata, payload)
        saved_meta = self._store.load_metadata(slug) or metadata
        self._finish_progress(slug)
        return {
            "metadata": asdict(saved_meta),
            "payload": payload,
            "cache_hit": False,
            "refreshing": False,
        }

    def _synthesize_local_project(
        self,
        resolved: Path,
        slug: str,
        fingerprint: str,
        cached_meta: ProjectMetadata | None,
    ) -> dict[str, Any]:
        """Synthesize and persist a local repository payload without touching target repo."""
        cancel_event, progress_cb, _ = self._begin_progress(slug)
        layout = detect_repo_layout(resolved)

        # Synthesize payload cooperatively and leave existing cache untouched on cancellation.
        try:
            payload, _, _, _, _, _ = AtlasOrchestrator(resolved).synthesize_payload(
                all_branches=True,
                include_worktree=False,
                progress_callback=progress_cb,
                cancel_event=cancel_event,
            )
        except SynthesisCancelledError as exc:
            self._finish_progress(slug, cancelled=True)
            raise InterruptedError("Analysis cancelled by user") from exc
        except Exception as exc:
            self._finish_progress(slug, error=str(exc))
            raise

        now_iso = datetime.now(UTC).isoformat()
        aliases = self._store.load_project_aliases()
        metadata = ProjectMetadata(
            slug=slug,
            repo_path=resolved.as_posix(),
            repo_name=layout.repo_name,
            brand_mark=layout.brand_mark,
            branch_tips_fingerprint=fingerprint,
            updated_at=now_iso,
            status="cached",
            has_offline_html=cached_meta.has_offline_html if cached_meta is not None else False,
            source_kind="local",
            source_url="",
            display_name=aliases.get(slug, cached_meta.display_name if cached_meta else ""),
            last_accessed_at=now_iso,
        )
        self._store.save_project(metadata, payload)
        saved_meta = self._store.load_metadata(slug) or metadata
        self._finish_progress(slug)
        return {
            "metadata": asdict(saved_meta),
            "payload": payload,
            "cache_hit": False,
            "refreshing": False,
        }

    def _get_writer_lock(self, slug: str) -> threading.Lock:
        """Return the dedicated single-writer lock for `slug`."""
        with self._bg_lock:
            lock = self._writer_locks.get(slug)
            if lock is None:
                lock = threading.Lock()
                self._writer_locks[slug] = lock
            return lock

    def _blob_cache_path(self, slug: str) -> Path:
        """Return the persistent `BlobAstCache` JSON path under the project cache dir."""
        return (
            self._store._data_dir / "projects" / validate_project_slug(slug) / "blob_ast_cache.json"
        )

    def _next_run_id(self, slug: str) -> int:
        """Cancel any prior worker for `slug` and allocate a new monotonic run token."""
        with self._bg_lock:
            prev_event = self._cancel_events.get(slug)
            if prev_event is not None:
                prev_event.set()
            run_id = self._run_ids.get(slug, 0) + 1
            self._run_ids[slug] = run_id
            return run_id

    def _record_payload_telemetry(self, slug: str, payload: dict[str, Any]) -> None:
        """Update in-memory Wave 30b summary, generation, and cache stats from `payload`."""
        generation = int(payload.get("payload_generation", 0) or 0)
        summary = payload.get("ingestion_summary")
        if not isinstance(summary, dict):
            summary = build_ingestion_summary(
                commits_payload=payload.get("commits", []),
                target_sha=str(payload.get("head_sha", "")),
                cache_stats=empty_cache_stats(),
                phase_timings_ms=empty_phase_timings_ms(),
            )
        raw_cache = summary.get("cache_stats")
        cache_stats = dict(raw_cache) if isinstance(raw_cache, dict) else empty_cache_stats()
        with self._bg_lock:
            self._payload_generation_by_slug[slug] = generation
            self._ingestion_summary_by_slug[slug] = dict(summary)
            self._cache_stats_by_slug[slug] = cache_stats

    def _spawn_backfill_worker(
        self,
        *,
        slug: str,
        run_id: int,
        metadata: ProjectMetadata,
        base_payload: dict[str, Any],
        layout: RepoLayout,
        zone_policy: ZonePolicy,
        commits: Sequence[CommitRecord],
        branches: Sequence[BranchRecord],
        snapshot_by_sha: dict[str, RepoSnapshot],
        deltas_by_sha: dict[str, list[SymbolDelta]],
        git_repo: SubprocessGitAdapter,
        snapshot_builder: BuildRepoSnapshotUseCase,
        cancel_event: threading.Event,
        timings: dict[str, int],
        errors_by_sha: dict[str, str] | None = None,
    ) -> None:
        """Launch the single-writer live priority backfill thread for `(slug, run_id)`."""
        writer_lock = self._get_writer_lock(slug)
        started_at = time.monotonic()
        total_commits = max(1, len(commits))
        initial_ready = sum(
            1 for c in base_payload.get("commits", []) if c.get("ingestion_state") == "ready"
        )

        # Initialize active backfill status and rate/ETA baseline under lock.
        with self._bg_lock:
            if self._run_ids.get(slug) != run_id or cancel_event.is_set():
                return
            self._cancel_events[slug] = cancel_event
            self._refreshing_slugs.add(slug)
            self._active_build_slug = slug
            self._backfill_started_at[slug] = started_at
            self._backfill_completed_count[slug] = 0
            self._current_item_by_slug[slug] = ""
            self._progress_by_slug[slug] = {
                "slug": slug,
                "active": True,
                "stage": "backfill",
                "label": f"Backfilling history ({initial_ready}/{total_commits})",
                "current": initial_ready,
                "total": total_commits,
                "percent": min(99, max(10, int((initial_ready / total_commits) * 100))),
                "elapsed_s": 0.0,
                "cancelled": False,
            }

        pending_priority_tail: list[str] = []

        def _select_next(remaining_shas: list[str]) -> str | None:
            if not remaining_shas:
                return None
            remaining_set = set(remaining_shas)
            with self._bg_lock:
                has_new_priority = bool(self._priority_shas.get(slug))
            if has_new_priority:
                reordered = self.consume_priority_backfill(slug, remaining_shas)
                pending_priority_tail[:] = [sha for sha in reordered[1:] if sha in remaining_set]
                chosen = reordered[0] if reordered else remaining_shas[0]
            else:
                chosen = ""
                while pending_priority_tail:
                    candidate = pending_priority_tail.pop(0)
                    if candidate in remaining_set:
                        chosen = candidate
                        break
                if not chosen:
                    chosen = remaining_shas[0]
            with self._bg_lock:
                if self._run_ids.get(slug) == run_id:
                    self._current_item_by_slug[slug] = chosen[:7]
            return chosen

        def _on_commit_ready(
            generation: int,
            updated_payload: dict[str, Any],
            commit_entry: dict[str, Any],
        ) -> None:
            # Drop stale writes immediately when superseded by a newer run or cancel.
            with self._bg_lock:
                if self._run_ids.get(slug) != run_id or cancel_event.is_set():
                    return

            # Serialize atomic cache writes per slug via dedicated writer lock.
            with writer_lock:
                with self._bg_lock:
                    if self._run_ids.get(slug) != run_id or cancel_event.is_set():
                        return
                now_iso = datetime.now(UTC).isoformat()
                updated_meta = replace(metadata, updated_at=now_iso, last_accessed_at=now_iso)
                self._store.save_project(updated_meta, updated_payload)

            summary = updated_payload.get("ingestion_summary", {})
            ready_count = int(summary.get("ready_commits", 0))
            failed_count = int(summary.get("failed_commits", 0))
            terminal_count = ready_count + failed_count
            short_sha = str(commit_entry.get("short_sha", ""))
            elapsed_s = round(time.monotonic() - started_at, 2)
            with self._bg_lock:
                if self._run_ids.get(slug) != run_id:
                    return
                self._backfill_completed_count[slug] = (
                    self._backfill_completed_count.get(slug, 0) + 1
                )
                self._payload_generation_by_slug[slug] = generation
                if isinstance(summary, dict):
                    self._ingestion_summary_by_slug[slug] = dict(summary)
                    raw_cache = summary.get("cache_stats")
                    if isinstance(raw_cache, dict):
                        self._cache_stats_by_slug[slug] = dict(raw_cache)
                if commit_entry.get("ingestion_state") == "failed":
                    err_msg = str(commit_entry.get("ingestion_error", ""))
                    if err_msg:
                        bucket = self._errors_by_slug.setdefault(slug, [])
                        if len(bucket) < _MAX_DIAGNOSTIC_ITEMS:
                            bucket.append(f"{short_sha}: {err_msg}")
                has_pending = bool(updated_payload.get("provisional_metrics", False))
                self._current_item_by_slug[slug] = short_sha if has_pending else ""
                self._progress_by_slug[slug] = {
                    "slug": slug,
                    "active": has_pending,
                    "stage": "backfill" if has_pending else "done",
                    "label": (
                        f"Backfilling {short_sha} ({terminal_count}/{total_commits})"
                        if has_pending
                        else "Atlas ready"
                    ),
                    "current": terminal_count,
                    "total": total_commits,
                    "percent": min(99, int((terminal_count / total_commits) * 100))
                    if has_pending
                    else 100,
                    "elapsed_s": elapsed_s,
                    "cancelled": False,
                }

        def _worker() -> None:
            cancelled = False
            error_msg = ""
            try:
                AtlasOrchestrator(layout.repo_root).run_incremental_backfill(
                    commits=commits,
                    branches=branches,
                    layout=layout,
                    zone_policy=zone_policy,
                    snapshot_by_sha=snapshot_by_sha,
                    deltas_by_sha=deltas_by_sha,
                    git_repo=git_repo,
                    snapshot_builder=snapshot_builder,
                    base_payload=base_payload,
                    next_commit_selector=_select_next,
                    on_commit_ready=_on_commit_ready,
                    cancel_event=cancel_event,
                    errors_by_sha=errors_by_sha,
                    start_generation=int(base_payload.get("payload_generation", 1) or 1),
                    target_sha=str(base_payload.get("head_sha", "")),
                    phase_timings_ms=timings,
                )
                cancelled = cancel_event.is_set()
            except Exception as exc:
                error_msg = str(exc)
                with self._bg_lock:
                    if self._run_ids.get(slug) == run_id:
                        self._refresh_errors[slug] = error_msg
                        bucket = self._errors_by_slug.setdefault(slug, [])
                        if len(bucket) < _MAX_DIAGNOSTIC_ITEMS:
                            bucket.append(error_msg)
            finally:
                with self._bg_lock:
                    if self._run_ids.get(slug) == run_id:
                        self._refreshing_slugs.discard(slug)
                        self._current_item_by_slug[slug] = ""
                        self._cancel_events.pop(slug, None)
                        if self._active_build_slug == slug:
                            self._active_build_slug = ""
                        entry = self._progress_by_slug.get(slug)
                        if entry is not None:
                            entry["active"] = False
                            entry["cancelled"] = cancelled
                            if cancelled:
                                entry["stage"] = "cancelled"
                                entry["label"] = "Analysis cancelled"
                            elif error_msg:
                                entry["stage"] = "error"
                                entry["label"] = error_msg
                            else:
                                entry["stage"] = "done"
                                entry["label"] = "Atlas ready"
                                entry["percent"] = 100

        thread = threading.Thread(
            target=_worker,
            name=f"atl-backfill-{slug}",
            daemon=True,
        )
        self._register_bg_thread(thread)
        thread.start()

    def _synthesize_local_project_head_first(
        self,
        resolved: Path,
        slug: str,
        fingerprint: str,
        cached_meta: ProjectMetadata | None,
    ) -> dict[str, Any]:
        """Run fast-path HEAD synthesis, persist Gen 1 immediately, and spawn backfill."""
        run_id = self._next_run_id(slug)
        cancel_event, progress_cb, _ = self._begin_progress(slug)
        writer_lock = self._get_writer_lock(slug)
        blob_cache = BlobAstCache(persist_path=self._blob_cache_path(slug))

        # Execute fast-path HEAD synthesis without parsing any historical commit ASTs.
        try:
            (
                payload,
                layout,
                zone_policy,
                commits,
                branches_tuple,
                snapshot_by_sha,
                deltas_by_sha,
                snapshot_builder,
                git_repo,
                timings,
            ) = AtlasOrchestrator(resolved).synthesize_head_fast_path(
                all_branches=True,
                include_worktree=False,
                blob_cache=blob_cache,
                progress_callback=progress_cb,
                cancel_event=cancel_event,
            )
        except SynthesisCancelledError as exc:
            self._finish_progress(slug, cancelled=True)
            raise InterruptedError("Analysis cancelled by user") from exc
        except Exception as exc:
            self._finish_progress(slug, error=str(exc))
            raise

        now_iso = datetime.now(UTC).isoformat()
        aliases = self._store.load_project_aliases()
        metadata = ProjectMetadata(
            slug=slug,
            repo_path=resolved.as_posix(),
            repo_name=layout.repo_name,
            brand_mark=layout.brand_mark,
            branch_tips_fingerprint=fingerprint,
            updated_at=now_iso,
            status="cached",
            has_offline_html=cached_meta.has_offline_html if cached_meta is not None else False,
            source_kind="local",
            source_url="",
            display_name=aliases.get(slug, cached_meta.display_name if cached_meta else ""),
            last_accessed_at=now_iso,
        )

        # Persist Generation 1 payload atomically before releasing UI caller.
        with writer_lock:
            self._store.save_project(metadata, payload)
        saved_meta = self._store.load_metadata(slug) or metadata
        self._record_payload_telemetry(slug, payload)

        has_pending = bool(payload.get("provisional_metrics", False))
        if has_pending and isinstance(git_repo, SubprocessGitAdapter):
            self._spawn_backfill_worker(
                slug=slug,
                run_id=run_id,
                metadata=saved_meta,
                base_payload=payload,
                layout=layout,
                zone_policy=zone_policy,
                commits=commits,
                branches=branches_tuple,
                snapshot_by_sha=snapshot_by_sha,
                deltas_by_sha=deltas_by_sha,
                git_repo=git_repo,
                snapshot_builder=snapshot_builder,
                cancel_event=cancel_event,
                timings=timings,
            )
            return {
                "metadata": asdict(saved_meta),
                "payload": payload,
                "cache_hit": False,
                "refreshing": True,
            }

        self._finish_progress(slug)
        return {
            "metadata": asdict(saved_meta),
            "payload": payload,
            "cache_hit": False,
            "refreshing": False,
        }

    def _resume_local_backfill_from_cache(
        self,
        *,
        slug: str,
        resolved: Path,
        metadata: ProjectMetadata,
        cached_payload: dict[str, Any],
    ) -> bool:
        """Resume background backfill for a persisted partial payload using durable cache."""
        with self._bg_lock:
            if slug in self._refreshing_slugs:
                return True
        commits_list = cached_payload.get("commits", [])
        if not isinstance(commits_list, list):
            return False
        has_pending = any(
            c.get("ingestion_state") in ("queued", "partial")
            for c in commits_list
            if isinstance(c, dict)
        )
        if not has_pending:
            return False

        run_id = self._next_run_id(slug)
        cancel_event = threading.Event()
        layout = detect_repo_layout(resolved)
        zone_policy = ZonePolicy.default_hexagonal(layout.root_pkg)
        git_repo = SubprocessGitAdapter(resolved)
        target_branch = git_repo.get_current_branch() or "HEAD"
        commits_tuple, branches_tuple = CollectBranchGraphUseCase(git_repo).execute(
            default_target=target_branch,
            all_branches=True,
        )
        blob_cache = BlobAstCache(persist_path=self._blob_cache_path(slug))
        snapshot_builder = BuildRepoSnapshotUseCase(
            file_source=git_repo,
            extractors=default_language_extractors(),
            zone_policy=zone_policy,
            blob_cache=blob_cache,
        )
        errors_by_sha: dict[str, str] = {}
        ready_shas: dict[str, RepoSnapshot] = {}
        for entry in commits_list:
            if not isinstance(entry, dict):
                continue
            sha = str(entry.get("sha", ""))
            state = str(entry.get("ingestion_state", ""))
            if not sha:
                continue
            if state == "failed":
                errors_by_sha[sha] = str(entry.get("ingestion_error", ""))
            elif state == "ready":
                # Keep ready commit marked as already present without re-parsing AST.
                ready_shas[sha] = RepoSnapshot(rev=sha, commit_sha=sha)

        raw_summary = cached_payload.get("ingestion_summary", {})
        raw_timings = raw_summary.get("phase_timings_ms") if isinstance(raw_summary, dict) else None
        timings = dict(raw_timings) if isinstance(raw_timings, dict) else empty_phase_timings_ms()
        self._record_payload_telemetry(slug, cached_payload)
        self._spawn_backfill_worker(
            slug=slug,
            run_id=run_id,
            metadata=metadata,
            base_payload=cached_payload,
            layout=layout,
            zone_policy=zone_policy,
            commits=commits_tuple,
            branches=branches_tuple,
            snapshot_by_sha=ready_shas,
            deltas_by_sha={},
            git_repo=git_repo,
            snapshot_builder=snapshot_builder,
            cancel_event=cancel_event,
            timings=timings,
            errors_by_sha=errors_by_sha,
        )
        return True

    def _trigger_background_project_refresh(
        self,
        *,
        slug: str,
        is_remote: bool,
        target: str,
        repo_name: str,
        cached_meta: ProjectMetadata,
    ) -> bool:
        """Schedule a deduplicated background freshness check and optional rebuild."""
        with self._bg_lock:
            if slug in self._refreshing_slugs:
                return True
            self._refreshing_slugs.add(slug)
            self._refresh_errors.pop(slug, None)

        def _worker() -> None:
            try:
                if is_remote:
                    tips = self._probe_remote_tips(target)
                else:
                    tips = self._branch_tips(Path(target))
                fingerprint = compute_branch_tips_fingerprint(
                    tips,
                    all_branches=True,
                    include_worktree=False,
                )

                # Skip synthesis when cached branch tips fingerprint still matches live Git refs.
                if is_cache_fresh(
                    cached_meta.branch_tips_fingerprint,
                    fingerprint,
                    force_rebuild=False,
                ):
                    with self._bg_lock:
                        self._last_checked_at[slug] = datetime.now(UTC).isoformat()
                    return

                if is_remote:
                    self._synthesize_remote_project(
                        target,
                        slug,
                        repo_name,
                        fingerprint,
                        cached_meta,
                    )
                else:
                    self._synthesize_local_project(
                        Path(target),
                        slug,
                        fingerprint,
                        cached_meta,
                    )
            except InterruptedError:
                self._finish_progress(slug, cancelled=True)
                return
            except Exception as exc:
                now_iso = datetime.now(UTC).isoformat()
                with self._bg_lock:
                    self._refresh_errors[slug] = str(exc)
                    self._last_checked_at[slug] = now_iso
                    bucket = self._errors_by_slug.setdefault(slug, [])
                    if len(bucket) < _MAX_DIAGNOSTIC_ITEMS:
                        bucket.append(str(exc))
            finally:
                with self._bg_lock:
                    self._refreshing_slugs.discard(slug)

        thread = threading.Thread(
            target=_worker,
            name=f"atl-refresh-{slug}",
            daemon=True,
        )
        self._register_bg_thread(thread)
        thread.start()
        return True

    def _touch_cached_metadata(self, meta: ProjectMetadata) -> ProjectMetadata:
        """Persist updated `last_accessed_at` and apply persisted display alias."""
        aliases = self._store.load_project_aliases()
        updated = replace(
            meta,
            display_name=aliases.get(meta.slug, meta.display_name),
            last_accessed_at=datetime.now(UTC).isoformat(),
        )
        self._store.save_metadata(updated)
        return updated

    def _record_active_project(self, slug: str) -> None:
        """Track previous and current active project slugs across project switches."""
        with self._bg_lock:
            if self._current_project_slug and self._current_project_slug != slug:
                self._previous_project_slug = self._current_project_slug
            self._current_project_slug = slug

    def _load_remote_project(
        self,
        url: str,
        *,
        force_rebuild: bool,
        background_refresh: bool,
    ) -> dict[str, Any]:
        """Load remote repository via instant SWR cache or synchronous synthesis."""
        repo_name = derive_repo_name_from_url(url)
        slug = build_project_slug(url, repo_name)
        self._record_active_project(slug)
        self._store.unhide_project_path(url)

        # Serve cached remote payload immediately without running ls-remote on the request path.
        if not force_rebuild:
            cached_meta = self._store.load_metadata(slug)
            cached_payload = self._store.load_payload(slug)
            if cached_meta is not None and cached_payload is not None:
                touched_meta = self._touch_cached_metadata(cached_meta)
                refreshing = (
                    self._trigger_background_project_refresh(
                        slug=slug,
                        is_remote=True,
                        target=url,
                        repo_name=repo_name,
                        cached_meta=touched_meta,
                    )
                    if background_refresh
                    else False
                )
                return {
                    "metadata": asdict(touched_meta),
                    "payload": cached_payload,
                    "cache_hit": True,
                    "refreshing": refreshing,
                }

        tips = self._probe_remote_tips(url)
        fingerprint = compute_branch_tips_fingerprint(
            tips,
            all_branches=True,
            include_worktree=False,
        )
        cached_meta = self._store.load_metadata(slug)
        return self._synthesize_remote_project(url, slug, repo_name, fingerprint, cached_meta)

    def _scan_workspace_repositories(self) -> list[ProjectMetadata]:
        """Scan tracked local workspace roots and persist `workspace_index.json`."""
        candidates: list[Path] = []
        if self._default_repo is not None and (self._default_repo / ".git").exists():
            candidates.append(self._default_repo)
        for root_str in self.list_workspace_roots():
            candidates.extend(discover_git_repositories(Path(root_str)))

        discovered_by_path: dict[str, ProjectMetadata] = {}
        for repo_path in candidates:
            resolved = repo_path.resolve()
            key = resolved.as_posix()
            if key in discovered_by_path:
                continue
            layout = detect_repo_layout(resolved)
            slug = build_project_slug(resolved, layout.repo_name)
            discovered_by_path[key] = ProjectMetadata(
                slug=slug,
                repo_path=key,
                repo_name=layout.repo_name,
                brand_mark=layout.brand_mark,
                branch_tips_fingerprint="",
                updated_at="",
                status="not_built",
                has_offline_html=False,
            )

        discovered = sorted(
            discovered_by_path.values(),
            key=lambda item: (item.repo_name.lower(), item.slug),
        )
        self._store.save_discovered_index(discovered)
        return discovered

    def _trigger_background_workspace_scan(self) -> bool:
        """Start a deduplicated background workspace scan thread."""
        with self._bg_lock:
            if self._workspace_refreshing:
                return True
            self._workspace_refreshing = True

        def _worker() -> None:
            try:
                self._scan_workspace_repositories()
            except Exception:
                pass
            finally:
                with self._bg_lock:
                    self._workspace_refreshing = False

        thread = threading.Thread(
            target=_worker,
            name="atl-workspace-scan",
            daemon=True,
        )
        self._register_bg_thread(thread)
        thread.start()
        return True

    def list_workspace_roots(self) -> list[str]:
        """Return sorted tracked local workspace roots that currently exist."""
        roots = set(self._store.load_workspace_roots())
        if self._workspace_dir is not None and self._workspace_dir.is_dir():
            roots.add(self._workspace_dir.as_posix())
        return sorted(path for path in roots if Path(path).is_dir())

    def add_workspace_root(self, dir_path: str) -> list[ProjectMetadata]:
        """Persist a local workspace directory and return refreshed project listing."""
        resolved = Path(dir_path).expanduser().resolve()
        if not resolved.is_dir():
            raise ValueError(f"Not a valid directory: {resolved}")
        self._store.add_workspace_root(resolved.as_posix())
        return self.list_projects(force_scan=True)

    def list_projects(self, *, force_scan: bool = False) -> list[ProjectMetadata]:
        """Return merged cached and discovered repositories using SWR index caching."""
        cached_projects = self._store.list_projects()
        indexed_projects = self._store.load_discovered_index()

        # Scan synchronously on explicit refresh or cold first run with no saved index.
        if force_scan or (not cached_projects and not indexed_projects):
            discovered = self._scan_workspace_repositories()
        else:
            discovered = indexed_projects
            self._trigger_background_workspace_scan()

        by_path: dict[str, ProjectMetadata] = {}
        hidden_paths = set(self._store.load_hidden_paths())
        aliases = self._store.load_project_aliases()
        for cached in cached_projects:
            if cached.repo_path in hidden_paths:
                continue
            by_path[cached.repo_path] = replace(
                cached,
                display_name=aliases.get(cached.slug, cached.display_name),
            )
        for entry in discovered:
            if entry.repo_path in hidden_paths or entry.repo_path in by_path:
                continue
            by_path[entry.repo_path] = replace(
                entry,
                display_name=aliases.get(entry.slug, entry.display_name),
            )

        return sorted(by_path.values(), key=lambda item: (item.repo_name.lower(), item.slug))

    def enrich_project_entry(self, meta: ProjectMetadata) -> dict[str, Any]:
        """Serialize `ProjectMetadata` enriched with Wave 28 cache health fields."""
        payload = asdict(meta)
        with self._bg_lock:
            progress = self._progress_by_slug.get(meta.slug)
            is_updating = (meta.slug in self._refreshing_slugs) or bool(
                progress is not None and progress.get("active")
            )
            last_error = self._refresh_errors.get(meta.slug, "")
            last_checked_at = self._last_checked_at.get(meta.slug, meta.updated_at)

        # Compute closed-domain cache_state value for modal badges and sorting.
        if is_updating:
            cache_state = "updating"
        elif last_error:
            cache_state = "failed"
        elif meta.status == "cached":
            cache_state = "ready"
        else:
            cache_state = "not_built"

        payload["cache_state"] = cache_state
        payload["last_checked_at"] = last_checked_at
        payload["last_error"] = last_error
        payload["parent_dir"] = _derive_parent_dir(meta)
        payload["payload_size_bytes"] = meta.payload_size_bytes if meta.payload_size_bytes else 0
        return payload

    def load_project(
        self,
        repo_path: str,
        *,
        force_rebuild: bool = False,
        background_refresh: bool = True,
    ) -> dict[str, Any]:
        """Load a cached Atlas payload immediately or synthesize and store a fresh one.

        Args:
            repo_path: Local git repository path, remote git URL, or cached remote slug.
            force_rebuild: When `True`, bypasses cache and synthesizes synchronously.
            background_refresh: When `True` on a cache hit, checks Git freshness in background.

        Returns:
            Dictionary with `metadata`, `payload`, `cache_hit`, and `refreshing`.

        Raises:
            ValueError: If `repo_path` does not point to a valid git repository.
        """
        cleaned = repo_path.strip()
        if is_remote_git_url(cleaned):
            return self._load_remote_project(
                cleaned,
                force_rebuild=force_rebuild,
                background_refresh=background_refresh,
            )

        cached_remote_url = self._resolve_cached_remote_url(cleaned)
        if cached_remote_url is not None:
            return self._load_remote_project(
                cached_remote_url,
                force_rebuild=force_rebuild,
                background_refresh=background_refresh,
            )

        resolved = Path(cleaned).expanduser().resolve()
        if not resolved.is_dir() or not (resolved / ".git").exists():
            raise ValueError(f"Not a valid git repository: {resolved}")

        self._store.unhide_project_path(resolved.as_posix())
        layout = detect_repo_layout(resolved)
        slug = build_project_slug(resolved, layout.repo_name)
        self._record_active_project(slug)

        # Return cached local payload immediately without running git status/log on request path.
        if not force_rebuild:
            cached_meta = self._store.load_metadata(slug)
            cached_payload = self._store.load_payload(slug)
            if cached_meta is not None and cached_payload is not None:
                touched_meta = self._touch_cached_metadata(cached_meta)
                self._record_payload_telemetry(slug, cached_payload)
                # Resume unfinished backfill automatically after a restart or pause.
                if bool(cached_payload.get("provisional_metrics", False)):
                    resumed = (
                        self._resume_local_backfill_from_cache(
                            slug=slug,
                            resolved=resolved,
                            metadata=touched_meta,
                            cached_payload=cached_payload,
                        )
                        if background_refresh
                        else False
                    )
                    return {
                        "metadata": asdict(touched_meta),
                        "payload": cached_payload,
                        "cache_hit": True,
                        "refreshing": resumed,
                    }
                refreshing = (
                    self._trigger_background_project_refresh(
                        slug=slug,
                        is_remote=False,
                        target=resolved.as_posix(),
                        repo_name=layout.repo_name,
                        cached_meta=touched_meta,
                    )
                    if background_refresh
                    else False
                )
                return {
                    "metadata": asdict(touched_meta),
                    "payload": cached_payload,
                    "cache_hit": True,
                    "refreshing": refreshing,
                }

        tips = self._branch_tips(resolved)
        fingerprint = compute_branch_tips_fingerprint(
            tips,
            all_branches=True,
            include_worktree=False,
        )
        cached_meta = self._store.load_metadata(slug)
        return self._synthesize_local_project_head_first(resolved, slug, fingerprint, cached_meta)

    def get_project_status(self, slug: str) -> dict[str, Any]:
        """Return background refresh state, progress snapshot, and metadata for `slug`."""
        valid_slug = validate_project_slug(slug)
        meta = self._store.load_metadata(valid_slug)
        with self._bg_lock:
            progress = self._progress_by_slug.get(valid_slug)
            progress_copy = (
                dict(progress)
                if progress is not None
                else {
                    "slug": valid_slug,
                    "active": False,
                    "stage": "idle",
                    "label": "",
                    "current": 0,
                    "total": 0,
                    "percent": 0,
                    "elapsed_s": 0.0,
                    "cancelled": False,
                }
            )
            refreshing = (valid_slug in self._refreshing_slugs) or bool(
                progress is not None and progress.get("active")
            )
            error = self._refresh_errors.get(valid_slug, "")
            last_checked_at = self._last_checked_at.get(
                valid_slug,
                meta.updated_at if meta is not None else "",
            )
            errors = list(self._errors_by_slug.get(valid_slug, ()))
            skipped = list(self._skipped_by_slug.get(valid_slug, ()))
            if error and error not in errors and len(errors) < _MAX_DIAGNOSTIC_ITEMS:
                errors.append(error)

        # Build structured 4-phase progress telemetry alongside legacy status fields.
        stages, provisional_metrics = _build_multiphase_stages(
            meta=meta,
            progress=progress_copy,
            refreshing=refreshing,
            error=error,
        )

        # Enforce monotonic current counters per stage across status polls.
        with self._bg_lock:
            prev_currents = self._last_stage_currents.setdefault(valid_slug, {})
            for stage in stages:
                stage_id = str(stage["id"])
                stage_cur = int(stage.get("current", 0) or 0)
                prev_cur = prev_currents.get(stage_id, 0)
                if stage_cur < prev_cur:
                    stage["current"] = prev_cur
                    stage["pct"] = _stage_pct(prev_cur, stage.get("total"))
                else:
                    prev_currents[stage_id] = stage_cur
            previous_project = self._previous_project_slug
        raw_elapsed = progress_copy.get("elapsed_s", 0.0)
        elapsed_s = float(raw_elapsed) if isinstance(raw_elapsed, int | float) else 0.0
        raw_current = progress_copy.get("current", 0)
        current_int = raw_current if isinstance(raw_current, int) else 0
        raw_total = progress_copy.get("total", 0)
        total_opt = raw_total if isinstance(raw_total, int) and raw_total > 0 else None
        eta_label = _format_eta_label(
            elapsed_s,
            current_int,
            total_opt,
            active=refreshing,
        )

        # Gather Wave 30b ingestion summary, generation, cache stats, and honest rate/ETA.
        with self._bg_lock:
            payload_generation = self._payload_generation_by_slug.get(valid_slug, 0)
            summary_raw = self._ingestion_summary_by_slug.get(valid_slug)
            summary_copy = dict(summary_raw) if summary_raw is not None else None
            cache_raw = self._cache_stats_by_slug.get(valid_slug)
            cache_copy = dict(cache_raw) if cache_raw is not None else empty_cache_stats()
            active_item = self._current_item_by_slug.get(valid_slug, "")
            bf_started = self._backfill_started_at.get(valid_slug)
            bf_completed = self._backfill_completed_count.get(valid_slug, 0)

        if summary_copy is None:
            cached_payload = self._store.load_payload(valid_slug)
            if isinstance(cached_payload, dict):
                payload_generation = int(cached_payload.get("payload_generation", 0) or 0)
                raw_sum = cached_payload.get("ingestion_summary")
                if isinstance(raw_sum, dict):
                    summary_copy = dict(raw_sum)
                else:
                    summary_copy = build_ingestion_summary(
                        commits_payload=cached_payload.get("commits", []),
                        target_sha=str(cached_payload.get("head_sha", "")),
                        cache_stats=empty_cache_stats(),
                        phase_timings_ms=empty_phase_timings_ms(),
                    )
                raw_c = summary_copy.get("cache_stats")
                if isinstance(raw_c, dict):
                    cache_copy = dict(raw_c)
            else:
                summary_copy = build_ingestion_summary(
                    commits_payload=[],
                    target_sha="",
                    cache_stats=empty_cache_stats(),
                    phase_timings_ms=empty_phase_timings_ms(),
                )

        # Compute measured throughput and keep eta_seconds strictly None until >= 2 commits.
        rate_commits_per_sec: float | None = None
        eta_seconds: float | None = None
        if refreshing and bf_started is not None and bf_completed >= 1:
            bf_elapsed = time.monotonic() - bf_started
            if bf_elapsed > 0.0:
                rate_commits_per_sec = round(bf_completed / bf_elapsed, 4)
                queued_rem = int(summary_copy.get("queued_commits", 0) or 0) + int(
                    summary_copy.get("partial_commits", 0) or 0
                )
                if bf_completed >= 2 and rate_commits_per_sec > 0.0:
                    eta_seconds = round(queued_rem / rate_commits_per_sec, 1)

        if summary_copy.get("queued_commits", 0) > 0 or summary_copy.get("partial_commits", 0) > 0:
            provisional_metrics = True

        current_item = (
            active_item
            if refreshing and active_item
            else (str(progress_copy.get("label", "")) if refreshing else "")
        )
        return {
            "slug": valid_slug,
            "refreshing": refreshing,
            "status": meta.status if meta is not None else "not_built",
            "updated_at": meta.updated_at if meta is not None else "",
            "last_checked_at": last_checked_at,
            "branch_tips_fingerprint": meta.branch_tips_fingerprint if meta is not None else "",
            "error": error,
            "progress": progress_copy,
            "stages": stages,
            "elapsed_s": elapsed_s,
            "current_item": current_item,
            "eta_label": eta_label,
            "errors": errors,
            "skipped": skipped,
            "provisional_metrics": provisional_metrics,
            "previous_project": previous_project,
            "payload_generation": payload_generation,
            "ingestion_summary": summary_copy,
            "cache_stats": cache_copy,
            "rate_commits_per_sec": rate_commits_per_sec,
            "eta_seconds": eta_seconds,
        }

    def get_active_progress(self) -> dict[str, Any]:
        """Return live staged progress for the currently running synthesis, if any."""
        with self._bg_lock:
            if self._active_build_slug and self._active_build_slug in self._progress_by_slug:
                return dict(self._progress_by_slug[self._active_build_slug])
            return {
                "slug": "",
                "active": False,
                "stage": "idle",
                "label": "",
                "current": 0,
                "total": 0,
                "percent": 0,
                "elapsed_s": 0.0,
                "cancelled": False,
            }

    def cancel_project_refresh(self, slug: str) -> dict[str, Any]:
        """Signal cooperative cancellation for an in-flight synthesis or refresh."""
        valid_slug = validate_project_slug(slug)

        # Mark active progress entry cancelled, bump run_id, and set cooperative event under lock.
        with self._bg_lock:
            event = self._cancel_events.get(valid_slug)
            if event is not None:
                event.set()
                self._run_ids[valid_slug] = self._run_ids.get(valid_slug, 0) + 1
                entry = self._progress_by_slug.get(valid_slug)
                if entry is not None:
                    entry["cancelled"] = True
                return {"slug": valid_slug, "cancelled": True, "was_running": True}
            return {"slug": valid_slug, "cancelled": False, "was_running": False}

    def export_project(self, slug: str) -> dict[str, Any]:
        """Assemble and save a self-contained offline `atlas.html` in the cache store.

        Args:
            slug: Validated project slug present in the cache store.

        Returns:
            Dictionary containing `slug`, `path`, and updated `metadata`.

        Raises:
            InvalidSlugError: If `slug` fails strict validation.
            LookupError: If no cached payload exists for `slug`.
        """
        valid_slug = validate_project_slug(slug)
        metadata = self._store.load_metadata(valid_slug)
        payload = self._store.load_payload(valid_slug)
        if metadata is None or payload is None:
            raise LookupError(f"Project not cached: {valid_slug!r}")

        # Assemble standalone single-file HTML reusing the untouched static assembler.
        html_doc = assemble_atlas_document(
            payload=payload,
            template=self._asset_loader.load_template(),
            css=self._asset_loader.load_css(),
            vendor_js=self._asset_loader.load_vendor_js(),
            js=self._asset_loader.load_js(),
        )
        html_path = self._store.save_offline_html(valid_slug, html_doc)
        updated_meta = self._store.load_metadata(valid_slug)
        if updated_meta is None:
            raise ProjectStoreError(f"Metadata disappeared after exporting {valid_slug!r}")

        return {
            "slug": valid_slug,
            "path": str(html_path),
            "metadata": asdict(updated_meta),
        }

    def _find_project_metadata(self, slug: str) -> ProjectMetadata | None:
        """Locate metadata for `slug` in cached projects or discovered workspace index."""
        cached = self._store.load_metadata(slug)
        if cached is not None:
            return cached
        for entry in self._store.load_discovered_index():
            if entry.slug == slug:
                return entry
        return None

    def rename_project(self, slug: str, display_name: str) -> ProjectMetadata:
        """Persist a validated display-name alias and update cached metadata if present."""
        valid_slug = validate_project_slug(slug)
        cleaned_name = _validate_display_name(display_name)
        meta = self._find_project_metadata(valid_slug)
        if meta is None:
            raise LookupError(f"Project not found: {valid_slug!r}")

        self._store.set_project_alias(valid_slug, cleaned_name)
        updated = replace(meta, display_name=cleaned_name)
        if self._store.load_metadata(valid_slug) is not None:
            self._store.save_metadata(updated)
        return updated

    def prioritize_commit(self, slug: str, sha: str) -> dict[str, Any]:
        """Move `sha` to the front of the background backfill priority queue for `slug`."""
        valid_slug = validate_project_slug(slug)
        if not isinstance(sha, str):
            raise ValueError("sha must be a string")
        cleaned_sha = sha.strip().lower()
        if not _COMMIT_SHA_RE.match(cleaned_sha):
            raise ValueError("sha must be a 7-40 character lowercase hexadecimal commit SHA")

        # Promote the requested commit SHA to index 0 while deduplicating existing entries.
        with self._bg_lock:
            queue = self._priority_shas.setdefault(valid_slug, [])
            if cleaned_sha in queue:
                queue.remove(cleaned_sha)
            queue.insert(0, cleaned_sha)

        # Allow retrying a previously failed commit without discarding already-ready commits.
        retried_failed = False
        meta = self._store.load_metadata(valid_slug)
        if meta is not None and meta.source_kind == "local" and meta.repo_path:
            writer_lock = self._get_writer_lock(valid_slug)
            cached_payload = self._store.load_payload(valid_slug)
            if isinstance(cached_payload, dict):
                commits_list = cached_payload.get("commits", [])
                for entry in commits_list:
                    if not isinstance(entry, dict):
                        continue
                    sha_val = str(entry.get("sha", "")).lower()
                    if sha_val == cleaned_sha or sha_val.startswith(cleaned_sha):
                        if entry.get("ingestion_state") == "failed":
                            entry["ingestion_state"] = "queued"
                            entry["ingestion_error"] = ""
                            cached_payload["provisional_metrics"] = True
                            cached_payload["ingestion_summary"] = build_ingestion_summary(
                                commits_payload=commits_list,
                                target_sha=str(cached_payload.get("head_sha", "")),
                                cache_stats=cached_payload.get("ingestion_summary", {}).get(
                                    "cache_stats"
                                ),
                                phase_timings_ms=cached_payload.get("ingestion_summary", {}).get(
                                    "phase_timings_ms"
                                ),
                            )
                            with writer_lock:
                                self._store.save_project(meta, cached_payload)
                            self._record_payload_telemetry(valid_slug, cached_payload)
                            retried_failed = True
                        break
            if retried_failed and Path(meta.repo_path).is_dir():
                self._resume_local_backfill_from_cache(
                    slug=valid_slug,
                    resolved=Path(meta.repo_path),
                    metadata=meta,
                    cached_payload=cached_payload,  # type: ignore[arg-type]
                )

        result: dict[str, Any] = {"ok": True, "slug": valid_slug, "sha": cleaned_sha}
        if retried_failed:
            result["retried_failed"] = True
        return result

    def consume_priority_backfill(self, slug: str, ordered_shas: Sequence[str]) -> list[str]:
        """Return backfill commit order draining priority SHAs and neighbors first.

        Args:
            slug: Validated project slug whose priority queue should be consumed.
            ordered_shas: Remaining commit SHAs in baseline chronological order.

        Returns:
            Deduplicated list placing queued priority SHAs (and their immediate
            neighbors in `ordered_shas`) ahead of remaining commits.
        """
        valid_slug = validate_project_slug(slug)
        ordered = [sha.strip().lower() for sha in ordered_shas if sha.strip()]
        index_by_sha = {sha: idx for idx, sha in enumerate(ordered)}

        # Drain queued priority SHAs under lock before expanding immediate neighbors.
        with self._bg_lock:
            queued_priority = list(self._priority_shas.pop(valid_slug, []))

        result: list[str] = []
        seen: set[str] = set()

        def _append(candidate: str) -> None:
            if candidate in index_by_sha and candidate not in seen:
                seen.add(candidate)
                result.append(candidate)

        # Emit each prioritized SHA followed by its immediate ordered neighbors.
        for prio in queued_priority:
            idx = index_by_sha.get(prio)
            if idx is None:
                continue
            _append(prio)
            if idx - 1 >= 0:
                _append(ordered[idx - 1])
            if idx + 1 < len(ordered):
                _append(ordered[idx + 1])

        # Append remaining commits preserving baseline monotonic order.
        for sha in ordered:
            _append(sha)

        return result

    def remove_project_from_list(
        self,
        slug: str,
        *,
        delete_cache: bool = False,
    ) -> dict[str, Any]:
        """Hide project from repertoire and optionally delete cache without touching git repo."""
        if not isinstance(delete_cache, bool):
            raise ValueError("delete_cache must be a boolean")
        valid_slug = validate_project_slug(slug)
        meta = self._find_project_metadata(valid_slug)
        if meta is None:
            raise LookupError(f"Project not found: {valid_slug!r}")

        # Persist hidden path and prune discovered index so scans will not resurrect it.
        self._store.hide_project_path(meta.repo_path)
        remaining_index = [
            entry
            for entry in self._store.load_discovered_index()
            if entry.slug != valid_slug and entry.repo_path != meta.repo_path
        ]
        self._store.save_discovered_index(remaining_index)

        # Delete strictly <data_dir>/projects/<slug> only when requested; never touch repo_path.
        deleted_cache = self._store.delete_project_cache(valid_slug) if delete_cache else False
        return {
            "removed": True,
            "deleted_cache": deleted_cache,
            "slug": valid_slug,
            "repo_deleted": False,
            "projects": [asdict(item) for item in self.list_projects()],
        }


__all__: list[str] = ["WorkspaceProjectService", "discover_git_repositories"]
