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


def assemble_server_shell_document(
    template: str,
    *,
    title: str,
    brand_mark: str,
    initial_payload: dict[str, Any] | None,
    default_repo: str,
) -> str:
    """Assemble a lightweight Workspace Server HTML shell linking `/assets/*`.

    Args:
        template: Raw `atlas_template.html` containing Atlas placeholders.
        title: Human-readable document `<title>` text.
        brand_mark: Brand badge label rendered in the top bar.
        initial_payload: Optional preloaded Atlas JSON payload for instant render.
        default_repo: Default repository path hint forwarded to the client shell.

    Returns:
        HTML document referencing `/assets/atlas.css`, vendor bundles, and
        `/assets/atlas.js` with all dynamic values safely escaped.

    Raises:
        InvalidPayloadError: If `initial_payload` cannot be serialized to JSON.
    """

    shell_payload: dict[str, Any]
    if initial_payload is not None:
        shell_payload = initial_payload
    else:
        shell_payload = {
            "repo_name": title,
            "brand_mark": brand_mark,
            "default_repo": default_repo,
            "commits": [],
            "branches": [],
            "lineage": {},
        }

    # Serialize payload deterministically and neutralize script breakout sequences.
    try:
        raw_json = json.dumps(shell_payload, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise InvalidPayloadError(f"Failed to serialize Server Shell payload: {exc}") from exc

    safe_title = html.escape(title, quote=True)
    safe_brand = html.escape(brand_mark, quote=True)
    safe_default_repo = html.escape(default_repo, quote=True)
    safe_json = escape_json_for_script(raw_json)

    vendor_tags = "\n".join(
        [
            '  <script src="/assets/vendor/cytoscape.min.js"></script>',
            '  <script src="/assets/vendor/elk.bundled.js"></script>',
            '  <script src="/assets/vendor/cytoscape-elk.js"></script>',
            '  <script src="/assets/vendor/d3.min.js"></script>',
        ]
    )

    # Replace inline asset blocks with cacheable loopback /assets/* references.
    result = (
        template.replace("__ATLAS_TITLE__", safe_title)
        .replace("__ATLAS_BRAND__", safe_brand)
        .replace(
            "<style>\n/*__ATLAS_CSS__*/\n  </style>",
            '<link rel="stylesheet" href="/assets/atlas.css">',
        )
        .replace("<script>\n/*__ATLAS_VENDOR_JS__*/\n  </script>", vendor_tags)
        .replace(
            "<script>\n/*__ATLAS_JS__*/\n  </script>",
            '<script src="/assets/atlas.js"></script>',
        )
        .replace("__ATLAS_DATA_JSON__", safe_json)
    )

    # Embed escaped default_repo meta tag so the client can pre-select on boot.
    meta_tag = f'  <meta name="atl-default-repo" content="{safe_default_repo}">\n</head>'
    return result.replace("</head>", meta_tag, 1)


__all__: list[str] = [
    "assemble_atlas_document",
    "assemble_server_shell_document",
    "escape_js_for_inline_script",
    "escape_json_for_script",
]
