"""Unit tests for lightweight Server Shell rendering and escaping."""

from __future__ import annotations

from atl.publishing.application.use_cases import RenderServerShellUseCase
from atl.publishing.domain.html_escaping import (
    assemble_atlas_document,
    assemble_server_shell_document,
)
from atl.publishing.infrastructure.assets import PackageAssetLoader


def test_assemble_server_shell_links_shared_assets_and_escapes() -> None:
    """Server shell links /assets/* bundles and escapes untrusted metadata."""
    template = PackageAssetLoader().load_template()
    html_out = assemble_server_shell_document(
        template,
        title="<script>alert(1)</script>",
        brand_mark="<b>BM</b>",
        initial_payload={"repo_name": "demo", "commits": [], "note": "</script>"},
        default_repo="/repos/demo\" onclick=\"evil()",
    )

    assert 'href="/assets/atlas.css"' in html_out
    assert 'src="/assets/vendor/cytoscape.min.js"' in html_out
    assert 'src="/assets/vendor/elk.bundled.js"' in html_out
    assert 'src="/assets/vendor/cytoscape-elk.js"' in html_out
    assert 'src="/assets/vendor/d3.min.js"' in html_out
    assert 'src="/assets/atlas.js"' in html_out
    assert "/*__ATLAS_CSS__*/" not in html_out
    assert "/*__ATLAS_VENDOR_JS__*/" not in html_out
    assert "/*__ATLAS_JS__*/" not in html_out
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "&lt;b&gt;BM&lt;/b&gt;" in html_out
    assert r"<\/script>" in html_out


def test_render_server_shell_use_case_with_package_loader() -> None:
    """RenderServerShellUseCase delegates template loading to AssetLoaderPort."""
    use_case = RenderServerShellUseCase(PackageAssetLoader())
    html_out = use_case.execute(
        title="ATL Workspace",
        brand_mark="ATL",
        initial_payload=None,
        default_repo="/repos/sample",
    )

    assert 'href="/assets/atlas.css"' in html_out
    assert 'src="/assets/atlas.js"' in html_out
    assert "__ATLAS_DATA_JSON__" not in html_out


def test_assemble_atlas_document_remains_self_contained() -> None:
    """Static offline assembler stays inline without /assets/* links."""
    loader = PackageAssetLoader()
    html_out = assemble_atlas_document(
        payload={"repo_name": "offline", "brand_mark": "OF", "commits": []},
        template=loader.load_template(),
        css=".test { color: red; }",
        vendor_js="window.v = 1;",
        js="window.app = 1;",
    )

    assert "/assets/atlas.css" not in html_out
    assert ".test { color: red; }" in html_out
    assert "window.v = 1;" in html_out
    assert "window.app = 1;" in html_out
