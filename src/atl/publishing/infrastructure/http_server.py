"""Loopback-only HTTP preview server for the offline Code Atlas Cockpit.

Serves `atlas.html` at `/` and `/atlas.html` from a local directory without
exposing the server beyond `127.0.0.1` by default.
No import side effects occur when importing this module.
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _AtlasRequestHandler(SimpleHTTPRequestHandler):
    """HTTP handler serving `atlas.html` for `/` and suppressing access spam."""

    def do_GET(self) -> None:
        """Serve `atlas.html` when the client requests the root path `/`."""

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


__all__: list[str] = ["create_atlas_server", "serve_atlas_directory"]
