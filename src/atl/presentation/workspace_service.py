"""Workspace repository discovery and cache-backed project service.

Implements `WorkspaceServicePort` at the Composition Root so the Publishing
HTTP layer never imports sibling bounded contexts. Remote repositories use a
zero-clone `git ls-remote` freshness check, self-cleaning ephemeral bare clones,
and optional GitHub REST API fallback. All cached artifacts live under
`data_dir/projects/<slug>/` with zero persistent clones on disk.
"""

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

        # Persist initial workspace directory so tracked roots survive restarts.
        if self._workspace_dir is not None and self._workspace_dir.is_dir():
            self._store.add_workspace_root(self._workspace_dir.as_posix())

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

    def _load_remote_project(self, url: str, *, force_rebuild: bool) -> dict[str, Any]:
        """Load remote repository via ls-remote probe, ephemeral bare clone, or GitHub API."""
        repo_name = derive_repo_name_from_url(url)
        slug = build_project_slug(url, repo_name)
        tips = self._probe_remote_tips(url)
        fingerprint = compute_branch_tips_fingerprint(
            tips,
            all_branches=True,
            include_worktree=False,
        )

        # Return cached payload immediately without cloning when branch tips match.
        cached_meta = self._store.load_metadata(slug)
        if cached_meta is not None and is_cache_fresh(
            cached_meta.branch_tips_fingerprint,
            fingerprint,
            force_rebuild=force_rebuild,
        ):
            cached_payload = self._store.load_payload(slug)
            if cached_payload is not None:
                return {
                    "metadata": asdict(cached_meta),
                    "payload": cached_payload,
                    "cache_hit": True,
                }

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
        }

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
        return self.list_projects()

    def list_projects(self) -> list[ProjectMetadata]:
        """Return merged list of cached projects and discovered unbuilt repositories."""
        by_path: dict[str, ProjectMetadata] = {}

        # Load previously cached entries first so their status and timestamps win.
        for cached in self._store.list_projects():
            by_path[cached.repo_path] = cached

        candidates: list[Path] = []
        if self._default_repo is not None and (self._default_repo / ".git").exists():
            candidates.append(self._default_repo)
        for root_str in self.list_workspace_roots():
            candidates.extend(discover_git_repositories(Path(root_str)))

        # Register discovered repositories not yet present in cache.
        for repo_path in candidates:
            resolved = repo_path.resolve()
            key = resolved.as_posix()
            if key in by_path:
                continue
            layout = detect_repo_layout(resolved)
            slug = build_project_slug(resolved, layout.repo_name)
            by_path[key] = ProjectMetadata(
                slug=slug,
                repo_path=key,
                repo_name=layout.repo_name,
                brand_mark=layout.brand_mark,
                branch_tips_fingerprint="",
                updated_at="",
                status="not_built",
                has_offline_html=False,
            )

        return sorted(by_path.values(), key=lambda item: (item.repo_name.lower(), item.slug))

    def load_project(self, repo_path: str, *, force_rebuild: bool = False) -> dict[str, Any]:
        """Load a cached Atlas payload or synthesize and store a fresh one.

        Args:
            repo_path: Local git repository path, remote git URL, or cached remote slug.
            force_rebuild: When `True`, bypasses the cache fingerprint check.

        Returns:
            Dictionary with `metadata`, `payload`, and `cache_hit`.

        Raises:
            ValueError: If `repo_path` does not point to a valid git repository.
        """
        cleaned = repo_path.strip()
        if is_remote_git_url(cleaned):
            return self._load_remote_project(cleaned, force_rebuild=force_rebuild)

        cached_remote_url = self._resolve_cached_remote_url(cleaned)
        if cached_remote_url is not None:
            return self._load_remote_project(cached_remote_url, force_rebuild=force_rebuild)

        resolved = Path(cleaned).expanduser().resolve()
        if not resolved.is_dir() or not (resolved / ".git").exists():
            raise ValueError(f"Not a valid git repository: {resolved}")

        layout = detect_repo_layout(resolved)
        slug = build_project_slug(resolved, layout.repo_name)
        tips = self._branch_tips(resolved)
        fingerprint = compute_branch_tips_fingerprint(
            tips,
            all_branches=True,
            include_worktree=False,
        )

        # Reuse cached payload immediately when branch tips fingerprint is unchanged.
        cached_meta = self._store.load_metadata(slug)
        if cached_meta is not None and is_cache_fresh(
            cached_meta.branch_tips_fingerprint,
            fingerprint,
            force_rebuild=force_rebuild,
        ):
            cached_payload = self._store.load_payload(slug)
            if cached_payload is not None:
                return {
                    "metadata": asdict(cached_meta),
                    "payload": cached_payload,
                    "cache_hit": True,
                }

        # Synthesize payload without writing any artifacts inside the target repo.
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
