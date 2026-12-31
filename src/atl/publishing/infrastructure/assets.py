"""Package resource loader adapter for bundled offline Cockpit web assets.

Loads `atlas_template.html`, `atlas.css`, `atlas.js`, and the vendored
JavaScript libraries via `importlib.resources` in strict dependency order.
No import side effects occur when importing this module.
"""

import re
from importlib import resources
from importlib.resources.abc import Traversable

from atl.publishing.domain.errors import AssetNotFoundError

VENDOR_BUNDLE_ORDER: tuple[str, ...] = (
    "cytoscape.min.js",
    "elk.bundled.js",
    "cytoscape-elk.js",
    "d3.min.js",
)

SERVABLE_ASSET_TYPES: dict[str, str] = {
    "atlas.css": "text/css; charset=utf-8",
    "atlas.js": "application/javascript; charset=utf-8",
    "vendor/cytoscape.min.js": "application/javascript; charset=utf-8",
    "vendor/elk.bundled.js": "application/javascript; charset=utf-8",
    "vendor/cytoscape-elk.js": "application/javascript; charset=utf-8",
    "vendor/d3.min.js": "application/javascript; charset=utf-8",
}

_CLOSE_SCRIPT_PATTERN: re.Pattern[str] = re.compile(r"</script", re.IGNORECASE)


def _escape_closing_script(raw_js: str) -> str:
    """Neutralize case-insensitive `</script` sequences inside bundled JS."""

    # Replace literal closing script tags so inline embedding never breaks out.
    return _CLOSE_SCRIPT_PATTERN.sub(r"<\/script", raw_js)


class PackageAssetLoader:
    """`AssetLoaderPort` adapter backed by `importlib.resources` package data.

    Attributes:
        _package: Dotted import path containing Cockpit templates and vendor JS.
    """

    def __init__(
        self,
        package: str = "atl.publishing.infrastructure.web_assets",
    ) -> None:
        """Initialize the loader with a target resource package.

        Args:
            package: Dotted package name hosting web assets and `vendor/`.
        """

        self._package = package

    def _read_resource(self, *parts: str) -> str:
        """Read a UTF-8 package resource or raise `AssetNotFoundError`.

        Args:
            *parts: Path segments relative to the configured asset package.

        Returns:
            Decoded UTF-8 text content of the target resource.

        Raises:
            AssetNotFoundError: If the package or requested file is missing.
        """

        # Resolve the Traversable root inside the configured resource package.
        try:
            node: Traversable = resources.files(self._package)
            for part in parts:
                node = node.joinpath(part)
            return node.read_text(encoding="utf-8")
        except (FileNotFoundError, ModuleNotFoundError, OSError) as exc:
            rel_path = "/".join(parts)
            raise AssetNotFoundError(
                f"Required web asset not found: {self._package}/{rel_path}"
            ) from exc

    def load_template(self) -> str:
        """Return the HTML template containing Atlas substitution placeholders."""

        return self._read_resource("atlas_template.html")

    def load_css(self) -> str:
        """Return the offline Cockpit stylesheet."""

        return self._read_resource("atlas.css")

    def load_js(self) -> str:
        """Return the offline Cockpit application JavaScript bundle."""

        return self._read_resource("atlas.js")

    def load_vendor_js(self) -> str:
        """Return concatenated vendor JS bundles in dependency order.

        Every bundle is neutralized against case-insensitive `</script` tags
        prior to concatenation.
        """

        # Load and neutralize each vendor bundle in strict registration order.
        chunks: list[str] = []
        for bundle_name in VENDOR_BUNDLE_ORDER:
            raw_bundle = self._read_resource("vendor", bundle_name)
            safe_bundle = _escape_closing_script(raw_bundle)
            chunks.append(f"/* vendor: {bundle_name} */\n{safe_bundle}")
        return "\n;\n".join(chunks)

    def read_named_asset(self, rel_path: str) -> tuple[bytes, str]:
        """Read an explicitly allowlisted web asset as raw bytes with MIME type.

        Args:
            rel_path: Relative asset key listed in `SERVABLE_ASSET_TYPES`.

        Returns:
            Tuple of `(content_bytes, content_type)`.

        Raises:
            AssetNotFoundError: If `rel_path` is not allowlisted or missing.
        """

        # Enforce strict allowlist before resolving any package resource path.
        content_type = SERVABLE_ASSET_TYPES.get(rel_path)
        if content_type is None:
            raise AssetNotFoundError(f"Asset not allowlisted: {rel_path!r}")

        parts = rel_path.split("/")
        text = self._read_resource(*parts)
        return text.encode("utf-8"), content_type


__all__: list[str] = ["SERVABLE_ASSET_TYPES", "VENDOR_BUNDLE_ORDER", "PackageAssetLoader"]
