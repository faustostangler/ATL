"""Unit and property tests for `atl.publishing.domain.html_escaping`."""

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.publishing.domain.errors import InvalidPayloadError
from atl.publishing.domain.html_escaping import (
    assemble_atlas_document,
    escape_js_for_inline_script,
    escape_json_for_script,
)


def test_escape_json_for_script_neutralizes_all_breakouts() -> None:
    """Verify </, <!--, U+2028, and U+2029 are neutralized."""
    raw = '{"x":"</script><!--\u2028\u2029"}'
    escaped = escape_json_for_script(raw)

    assert "</" not in escaped
    assert "<!--" not in escaped
    assert "\u2028" not in escaped
    assert "\u2029" not in escaped
    assert r"<\/" in escaped
    assert r"\u003c!--" in escaped
    assert r"\u2028" in escaped
    assert r"\u2029" in escaped


@given(text=st.text())
def test_escape_json_for_script_property_no_breakouts(text: str) -> None:
    """Verify arbitrary Unicode strings contain zero script breakout sequences."""
    escaped = escape_json_for_script(text)
    assert "</" not in escaped
    assert "<!--" not in escaped
    assert "\u2028" not in escaped
    assert "\u2029" not in escaped


def test_escape_js_for_inline_script_is_case_insensitive() -> None:
    """Verify case-insensitive </script sequences are neutralized."""
    raw = "const a = '</script>'; const b = '</SCRIPT>'; const c = '</ScRiPt';"
    escaped = escape_js_for_inline_script(raw)
    assert re.search(r"</script", escaped, re.IGNORECASE) is None


@given(text=st.text())
def test_escape_js_for_inline_script_property_no_closing_script(text: str) -> None:
    """Verify arbitrary Unicode strings contain zero case-insensitive </script."""
    escaped = escape_js_for_inline_script(text)
    assert re.search(r"</script", escaped, re.IGNORECASE) is None


def test_assemble_atlas_document_replaces_placeholders_and_escapes_html() -> None:
    """Verify all six placeholders are replaced and HTML-special chars are escaped."""
    template = (
        "<html><head><title>__ATLAS_TITLE__</title>"
        "<style>/*__ATLAS_CSS__*/</style></head>"
        "<body><span id='b'>__ATLAS_BRAND__</span>"
        "<script>/*__ATLAS_VENDOR_JS__*/</script>"
        "<script>const DATA = __ATLAS_DATA_JSON__;</script>"
        "<script>/*__ATLAS_JS__*/</script></body></html>"
    )
    payload = {
        "schema_version": "1.1",
        "repo_name": 'Acme <"X">',
        "brand_mark": "A&B",
        "commits": [{"subject": "</script><!--\u2028"}],
    }

    html_out = assemble_atlas_document(
        payload=payload,
        template=template,
        css="body{color:#fff}",
        vendor_js="const v='</SCRIPT>';",
        js="console.log('ok');",
    )

    assert "__ATLAS_TITLE__" not in html_out
    assert "__ATLAS_BRAND__" not in html_out
    assert "/*__ATLAS_CSS__*/" not in html_out
    assert "/*__ATLAS_VENDOR_JS__*/" not in html_out
    assert "/*__ATLAS_JS__*/" not in html_out
    assert "__ATLAS_DATA_JSON__" not in html_out
    assert "Acme &lt;&quot;X&quot;&gt; | ATL 5-Axis Code Atlas" in html_out
    assert "A&amp;B" in html_out
    assert "body{color:#fff}" in html_out
    assert "console.log('ok');" in html_out
    assert re.search(r"</script", html_out.replace("</script>", ""), re.IGNORECASE) is None
    assert "<!--" not in html_out
    assert "\u2028" not in html_out


def test_assemble_atlas_document_rejects_non_serializable_payload() -> None:
    """Verify unserializable payload objects raise InvalidPayloadError."""
    with pytest.raises(InvalidPayloadError, match="serialize"):
        assemble_atlas_document(
            payload={"bad": object()},
            template="__ATLAS_DATA_JSON__",
            css="",
            vendor_js="",
            js="",
        )
