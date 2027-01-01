"""Integration tests for the live loopback Workspace Server HTTP API."""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from atl.presentation.workspace_service import WorkspaceProjectService
from atl.publishing.infrastructure.assets import PackageAssetLoader
from atl.publishing.infrastructure.http_server import create_workspace_server


def _init_sample_repo(repo_dir: Path, name: str) -> Path:
    """Create a minimal git repository with one Python module and commit."""
    pkg = repo_dir / "src" / name
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""Sample package."""\n', encoding="utf-8")
    (pkg / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", "utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: initial commit"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    return repo_dir


@pytest.fixture
def live_workspace(
    tmp_path: Path,
) -> Iterator[tuple[str, Path, Path, ThreadingHTTPServer]]:
    """Start an ephemeral loopback Workspace Server backed by a temp git repo."""
    repo = _init_sample_repo(tmp_path / "demo_repo", "demo_repo")
    data_dir = tmp_path / "cache"
    service = WorkspaceProjectService(data_dir=data_dir, workspace_dir=tmp_path)
    server = create_workspace_server(
        workspace_service=service,
        asset_loader=PackageAssetLoader(),
        port=0,
        default_repo=str(repo),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    raw_host, port = server.server_address[0], server.server_address[1]
    host = raw_host.decode("ascii") if isinstance(raw_host, bytes) else raw_host
    base_url = f"http://{host}:{port}"
    try:
        yield base_url, repo, data_dir, server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _post_json(url: str, body: dict[str, Any]) -> tuple[int, dict[str, str], dict[str, Any]]:
    """Send a JSON POST request and return status, headers, and decoded body."""
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        return (
            resp.status,
            {k.lower(): v for k, v in resp.headers.items()},
            json.loads(resp.read().decode("utf-8")),
        )


def test_workspace_server_routes_headers_and_clean_repo(
    live_workspace: tuple[str, Path, Path, ThreadingHTTPServer],
) -> None:
    """Verify shell, allowlisted assets, load/cache/rebuild/export, and security headers."""
    base_url, repo, data_dir, server = live_workspace
    assert server.server_address[0] == "127.0.0.1"

    # Root shell serves lightweight HTML referencing /assets/*.
    with urllib.request.urlopen(f"{base_url}/") as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        body = resp.read().decode("utf-8")
        assert resp.status == 200
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("referrer-policy") == "no-referrer"
        assert "/assets/atlas.css" in body
        assert "/assets/atlas.js" in body

    # Allowlisted asset returns 200 with security headers.
    with urllib.request.urlopen(f"{base_url}/assets/atlas.css") as resp:
        assert resp.status == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"

    # Disallowed and traversal asset paths return 400 or 404.
    for bad_path in ("/assets/secret.py", "/assets/../assets.py", "/assets/atlas_template.html"):
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base_url}{bad_path}")
        assert exc_info.value.code in (400, 404)

    # Initial project listing includes discovered repo, tracked roots, and refreshing flag.
    with urllib.request.urlopen(f"{base_url}/api/projects") as resp:
        listing = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert len(listing["projects"]) == 1
        assert isinstance(listing["workspace_roots"], list)
        assert isinstance(listing["refreshing"], bool)

    # Explicit ?refresh=1 forces synchronous rescan.
    with urllib.request.urlopen(f"{base_url}/api/projects?refresh=1") as resp:
        forced_listing = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert len(forced_listing["projects"]) == 1
        assert forced_listing["refreshing"] is False

    # Adding a second local workspace folder discovers its repos and returns 400 on invalid path.
    extra_ws = repo.parent.parent / f"{repo.parent.name}_extra"
    extra_ws.mkdir(exist_ok=True)
    _init_sample_repo(extra_ws / "second_repo", "second_repo")
    status_ws, _, added_ws = _post_json(
        f"{base_url}/api/workspaces/add",
        {"dir_path": str(extra_ws)},
    )
    assert status_ws == 200
    assert any(p["repo_name"] == "second_repo" for p in added_ws["projects"])
    assert extra_ws.resolve().as_posix() in added_ws["workspace_roots"]

    req_bad_ws = urllib.request.Request(
        f"{base_url}/api/workspaces/add",
        data=json.dumps({"dir_path": str(extra_ws / "missing")}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_bad_ws:
        urllib.request.urlopen(req_bad_ws)
    assert exc_bad_ws.value.code == 400

    # Load miss, cache hit, and force rebuild.
    status_miss, hdrs_miss, miss = _post_json(
        f"{base_url}/api/projects/load",
        {"repo_path": str(repo)},
    )
    assert status_miss == 200
    assert hdrs_miss.get("x-content-type-options") == "nosniff"
    assert miss["cache_hit"] is False

    _, _, hit = _post_json(
        f"{base_url}/api/projects/load",
        {"repo_path": str(repo), "background_refresh": False},
    )
    assert hit["cache_hit"] is True
    assert hit["refreshing"] is False

    _, _, rebuilt = _post_json(
        f"{base_url}/api/projects/load",
        {"repo_path": str(repo), "force_rebuild": True},
    )
    assert rebuilt["cache_hit"] is False
    assert rebuilt["refreshing"] is False

    # Status endpoint returns background refresh state and validates slug grammar.
    slug = miss["metadata"]["slug"]
    with urllib.request.urlopen(f"{base_url}/api/projects/{slug}/status") as resp:
        status_data = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert status_data["slug"] == slug
        assert isinstance(status_data["refreshing"], bool)
        assert "updated_at" in status_data
        assert "branch_tips_fingerprint" in status_data
        assert "error" in status_data

    with pytest.raises(urllib.error.HTTPError) as exc_bad_slug:
        urllib.request.urlopen(f"{base_url}/api/projects/UPPER/status")
    assert exc_bad_slug.value.code == 400

    # Export writes offline HTML inside data_dir while keeping repo clean.
    status_exp, _, exported = _post_json(f"{base_url}/api/projects/{slug}/export", {})
    assert status_exp == 200
    assert Path(exported["path"]).is_file()
    assert Path(exported["path"]).is_relative_to(data_dir.resolve())
    assert not (repo / "_site").exists()
    assert not (repo / ".atlas_state.json").exists()

    # Invalid repository returns 400.
    req_bad = urllib.request.Request(
        f"{base_url}/api/projects/load",
        data=json.dumps({"repo_path": str(repo / "does-not-exist")}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_bad:
        urllib.request.urlopen(req_bad)
    assert exc_bad.value.code == 400

    # Oversized POST > 64 KB returns 413.
    oversized = b"{" + (b"x" * 70_000) + b"}"
    req_big = urllib.request.Request(
        f"{base_url}/api/projects/load",
        data=oversized,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_big:
        urllib.request.urlopen(req_big)
    assert exc_big.value.code == 413


def test_workspace_server_progress_and_cancel_endpoints(
    live_workspace: tuple[str, Path, Path, ThreadingHTTPServer],
) -> None:
    """Verify GET /api/progress, status progress field, and POST /api/projects/<slug>/cancel."""
    base_url, repo, _data_dir, _server = live_workspace

    # Global progress endpoint responds 200 with idle shape before any build starts.
    with urllib.request.urlopen(f"{base_url}/api/progress") as resp:
        prog = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert isinstance(prog["active"], bool)
        assert prog["active"] is False
        assert "stage" in prog
        assert "percent" in prog

    # Load project so we have a valid slug.
    _, _, loaded = _post_json(f"{base_url}/api/projects/load", {"repo_path": str(repo)})
    slug = loaded["metadata"]["slug"]

    # Status endpoint includes progress payload.
    with urllib.request.urlopen(f"{base_url}/api/projects/{slug}/status") as resp:
        status_data = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert "progress" in status_data
        assert status_data["progress"]["stage"] == "done"
        assert status_data["progress"]["percent"] == 100

    # Cancel endpoint returns 200 with was_running=False when idle.
    status_cancel, _, cancel_data = _post_json(f"{base_url}/api/projects/{slug}/cancel", {})
    assert status_cancel == 200
    assert cancel_data == {"slug": slug, "cancelled": False, "was_running": False}

    # Cancel endpoint rejects invalid slug with HTTP 400.
    req_bad = urllib.request.Request(
        f"{base_url}/api/projects/UPPER/cancel",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_bad:
        urllib.request.urlopen(req_bad)
    assert exc_bad.value.code == 400
