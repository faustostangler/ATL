"""Filesystem adapter implementing `ProjectCacheStorePort`.

Stores per-project metadata (`project.json`), synthesized payloads
(`atlas_data.json`), incremental state (`.atlas_state.json`), and on-demand
exported offline Cockpits (`atlas.html`) under `<data_dir>/projects/<slug>/`.
"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal, cast

from atl.contracts.atlas_types import ProjectMetadata
from atl.publishing.domain.errors import ProjectStoreError
from atl.publishing.domain.project_store import validate_project_slug

_METADATA_FILE = "project.json"
_PAYLOAD_FILE = "atlas_data.json"
_STATE_FILE = ".atlas_state.json"
_OFFLINE_HTML_FILE = "atlas.html"
_REGISTRY_FILE = "registry.json"


class FilesystemProjectCacheStore:
    """`ProjectCacheStorePort` adapter rooted at `<data_dir>/projects/`."""

    def __init__(self, data_dir: Path) -> None:
        """Initialize the store rooted under `data_dir`."""
        self._data_dir = data_dir.resolve()
        self._projects_root = (self._data_dir / "projects").resolve()

    def _project_dir(self, slug: str) -> Path:
        """Resolve and verify `<data_dir>/projects/<slug>` stays inside root."""

        # Validate strict slug grammar before constructing filesystem paths.
        valid_slug = validate_project_slug(slug)
        candidate = (self._projects_root / valid_slug).resolve()
        if not candidate.is_relative_to(self._projects_root):
            raise ProjectStoreError(f"Path traversal rejected for slug: {slug!r}")
        return candidate

    def list_projects(self) -> list[ProjectMetadata]:
        """Return metadata for every valid cached project directory."""
        if not self._projects_root.is_dir():
            return []

        projects: list[ProjectMetadata] = []
        for child in sorted(self._projects_root.iterdir()):
            if not child.is_dir():
                continue
            try:
                meta = self.load_metadata(child.name)
            except (ProjectStoreError, ValueError):
                continue
            if meta is not None:
                projects.append(meta)
        return projects

    def load_metadata(self, slug: str) -> ProjectMetadata | None:
        """Load `project.json` for `slug`, returning `None` when absent."""
        project_dir = self._project_dir(slug)
        meta_path = project_dir / _METADATA_FILE
        if not meta_path.is_file():
            return None

        # Parse cached metadata defensively so corrupt JSON raises ProjectStoreError.
        try:
            raw: Any = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProjectStoreError(f"Corrupt metadata for project {slug!r}: {exc}") from exc

        if not isinstance(raw, dict):
            raise ProjectStoreError(f"Metadata for project {slug!r} must be a JSON object")

        status_raw = raw.get("status", "cached")
        status: Literal["cached", "not_built"] = (
            cast(Literal["cached", "not_built"], status_raw)
            if status_raw in ("cached", "not_built")
            else "cached"
        )
        has_offline = (project_dir / _OFFLINE_HTML_FILE).is_file() or bool(
            raw.get("has_offline_html", False)
        )
        source_kind_raw = raw.get("source_kind", "local")
        source_kind: Literal["local", "remote"] = (
            cast(Literal["local", "remote"], source_kind_raw)
            if source_kind_raw in ("local", "remote")
            else "local"
        )
        return ProjectMetadata(
            slug=str(raw.get("slug", slug)),
            repo_path=str(raw.get("repo_path", "")),
            repo_name=str(raw.get("repo_name", slug)),
            brand_mark=str(raw.get("brand_mark", "ATL")),
            branch_tips_fingerprint=str(raw.get("branch_tips_fingerprint", "")),
            updated_at=str(raw.get("updated_at", "")),
            status=status,
            has_offline_html=has_offline,
            source_kind=source_kind,
            source_url=str(raw.get("source_url", "")),
        )

    def load_payload(self, slug: str) -> dict[str, Any] | None:
        """Load `atlas_data.json` for `slug`, returning `None` when absent."""
        project_dir = self._project_dir(slug)
        payload_path = project_dir / _PAYLOAD_FILE
        if not payload_path.is_file():
            return None

        try:
            raw: Any = json.loads(payload_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ProjectStoreError(f"Corrupt payload for project {slug!r}: {exc}") from exc

        if not isinstance(raw, dict):
            raise ProjectStoreError(f"Payload for project {slug!r} must be a JSON object")
        return raw

    def save_project(self, metadata: ProjectMetadata, payload: dict[str, Any]) -> None:
        """Persist `project.json`, `atlas_data.json`, and `.atlas_state.json`."""
        project_dir = self._project_dir(metadata.slug)
        project_dir.mkdir(parents=True, exist_ok=True)

        # Write payload, state marker, and metadata atomically inside the project cache dir.
        payload_path = project_dir / _PAYLOAD_FILE
        payload_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        state_path = project_dir / _STATE_FILE
        state_data = {
            "branch_tips_fingerprint": metadata.branch_tips_fingerprint,
            "updated_at": metadata.updated_at,
        }
        state_path.write_text(json.dumps(state_data, indent=2) + "\n", encoding="utf-8")

        meta_dict = asdict(metadata)
        meta_dict["has_offline_html"] = (
            project_dir / _OFFLINE_HTML_FILE
        ).is_file() or metadata.has_offline_html
        meta_path = project_dir / _METADATA_FILE
        meta_path.write_text(json.dumps(meta_dict, indent=2) + "\n", encoding="utf-8")

    def save_offline_html(self, slug: str, html_content: str) -> Path:
        """Write offline `atlas.html` inside the project cache dir and update metadata."""
        project_dir = self._project_dir(slug)
        project_dir.mkdir(parents=True, exist_ok=True)

        html_path = project_dir / _OFFLINE_HTML_FILE
        html_path.write_text(html_content, encoding="utf-8")

        # Refresh has_offline_html flag in project.json when metadata already exists.
        meta_path = project_dir / _METADATA_FILE
        if meta_path.is_file():
            try:
                raw: Any = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw["has_offline_html"] = True
                    meta_path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
            except (OSError, json.JSONDecodeError) as exc:
                raise ProjectStoreError(f"Failed updating metadata for {slug!r}: {exc}") from exc

        return html_path

    def load_workspace_roots(self) -> list[str]:
        """Load persisted tracked local workspace roots from `registry.json`."""
        registry_path = self._data_dir / _REGISTRY_FILE
        if not registry_path.is_file():
            return []

        try:
            raw: Any = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

        if not isinstance(raw, dict):
            return []

        roots = raw.get("workspace_roots", [])
        if not isinstance(roots, list):
            return []

        return sorted({item for item in roots if isinstance(item, str) and item.strip()})

    def add_workspace_root(self, root_path: str) -> list[str]:
        """Persist a deduplicated workspace root path in `registry.json`."""
        resolved = Path(root_path).expanduser().resolve().as_posix()
        current = set(self.load_workspace_roots())
        current.add(resolved)
        updated = sorted(current)

        self._data_dir.mkdir(parents=True, exist_ok=True)
        registry_path = self._data_dir / _REGISTRY_FILE
        registry_path.write_text(
            json.dumps({"workspace_roots": updated}, indent=2) + "\n",
            encoding="utf-8",
        )
        return updated


__all__: list[str] = ["FilesystemProjectCacheStore"]
