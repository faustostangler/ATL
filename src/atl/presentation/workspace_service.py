"""Workspace repository discovery and cache-backed project service.

Implements `WorkspaceServicePort` at the Composition Root so the Publishing
HTTP layer never imports sibling bounded contexts. All synthesized payloads
and exported HTML artifacts live under `data_dir`, leaving target repositories
completely untouched.
"""

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atl.contracts.atlas_types import ProjectMetadata
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter
from atl.presentation.composition import AtlasOrchestrator, detect_repo_layout
from atl.publishing.domain.errors import ProjectStoreError
from atl.publishing.domain.html_escaping import assemble_atlas_document
from atl.publishing.domain.project_store import (
    build_project_slug,
    compute_branch_tips_fingerprint,
    is_cache_fresh,
    validate_project_slug,
)
from atl.publishing.infrastructure.assets import PackageAssetLoader
from atl.publishing.infrastructure.project_store import FilesystemProjectCacheStore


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
            if child.name in {"node_modules", "__pycache__", ".venv", "dist", "build"}:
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
    ) -> None:
        """Initialize the workspace service with cache directory and optional scan root."""
        self._store = FilesystemProjectCacheStore(data_dir)
        self._workspace_dir = workspace_dir.resolve() if workspace_dir is not None else None
        self._default_repo = default_repo.resolve() if default_repo is not None else None
        self._asset_loader = PackageAssetLoader()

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

    def list_projects(self) -> list[ProjectMetadata]:
        """Return merged list of cached projects and discovered unbuilt repositories."""
        by_path: dict[str, ProjectMetadata] = {}

        # Load previously cached entries first so their status and timestamps win.
        for cached in self._store.list_projects():
            by_path[cached.repo_path] = cached

        candidates: list[Path] = []
        if self._default_repo is not None and (self._default_repo / ".git").exists():
            candidates.append(self._default_repo)
        if self._workspace_dir is not None:
            candidates.extend(discover_git_repositories(self._workspace_dir))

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
            repo_path: Local path to a git repository directory.
            force_rebuild: When `True`, bypasses the cache fingerprint check.

        Returns:
            Dictionary with `metadata`, `payload`, and `cache_hit`.

        Raises:
            ValueError: If `repo_path` does not point to a valid git repository.
        """
        resolved = Path(repo_path).expanduser().resolve()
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
