"""Unit tests for Workspace and Static HTTP server endpoints (Wave 18)."""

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
from atl.publishing.infrastructure.http_server import (
    create_atlas_server,
    create_workspace_server,
)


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


def _post_json(url: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Send a JSON POST request and return HTTP status and decoded body."""
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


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
    try:
        yield f"http://{host}:{port}", repo, data_dir, server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_favicon_returns_204_on_workspace_and_static_servers(
    live_workspace: tuple[str, Path, Path, ThreadingHTTPServer],
    tmp_path: Path,
) -> None:
    """GET /favicon.ico returns 204 No Content on both HTTP handlers."""
    base_url, _repo, _data_dir, _server = live_workspace
    with urllib.request.urlopen(f"{base_url}/favicon.ico") as resp:
        assert resp.status == 204
        assert resp.read() == b""

    static_dir = tmp_path / "static_out"
    static_dir.mkdir()
    (static_dir / "atlas.html").write_text("<html>ok</html>", encoding="utf-8")
    static_server = create_atlas_server(static_dir, port=0)
    thread = threading.Thread(target=static_server.serve_forever, daemon=True)
    thread.start()
    raw_host, port = static_server.server_address[0], static_server.server_address[1]
    host = raw_host.decode("ascii") if isinstance(raw_host, bytes) else raw_host
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/favicon.ico") as resp:
            assert resp.status == 204
            assert resp.read() == b""
    finally:
        static_server.shutdown()
        static_server.server_close()
        thread.join(timeout=2)


def test_rename_and_remove_endpoints(
    live_workspace: tuple[str, Path, Path, ThreadingHTTPServer],
) -> None:
    """POST rename/remove endpoints validate inputs and never delete target git repo."""
    base_url, repo, data_dir, _server = live_workspace
    _, loaded = _post_json(f"{base_url}/api/projects/load", {"repo_path": str(repo)})
    slug = loaded["metadata"]["slug"]

    # Valid rename returns 200 and updated metadata.
    status, renamed = _post_json(
        f"{base_url}/api/projects/{slug}/rename",
        {"display_name": "Demo Renamed"},
    )
    assert status == 200
    assert renamed["display_name"] == "Demo Renamed"
    assert renamed["slug"] == slug

    # Invalid display_name or slug returns 400.
    for url, payload in (
        (f"{base_url}/api/projects/{slug}/rename", {"display_name": "   "}),
        (f"{base_url}/api/projects/{slug}/rename", {"display_name": "a" * 81}),
        (f"{base_url}/api/projects/UPPER/rename", {"display_name": "Valid"}),
        (f"{base_url}/api/projects/{slug}/rename", {"display_name": 123}),
    ):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        assert exc.value.code == 400

    # Unknown slug returns 404.
    req_404 = urllib.request.Request(
        f"{base_url}/api/projects/unknown-12345678/rename",
        data=json.dumps({"display_name": "Valid"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_404:
        urllib.request.urlopen(req_404)
    assert exc_404.value.code == 404

    # Invalid slug on remove returns 400; unknown slug returns 404.
    req_rm_bad = urllib.request.Request(
        f"{base_url}/api/projects/UPPER/remove",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_rm_bad:
        urllib.request.urlopen(req_rm_bad)
    assert exc_rm_bad.value.code == 400

    req_rm_404 = urllib.request.Request(
        f"{base_url}/api/projects/unknown-12345678/remove",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_rm_404:
        urllib.request.urlopen(req_rm_404)
    assert exc_rm_404.value.code == 404

    # Valid remove with delete_cache=false hides entry while preserving cache and repo.
    status_rm_keep, removed_keep = _post_json(f"{base_url}/api/projects/{slug}/remove", {})
    assert status_rm_keep == 200
    assert removed_keep["removed"] is True
    assert removed_keep["deleted_cache"] is False
    assert removed_keep["slug"] == slug
    assert removed_keep["repo_deleted"] is False
    assert removed_keep["projects"] == []
    assert (data_dir / "projects" / slug).exists()
    assert repo.is_dir()
    assert (repo / ".git").exists()

    # Valid remove with delete_cache=true deletes cache only and preserves target repo.
    status_rm, removed = _post_json(
        f"{base_url}/api/projects/{slug}/remove",
        {"delete_cache": True},
    )
    assert status_rm == 200
    assert removed["removed"] is True
    assert removed["deleted_cache"] is True
    assert removed["slug"] == slug
    assert removed["repo_deleted"] is False
    assert removed["projects"] == []
    assert not (data_dir / "projects" / slug).exists()
    assert repo.is_dir()
    assert (repo / ".git").exists()


def test_wave28_http_contracts(
    live_workspace: tuple[str, Path, Path, ThreadingHTTPServer],
) -> None:
    """Verify Wave 28 JSON contracts for projects list, prioritize, remove, and status."""
    base_url, repo, _data_dir, _server = live_workspace
    _, loaded = _post_json(f"{base_url}/api/projects/load", {"repo_path": str(repo)})
    slug = loaded["metadata"]["slug"]

    # GET /api/projects exposes Wave 28 enrichment fields.
    with urllib.request.urlopen(f"{base_url}/api/projects") as resp:
        assert resp.status == 200
        listing = json.loads(resp.read().decode("utf-8"))
    assert len(listing["projects"]) == 1
    entry = listing["projects"][0]
    assert entry["cache_state"] == "ready"
    assert isinstance(entry["last_checked_at"], str)
    assert entry["last_error"] == ""
    assert entry["parent_dir"] == repo.parent.name
    assert entry["payload_size_bytes"] > 0

    # POST /api/projects/<slug>/prioritize validates and accepts hex SHAs.
    status_prio, prio = _post_json(
        f"{base_url}/api/projects/{slug}/prioritize",
        {"sha": "deadbeef1234"},
    )
    assert status_prio == 200
    assert prio == {"ok": True, "slug": slug, "sha": "deadbeef1234"}

    bad_req = urllib.request.Request(
        f"{base_url}/api/projects/{slug}/prioritize",
        data=json.dumps({"sha": "bad!"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_bad_sha:
        urllib.request.urlopen(bad_req)
    assert exc_bad_sha.value.code == 400

    # GET /api/projects/<slug>/status returns multiphase stages and telemetry.
    with urllib.request.urlopen(f"{base_url}/api/projects/{slug}/status") as resp:
        assert resp.status == 200
        status_payload = json.loads(resp.read().decode("utf-8"))
    assert [s["id"] for s in status_payload["stages"]] == [
        "skeleton",
        "head_ast",
        "parent_diff",
        "backfill",
    ]
    assert "elapsed_s" in status_payload
    assert "current_item" in status_payload
    assert status_payload["eta_label"] == "ETA unknown"
    assert isinstance(status_payload["errors"], list)
    assert isinstance(status_payload["skipped"], list)
    assert isinstance(status_payload["provisional_metrics"], bool)

    # Non-boolean delete_cache returns 400.
    bad_rm_req = urllib.request.Request(
        f"{base_url}/api/projects/{slug}/remove",
        data=json.dumps({"delete_cache": "yes"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc_bad_rm:
        urllib.request.urlopen(bad_rm_req)
    assert exc_bad_rm.value.code == 400
