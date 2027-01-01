"""Shared Port Contract tests for ProjectCacheStorePort and named asset allowlist."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from atl.contracts.atlas_types import ProjectMetadata
from atl.publishing.application.ports import ProjectCacheStorePort
from atl.publishing.domain.errors import AssetNotFoundError, InvalidSlugError
from atl.publishing.infrastructure.assets import SERVABLE_ASSET_TYPES, PackageAssetLoader
from atl.publishing.infrastructure.project_store import FilesystemProjectCacheStore


class InMemoryProjectCacheStore:
    """In-memory reference adapter implementing `ProjectCacheStorePort`."""

    def __init__(self) -> None:
        """Initialize empty in-memory project cache tables."""
        self._meta: dict[str, ProjectMetadata] = {}
        self._payloads: dict[str, dict[str, Any]] = {}
        self._html: dict[str, str] = {}
        self._workspace_roots: set[str] = set()
        self._discovered_index: list[ProjectMetadata] = []
        self._aliases: dict[str, str] = {}
        self._hidden_paths: set[str] = set()

    def load_project_aliases(self) -> dict[str, str]:
        """Return persisted project display-name aliases keyed by slug."""
        return dict(self._aliases)

    def set_project_alias(self, slug: str, display_name: str) -> dict[str, str]:
        """Set or remove a project display-name alias keyed by validated slug."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(slug)
        cleaned = display_name.strip()
        if cleaned:
            self._aliases[valid] = cleaned
        else:
            self._aliases.pop(valid, None)
        return dict(self._aliases)

    def load_hidden_paths(self) -> list[str]:
        """Return sorted hidden repository paths."""
        return sorted(self._hidden_paths)

    def hide_project_path(self, repo_path: str) -> list[str]:
        """Hide a repository path from repertoire listing."""
        self._hidden_paths.add(repo_path)
        return sorted(self._hidden_paths)

    def unhide_project_path(self, repo_path: str) -> list[str]:
        """Unhide a repository path so it reappears in repertoire listing."""
        self._hidden_paths.discard(repo_path)
        return sorted(self._hidden_paths)

    def delete_project_cache(self, slug: str) -> bool:
        """Delete cached project artifacts for a validated slug."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(slug)
        existed = valid in self._meta or valid in self._payloads or valid in self._html
        self._meta.pop(valid, None)
        self._payloads.pop(valid, None)
        self._html.pop(valid, None)
        return existed

    def load_discovered_index(self) -> list[ProjectMetadata]:
        """Return cached discovered workspace repository metadata."""
        return list(self._discovered_index)

    def save_discovered_index(self, projects: list[ProjectMetadata]) -> None:
        """Replace cached discovered workspace repository metadata."""
        self._discovered_index = list(projects)

    def load_workspace_roots(self) -> list[str]:
        """Return sorted tracked local workspace root directories."""
        return sorted(self._workspace_roots)

    def add_workspace_root(self, root_path: str) -> list[str]:
        """Record a tracked workspace root and return the sorted list."""
        resolved = Path(root_path).expanduser().resolve().as_posix()
        self._workspace_roots.add(resolved)
        return sorted(self._workspace_roots)

    def list_projects(self) -> list[ProjectMetadata]:
        """Return cached project metadata sorted by slug."""
        return [self._meta[key] for key in sorted(self._meta)]

    def load_metadata(self, slug: str) -> ProjectMetadata | None:
        """Return metadata for a validated slug, or None when absent."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(slug)
        return self._meta.get(valid)

    def load_payload(self, slug: str) -> dict[str, Any] | None:
        """Return cached JSON payload for a validated slug, or None when absent."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(slug)
        return self._payloads.get(valid)

    def save_project(self, metadata: ProjectMetadata, payload: dict[str, Any]) -> None:
        """Store project metadata and payload keyed by validated slug."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(metadata.slug)
        self._meta[valid] = metadata
        self._payloads[valid] = payload

    def save_offline_html(self, slug: str, html_content: str) -> Path:
        """Store offline HTML content and return synthetic path."""
        from atl.publishing.domain.project_store import validate_project_slug

        valid = validate_project_slug(slug)
        self._html[valid] = html_content
        if valid in self._meta:
            old = self._meta[valid]
            self._meta[valid] = ProjectMetadata(
                slug=old.slug,
                repo_path=old.repo_path,
                repo_name=old.repo_name,
                brand_mark=old.brand_mark,
                branch_tips_fingerprint=old.branch_tips_fingerprint,
                updated_at=old.updated_at,
                status=old.status,
                has_offline_html=True,
                source_kind=old.source_kind,
                source_url=old.source_url,
            )
        return Path(f"/memory/projects/{valid}/atlas.html")


@pytest.fixture(params=["in_memory", "filesystem"])
def cache_store(request: pytest.FixtureRequest, tmp_path: Path) -> ProjectCacheStorePort:
    """Yield both in-memory and filesystem ProjectCacheStorePort implementations."""
    if request.param == "in_memory":
        return InMemoryProjectCacheStore()
    return FilesystemProjectCacheStore(tmp_path / "atl-cache")


def _sample_metadata(slug: str = "demo-1234abcd") -> ProjectMetadata:
    """Build deterministic ProjectMetadata fixture."""
    return ProjectMetadata(
        slug=slug,
        repo_path="/repos/demo",
        repo_name="demo",
        brand_mark="DM",
        branch_tips_fingerprint="fp-1",
        updated_at="2026-12-31T00:00:00+00:00",
    )


def test_project_cache_store_roundtrip(cache_store: ProjectCacheStorePort) -> None:
    """Saved metadata, payload, and offline HTML roundtrip through the store."""
    assert cache_store.list_projects() == []
    meta = _sample_metadata()
    payload = {"repo_name": "demo", "commits": []}

    cache_store.save_project(meta, payload)

    loaded_meta = cache_store.load_metadata(meta.slug)
    assert loaded_meta is not None
    assert loaded_meta.slug == meta.slug
    assert loaded_meta.has_offline_html is False
    assert cache_store.load_payload(meta.slug) == payload
    assert len(cache_store.list_projects()) == 1

    html_path = cache_store.save_offline_html(meta.slug, "<html>ok</html>")
    assert html_path.name == "atlas.html"

    refreshed = cache_store.load_metadata(meta.slug)
    assert refreshed is not None
    assert refreshed.has_offline_html is True


@pytest.mark.parametrize("bad_slug", ["../escape", "UPPER", "nested/slug", ""])
def test_project_cache_store_rejects_bad_slugs(
    cache_store: ProjectCacheStorePort,
    bad_slug: str,
) -> None:
    """Store methods reject invalid or traversal slugs."""
    with pytest.raises(InvalidSlugError):
        cache_store.load_metadata(bad_slug)

    with pytest.raises(InvalidSlugError):
        cache_store.load_payload(bad_slug)

    with pytest.raises(InvalidSlugError):
        cache_store.save_offline_html(bad_slug, "<html/>")


def test_package_asset_loader_read_named_asset_allowlist() -> None:
    """read_named_asset serves only explicitly allowlisted web assets."""
    loader = PackageAssetLoader()
    for rel_path, expected_mime in SERVABLE_ASSET_TYPES.items():
        data, content_type = loader.read_named_asset(rel_path)
        assert len(data) > 0
        assert content_type == expected_mime

    for forbidden in ("atlas_template.html", "../assets.py", "secret.py", "vendor/unknown.js"):
        with pytest.raises(AssetNotFoundError):
            loader.read_named_asset(forbidden)


def test_project_cache_store_persists_workspace_roots_and_remote_source(
    cache_store: ProjectCacheStorePort,
    tmp_path: Path,
) -> None:
    """Store persists deduplicated workspace roots and remote source metadata."""
    dir_a = tmp_path / "ws_a"
    dir_b = tmp_path / "ws_b"
    dir_a.mkdir()
    dir_b.mkdir()

    assert cache_store.load_workspace_roots() == []
    roots = cache_store.add_workspace_root(str(dir_b))
    roots = cache_store.add_workspace_root(str(dir_a))
    roots = cache_store.add_workspace_root(str(dir_a))
    assert roots == sorted([dir_a.resolve().as_posix(), dir_b.resolve().as_posix()])
    assert cache_store.load_workspace_roots() == roots

    remote_meta = ProjectMetadata(
        slug="fly-1234abcd",
        repo_path="/cache/clones/fly-1234abcd/FLY",
        repo_name="FLY",
        brand_mark="FL",
        branch_tips_fingerprint="fp-remote",
        updated_at="2026-12-31T00:00:00+00:00",
        source_kind="remote",
        source_url="https://github.com/faustostangler/FLY",
    )
    cache_store.save_project(remote_meta, {"repo_name": "FLY", "commits": []})
    loaded = cache_store.load_metadata("fly-1234abcd")
    assert loaded is not None
    assert loaded.source_kind == "remote"
    assert loaded.source_url == "https://github.com/faustostangler/FLY"


def test_project_cache_store_discovered_index_roundtrip(
    cache_store: ProjectCacheStorePort,
) -> None:
    """Store persists and overwrites the discovered local workspace index."""
    assert cache_store.load_discovered_index() == []

    first_batch = [
        ProjectMetadata(
            slug="alpha-1111aaaa",
            repo_path="/repos/alpha",
            repo_name="alpha",
            brand_mark="AL",
            branch_tips_fingerprint="",
            updated_at="",
            status="not_built",
        ),
        ProjectMetadata(
            slug="beta-2222bbbb",
            repo_path="/repos/beta",
            repo_name="beta",
            brand_mark="BT",
            branch_tips_fingerprint="",
            updated_at="",
            status="not_built",
        ),
    ]
    cache_store.save_discovered_index(first_batch)
    loaded = cache_store.load_discovered_index()
    assert [p.slug for p in loaded] == ["alpha-1111aaaa", "beta-2222bbbb"]
    assert all(p.status == "not_built" for p in loaded)

    # Overwriting replaces the previous discovered snapshot cleanly.
    cache_store.save_discovered_index(first_batch[:1])
    replaced = cache_store.load_discovered_index()
    assert [p.slug for p in replaced] == ["alpha-1111aaaa"]


def test_project_cache_store_aliases_hidden_paths_metadata_and_delete(
    cache_store: ProjectCacheStorePort,
) -> None:
    """Store persists aliases, hidden paths, extended metadata, and safe cache deletion."""
    meta = ProjectMetadata(
        slug="meta-1234abcd",
        repo_path="/repos/meta",
        repo_name="meta",
        brand_mark="MT",
        branch_tips_fingerprint="fp-meta",
        updated_at="2027-01-01T00:00:00+00:00",
        display_name="Meta Atlas",
        last_accessed_at="2027-01-01T01:00:00+00:00",
    )
    payload = {"repo_name": "meta", "commits": []}
    cache_store.save_project(meta, payload)

    loaded = cache_store.load_metadata(meta.slug)
    assert loaded is not None
    assert loaded.display_name == "Meta Atlas"
    assert loaded.last_accessed_at == "2027-01-01T01:00:00+00:00"
    assert loaded.payload_size_bytes >= 0

    assert cache_store.load_project_aliases() == {}
    aliases = cache_store.set_project_alias(meta.slug, "Renamed Meta")
    assert aliases == {meta.slug: "Renamed Meta"}
    assert cache_store.load_project_aliases() == {meta.slug: "Renamed Meta"}

    assert cache_store.load_hidden_paths() == []
    hidden = cache_store.hide_project_path("/repos/meta")
    assert hidden == ["/repos/meta"]
    assert cache_store.load_hidden_paths() == ["/repos/meta"]
    unhidden = cache_store.unhide_project_path("/repos/meta")
    assert unhidden == []

    assert cache_store.delete_project_cache(meta.slug) is True
    assert cache_store.delete_project_cache(meta.slug) is False
    assert cache_store.load_metadata(meta.slug) is None
    assert cache_store.load_payload(meta.slug) is None

    with pytest.raises(InvalidSlugError):
        cache_store.delete_project_cache("../escape")
