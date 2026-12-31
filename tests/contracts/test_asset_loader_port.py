"""Shared Port Contract suite for `AssetLoaderPort` and infrastructure adapters.

Verifies `InMemoryAssetLoader` and `PackageAssetLoader` against identical
`AssetLoaderPort` assertions, plus `FilesystemWriter`, `JsonStateCache`,
`install_post_commit_hook`, `create_atlas_server`, bundled vendor assets,
and absence of legacy repository references inside `web_assets/`.
"""

import inspect
import re
import stat
import threading
from importlib import resources
from pathlib import Path
from urllib.request import urlopen

import pytest

from atl.publishing.application.ports import AssetLoaderPort
from atl.publishing.domain.errors import AssetNotFoundError, HookInstallError
from atl.publishing.infrastructure.assets import (
    VENDOR_BUNDLE_ORDER,
    PackageAssetLoader,
)
from atl.publishing.infrastructure.filesystem import (
    STATE_CACHE_FILENAME,
    FilesystemWriter,
    JsonStateCache,
)
from atl.publishing.infrastructure.git_hook import (
    HOOK_MARKER,
    install_post_commit_hook,
)
from atl.publishing.infrastructure.http_server import create_atlas_server

REQUIRED_PLACEHOLDERS: tuple[str, ...] = (
    "__ATLAS_TITLE__",
    "__ATLAS_BRAND__",
    "/*__ATLAS_CSS__*/",
    "/*__ATLAS_VENDOR_JS__*/",
    "/*__ATLAS_JS__*/",
    "__ATLAS_DATA_JSON__",
)


class InMemoryAssetLoader:
    """In-memory double implementing `AssetLoaderPort` for contract verification."""

    def load_template(self) -> str:
        return (
            "<!DOCTYPE html><html><head><title>__ATLAS_TITLE__</title>"
            "<style>/*__ATLAS_CSS__*/</style></head><body>"
            '<span id="brand-mark">__ATLAS_BRAND__</span>'
            '<script id="atlas-data" type="application/json">__ATLAS_DATA_JSON__</script>'
            "<script>/*__ATLAS_VENDOR_JS__*/</script>"
            "<script>/*__ATLAS_JS__*/</script></body></html>"
        )

    def load_css(self) -> str:
        return "body { margin: 0; }"

    def load_js(self) -> str:
        return "(function () { 'use strict'; })();"

    def load_vendor_js(self) -> str:
        return "/* vendor: cytoscape.min.js */\nwindow.cytoscape = {};"


@pytest.fixture(params=["in_memory", "package"])
def asset_loader(request: pytest.FixtureRequest) -> AssetLoaderPort:
    """Yield both `InMemoryAssetLoader` and `PackageAssetLoader`."""

    if request.param == "in_memory":
        return InMemoryAssetLoader()
    return PackageAssetLoader()


def test_asset_loader_returns_non_empty_assets(asset_loader: AssetLoaderPort) -> None:
    """Both loaders return non-empty template, CSS, JS, and vendor JS."""

    template = asset_loader.load_template()
    css = asset_loader.load_css()
    js = asset_loader.load_js()
    vendor_js = asset_loader.load_vendor_js()

    assert template.strip()
    assert css.strip()
    assert js.strip()
    assert vendor_js.strip()


def test_asset_loader_template_contains_all_placeholders(
    asset_loader: AssetLoaderPort,
) -> None:
    """Template includes all six required Cockpit substitution placeholders."""

    template = asset_loader.load_template()

    for placeholder in REQUIRED_PLACEHOLDERS:
        assert placeholder in template, f"Missing placeholder: {placeholder}"


def test_asset_loader_vendor_js_has_no_closing_script_tag(
    asset_loader: AssetLoaderPort,
) -> None:
    """Concatenated vendor JS contains zero case-insensitive `</script` sequences."""

    vendor_js = asset_loader.load_vendor_js()

    assert re.search(r"</script", vendor_js, re.IGNORECASE) is None


def test_package_asset_loader_orders_all_four_vendor_bundles() -> None:
    """`PackageAssetLoader` concatenates all four vendor bundles in dependency order."""

    loader = PackageAssetLoader()
    vendor_js = loader.load_vendor_js()

    positions = [vendor_js.index(f"/* vendor: {name} */") for name in VENDOR_BUNDLE_ORDER]
    assert positions == sorted(positions)
    assert VENDOR_BUNDLE_ORDER == (
        "cytoscape.min.js",
        "elk.bundled.js",
        "cytoscape-elk.js",
        "d3.min.js",
    )


def test_package_asset_loader_raises_on_missing_package() -> None:
    """`PackageAssetLoader` raises `AssetNotFoundError` when resource package is missing."""

    loader = PackageAssetLoader(package="atl.publishing.infrastructure.does_not_exist")

    with pytest.raises(AssetNotFoundError):
        loader.load_template()


def test_web_assets_contain_zero_scx_remnants() -> None:
    """Bundled template, CSS, and app JS contain zero hardcoded legacy repo strings."""

    root = resources.files("atl.publishing.infrastructure.web_assets")
    for asset_name in ("atlas_template.html", "atlas.css", "atlas.js"):
        text = root.joinpath(asset_name).read_text(encoding="utf-8")
        assert re.search(r"scx", text, re.IGNORECASE) is None, asset_name
        assert re.search(r"summa\s+chrestorum", text, re.IGNORECASE) is None, asset_name


def test_filesystem_writer_writes_and_cleans_directory(tmp_path: Path) -> None:
    """`FilesystemWriter` creates parent directories, writes UTF-8 text, and cleans dirs."""

    writer = FilesystemWriter()
    target = tmp_path / "nested" / "dir" / "atlas.html"

    returned = writer.write_text(target, "hello atlas")

    assert returned == target
    assert target.read_text(encoding="utf-8") == "hello atlas"

    writer.clean_dir(tmp_path / "nested")
    assert not (tmp_path / "nested").exists()
    # Calling clean_dir on a missing directory is an idempotent no-op.
    writer.clean_dir(tmp_path / "nested")


def test_json_state_cache_roundtrip_and_corrupt_fallback(tmp_path: Path) -> None:
    """`JsonStateCache` saves/loads hashes and returns `{}` when missing or corrupt."""

    cache = JsonStateCache()
    assert cache.load(tmp_path) == {}

    cache.save(tmp_path, {"README.md": "abc123"}, head_sha="deadbeef")
    assert cache.load(tmp_path) == {"README.md": "abc123"}

    # Corrupt JSON returns empty dict without crashing publishing.
    (tmp_path / STATE_CACHE_FILENAME).write_text("{not-valid-json", encoding="utf-8")
    assert cache.load(tmp_path) == {}

    # Non-dict JSON payloads also return empty dict safely.
    (tmp_path / STATE_CACHE_FILENAME).write_text('["unexpected"]', encoding="utf-8")
    assert cache.load(tmp_path) == {}


def test_install_post_commit_hook_is_idempotent_and_executable(tmp_path: Path) -> None:
    """`install_post_commit_hook` writes the marker exactly once and sets +x bits."""

    hooks_dir = tmp_path / ".git" / "hooks"
    hooks_dir.mkdir(parents=True)

    first_path = install_post_commit_hook(tmp_path, command="atl sync")
    second_path = install_post_commit_hook(tmp_path, command="atl sync")

    assert first_path == second_path
    content = first_path.read_text(encoding="utf-8")
    assert content.count(HOOK_MARKER) == 1
    assert "atl sync" in content
    assert first_path.stat().st_mode & stat.S_IXUSR


def test_install_post_commit_hook_preserves_existing_content(tmp_path: Path) -> None:
    """`install_post_commit_hook` appends cleanly without clobbering existing hooks."""

    hooks_dir = tmp_path / ".git" / "hooks"
    hooks_dir.mkdir(parents=True)
    hook_path = hooks_dir / "post-commit"
    hook_path.write_text("#!/bin/sh\necho existing\n", encoding="utf-8")

    install_post_commit_hook(tmp_path, command="atl sync")
    content = hook_path.read_text(encoding="utf-8")

    assert "echo existing" in content
    assert content.count(HOOK_MARKER) == 1


def test_install_post_commit_hook_raises_without_git_hooks(tmp_path: Path) -> None:
    """`install_post_commit_hook` raises `HookInstallError` when `.git/hooks` is absent."""

    with pytest.raises(HookInstallError):
        install_post_commit_hook(tmp_path)


def test_create_atlas_server_defaults_to_loopback_and_serves_html(
    tmp_path: Path,
) -> None:
    """`create_atlas_server` defaults to `127.0.0.1` and serves `/` and `/atlas.html`."""

    sig = inspect.signature(create_atlas_server)
    assert sig.parameters["host"].default == "127.0.0.1"

    html_body = "<!DOCTYPE html><html><body>ATL Cockpit</body></html>"
    (tmp_path / "atlas.html").write_text(html_body, encoding="utf-8")

    server = create_atlas_server(tmp_path, port=0)
    host, port = server.server_address[0], server.server_address[1]
    assert host == "127.0.0.1"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for route in ("/", "/atlas.html"):
            with urlopen(f"http://127.0.0.1:{port}{route}", timeout=5) as resp:
                assert resp.status == 200
                assert resp.read().decode("utf-8") == html_body
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
