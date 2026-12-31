"""XSS-safe HTML/JSON/JS escaping and offline Cockpit document assembly.

Pure Functional Core module preventing script-tag breakout when embedding
untrusted repository metadata inside inline `<script>` elements.
"""

from typing import Any


def escape_json_for_script(raw_json: str) -> str:
    """Neutralize `</`, `<!--`, `\\u2028`, and `\\u2029` inside inline JSON."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("escape_json_for_script is not implemented yet.")


def escape_js_for_inline_script(raw_js: str) -> str:
    """Neutralize case-insensitive `</script` sequences inside inline JS."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("escape_js_for_inline_script is not implemented yet.")


def assemble_atlas_document(
    payload: dict[str, Any],
    template: str,
    css: str,
    vendor_js: str,
    js: str,
) -> str:
    """Assemble a self-contained offline `atlas.html` document from assets and payload."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("assemble_atlas_document is not implemented yet.")


__all__: list[str] = [
    "assemble_atlas_document",
    "escape_js_for_inline_script",
    "escape_json_for_script",
]
