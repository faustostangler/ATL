"""Loopback-only HTTP preview server for the offline Code Atlas Cockpit.

Serves `atlas.html` at `/` and `/atlas.html` from a local directory without
exposing the server beyond `127.0.0.1` by default.
No import side effects occur when importing this module.
"""

import json
from dataclasses import asdict
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from atl.publishing.application.ports import WorkspaceServicePort
from atl.publishing.application.use_cases import RenderServerShellUseCase
from atl.publishing.domain.errors import AssetNotFoundError, InvalidSlugError, ProjectStoreError
from atl.publishing.infrastructure.assets import PackageAssetLoader

MAX_POST_BODY_BYTES: int = 65_536


class _AtlasRequestHandler(SimpleHTTPRequestHandler):
    """HTTP handler serving `atlas.html` for `/` and suppressing access spam."""

    def do_GET(self) -> None:
        """Serve `atlas.html` for `/` and return 204 for `/favicon.ico`."""

        # Suppress noisy browser favicon 404 responses with explicit 204 No Content.
        if urlsplit(self.path).path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # Route bare root requests directly to the bundled single-file Cockpit.
        if self.path == "/":
            self.path = "/atlas.html"
        super().do_GET()

    def log_message(self, format: str, *args: object) -> None:
        """Silence default stderr request logging for clean CLI/test execution."""


def create_atlas_server(
    out_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a configured `ThreadingHTTPServer` bound to loopback by default.

    Args:
        out_dir: Directory containing `atlas.html` and optional companion assets.
        host: Bind address (defaults strictly to loopback `"127.0.0.1"`).
        port: TCP port (`0` selects an ephemeral OS-assigned port).

    Returns:
        Ready-to-serve `ThreadingHTTPServer` instance.
    """

    # Bind handler factory to the resolved publishing directory.
    resolved_dir = str(out_dir.resolve())
    handler_cls = partial(_AtlasRequestHandler, directory=resolved_dir)
    return ThreadingHTTPServer((host, port), handler_cls)


def serve_atlas_directory(
    out_dir: Path,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    """Serve `out_dir` until interrupted by keyboard signal.

    Args:
        out_dir: Directory containing `atlas.html` and companion assets.
        host: Bind address (defaults strictly to loopback `"127.0.0.1"`).
        port: TCP port to listen on.
    """

    server = create_atlas_server(out_dir=out_dir, host=host, port=port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


class _WorkspaceRequestHandler(BaseHTTPRequestHandler):
    """HTTP handler exposing the Server Shell, `/assets/*`, and `/api/projects*`."""

    workspace_service: WorkspaceServicePort
    asset_loader: PackageAssetLoader
    default_repo: str

    def log_message(self, format: str, *args: object) -> None:
        """Silence default stderr request logging for clean CLI/test execution."""

    def _send_security_headers(self) -> None:
        """Attach baseline loopback security headers to every response."""
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        """Send raw byte response with security headers and exact Content-Length."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._send_security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        """Serialize and transmit a UTF-8 JSON response."""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _read_json_body(self) -> dict[str, Any] | None:
        """Read and parse a bounded JSON POST body (<= 64 KB).

        Returns `None` after sending an HTTP error response when invalid or oversized.
        """
        raw_len = self.headers.get("Content-Length", "0")
        try:
            content_length = int(raw_len)
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return None

        if content_length < 0:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return None

        # Reject oversized payloads before reading into memory.
        if content_length > MAX_POST_BODY_BYTES:
            self._send_json(413, {"error": "Request body exceeds 64 KB limit"})
            return None

        if content_length == 0:
            return {}

        raw_body = self.rfile.read(content_length)
        try:
            parsed: Any = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Malformed JSON request body"})
            return None

        if not isinstance(parsed, dict):
            self._send_json(400, {"error": "JSON body must be an object"})
            return None
        return parsed

    def do_GET(self) -> None:
        """Handle GET requests for `/`, `/favicon.ico`, `/assets/*`, and `/api/projects`."""
        parsed_path = unquote(urlsplit(self.path).path)

        # Suppress noisy browser favicon 404 responses with explicit 204 No Content.
        if parsed_path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self._send_security_headers()
            self.end_headers()
            return

        # Serve the lightweight HTML Server Shell at root.
        if parsed_path == "/":
            shell_html = RenderServerShellUseCase(self.asset_loader).execute(
                title="ATL | Workspace Code Atlas",
                brand_mark="ATL",
                initial_payload=None,
                default_repo=self.default_repo,
            )
            self._send_bytes(200, shell_html.encode("utf-8"), "text/html; charset=utf-8")
            return

        # Serve only explicitly allowlisted packaged web assets.
        if parsed_path.startswith("/assets/"):
            rel_path = parsed_path.removeprefix("/assets/")
            if ".." in rel_path.split("/") or rel_path.startswith("/"):
                self._send_json(400, {"error": "Invalid asset path"})
                return
            try:
                content, mime = self.asset_loader.read_named_asset(rel_path)
            except AssetNotFoundError:
                self._send_json(404, {"error": "Asset not found"})
                return
            self._send_bytes(200, content, mime)
            return

        # List discovered and cached workspace repositories alongside tracked roots.
        if parsed_path == "/api/projects":
            qs = parse_qs(urlsplit(self.path).query)
            force_scan = qs.get("refresh", ["0"])[0].lower() in ("1", "true", "yes")
            projects = [
                self.workspace_service.enrich_project_entry(item)
                for item in self.workspace_service.list_projects(force_scan=force_scan)
            ]
            self._send_json(
                200,
                {
                    "projects": projects,
                    "workspace_roots": self.workspace_service.list_workspace_roots(),
                    "default_repo": self.default_repo,
                    "refreshing": self.workspace_service.is_workspace_refreshing(),
                },
            )
            return

        # Return live staged progress for the active synthesis, if any.
        if parsed_path == "/api/progress":
            self._send_json(200, self.workspace_service.get_active_progress())
            return

        # Return background refresh status metadata for a cached or active project slug.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/status"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/status")
            try:
                status_payload = self.workspace_service.get_project_status(slug)
            except InvalidSlugError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, status_payload)
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        """Handle POST requests for loading and exporting workspace projects."""
        parsed_path = unquote(urlsplit(self.path).path)
        body = self._read_json_body()
        if body is None:
            return

        # Register a local workspace directory and return refreshed repertoire.
        if parsed_path == "/api/workspaces/add":
            dir_path = body.get("dir_path")
            if not isinstance(dir_path, str) or not dir_path.strip():
                self._send_json(400, {"error": "dir_path is required"})
                return
            try:
                projects = [
                    asdict(item) for item in self.workspace_service.add_workspace_root(dir_path)
                ]
            except (ValueError, OSError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(
                200,
                {
                    "projects": projects,
                    "workspace_roots": self.workspace_service.list_workspace_roots(),
                },
            )
            return

        # Load cached or freshly synthesized Atlas payload for a repository path.
        if parsed_path == "/api/projects/load":
            repo_path = body.get("repo_path")
            if not isinstance(repo_path, str) or not repo_path.strip():
                self._send_json(400, {"error": "repo_path is required"})
                return
            force_rebuild = bool(body.get("force_rebuild", False))
            background_refresh = bool(body.get("background_refresh", True))
            try:
                result = self.workspace_service.load_project(
                    repo_path.strip(),
                    force_rebuild=force_rebuild,
                    background_refresh=background_refresh,
                )
            except InterruptedError as exc:
                self._send_json(409, {"cancelled": True, "error": str(exc)})
                return
            except (ValueError, InvalidSlugError, ProjectStoreError, OSError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
            return

        # Signal cooperative cancellation for an active synthesis or refresh.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/cancel"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/cancel")
            try:
                result = self.workspace_service.cancel_project_refresh(slug)
            except InvalidSlugError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            self._send_json(200, result)
            return

        # Rename project display alias without altering slug or git repository path.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/rename"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/rename")
            display_name = body.get("display_name")
            if not isinstance(display_name, str):
                self._send_json(400, {"error": "display_name must be a string"})
                return
            try:
                updated_meta = self.workspace_service.rename_project(slug, display_name)
            except (InvalidSlugError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except (LookupError, FileNotFoundError) as exc:
                self._send_json(404, {"error": str(exc)})
                return
            self._send_json(200, asdict(updated_meta))
            return

        # Prioritize a commit SHA for background backfill extraction.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/prioritize"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/prioritize")
            sha = body.get("sha")
            if not isinstance(sha, str) or not sha.strip():
                self._send_json(400, {"error": "sha is required"})
                return
            try:
                result = self.workspace_service.prioritize_commit(slug, sha)
            except (InvalidSlugError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except (LookupError, FileNotFoundError) as exc:
                self._send_json(404, {"error": str(exc)})
                return
            self._send_json(200, result)
            return

        # Remove project from repertoire list and optionally delete cache without touching git repo.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/remove"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/remove")
            delete_cache = body.get("delete_cache", False)
            if not isinstance(delete_cache, bool):
                self._send_json(400, {"error": "delete_cache must be a boolean"})
                return
            try:
                result = self.workspace_service.remove_project_from_list(
                    slug,
                    delete_cache=delete_cache,
                )
            except (InvalidSlugError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except (LookupError, FileNotFoundError) as exc:
                self._send_json(404, {"error": str(exc)})
                return
            self._send_json(200, result)
            return

        # Export self-contained offline atlas.html for a cached slug.
        if parsed_path.startswith("/api/projects/") and parsed_path.endswith("/export"):
            slug = parsed_path.removeprefix("/api/projects/").removesuffix("/export")
            try:
                result = self.workspace_service.export_project(slug)
            except InvalidSlugError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except (LookupError, ProjectStoreError, FileNotFoundError) as exc:
                self._send_json(404, {"error": str(exc)})
                return
            self._send_json(200, result)
            return

        self._send_json(404, {"error": "Not found"})


def create_workspace_server(
    workspace_service: WorkspaceServicePort,
    asset_loader: PackageAssetLoader,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    default_repo: str = "",
) -> ThreadingHTTPServer:
    """Create a loopback Workspace Server exposing the shell and JSON API."""

    # Subclass handler per server instance to bind dependencies cleanly.
    class _BoundWorkspaceHandler(_WorkspaceRequestHandler):
        pass

    _BoundWorkspaceHandler.workspace_service = workspace_service
    _BoundWorkspaceHandler.asset_loader = asset_loader
    _BoundWorkspaceHandler.default_repo = default_repo
    return ThreadingHTTPServer((host, port), _BoundWorkspaceHandler)


def serve_workspace(
    workspace_service: WorkspaceServicePort,
    asset_loader: PackageAssetLoader,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    default_repo: str = "",
) -> None:
    """Run the Workspace Server until interrupted by keyboard signal."""
    server = create_workspace_server(
        workspace_service=workspace_service,
        asset_loader=asset_loader,
        host=host,
        port=port,
        default_repo=default_repo,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


__all__: list[str] = [
    "MAX_POST_BODY_BYTES",
    "create_atlas_server",
    "create_workspace_server",
    "serve_atlas_directory",
    "serve_workspace",
]
