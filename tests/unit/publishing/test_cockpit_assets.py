"""Unit tests for Wave 8 Cockpit web assets and Project Selector UI."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB_ASSETS_DIR = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "atl"
    / "publishing"
    / "infrastructure"
    / "web_assets"
)
TEMPLATE_PATH = WEB_ASSETS_DIR / "atlas_template.html"
CSS_PATH = WEB_ASSETS_DIR / "atlas.css"
JS_PATH = WEB_ASSETS_DIR / "atlas.js"


def _read_asset(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_project_controls_start_hidden_in_template() -> None:
    """Confirm `#project-controls` exists in `.topbar-primary` and starts hidden."""
    html = _read_asset(TEMPLATE_PATH)

    match = re.search(
        r'<div[^>]*id="project-controls"[^>]*>',
        html,
    )
    assert match is not None
    tag = match.group(0)
    assert "hidden" in tag
    assert 'id="project-select"' in html
    assert 'id="btn-add-repo"' in html
    assert 'id="btn-rebuild-project"' in html
    assert 'id="btn-export-offline-html"' in html
    assert 'id="project-status-pill"' in html


def test_repo_path_dialog_exists_with_required_controls() -> None:
    """Confirm `#repo-path-dialog` includes input, submit, cancel, and error elements."""
    html = _read_asset(TEMPLATE_PATH)

    assert '<dialog id="repo-path-dialog"' in html
    assert 'id="repo-path-input"' in html
    assert 'id="repo-path-error"' in html
    assert "Load Repository" in html
    assert "Cancel" in html


def test_atlas_js_passes_node_syntax_check() -> None:
    """Validate `atlas.js` syntax via `node --check` when Node.js is available."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    result = subprocess.run(
        [node_bin, "--check", str(JS_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_atlas_js_contains_workspace_server_contract_and_guards() -> None:
    """Verify server API endpoints, `file:` guard, hydration helper, and safe DOM rules."""
    js = _read_asset(JS_PATH)

    assert 'window.location.protocol === "file:"' in js
    assert "/api/projects" in js
    assert "/api/projects/load" in js
    assert "/export" in js
    assert "function hydratePayload(" in js
    assert "let uiBound = false;" in js
    assert "initWorkspaceServerMode" in js
    assert "innerHTML" not in js


def test_assets_have_zero_scx_remnants_and_zero_external_cdns() -> None:
    """Ensure Cockpit assets contain no SCX hardcoding or external CDN references."""
    for path in (TEMPLATE_PATH, CSS_PATH, JS_PATH):
        content = _read_asset(path)
        assert "SCX" not in content.upper(), f"Unexpected SCX token in {path.name}"

        urls = re.findall(r"https?://[^\s'\"<>)]+", content)
        external_urls = [u for u in urls if u != "http://www.w3.org/2000/svg"]
        assert not external_urls, f"External URLs found in {path.name}: {external_urls}"
