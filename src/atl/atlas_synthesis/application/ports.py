"""Application ports for the Atlas Synthesis bounded context.

Defines `SourceReaderPort` (structural protocol decoupled from `git_history`)
and `AtlasPayloadStorePort` for deterministic JSON persistence.
"""

from pathlib import Path
from typing import Any, Protocol


class SourceReaderPort(Protocol):
    """Read-only revision-scoped source file lookup port."""

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or `None` if absent."""
        ...


class AtlasPayloadStorePort(Protocol):
    """Persistence port for writing synthesized Atlas JSON payloads."""

    def write_payload(self, payload: dict[str, Any], out_path: Path) -> Path:
        """Persist `payload` to `out_path` and return the written path."""
        ...


__all__: list[str] = ["AtlasPayloadStorePort", "SourceReaderPort"]
