"""JSON persistence adapter implementing `AtlasPayloadStorePort`.

Writes deterministic UTF-8 JSON with `indent=2`, `ensure_ascii=False`, and
a trailing newline, creating missing parent directories automatically.
"""

from pathlib import Path
from typing import Any


class JsonAtlasWriter:
    """Persist Atlas payload dictionaries as deterministic UTF-8 JSON files."""

    def write_payload(self, payload: dict[str, Any], out_path: Path) -> Path:
        """Write `payload` to `out_path` and return the written path."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("JsonAtlasWriter.write_payload is not implemented yet.")


__all__: list[str] = ["JsonAtlasWriter"]
