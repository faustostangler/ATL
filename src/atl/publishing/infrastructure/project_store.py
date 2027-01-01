"""Filesystem adapter implementing `ProjectCacheStorePort`.

Stores per-project metadata (`project.json`), synthesized payloads
(`atlas_data.json`), incremental state (`.atlas_state.json`), and on-demand
exported offline Cockpits (`atlas.html`) under `<data_dir>/projects/<slug>/`.
"""

import json
import os
import shutil
import tempfile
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
_WORKSPACE_INDEX_FILE = "workspace_index.json"


def _atomic_write_text(path: Path, content: str) -> None:
    """Write UTF-8 text atomically via a same-directory temporary file and `os.replace`."""

    # Ensure target directory exists before creating the temporary sibling file.
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _parse_project_metadata(raw: dict[str, Any], default_slug: str = "") -> ProjectMetadata:
    """Parse a JSON object into a normalized `ProjectMetadata` instance."""
    status_raw = raw.get("status", "cached")
    status: Literal["cached", "not_built"] = (
        cast(Literal["cached", "not_built"], status_raw)
        if status_raw in ("cached", "not_built")
        else "cached"
    )
    source_kind_raw = raw.get("source_kind", "local")
    source_kind: Literal["local", "remote"] = (
        cast(Literal["local", "remote"], source_kind_raw)
        if source_kind_raw in ("local", "remote")
        else "local"
    )
    raw_size = raw.get("payload_size_bytes", 0)
    try:
        payload_size_bytes = max(0, int(raw_size)) if not isinstance(raw_size, bool) else 0
    except (TypeError, ValueError):
        payload_size_bytes = 0
    return ProjectMetadata(
        slug=str(raw.get("slug", default_slug)),
        repo_path=str(raw.get("repo_path", "")),
        repo_name=str(raw.get("repo_name", default_slug)),
        brand_mark=str(raw.get("brand_mark", "ATL")),
        branch_tips_fingerprint=str(raw.get("branch_tips_fingerprint", "")),
        updated_at=str(raw.get("updated_at", "")),
        status=status,
        has_offline_html=bool(raw.get("has_offline_html", False)),
        source_kind=source_kind,
        source_url=str(raw.get("source_url", "")),
        display_name=str(raw.get("display_name", "")),
        last_accessed_at=str(raw.get("last_accessed_at", "")),
        payload_size_bytes=payload_size_bytes,
    )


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

        parsed = _parse_project_metadata(raw, default_slug=slug)
        has_offline = (project_dir / _OFFLINE_HTML_FILE).is_file() or parsed.has_offline_html
        payload_path = project_dir / _PAYLOAD_FILE
        payload_size = (
            payload_path.stat().st_size if payload_path.is_file() else parsed.payload_size_bytes
        )
        return ProjectMetadata(
            slug=parsed.slug,
            repo_path=parsed.repo_path,
            repo_name=parsed.repo_name,
            brand_mark=parsed.brand_mark,
            branch_tips_fingerprint=parsed.branch_tips_fingerprint,
            updated_at=parsed.updated_at,
            status=parsed.status,
            has_offline_html=has_offline,
            source_kind=parsed.source_kind,
            source_url=parsed.source_url,
            display_name=parsed.display_name,
            last_accessed_at=parsed.last_accessed_at,
            payload_size_bytes=payload_size,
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
        _atomic_write_text(payload_path, json.dumps(payload, ensure_ascii=False))

        state_path = project_dir / _STATE_FILE
        state_data = {
            "branch_tips_fingerprint": metadata.branch_tips_fingerprint,
            "updated_at": metadata.updated_at,
        }
        _atomic_write_text(state_path, json.dumps(state_data, indent=2) + "\n")

        meta_dict = asdict(metadata)
        meta_dict["has_offline_html"] = (
            project_dir / _OFFLINE_HTML_FILE
        ).is_file() or metadata.has_offline_html
        meta_dict["payload_size_bytes"] = (
            payload_path.stat().st_size if payload_path.is_file() else 0
        )
        meta_path = project_dir / _METADATA_FILE
        _atomic_write_text(meta_path, json.dumps(meta_dict, indent=2) + "\n")

    def save_metadata(self, metadata: ProjectMetadata) -> None:
        """Persist updated `project.json` without rewriting `atlas_data.json`."""
        project_dir = self._project_dir(metadata.slug)
        project_dir.mkdir(parents=True, exist_ok=True)
        payload_path = project_dir / _PAYLOAD_FILE
        meta_dict = asdict(metadata)
        meta_dict["has_offline_html"] = (
            project_dir / _OFFLINE_HTML_FILE
        ).is_file() or metadata.has_offline_html
        meta_dict["payload_size_bytes"] = (
            payload_path.stat().st_size if payload_path.is_file() else metadata.payload_size_bytes
        )
        _atomic_write_text(project_dir / _METADATA_FILE, json.dumps(meta_dict, indent=2) + "\n")

    def save_offline_html(self, slug: str, html_content: str) -> Path:
        """Write offline `atlas.html` inside the project cache dir and update metadata."""
        project_dir = self._project_dir(slug)
        project_dir.mkdir(parents=True, exist_ok=True)

        html_path = project_dir / _OFFLINE_HTML_FILE
        _atomic_write_text(html_path, html_content)

        # Refresh has_offline_html flag in project.json when metadata already exists.
        meta_path = project_dir / _METADATA_FILE
        if meta_path.is_file():
            try:
                raw: Any = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw["has_offline_html"] = True
                    _atomic_write_text(meta_path, json.dumps(raw, indent=2) + "\n")
            except (OSError, json.JSONDecodeError) as exc:
                raise ProjectStoreError(f"Failed updating metadata for {slug!r}: {exc}") from exc

        return html_path

    def _load_registry(self) -> dict[str, Any]:
        """Load the full `registry.json` dictionary, returning `{}` when absent or corrupt."""
        registry_path = self._data_dir / _REGISTRY_FILE
        if not registry_path.is_file():
            return {}

        try:
            raw: Any = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

        return raw if isinstance(raw, dict) else {}

    def _save_registry(self, registry: dict[str, Any]) -> None:
        """Persist `registry.json` atomically under `data_dir`."""
        self._data_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(self._data_dir / _REGISTRY_FILE, json.dumps(registry, indent=2) + "\n")

    def load_workspace_roots(self) -> list[str]:
        """Load persisted tracked local workspace roots from `registry.json`."""
        raw = self._load_registry()
        roots = raw.get("workspace_roots", [])
        if not isinstance(roots, list):
            return []

        return sorted({item for item in roots if isinstance(item, str) and item.strip()})

    def add_workspace_root(self, root_path: str) -> list[str]:
        """Persist a deduplicated workspace root path in `registry.json`."""
        resolved = Path(root_path).expanduser().resolve().as_posix()
        registry = self._load_registry()
        current = set(self.load_workspace_roots())
        current.add(resolved)
        updated = sorted(current)
        registry["workspace_roots"] = updated
        self._save_registry(registry)
        return updated

    def load_project_aliases(self) -> dict[str, str]:
        """Load persisted project display-name aliases from `registry.json`."""
        raw = self._load_registry()
        aliases = raw.get("display_names", {})
        if not isinstance(aliases, dict):
            return {}
        return {
            str(key): str(val)
            for key, val in aliases.items()
            if isinstance(key, str) and isinstance(val, str) and val.strip()
        }

    def set_project_alias(self, slug: str, display_name: str) -> dict[str, str]:
        """Persist or clear a project display-name alias in `registry.json`."""
        valid_slug = validate_project_slug(slug)
        registry = self._load_registry()
        aliases = self.load_project_aliases()
        cleaned = display_name.strip()
        if cleaned:
            aliases[valid_slug] = cleaned
        else:
            aliases.pop(valid_slug, None)
        registry["display_names"] = dict(sorted(aliases.items()))
        self._save_registry(registry)
        return dict(aliases)

    def load_hidden_paths(self) -> list[str]:
        """Load sorted hidden repository paths from `registry.json`."""
        raw = self._load_registry()
        hidden = raw.get("hidden_paths", [])
        if not isinstance(hidden, list):
            return []
        return sorted({item for item in hidden if isinstance(item, str) and item.strip()})

    def hide_project_path(self, repo_path: str) -> list[str]:
        """Add a repository path to `hidden_paths` in `registry.json`."""
        registry = self._load_registry()
        hidden = set(self.load_hidden_paths())
        if repo_path.strip():
            hidden.add(repo_path.strip())
        updated = sorted(hidden)
        registry["hidden_paths"] = updated
        self._save_registry(registry)
        return updated

    def unhide_project_path(self, repo_path: str) -> list[str]:
        """Remove a repository path from `hidden_paths` in `registry.json`."""
        registry = self._load_registry()
        hidden = set(self.load_hidden_paths())
        hidden.discard(repo_path.strip())
        updated = sorted(hidden)
        registry["hidden_paths"] = updated
        self._save_registry(registry)
        return updated

    def delete_project_cache(self, slug: str) -> bool:
        """Delete strictly `<data_dir>/projects/<slug>`, never touching any git repo."""
        project_dir = self._project_dir(slug)
        if (
            not project_dir.is_relative_to(self._projects_root)
            or project_dir == self._projects_root
        ):
            raise ProjectStoreError(f"Refusing to delete path outside projects root: {slug!r}")
        if not project_dir.exists():
            return False
        shutil.rmtree(project_dir)
        return True

    def load_discovered_index(self) -> list[ProjectMetadata]:
        """Load cached discovered local repositories from `workspace_index.json`."""
        index_path = self._data_dir / _WORKSPACE_INDEX_FILE
        if not index_path.is_file():
            return []

        try:
            raw: Any = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

        if not isinstance(raw, dict):
            return []

        items = raw.get("projects", [])
        if not isinstance(items, list):
            return []

        projects: list[ProjectMetadata] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            slug = entry.get("slug")
            repo_path = entry.get("repo_path")
            if not isinstance(slug, str) or not isinstance(repo_path, str):
                continue
            projects.append(_parse_project_metadata(entry, default_slug=slug))
        return projects

    def save_discovered_index(self, projects: list[ProjectMetadata]) -> None:
        """Persist discovered local workspace repositories to `workspace_index.json`."""
        index_path = self._data_dir / _WORKSPACE_INDEX_FILE
        payload = {"projects": [asdict(item) for item in projects]}
        _atomic_write_text(index_path, json.dumps(payload, indent=2) + "\n")


__all__: list[str] = ["FilesystemProjectCacheStore"]
