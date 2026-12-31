"""JSON persistence adapter implementing `AtlasPayloadStorePort`.

Writes deterministic UTF-8 JSON with `indent=2`, `ensure_ascii=False`, and
a trailing newline, creating missing parent directories automatically.
"""

import json
from pathlib import Path
from typing import Any


class JsonAtlasWriter:
    """Persist Atlas payload dictionaries as deterministic UTF-8 JSON files."""

    def write_payload(self, payload: dict[str, Any], out_path: Path) -> Path:
        """Write `payload` to `out_path` and return the written path."""

        # Ensure destination directory exists before writing UTF-8 formatted JSON.
        out_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        out_path.write_text(serialized, encoding="utf-8")
        return out_path


__all__: list[str] = ["JsonAtlasWriter"]
