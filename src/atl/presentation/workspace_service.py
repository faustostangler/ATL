"""Workspace repository discovery and cache-backed project service.

Implements `WorkspaceServicePort` at the Composition Root so the Publishing
HTTP layer never imports sibling bounded contexts. All synthesized payloads
and exported HTML artifacts live under `data_dir`, leaving target repositories
completely untouched.
"""

import os
import re
import subprocess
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
    ) -> None:
        """Initialize the workspace service with cache directory and optional scan root."""
        self._store = FilesystemProjectCacheStore(data_dir)
        self._clones_root = (data_dir / "clones").resolve()
        self._workspace_dir = workspace_dir.resolve() if workspace_dir is not None else None
        self._default_repo = default_repo.resolve() if default_repo is not None else None
        self._asset_loader = PackageAssetLoader()

        # Persist initial workspace directory so tracked roots survive restarts.
        if self._workspace_dir is not None and self._workspace_dir.is_dir():
            self._store.add_workspace_root(self._workspace_dir.as_posix())

    def _run_git(
        self, args: list[str], *, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run a non-interactive git command failing fast on auth prompts."""
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )

    def _materialize_remote_branches(self, clone_dir: Path) -> None:
        """Create or update local branch refs for every `origin/*` branch."""
        head_res = self._run_git(["symbolic-ref", "--short", "-q", "HEAD"], cwd=clone_dir)
        current_branch = head_res.stdout.strip() if head_res.returncode == 0 else ""

        refs_res = self._run_git(
            ["for-each-ref", "--format=%(refname:short) %(objectname)", "refs/remotes/origin"],
            cwd=clone_dir,
        )
        if refs_res.returncode != 0:
            return

        for line in refs_res.stdout.splitlines():
            parts = line.strip().split(maxsplit=1)
            if len(parts) != 2:
                continue
            ref_name, sha = parts
            if ref_name == "origin" or not ref_name.startswith("origin/"):
                continue
            branch = ref_name.removeprefix("origin/")
            if branch in {"HEAD", current_branch}:
                continue
            self._run_git(["branch", "-f", branch, sha], cwd=clone_dir)

    def _sync_remote_repo(self, url: str) -> Path:
        """Clone or fetch a remote Git URL into the isolated `data_dir/clones` area."""
        repo_name = derive_repo_name_from_url(url)
        clone_slug = validate_project_slug(build_project_slug(url, repo_name))
        safe_folder = re.sub(r"[^A-Za-z0-9._-]+", "-", repo_name).strip(".-") or "repo"
        clone_dir = (self._clones_root / clone_slug / safe_folder).resolve()

        # Enforce strict containment inside the managed clones directory.
        if not clone_dir.is_relative_to(self._clones_root):
            raise ValueError(f"Unsafe clone destination for {url}")

        if (clone_dir / ".git").exists():
            res = self._run_git(["fetch", "--all", "--prune", "--no-tags"], cwd=clone_dir)
        else:
            clone_dir.parent.mkdir(parents=True, exist_ok=True)
            res = self._run_git(
                ["clone", "--no-single-branch", "--", url, str(clone_dir)],
            )

        if res.returncode != 0:
            detail = (res.stderr or res.stdout).strip().splitlines()
            summary = detail[-1] if detail else f"exit code {res.returncode}"
            raise ValueError(f"Failed to clone or fetch {url}: {summary}")

        self._materialize_remote_branches(clone_dir)
        return clone_dir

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
            repo_path: Local path to a git repository directory.
            force_rebuild: When `True`, bypasses the cache fingerprint check.

        Returns:
            Dictionary with `metadata`, `payload`, and `cache_hit`.

        Raises:
            ValueError: If `repo_path` does not point to a valid git repository.
        """
        cleaned = repo_path.strip()
        is_remote = is_remote_git_url(cleaned)
        if is_remote:
            resolved = self._sync_remote_repo(cleaned)
        else:
            resolved = Path(cleaned).expanduser().resolve()
            if (
                force_rebuild
                and resolved.is_relative_to(self._clones_root)
                and (resolved / ".git").exists()
            ):
                res = self._run_git(["fetch", "--all", "--prune", "--no-tags"], cwd=resolved)
                if res.returncode != 0:
                    detail = (res.stderr or res.stdout).strip().splitlines()
                    summary = detail[-1] if detail else f"exit code {res.returncode}"
                    raise ValueError(f"Failed to fetch remote updates for {resolved}: {summary}")
                self._materialize_remote_branches(resolved)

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

        # Preserve remote provenance metadata across refreshes and card reloads.
        source_kind = (
            "remote" if is_remote else (cached_meta.source_kind if cached_meta else "local")
        )
        source_url = cleaned if is_remote else (cached_meta.source_url if cached_meta else "")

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
            source_kind=source_kind,
            source_url=source_url,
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
