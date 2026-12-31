"""XSS-safe HTML/JSON/JS escaping and offline Cockpit document assembly.

Pure Functional Core module preventing script-tag breakout when embedding
untrusted repository metadata inside inline `<script>` elements.
"""

import html
import json
import re
from typing import Any

from atl.publishing.domain.errors import InvalidPayloadError

_CLOSING_SCRIPT_RE = re.compile(r"</script", re.IGNORECASE)


def escape_json_for_script(raw_json: str) -> str:
    """Neutralize `</`, `<!--`, `\\u2028`, and `\\u2029` inside inline JSON."""
    return (
        raw_json.replace("</", r"<\/")
        .replace("<!--", r"\u003c!--")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )


def escape_js_for_inline_script(raw_js: str) -> str:
    """Neutralize case-insensitive `</script` sequences inside inline JS."""
    return _CLOSING_SCRIPT_RE.sub(r"<\/script", raw_js)


def assemble_atlas_document(
    payload: dict[str, Any],
    template: str,
    css: str,
    vendor_js: str,
    js: str,
) -> str:
    """Assemble a self-contained offline `atlas.html` document from assets and payload."""

    # Serialize payload deterministically and fail fast on non-JSON values.
    try:
        raw_json = json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise InvalidPayloadError(f"Failed to serialize Atlas payload: {exc}") from exc

    repo_name = str(payload.get("repo_name") or "ATL")
    brand_mark = str(payload.get("brand_mark") or "ATL")
    safe_title = html.escape(f"{repo_name} | ATL 5-Axis Code Atlas", quote=True)
    safe_brand = html.escape(brand_mark, quote=True)
    safe_vendor_js = escape_js_for_inline_script(vendor_js)
    safe_js = escape_js_for_inline_script(js)
    safe_json = escape_json_for_script(raw_json)

    # Substitute placeholders sequentially so payload contents never re-trigger replacement.
    return (
        template.replace("__ATLAS_TITLE__", safe_title)
        .replace("__ATLAS_BRAND__", safe_brand)
        .replace("/*__ATLAS_CSS__*/", css)
        .replace("/*__ATLAS_VENDOR_JS__*/", safe_vendor_js)
        .replace("/*__ATLAS_JS__*/", safe_js)
        .replace("__ATLAS_DATA_JSON__", safe_json)
    )


__all__: list[str] = [
    "assemble_atlas_document",
    "escape_js_for_inline_script",
    "escape_json_for_script",
]
