"""Unit tests for `atl.atlas_synthesis.infrastructure.json_writer`."""

import json
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.infrastructure.json_writer import JsonAtlasWriter


def test_json_atlas_writer_creates_parents_and_writes_utf8_json(tmp_path: Path) -> None:
    """Verify JsonAtlasWriter creates parent dirs and writes trailing-newline UTF-8 JSON."""
    payload: dict[str, Any] = {"schema_version": "1.1", "repo_name": "ATL — Atlas", "commits": []}
    out_path = tmp_path / "nested" / "dir" / "atlas_data.json"

    result = JsonAtlasWriter().write_payload(payload, out_path)

    assert result == out_path
    text = out_path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert "ATL — Atlas" in text
    assert json.loads(text) == payload
