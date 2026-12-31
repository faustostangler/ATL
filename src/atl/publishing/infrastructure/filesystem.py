"""Filesystem writer and JSON state cache adapters for Publishing.

Provides `FilesystemWriter` implementing `OutputWriterPort` and
`JsonStateCache` implementing `StateCachePort`.
No import side effects occur when importing this module.
"""

import json
import shutil
from pathlib import Path
from typing import Any

STATE_CACHE_FILENAME: str = ".atlas_state.json"


class FilesystemWriter:
    """`OutputWriterPort` adapter writing UTF-8 artifacts to the local filesystem."""

    def write_text(self, path: Path, content: str) -> Path:
        """Write UTF-8 `content` to `path`, creating parent directories as needed.

        Args:
            path: Destination file path.
            content: UTF-8 text payload to persist.

        Returns:
            The destination `path` that was written.
        """

        # Ensure parent directories exist before persisting the output artifact.
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def clean_dir(self, path: Path) -> None:
        """Remove directory `path` and its contents when it exists.

        Args:
            path: Directory path to remove recursively.
        """

        # Guard removal so missing directories behave as an idempotent no-op.
        if path.exists():
            shutil.rmtree(path)


class JsonStateCache:
    """`StateCachePort` adapter persisting incremental hashes in `.atlas_state.json`."""

    def __init__(self, filename: str = STATE_CACHE_FILENAME) -> None:
        """Initialize the JSON state cache with a target filename.

        Args:
            filename: Cache file name stored inside the publishing output directory.
        """

        self._filename = filename

    def load(self, out_dir: Path) -> dict[str, str]:
        """Load cached file hashes from `out_dir`.

        Returns `{}` when the cache file is missing, unreadable, corrupt JSON,
        or does not match the expected mapping structure.

        Args:
            out_dir: Publishing output directory containing the state cache file.

        Returns:
            Mapping of artifact relative keys to string content hashes.
        """

        cache_path = out_dir / self._filename
        if not cache_path.is_file():
            return {}

        # Parse cached JSON defensively so corrupt state never crashes publishing.
        try:
            raw: Any = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

        if not isinstance(raw, dict):
            return {}

        raw_hashes: Any = raw.get("hashes", {})
        if not isinstance(raw_hashes, dict):
            return {}

        return {
            str(key): str(value)
            for key, value in raw_hashes.items()
            if isinstance(key, str) and isinstance(value, str)
        }

    def save(self, out_dir: Path, hashes: dict[str, str], head_sha: str) -> None:
        """Persist `hashes` and `head_sha` to `out_dir` as formatted JSON.

        Args:
            out_dir: Publishing output directory where the cache file is written.
            hashes: Mapping of artifact relative keys to content hashes.
            head_sha: Commit SHA corresponding to the persisted snapshot state.
        """

        # Ensure output directory exists before serializing incremental state.
        out_dir.mkdir(parents=True, exist_ok=True)
        cache_path = out_dir / self._filename
        payload = {"head_sha": head_sha, "hashes": hashes}
        cache_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


__all__: list[str] = [
    "STATE_CACHE_FILENAME",
    "FilesystemWriter",
    "JsonStateCache",
]
