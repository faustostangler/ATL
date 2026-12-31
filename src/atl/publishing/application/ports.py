"""Application ports for the Publishing bounded context.

Defines `AssetLoaderPort`, `OutputWriterPort`, and `StateCachePort` separating
pure publishing orchestration from package resource loading and filesystem I/O.
"""

from pathlib import Path
from typing import Protocol


class AssetLoaderPort(Protocol):
    """Port interface for loading bundled Cockpit web assets."""

    def load_template(self) -> str:
        """Return the HTML template containing Atlas substitution placeholders."""
        ...

    def load_css(self) -> str:
        """Return the stylesheet content for the Cockpit."""
        ...

    def load_js(self) -> str:
        """Return the application JavaScript bundle for the Cockpit."""
        ...

    def load_vendor_js(self) -> str:
        """Return concatenated vendor JavaScript bundles in dependency order."""
        ...


class OutputWriterPort(Protocol):
    """Port interface for writing generated UTF-8 artifacts and cleaning directories."""

    def write_text(self, path: Path, content: str) -> Path:
        """Write UTF-8 `content` to `path` and return the written path."""
        ...

    def clean_dir(self, path: Path) -> None:
        """Remove `path` if it exists."""
        ...


class StateCachePort(Protocol):
    """Port interface for persisting incremental publishing state hashes."""

    def load(self, out_dir: Path) -> dict[str, str]:
        """Load cached file hashes from `out_dir`, returning `{}` when absent/corrupt."""
        ...

    def save(self, out_dir: Path, hashes: dict[str, str], head_sha: str) -> None:
        """Persist `hashes` and `head_sha` to `out_dir`."""
        ...


__all__: list[str] = ["AssetLoaderPort", "OutputWriterPort", "StateCachePort"]
