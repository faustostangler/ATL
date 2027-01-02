"""Application ports for the Publishing bounded context.

Defines `AssetLoaderPort`, `OutputWriterPort`, and `StateCachePort` separating
pure publishing orchestration from package resource loading and filesystem I/O.
"""

from pathlib import Path
from typing import Any, Protocol

from atl.contracts.atlas_types import ProjectMetadata


class AssetLoaderPort(Protocol):
    """Port interface for loading bundled Cockpit web assets."""

    def load_template(self) -> str:
        """Return the HTML template containing Atlas substitution placeholders."""
        ...

    def load_css(self) -> str:
        """Return the stylesheet content for the Cockpit."""
        ...

    def load_js(self) -> str:
        """Return the application JavaScript bundle for the Cockpit."""
        ...

    def load_vendor_js(self) -> str:
        """Return concatenated vendor JavaScript bundles in dependency order."""
        ...


class OutputWriterPort(Protocol):
    """Port interface for writing generated UTF-8 artifacts and cleaning directories."""

    def write_text(self, path: Path, content: str) -> Path:
        """Write UTF-8 `content` to `path` and return the written path."""
        ...

    def clean_dir(self, path: Path) -> None:
        """Remove `path` if it exists."""
        ...


class StateCachePort(Protocol):
    """Port interface for persisting incremental publishing state hashes."""

    def load(self, out_dir: Path) -> dict[str, str]:
        """Load cached file hashes from `out_dir`, returning `{}` when absent/corrupt."""
        ...

    def save(self, out_dir: Path, hashes: dict[str, str], head_sha: str) -> None:
        """Persist `hashes` and `head_sha` to `out_dir`."""
        ...


class ProjectCacheStorePort(Protocol):
    """Port interface for per-project Workspace Server cache storage."""

    def list_projects(self) -> list[ProjectMetadata]:
        """Return metadata for all cached projects."""
        ...

    def load_metadata(self, slug: str) -> ProjectMetadata | None:
        """Return metadata for `slug`, or `None` when absent."""
        ...

    def load_payload(self, slug: str) -> dict[str, Any] | None:
        """Return cached Atlas JSON payload for `slug`, or `None` when absent."""
        ...

    def save_project(self, metadata: ProjectMetadata, payload: dict[str, Any]) -> None:
        """Persist `metadata` and `payload` under the validated project slug."""
        ...

    def save_offline_html(self, slug: str, html_content: str) -> Path:
        """Persist self-contained offline `atlas.html` and return its path."""
        ...

    def load_workspace_roots(self) -> list[str]:
        """Return sorted tracked local workspace root directories."""
        ...

    def add_workspace_root(self, root_path: str) -> list[str]:
        """Persist and return updated sorted tracked local workspace roots."""
        ...

    def load_discovered_index(self) -> list[ProjectMetadata]:
        """Return cached discovered workspace repository metadata."""
        ...

    def save_discovered_index(self, projects: list[ProjectMetadata]) -> None:
        """Persist discovered workspace repository metadata snapshot."""
        ...

    def load_project_aliases(self) -> dict[str, str]:
        """Return persisted project display-name aliases keyed by slug."""
        ...

    def set_project_alias(self, slug: str, display_name: str) -> dict[str, str]:
        """Persist or clear a project display-name alias keyed by validated slug."""
        ...

    def load_hidden_paths(self) -> list[str]:
        """Return sorted hidden repository paths excluded from listing."""
        ...

    def hide_project_path(self, repo_path: str) -> list[str]:
        """Hide a repository path from repertoire listing and return updated list."""
        ...

    def unhide_project_path(self, repo_path: str) -> list[str]:
        """Unhide a repository path so it reappears in repertoire listing."""
        ...

    def delete_project_cache(self, slug: str) -> bool:
        """Delete cached artifacts strictly under `<data_dir>/projects/<slug>`."""
        ...


class WorkspaceServicePort(Protocol):
    """Port interface consumed by the Workspace Server HTTP layer."""

    def list_projects(self, *, force_scan: bool = False) -> list[ProjectMetadata]:
        """Return discovered and cached workspace repositories."""
        ...

    def is_workspace_refreshing(self) -> bool:
        """Return `True` while a background workspace rescan is running."""
        ...

    def list_workspace_roots(self) -> list[str]:
        """Return tracked local workspace root directories."""
        ...

    def add_workspace_root(self, dir_path: str) -> list[ProjectMetadata]:
        """Register a local workspace root directory and return updated projects."""
        ...

    def load_project(
        self,
        repo_path: str,
        *,
        force_rebuild: bool = False,
        background_refresh: bool = True,
    ) -> dict[str, Any]:
        """Load cached or freshly synthesized Atlas payload for `repo_path`."""
        ...

    def get_project_status(self, slug: str) -> dict[str, Any]:
        """Return background refresh status metadata for a validated project slug."""
        ...

    def get_active_progress(self) -> dict[str, Any]:
        """Return live staged progress for the currently running synthesis, if any."""
        ...

    def cancel_project_refresh(self, slug: str) -> dict[str, Any]:
        """Signal cancellation for an in-flight synthesis or refresh for `slug`."""
        ...

    def export_project(self, slug: str) -> dict[str, Any]:
        """Export self-contained offline `atlas.html` for a cached project slug."""
        ...

    def rename_project(self, slug: str, display_name: str) -> ProjectMetadata:
        """Update the persisted display-name alias for a validated project slug."""
        ...

    def remove_project_from_list(self, slug: str, *, delete_cache: bool = False) -> dict[str, Any]:
        """Hide project from repertoire and optionally delete cache without touching git repo."""
        ...

    def prioritize_commit(self, slug: str, sha: str) -> dict[str, Any]:
        """Record a priority commit SHA for background backfill of `slug`."""
        ...

    def enrich_project_entry(self, meta: ProjectMetadata) -> dict[str, Any]:
        """Serialize `ProjectMetadata` enriched with Wave 28 cache health fields."""
        ...


__all__: list[str] = [
    "AssetLoaderPort",
    "OutputWriterPort",
    "ProjectCacheStorePort",
    "StateCachePort",
    "WorkspaceServicePort",
]
