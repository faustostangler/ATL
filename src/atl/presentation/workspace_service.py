"""Workspace repository discovery and cache-backed project service.

Implements `WorkspaceServicePort` at the Composition Root so the Publishing
HTTP layer never imports sibling bounded contexts. Remote repositories use a
zero-clone `git ls-remote` freshness check, self-cleaning ephemeral bare clones,
and optional GitHub REST API fallback. All cached artifacts live under
`data_dir/projects/<slug>/` with zero persistent clones on disk.
"""

import threading
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atl.config import AtlasSettings
from atl.contracts.atlas_types import ProjectMetadata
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
    detect_repo_layout,
    detect_repo_layout_from_git,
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

        # Prefer self-cleaning ephemeral bare clone; fall back to GitHub REST API if blocked.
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
                )
        except GitCommandError as clone_err:
            gh_ref = parse_github_owner_repo(url)
            if gh_ref is None:
                raise ValueError(f"Failed to analyze remote repository {url}: {clone_err}") from (
                    clone_err
                )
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
            )

        now_iso = datetime.now(UTC).isoformat()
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
        )
        self._store.save_project(metadata, payload)
        return {
            "metadata": asdict(metadata),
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
        layout = detect_repo_layout(resolved)
        payload, _, _, _, _, _ = AtlasOrchestrator(resolved).synthesize_payload(
            all_branches=True,
            include_worktree=False,
        )
        now_iso = datetime.now(UTC).isoformat()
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
        )
        self._store.save_project(metadata, payload)
        return {
            "metadata": asdict(metadata),
            "payload": payload,
            "cache_hit": False,
            "refreshing": False,
        }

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
            except Exception as exc:
                with self._bg_lock:
                    self._refresh_errors[slug] = str(exc)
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

        # Serve cached remote payload immediately without running ls-remote on the request path.
        if not force_rebuild:
            cached_meta = self._store.load_metadata(slug)
            cached_payload = self._store.load_payload(slug)
            if cached_meta is not None and cached_payload is not None:
                refreshing = (
                    self._trigger_background_project_refresh(
                        slug=slug,
                        is_remote=True,
                        target=url,
                        repo_name=repo_name,
                        cached_meta=cached_meta,
                    )
                    if background_refresh
                    else False
                )
                return {
                    "metadata": asdict(cached_meta),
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
        for cached in cached_projects:
            by_path[cached.repo_path] = cached
        for entry in discovered:
            if entry.repo_path not in by_path:
                by_path[entry.repo_path] = entry

        return sorted(by_path.values(), key=lambda item: (item.repo_name.lower(), item.slug))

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

        layout = detect_repo_layout(resolved)
        slug = build_project_slug(resolved, layout.repo_name)

        # Return cached local payload immediately without running git status/log on request path.
        if not force_rebuild:
            cached_meta = self._store.load_metadata(slug)
            cached_payload = self._store.load_payload(slug)
            if cached_meta is not None and cached_payload is not None:
                refreshing = (
                    self._trigger_background_project_refresh(
                        slug=slug,
                        is_remote=False,
                        target=resolved.as_posix(),
                        repo_name=layout.repo_name,
                        cached_meta=cached_meta,
                    )
                    if background_refresh
                    else False
                )
                return {
                    "metadata": asdict(cached_meta),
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
        return self._synthesize_local_project(resolved, slug, fingerprint, cached_meta)

    def get_project_status(self, slug: str) -> dict[str, Any]:
        """Return background refresh state and latest cached metadata for `slug`."""
        valid_slug = validate_project_slug(slug)
        meta = self._store.load_metadata(valid_slug)
        with self._bg_lock:
            refreshing = valid_slug in self._refreshing_slugs
            error = self._refresh_errors.get(valid_slug, "")
        return {
            "slug": valid_slug,
            "refreshing": refreshing,
            "status": meta.status if meta is not None else "not_built",
            "updated_at": meta.updated_at if meta is not None else "",
            "branch_tips_fingerprint": meta.branch_tips_fingerprint if meta is not None else "",
            "error": error,
        }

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


__all__: list[str] = ["WorkspaceProjectService", "discover_git_repositories"]
