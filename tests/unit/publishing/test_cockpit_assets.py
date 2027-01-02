"""Unit tests for Wave 8 Cockpit web assets and Project Selector UI."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB_ASSETS_DIR = (
    Path(__file__).resolve().parents[3]
    / "src"
    / "atl"
    / "publishing"
    / "infrastructure"
    / "web_assets"
)
TEMPLATE_PATH = WEB_ASSETS_DIR / "atlas_template.html"
CSS_PATH = WEB_ASSETS_DIR / "atlas.css"
JS_PATH = WEB_ASSETS_DIR / "atlas.js"


def _read_asset(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_project_controls_start_hidden_in_template() -> None:
    """Confirm `#project-controls` exists in `.topbar-primary` and starts hidden."""
    html = _read_asset(TEMPLATE_PATH)

    match = re.search(
        r'<div[^>]*id="project-controls"[^>]*>',
        html,
    )
    assert match is not None
    tag = match.group(0)
    assert "hidden" in tag
    assert 'id="project-select"' in html
    assert 'id="btn-add-repo"' in html
    assert 'id="btn-rebuild-project"' in html
    assert 'id="btn-export-offline-html"' in html
    assert 'id="project-status-pill"' in html


def test_repo_path_dialog_exists_with_required_controls() -> None:
    """Confirm `#repo-path-dialog` includes input, submit, cancel, and error elements."""
    html = _read_asset(TEMPLATE_PATH)

    assert '<dialog id="repo-path-dialog"' in html
    assert 'id="repo-path-input"' in html
    assert 'id="repo-path-error"' in html
    assert "Load Repository" in html
    assert "Cancel" in html


def test_atlas_js_passes_node_syntax_check() -> None:
    """Validate `atlas.js` syntax via `node --check` when Node.js is available."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    result = subprocess.run(
        [node_bin, "--check", str(JS_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_atlas_js_contains_workspace_server_contract_and_guards() -> None:
    """Verify server API endpoints, `file:` guard, hydration helper, and safe DOM rules."""
    js = _read_asset(JS_PATH)

    assert 'window.location.protocol === "file:"' in js
    assert "/api/projects" in js
    assert "/api/projects/load" in js
    assert "/export" in js
    assert "function hydratePayload(" in js
    assert "let uiBound = false;" in js
    assert "initWorkspaceServerMode" in js
    assert "innerHTML" not in js


def test_assets_have_zero_scx_remnants_and_zero_external_cdns() -> None:
    """Ensure Cockpit assets contain no SCX hardcoding or external CDN references."""
    for path in (TEMPLATE_PATH, CSS_PATH, JS_PATH):
        content = _read_asset(path)
        assert "SCX" not in content.upper(), f"Unexpected SCX token in {path.name}"

        urls = re.findall(r"https?://[^\s'\"<>)]+", content)
        allowed_urls = {"http://www.w3.org/2000/svg", "https://github.com/owner/repo"}
        external_urls = [u for u in urls if u not in allowed_urls]
        assert not external_urls, f"External URLs found in {path.name}: {external_urls}"


def test_loading_overlay_markup_styles_and_js_hooks() -> None:
    """Confirm dominant loading spinner overlay meets accessibility and fallback rules."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    overlay_match = re.search(r'<div[^>]*id="atlas-loading-overlay"[^>]*>', html)
    assert overlay_match is not None
    overlay_tag = overlay_match.group(0)
    assert "hidden" in overlay_tag
    assert 'role="status"' in overlay_tag
    assert '<progress class="loading-spinner"' in html
    assert 'id="atlas-loading-title"' in html
    assert 'id="atlas-loading-subtitle"' in html
    assert 'id="atlas-loading-elapsed"' in html

    assert ".atlas-loading-overlay" in css
    assert ".atlas-loading-overlay[hidden]" in css
    assert "progress.loading-spinner:indeterminate" in css
    assert "@property --arc-start" in css
    assert "@supports not (background-clip: border-area)" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert "@media (forced-colors: active)" in css

    assert "function showLoadingOverlay(" in js
    assert "function hideLoadingOverlay(" in js


def test_repo_dialog_supports_local_path_or_remote_git_url() -> None:
    """Modal copy, pill title tooltip, and loading label reflect local path or Git URL."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    assert "Local Path or Git URL" in html
    assert "https://github.com/owner/repo" in html
    assert "pill.title = text;" in js
    assert "Cloning & analyzing" in js
    assert "white-space: nowrap;" in css


def test_project_repertoire_modal_and_accessibility_rules() -> None:
    """Confirm native Project Repertoire modal, cards grid, forms, and dialog CSS rules."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    assert 'id="btn-open-projects"' in html
    assert '<dialog id="project-picker-dialog"' in html
    assert 'id="project-card-grid"' in html
    assert 'id="repertoire-add-form"' in html
    assert 'id="repertoire-workspace-form"' in html
    assert 'id="project-card-search"' in html
    assert 'role="dialog"' not in html
    assert "aria-modal" not in html
    assert "overscroll-behavior: contain;" in css
    assert "/api/workspaces/add" in js
    assert "renderProjectRepertoireModal" in js


def test_atlas_js_supports_swr_cached_fast_path_and_background_polling() -> None:
    """Confirm Cockpit skips blocking spinner for cached repos and polls background status."""
    js = _read_asset(JS_PATH)

    assert "/status" in js
    assert "Updating in background..." in js
    assert "?refresh=1" in js
    assert "background_refresh" in js
    assert "isCachedFastPath" in js


def test_wave15a_template_contains_snapshot_age_and_empty_state_hooks() -> None:
    """Confirm Wave 15a HTML hooks exist for snapshot age, lens notices, and empty hotspots."""
    html = _read_asset(TEMPLATE_PATH)

    assert 'id="snapshot-age-pill"' in html
    assert "snapshot-age-pill" in html
    assert 'id="lens-notice-banner"' in html
    assert 'id="hotspot-empty"' in html
    assert "reachable commits" in html


def test_wave15a_js_human_dates_churn_unavailable_and_snapshot_age() -> None:
    """Verify Wave 15a helpers, integer churn ticks, honest N/A churn, and safe DOM rules."""
    js = _read_asset(JS_PATH)

    assert "function formatHumanDate(" in js
    assert "function renderSnapshotAgeBadge(" in js
    assert "function getCommitChurnState(" in js
    assert "function renderLensNoticeBanner(" in js
    assert 'd3Lib.format("d")' in js
    assert "Churn N/A" in js
    assert "Churn unavailable:" in js
    assert "Rebuild Index" in js
    assert "insp-reach-summary" in js
    assert "innerHTML" not in js


def test_wave15a_css_axis_bar_wrap_contrast_focus_and_hit_targets() -> None:
    """Verify Wave 15a CSS fixes overflow, contrast, focus indicators, and target sizes."""
    css = _read_asset(CSS_PATH)

    assert "--text-muted: #475569;" in css
    assert "flex-wrap: wrap;" in css
    assert ".insp-metrics-table" in css
    assert '.btn[aria-pressed="true"]:hover:not(:disabled)' in css
    assert "outline: 2.5px solid #1d4ed8;" in css
    assert ".snapshot-age-pill" in css
    assert ".lens-notice-banner" in css
    assert ".hotspot-empty" in css
    assert "max-width: 240px;" in css

    tree_toggle_match = re.search(r"\.tree-toggle\s*\{[^}]*\}", css)
    assert tree_toggle_match is not None
    tree_toggle_block = tree_toggle_match.group(0)
    assert "min-width: 24px;" in tree_toggle_block
    assert "min-height: 24px;" in tree_toggle_block


def test_wave15b_template_single_diff_pair_drawer_and_reader_button() -> None:
    """Confirm Wave 15b template removes redundant branch presets and adds drawer/reader hooks."""
    html = _read_asset(TEMPLATE_PATH)

    assert 'id="diff-branch-presets"' not in html
    assert 'id="diff-branch-a"' not in html
    assert 'id="diff-branch-b"' not in html
    assert 'id="diff-base-select"' in html
    assert 'id="btn-diff-swap"' in html
    assert 'title="Swap Base A and Target B"' in html
    assert 'id="diff-target-select"' in html
    assert 'id="diff-summary-badge"' in html
    assert 'id="diff-changes-drawer"' in html
    assert 'id="btn-toggle-diff-drawer"' in html
    assert 'id="btn-open-adr-reader"' in html


def test_wave15b_js_unified_diff_and_drawer_contract() -> None:
    """Verify Wave 15b unified diff counts, swap, identical notices, and drawer renderer."""
    js = _read_asset(JS_PATH)

    assert "syncBranchPresetSelects" not in js
    assert "diff-branch-" not in js
    assert "function renderDiffDrawer(" in js
    assert "symbolCounts" in js
    assert "identicalTree" in js
    assert "sameCommit" in js
    assert "Identical snapshots: Base A and Target B point to the same commit." in js
    assert "Identical snapshots (Base and Target have the same tree)." in js
    assert "Changes relative to commit parent[0]" in js
    assert "innerHTML" not in js


def test_wave15b_js_sanitized_doc_reader_and_navigation() -> None:
    """Verify Wave 15b ADR/SPEC reader uses safe DOM construction and restores prior state."""
    js = _read_asset(JS_PATH)

    assert "documentsMap" in js
    assert "function isSafeMarkdownHref(" in js
    assert "function appendInlineMarkdown(" in js
    assert "function renderSafeMarkdown(" in js
    assert "function resolveDocRecord(" in js
    assert "function openDocumentReader(" in js
    assert "function closeDocumentReader(" in js
    assert "function normalizeDocId(" in js
    assert "btn-doc-back" in js
    assert "btn-doc-highlight-lens" in js
    assert "Document content unavailable for" in js
    assert "Rebuild index to embed ADR/SPEC documents" in js
    assert "innerHTML" not in js

    # Confirm the href validator rejects dangerous schemes and allows safe schemes/relative URLs.
    node_bin = shutil.which("node")
    if node_bin is not None:
        match = re.search(
            r"function isSafeMarkdownHref\([^)]*\)\s*\{[^}]*\}",
            js,
        )
        assert match is not None, "isSafeMarkdownHref function not found in atlas.js"
        script = (
            match.group(0)
            + """
const assert = require("assert");
assert.strictEqual(isSafeMarkdownHref("https://example.com/a"), true);
assert.strictEqual(isSafeMarkdownHref("http://example.com"), true);
assert.strictEqual(isSafeMarkdownHref("./docs/adr/ADR-0011.md"), true);
assert.strictEqual(isSafeMarkdownHref("../SPEC-0011.md"), true);
assert.strictEqual(isSafeMarkdownHref("docs/adr/ADR-0011.md#context"), true);
assert.strictEqual(isSafeMarkdownHref("#section"), true);
assert.strictEqual(isSafeMarkdownHref("javascript:alert(1)"), false);
assert.strictEqual(isSafeMarkdownHref("JAVASCRIPT:alert(1)"), false);
assert.strictEqual(isSafeMarkdownHref("data:text/html,<script>alert(1)</script>"), false);
assert.strictEqual(isSafeMarkdownHref("vbscript:msgbox(1)"), false);
assert.strictEqual(isSafeMarkdownHref(""), false);
assert.strictEqual(isSafeMarkdownHref("   "), false);
"""
        )
        result = subprocess.run(
            [node_bin, "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr or result.stdout


def test_wave15b_css_diff_drawer_and_doc_reader_styles() -> None:
    """Verify Wave 15b CSS styles for diff changes drawer and ADR/SPEC reader panel."""
    css = _read_asset(CSS_PATH)

    assert ".diff-branch-presets" not in css
    assert ".diff-changes-drawer" in css
    assert ".diff-change-group" in css
    assert ".diff-change-item" in css
    assert ".diff-identical-banner" in css
    assert ".doc-reader-header" in css
    assert ".doc-reader-meta" in css
    assert ".doc-reader-body" in css


def test_wave15c_template_contains_generated_toggle_and_lineage_scope_summary() -> None:
    """Confirm Wave 15c template hooks exist for asset toggle and lineage reconciliation."""
    html = _read_asset(TEMPLATE_PATH)

    assert 'id="chk-include-generated"' in html
    assert 'id="include-generated-label"' in html
    assert 'id="include-generated-wrap"' in html
    assert 'id="lineage-scope-summary"' in html


def test_wave15c_js_view_state_coherence_generated_toggle_and_symbol_reconciliation() -> None:
    """Verify Wave 15c viewport memory, blast scope, asset toggle, CC, and 3-scope symbols."""
    js = _read_asset(JS_PATH)

    assert "viewportMemory" in js
    assert "function viewportKey(" in js
    assert "blastScope" in js
    assert "function isEntityPresentInCurrentView(" in js
    assert "insp-context-notice" in js
    assert "Reach outlines cleared after changing zoom level or selection." in js
    assert "function isModuleGenerated(" in js
    assert "function getVisibleModules(" in js
    assert "function getExcludedAssetSummary(" in js
    assert "function getEffectiveContexts(" in js
    assert "function formatModuleCC(" in js
    assert "Include assets/generated" in js
    assert "Asset/Gen" in js
    assert "Snapshot:" in js
    assert "Symbols vs parent[0]:" in js
    assert "All branches:" in js
    assert "Showing " in js
    assert "innerHTML" not in js


def test_wave15c_css_context_notice_toggle_and_lineage_summary_styles() -> None:
    """Verify Wave 15c CSS styles for contextual selection notice and lineage summary pills."""
    css = _read_asset(CSS_PATH)

    assert ".insp-context-notice" in css
    assert ".include-generated-wrap" in css
    assert ".lineage-scope-summary" in css


def test_wave16a_template_identity_exports_timeline_and_progress_hooks() -> None:
    """Confirm Wave 16a HTML hooks for identity strip, unified exports, timeline, and progress."""
    html = _read_asset(TEMPLATE_PATH)

    required_ids = (
        'id="identity-strip"',
        'id="identity-languages-pill"',
        'id="btn-exports-menu"',
        'id="exports-popover"',
        'id="exports-context-summary"',
        'id="timeline-strip"',
        'id="timeline-graph-svg"',
        'id="atlas-loading-stages"',
        'id="atlas-stage-progress"',
        'id="atlas-loading-counter"',
        'id="btn-cancel-loading"',
        'id="staged-progress-banner"',
        'id="staged-banner-label"',
        'id="staged-banner-counter"',
        'id="staged-banner-progress"',
        'id="staged-banner-elapsed"',
        'id="btn-cancel-banner"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 16a template hook: {token}"

    assert 'id="btn-toggle-timeline"' not in html
    assert 'popover="auto"' in html
    assert 'aria-controls="exports-popover"' in html
    assert "Code Atlas" in html


def test_wave16a_js_identity_markers_exports_and_staged_progress_contract() -> None:
    """Verify Wave 16a JS helpers, API contracts, safe DOM rules, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function detectPayloadLanguages(",
        "function isSelfViewPayload(",
        "function renderTimelineMarkers(",
        "function startProgressPolling(",
        "function cancelActiveAnalysis(",
        "atl (root pkg)",
        "/cancel",
        "/api/progress",
        "Analysis cancelled",
        "activeAbortController",
        "progressPollTimer",
        "activeBuildSlug",
        "showPopover",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 16a JS token: {token}"

    assert "innerHTML" not in js


def test_wave16a_js_pure_identity_helpers_execute_cleanly() -> None:
    """Execute pure `detectPayloadLanguages` and `isSelfViewPayload` checks via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    lang_match = re.search(
        r"function detectPayloadLanguages\(rawPayload\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    self_match = re.search(
        r"function isSelfViewPayload\(rawPayload\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert lang_match is not None, "detectPayloadLanguages not found in atlas.js"
    assert self_match is not None, "isSelfViewPayload not found in atlas.js"

    script = (
        lang_match.group(0)
        + "\n"
        + self_match.group(0)
        + """
const assert = require("assert");
assert.deepStrictEqual(
  detectPayloadLanguages({ languages: ["Python", "TypeScript"] }),
  ["Python", "TypeScript"]
);
assert.deepStrictEqual(
  detectPayloadLanguages({
    commits: [{
      modules: [
        { repo_path: "src/a.py" },
        { repo_path: "src/b.py" },
        { repo_path: "src/c.py" },
        { repo_path: "web/app.ts" },
        { repo_path: "web/ui.tsx" },
        { repo_path: "web/view.js" },
      ]
    }]
  }),
  ["Python", "TypeScript", "JavaScript"]
);
assert.strictEqual(isSelfViewPayload({ root_pkg: "atl", repo_name: "other" }), true);
assert.strictEqual(isSelfViewPayload({ root_pkg: "foo", repo_name: "ATL" }), true);
assert.strictEqual(isSelfViewPayload({ root_pkg: "demo", repo_name: "demo" }), false);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave16a_css_identity_exports_timeline_and_progress_styles() -> None:
    """Verify Wave 16a CSS rules for identity strip, exports popover, timeline, and banner."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".identity-strip",
        ".identity-tool-badge",
        ".exports-popover",
        ".timeline-strip",
        ".timeline-markers",
        ".timeline-marker-btn",
        ".loading-stages",
        ".stage-progress-bar",
        ".staged-progress-banner",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 16a CSS selector: {sel}"


def test_wave16b_template_resizer_legend_stubs_and_glossary_hooks() -> None:
    """Confirm Wave 16b HTML hooks for resizer, universal legend, stub count, and glossary."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="inspector-resizer"',
        'role="separator"',
        'aria-orientation="vertical"',
        'id="universal-legend-bar"',
        'id="btn-open-glossary"',
        'id="glossary-dialog"',
        'id="glossary-dialog-title"',
        'class="glossary-list"',
        'id="show-stubs-label"',
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 16b template hook: {token}"

    glossary_terms = (
        "Projection",
        "Lens",
        "Scope",
        "Z-Level",
        "Populated / Total Files",
        "Stub",
        "Churn",
        "Cyclomatic Complexity",
        "Relational Reach",
        "Snapshot Symbols vs Lineage Entries",
    )
    for term in glossary_terms:
        assert term in html, f"Missing glossary term in template: {term}"

    # Resizer must appear immediately before the inspector aside.
    resizer_idx = html.index('id="inspector-resizer"')
    inspector_idx = html.index('<aside class="inspector" id="inspector"')
    assert resizer_idx < inspector_idx


def test_wave16b_js_inspector_legend_glossary_and_safe_helpers() -> None:
    """Verify Wave 16b JS helpers, safe DOM invariants, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function buildSafeEditorHref(",
        "function copyTextToClipboard(",
        "function collectCallersForSymbol(",
        "function classifySymbolCalls(",
        "function renderUniversalLegend(",
        "function initInspectorResizer(",
        "function initGlossaryDialog(",
        "atl.inspectorWidth",
        "SAFE_EDITOR_URI_TEMPLATES",
        "vscode://file/{path}:{line}",
        "cursor://file/{path}:{line}",
        "zed://file/{path}:{line}",
        "idea://open?file={path}&line={line}",
        "pycharm://open?file={path}&line={line}",
        "subl://open?url=file://{path}&line={line}",
        "Depends On (Outgoing",
        "Used By (Incoming",
        "Internal Imports",
        "External Imports",
        "Direct Importers",
        "Declared Symbols",
        "External & Builtin Calls",
        "Callers (",
        "visible nodes",
        "Hotspot scale unavailable (no churn data)",
        "Show Stubs (",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 16b JS token: {token}"

    assert "innerHTML" not in js


def test_wave16b_js_build_safe_editor_href_validation() -> None:
    """Execute `buildSafeEditorHref` and `isSafeRepoRelativePath` via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    path_fn = re.search(
        r"function isSafeRepoRelativePath\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    templates_decl = re.search(
        r"const SAFE_EDITOR_URI_TEMPLATES = \[.*?\];",
        js,
        re.DOTALL,
    )
    href_fn = re.search(
        r"function buildSafeEditorHref\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert path_fn is not None, "isSafeRepoRelativePath not found in atlas.js"
    assert templates_decl is not None, "SAFE_EDITOR_URI_TEMPLATES not found in atlas.js"
    assert href_fn is not None, "buildSafeEditorHref not found in atlas.js"

    script = (
        path_fn.group(0)
        + "\n"
        + templates_decl.group(0)
        + "\n"
        + href_fn.group(0)
        + """
const assert = require("assert");
assert.strictEqual(
  buildSafeEditorHref("/home/user/repo", "src/atl/app.py", 42),
  "vscode://file//home/user/repo/src/atl/app.py:42"
);
assert.strictEqual(
  buildSafeEditorHref("/home/user/repo", "src/atl/app.py", 7, "cursor://file/{path}:{line}"),
  "cursor://file//home/user/repo/src/atl/app.py:7"
);
assert.strictEqual(
  buildSafeEditorHref("/home/user/repo", "src/atl/app.py", 12, "idea://open?file={path}&line={line}"),
  "idea://open?file=/home/user/repo/src/atl/app.py&line=12"
);
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "../etc/passwd", 1), "");
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "/abs/path.py", 1), "");
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "src/bad\\0.py", 1), "");
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "src/bad\\n.py", 1), "");
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "src/ok.py", 0), "");
assert.strictEqual(buildSafeEditorHref("/home/user/repo", "src/ok.py", -5), "");
assert.strictEqual(
  buildSafeEditorHref("/home/user/repo", "src/ok.py", 1, "javascript:alert(1)"),
  ""
);
assert.strictEqual(buildSafeEditorHref("", "src/ok.py", 1), "");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave16b_css_resizer_legend_inspector_and_glossary_styles() -> None:
    """Verify Wave 16b CSS rules for resizer, legend bar, dense inspector, and glossary."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".inspector-resizer",
        ".universal-legend-bar",
        ".legend-question",
        ".legend-swatches",
        ".legend-swatch-dashed",
        ".insp-sig-strip",
        ".insp-details",
        ".insp-module-list",
        ".insp-module-row",
        ".glossary-dialog",
        ".glossary-list",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 16b CSS selector: {sel}"

    inspector_match = re.search(r"\.inspector\s*\{[^}]*\}", css)
    assert inspector_match is not None
    inspector_block = inspector_match.group(0)
    assert "min-width: 280px;" in inspector_block
    assert "max-width: 56vw;" in inspector_block


def test_exports_popover_clamps_left_inside_viewport() -> None:
    """Verify `positionExportsPopover` never clips left of viewport padding."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    clamp_fn = re.search(
        r"function clamp\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    pos_fn = re.search(
        r"function positionExportsPopover\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert clamp_fn is not None, "clamp not found in atlas.js"
    assert pos_fn is not None, "positionExportsPopover not found in atlas.js"

    script = (
        clamp_fn.group(0)
        + "\n"
        + pos_fn.group(0)
        + """
const assert = require("assert");
global.window = { innerWidth: 1024, innerHeight: 768 };

function runCase(rect, popWidth, popHeight) {
  const pop = { offsetWidth: popWidth, offsetHeight: popHeight, style: {} };
  const btn = { getBoundingClientRect: () => rect };
  positionExportsPopover(btn, pop);
  return {
    left: parseInt(pop.style.left, 10),
    top: parseInt(pop.style.top, 10),
    right: pop.style.right,
  };
}

// Button near left edge (would previously produce left = -184px).
const nearLeft = runCase({ left: 4, right: 76, top: 8, bottom: 34 }, 260, 180);
assert.strictEqual(nearLeft.left, 8);
assert.strictEqual(nearLeft.top, 38);
assert.strictEqual(nearLeft.right, "auto");

// Button near right edge clamps right side inside 8px viewport padding.
const nearRight = runCase({ left: 950, right: 1020, top: 8, bottom: 34 }, 260, 180);
assert.strictEqual(nearRight.left, 1024 - 260 - 8);
assert.strictEqual(nearRight.right, "auto");

// Button near bottom edge flips popover above button.
const nearBottom = runCase({ left: 400, right: 480, top: 720, bottom: 750 }, 260, 180);
assert.strictEqual(nearBottom.left, 400);
assert.strictEqual(nearBottom.top, 720 - 180 - 4);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave17b_template_always_visible_timeline_scope_z1_and_minimap() -> None:
    """Confirm Wave 17b template hooks and removal of `#btn-toggle-timeline`."""
    html = _read_asset(TEMPLATE_PATH)

    assert 'id="btn-toggle-timeline"' not in html
    strip_match = re.search(r'<div[^>]*id="timeline-strip"[^>]*>', html)
    assert strip_match is not None
    assert "hidden" not in strip_match.group(0)

    required_tokens = (
        'id="scope-context-select"',
        'id="scope-module-select"',
        'id="scope-class-select"',
        'id="scope-status-pill"',
        'id="z1-controls"',
        'id="z1-dep-filter"',
        'id="btn-z1-collapse-all"',
        'id="btn-z1-expand-all"',
        'id="cycle-status-pill"',
        'id="graph-minimap"',
        "Click node: inspect &amp; reach outlines",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 17b template hook: {token}"


def test_wave17b_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 17b JS helpers, explicit labels, safe DOM rules, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function computeUnionBlastRadius(",
        "function renderEdgeInspector(",
        "function renderMinimap(",
        "function renderCycleStatusPill(",
        "function renderScopeControls(",
        "function getCycleEdgeKeySet(",
        "No description declared",
        "Symbols vs parent[0]:",
        "Direct dependencies:",
        "Additional transitive dependencies:",
        "Direct dependents:",
        "Additional transitive dependents:",
        "Open producing modules in Z1",
        "Broken ref:",
        "selectedIds",
        "blastMode",
        "collapsedZ1Contexts",
        "selectedEdge",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 17b JS token: {token}"

    assert "btn-toggle-timeline" not in js
    assert "innerHTML" not in js


def test_wave17b_js_compute_union_blast_radius_unit() -> None:
    """Execute `computeUnionBlastRadius` via Node.js verifying exact set-union semantics."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function computeUnionBlastRadius\(commit, selectedIds, zoomLevel\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "computeUnionBlastRadius not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
const commit = {
  edges: {
    module_deps: [
      { source: "U_shared", target: "N1" },
      { source: "U_shared", target: "N2" },
      { source: "U_trans", target: "U1" },
      { source: "U1", target: "N1" },
      { source: "N1", target: "N2" },
      { source: "N2", target: "N1" },
      { source: "N1", target: "D1" },
      { source: "D1", target: "D_trans" },
      { source: "N1", target: "D_shared" },
      { source: "N2", target: "D_shared" },
      { source: "N1", target: "B" },
      { source: "B", target: "N2" },
    ],
  },
};

const single = computeUnionBlastRadius(commit, ["N1"], 1);
assert.strictEqual(single.upstreamMap.get("U_shared").minDist, 1);
assert.strictEqual(single.upstreamMap.get("U1").minDist, 1);
assert.strictEqual(single.upstreamMap.get("U_trans").minDist, 2);
assert.strictEqual(single.downstreamMap.get("D1").minDist, 1);
assert.strictEqual(single.downstreamMap.get("D_trans").minDist, 2);
assert.strictEqual(single.directUp, 3);
assert.strictEqual(single.transitiveUp, 2);

const union = computeUnionBlastRadius(commit, ["N1", "N2"], 1);
assert.strictEqual(union.upstreamMap.has("N1"), false);
assert.strictEqual(union.upstreamMap.has("N2"), false);
assert.strictEqual(union.downstreamMap.has("N1"), false);
assert.strictEqual(union.downstreamMap.has("N2"), false);
assert.strictEqual(union.sharedIds.has("U_shared"), true);
assert.strictEqual(union.sharedIds.has("D_shared"), true);
assert.strictEqual(union.bothIds.has("B"), true);
assert.ok(union.internalSelectedCycles.length >= 1);
assert.strictEqual(union.totalUp, union.upstreamMap.size);
assert.strictEqual(union.totalDown, union.downstreamMap.size);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave17b_css_minimap_scope_z1_and_blast_styles() -> None:
    """Verify Wave 17b CSS selectors for minimap, scope selects, Z1 controls, and evidence cards."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".scope-select",
        ".scope-status-pill",
        ".z1-controls",
        ".graph-minimap",
        ".cycle-status-pill",
        ".edge-evidence-list",
        ".edge-evidence-card",
        ".ctx-doc-card",
        ".blast-summary-grid",
        ".blast-chip-row",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 17b CSS selector: {sel}"


def test_wave17c_template_treemap_and_dsm_controls() -> None:
    """Confirm Wave 17c template hooks for churn treemap, small tiles, and DSM controls."""
    html = _read_asset(TEMPLATE_PATH)

    treemap_tokens = (
        'data-metric="churn"',
        'id="treemap-small-tiles"',
        'class="treemap-small-tiles"',
        'aria-label="Small treemap tiles list"',
    )
    for token in treemap_tokens:
        assert token in html, f"Missing required Wave 17c treemap hook: {token}"

    small_tiles_match = re.search(r'<div[^>]*id="treemap-small-tiles"[^>]*>', html)
    assert small_tiles_match is not None
    assert "hidden" in small_tiles_match.group(0)

    dsm_tokens = (
        'id="dsm-context-filter"',
        'id="dsm-sort-select"',
        'value="context_layer"',
        'value="alpha"',
        'id="dsm-search"',
        'id="chk-dsm-cycles-only"',
        'id="dsm-cycle-pill"',
        'id="dsm-info"',
        "0 cycles",
    )
    for token in dsm_tokens:
        assert token in html, f"Missing required Wave 17c DSM hook: {token}"


def test_wave17c_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 17c JS helper names, state fields, explicit labels, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function computeTreemapPercentages(",
        "function buildDsmModel(",
        "dsmContextFilter",
        "dsmSort",
        "dsmSearch",
        "dsmCyclesOnly",
        "selectedDsmCellKey",
        'churn: "Churn"',
        "treemap-small-tiles",
        "No dependency cycles detected in this scope.",
        "Self (diagonal):",
        "No direct dependency:",
        "Out / In totals",
        "↻",
        "Open producing modules in Z1",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 17c JS token: {token}"

    assert "innerHTML" not in js


def test_wave17c_js_compute_treemap_percentages_unit() -> None:
    """Execute `computeTreemapPercentages` via Node.js verifying percentage conservation."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function computeTreemapPercentages\(items, grandTotal\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "computeTreemapPercentages not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");

const res = computeTreemapPercentages([
  { id: "a", rawValue: 30 },
  { id: "b", rawValue: 70 },
], 200);
assert.strictEqual(res.parentTotal, 100);
assert.strictEqual(res.grandTotal, 200);
assert.strictEqual(res.items.length, 2);
assert.strictEqual(res.items[0].pctOfParent, 30);
assert.strictEqual(res.items[1].pctOfParent, 70);
assert.strictEqual(res.items[0].pctOfTotal, 15);
assert.strictEqual(res.items[1].pctOfTotal, 35);
const parentSum = res.items.reduce((acc, it) => acc + it.pctOfParent, 0);
assert.ok(Math.abs(parentSum - 100) < 0.01);

const zeroRes = computeTreemapPercentages([
  { id: "z1", rawValue: 0 },
  { id: "z2", rawValue: 0 },
], 0);
assert.strictEqual(zeroRes.parentTotal, 0);
assert.strictEqual(zeroRes.items[0].pctOfParent, 0);
assert.strictEqual(zeroRes.items[0].pctOfTotal, 0);

const defaultGrand = computeTreemapPercentages([
  { id: "x", rawValue: 25 },
  { id: "y", rawValue: 75 },
]);
assert.strictEqual(defaultGrand.grandTotal, 100);
assert.strictEqual(defaultGrand.items[0].pctOfTotal, 25);
assert.strictEqual(defaultGrand.items[1].pctOfTotal, 75);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave17c_js_build_dsm_model_unit() -> None:
    """Execute `buildDsmModel` via Node.js verifying grouping, sorting, cycles, and totals."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    cycle_fn = re.search(
        r"function getCycleEdgeKeySet\(commit, zoomLevel\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    model_fn = re.search(
        r"function buildDsmModel\(commit, options\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert cycle_fn is not None, "getCycleEdgeKeySet not found in atlas.js"
    assert model_fn is not None, "buildDsmModel not found in atlas.js"

    script = (
        cycle_fn.group(0)
        + "\n"
        + model_fn.group(0)
        + """
const assert = require("assert");

const commit = {
  contexts: [
    { id: "infra", name: "Infrastructure", zone: "infra" },
    { id: "core", name: "Core", zone: "domain" },
  ],
  modules: [
    {
      id: "m_infra_db",
      short_name: "db",
      module_name: "infra.db",
      context: "infra",
      layer: "infrastructure",
      is_populated: true,
    },
    {
      id: "m_core_api",
      short_name: "api",
      module_name: "core.api",
      context: "core",
      layer: "application",
      is_populated: true,
    },
    {
      id: "m_core_dom",
      short_name: "model",
      module_name: "core.model",
      context: "core",
      layer: "domain",
      is_populated: true,
    },
    {
      id: "m_core_stub",
      short_name: "__init__",
      module_name: "core.__init__",
      context: "core",
      layer: "domain",
      is_populated: false,
    },
  ],
  edges: {
    context_deps: [
      {
        source: "infra",
        target: "core",
        weight: 3,
        module_pairs: 2,
        evidences: [{ file: "infra/db.py", line: 4 }],
      },
      {
        source: "core",
        target: "infra",
        weight: 1,
        module_pairs: 1,
        evidences: [{ file: "core/api.py", line: 9 }],
      },
    ],
    module_deps: [
      {
        source: "m_infra_db",
        target: "m_core_dom",
        weight: 2,
        evidences: [{ file: "infra/db.py", line: 4 }],
      },
      {
        source: "m_core_api",
        target: "m_core_dom",
        weight: 1,
        evidences: [{ file: "core/api.py", line: 2 }],
      },
      {
        source: "m_core_dom",
        target: "m_infra_db",
        weight: 1,
        evidences: [{ file: "core/model.py", line: 8 }],
      },
    ],
    cycles: {
      contexts: [["infra", "core", "infra"]],
      modules: [["m_infra_db", "m_core_dom", "m_infra_db"]],
    },
  },
};

const modModel = buildDsmModel(commit, {
  scope: "modules",
  contextFilter: "all",
  sort: "context_layer",
  cyclesOnly: false,
  addedEdges: new Set(["m_core_api->m_core_dom"]),
});
assert.strictEqual(modModel.emptyReason, "");
assert.deepStrictEqual(modModel.items.map((m) => m.id), ["m_core_dom", "m_core_api", "m_infra_db"]);
assert.strictEqual(modModel.maxWeight, 2);
assert.strictEqual(modModel.groups.length, 2);
assert.strictEqual(modModel.groups[0].context, "core");
assert.strictEqual(modModel.groups[0].count, 2);
assert.strictEqual(modModel.groups[1].context, "infra");
assert.strictEqual(modModel.groups[1].count, 1);

const cycEdge = modModel.edgeMap.get("m_infra_db->m_core_dom");
assert.ok(cycEdge);
assert.strictEqual(cycEdge.isCycle, true);
assert.strictEqual(cycEdge.weight, 2);
assert.strictEqual(cycEdge.isInternal, false);

const addedEdge = modModel.edgeMap.get("m_core_api->m_core_dom");
assert.strictEqual(addedEdge.isAdded, true);
assert.strictEqual(addedEdge.isInternal, true);
assert.strictEqual(addedEdge.isCycle, false);

assert.deepStrictEqual(modModel.rowTotals.get("m_infra_db"), { outEdges: 1, outWeight: 2 });
assert.deepStrictEqual(modModel.colTotals.get("m_core_dom"), { inEdges: 2, inWeight: 3 });

const alphaModel = buildDsmModel(commit, {
  scope: "modules",
  contextFilter: "all",
  sort: "alpha",
  cyclesOnly: false,
});
assert.deepStrictEqual(alphaModel.items.map((m) => m.short_name), ["api", "db", "model"]);

const filteredModel = buildDsmModel(commit, {
  scope: "modules",
  contextFilter: "core",
  sort: "context_layer",
  cyclesOnly: false,
});
assert.deepStrictEqual(filteredModel.items.map((m) => m.id), ["m_core_dom", "m_core_api"]);

const cyclesOnlyModel = buildDsmModel(commit, {
  scope: "modules",
  contextFilter: "all",
  sort: "context_layer",
  cyclesOnly: true,
});
assert.deepStrictEqual(cyclesOnlyModel.items.map((m) => m.id), ["m_core_dom", "m_infra_db"]);

const noCycleCommit = {
  contexts: [{ id: "core", name: "Core" }],
  modules: [{ id: "m1", short_name: "a", context: "core", is_populated: true }],
  edges: { context_deps: [], module_deps: [], cycles: { contexts: [], modules: [] } },
};
const emptyCycleModel = buildDsmModel(noCycleCommit, {
  scope: "modules",
  cyclesOnly: true,
});
assert.strictEqual(emptyCycleModel.items.length, 0);
assert.strictEqual(emptyCycleModel.emptyReason, "No dependency cycles detected in this scope.");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave17c_css_treemap_and_dsm_styles() -> None:
    """Verify Wave 17c CSS selectors for nested treemap, small tiles, and DSM enhancements."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".treemap-small-tiles",
        ".tm-small-pill",
        ".tm-cell.is-selected",
        ".tm-group-header",
        ".dsm-search-input",
        ".dsm-cycle-cell",
        ".dsm-total-label",
        ".dsm-group-band",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 17c CSS selector: {sel}"


def test_wave18a_template_forest_evolution_hotspots_attention_and_lineage() -> None:
    """Confirm Wave 18a template hooks for Forest, Evolution, Hotspots, Attention, and Lineage."""
    html = _read_asset(TEMPLATE_PATH)

    forest_tokens = (
        'id="tree-kind-chips"',
        'data-kind="all"',
        'data-kind="context"',
        'data-kind="module"',
        'data-kind="class"',
        'data-kind="function"',
        'data-kind="method"',
        'id="tree-sort-select"',
        'value="name"',
        'value="loc"',
        'value="cc"',
        'value="churn"',
    )
    for token in forest_tokens:
        assert token in html, f"Missing required Wave 18a Forest hook: {token}"

    evolution_tokens = (
        "Bars: Symbols",
        "Green: Tests",
        "Blue dashed: LOC",
    )
    for token in evolution_tokens:
        assert token in html, f"Missing required Wave 18a Evolution hook: {token}"

    hotspot_tokens = (
        "Hotspots &amp; Operational Dormancy Map",
        'id="hotspot-window-select"',
        "Last 20 commits",
        "Last 10 commits",
        "Last 50 commits",
        "Last 30 days",
        "Last 90 days",
        'id="hotspot-category-filters"',
        'id="chk-hotspot-hide-frozen"',
        'id="hotspot-rule-summary"',
        'id="hotspot-candidates"',
        'id="attention-filter-select"',
        'value="hotspots"',
        'value="dormant"',
        'value="risk_dormancy"',
        'value="orphans"',
        'value="hide_frozen"',
    )
    for token in hotspot_tokens:
        assert token in html, f"Missing required Wave 18a Hotspot/Attention hook: {token}"

    lineage_tokens = (
        'data-sort="module"',
        'data-sort="kind"',
        'data-sort="symbol"',
        'data-sort="state"',
        'data-sort="created"',
        'data-sort="last"',
        'id="lineage-result-count"',
        'id="lineage-pagination"',
        'id="btn-lineage-show-more"',
        'value="renamed"',
    )
    for token in lineage_tokens:
        assert token in html, f"Missing required Wave 18a Lineage hook: {token}"


def test_wave18a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 18a JS helper names, labels, caveats, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function appendHighlightedText(",
        "function classifyModuleHotspotDormancy(",
        "function moduleMatchesAttentionFilter(",
        "tree-match",
        "visible (incl. ancestors)",
        "All-time churn fallback (rebuild for recency)",
        (
            "No resolved static dependents; does not prove dead code "
            "(dynamic, CLI, or external entry points may exist)."
        ),
        "[HOT]",
        "[RISK-DORM]",
        "[STABLE]",
        "[ORPHAN]",
        "[FROZEN]",
        "View in Blueprint",
        "Commit #",
        "Showing ",
        " of ",
        " matches",
        "Show more",
        "treeKindFilter",
        "treeSort",
        "attentionFilter",
        "hotspotWindow",
        "hotspotCategoryFilter",
        "hotspotHideFrozen",
        "lineageSortCol",
        "lineageSortDir",
        "lineageLimit",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 18a JS token: {token}"

    assert "innerHTML" not in js


def test_wave18a_js_append_highlighted_text_unit() -> None:
    """Execute `appendHighlightedText` via Node.js verifying safe `<mark>` DOM creation."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function appendHighlightedText\(parent, text, query\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "appendHighlightedText not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
global.document = {
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
  createElement: (tag) => ({
    nodeType: 1,
    tagName: tag.toUpperCase(),
    className: "",
    textContent: "",
    children: [],
    appendChild(c) { this.children.push(c); return c; },
  }),
};

const parent = {
  children: [],
  appendChild(c) { this.children.push(c); return c; },
};
appendHighlightedText(parent, "AtlasEngineModule", "engine");
assert.strictEqual(parent.children.length, 3);
assert.strictEqual(parent.children[0].textContent, "Atlas");
assert.strictEqual(parent.children[1].tagName, "MARK");
assert.strictEqual(parent.children[1].className, "tree-match");
assert.strictEqual(parent.children[1].textContent, "Engine");
assert.strictEqual(parent.children[2].textContent, "Module");

const emptyParent = {
  children: [],
  appendChild(c) { this.children.push(c); return c; },
};
appendHighlightedText(emptyParent, "PlainName", "");
assert.strictEqual(emptyParent.children.length, 1);
assert.strictEqual(emptyParent.children[0].nodeType, 3);
assert.strictEqual(emptyParent.children[0].textContent, "PlainName");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave18a_js_classify_module_hotspot_dormancy_unit() -> None:
    """Execute `classifyModuleHotspotDormancy` via Node.js verifying all 7 categories and guards."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        (
            r"function classifyModuleHotspotDormancy"
            r"\(mod, commit, dependentsCount, rules\)\s*\{.*?\n  \}"
        ),
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "classifyModuleHotspotDormancy not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
const commit = { index: 40, ts: 1800000000 };
const rules = {
  windowMode: "commits",
  windowValue: 20,
  minAgeCommits: 5,
  hotspotMinRecentChurn: 3,
  highCC: 10,
  highLoc: 200,
  goodDocCov: 0.5,
};

// 1. Declared frozen
const frozen = classifyModuleHotspotDormancy(
  {
    declared_frozen: true,
    age_commits: 30,
    last_touch_index: 5,
    touch_indices: [5],
    complexity_max: 2,
    loc: 50,
  },
  commit,
  1,
  rules
);
assert.strictEqual(frozen.category, "declared_frozen");
assert.strictEqual(frozen.badge, "[FROZEN]");

// 2. Hotspot candidate
const hotspot = classifyModuleHotspotDormancy(
  {
    age_commits: 25,
    last_touch_index: 40,
    touch_indices: [25, 30, 35, 40],
    complexity_max: 14,
    loc: 240,
    docstring_coverage: 0.2,
  },
  commit,
  2,
  rules
);
assert.strictEqual(hotspot.category, "hotspot_candidate");
assert.strictEqual(hotspot.badge, "[HOT]");
assert.strictEqual(hotspot.recentChurn, 4);

// 3. New module guard: never dormant even with 0 dependents and 0 recent touches
const brandNew = classifyModuleHotspotDormancy(
  {
    age_commits: 2,
    last_touch_index: 39,
    touch_indices: [39],
    complexity_max: 15,
    loc: 250,
    docstring_coverage: 0.0,
  },
  commit,
  0,
  rules
);
assert.strictEqual(brandNew.category, "active_normal");

// 4. Risk dormancy candidate (mature, untouched, high CC/LOC)
const riskDorm = classifyModuleHotspotDormancy(
  {
    age_commits: 30,
    last_touch_index: 5,
    touch_indices: [2, 5],
    complexity_max: 15,
    loc: 260,
    docstring_coverage: 0.1,
  },
  commit,
  2,
  rules
);
assert.strictEqual(riskDorm.category, "risk_dormancy_candidate");
assert.strictEqual(riskDorm.badge, "[RISK-DORM]");

// 5. Stable foundation candidate (mature, untouched, dependents > 0, low CC, good doc coverage)
const stable = classifyModuleHotspotDormancy(
  {
    age_commits: 30,
    last_touch_index: 5,
    touch_indices: [2, 5],
    complexity_max: 4,
    loc: 120,
    docstring_coverage: 0.8,
  },
  commit,
  4,
  rules
);
assert.strictEqual(stable.category, "stable_foundation_candidate");
assert.strictEqual(stable.badge, "[STABLE]");

// 6. Structural orphan candidate (mature, untouched, 0 dependents) ALWAYS has caveat
const orphan = classifyModuleHotspotDormancy(
  {
    age_commits: 30,
    last_touch_index: 5,
    touch_indices: [2, 5],
    complexity_max: 3,
    loc: 80,
    docstring_coverage: 0.7,
  },
  commit,
  0,
  rules
);
assert.strictEqual(orphan.category, "structural_orphan_candidate");
assert.strictEqual(orphan.badge, "[ORPHAN]");
assert.strictEqual(
  orphan.caveat,
  "No resolved static dependents; does not prove dead code " +
    "(dynamic, CLI, or external entry points may exist)."
);

// 7. Dormant other (mature, untouched, dependents > 0, low doc coverage, low CC)
const dormOther = classifyModuleHotspotDormancy(
  {
    age_commits: 30,
    last_touch_index: 5,
    touch_indices: [2, 5],
    complexity_max: 3,
    loc: 80,
    docstring_coverage: 0.1,
  },
  commit,
  2,
  rules
);
assert.strictEqual(dormOther.category, "dormant_other");

// 8. Fallback payload lacking touch_indices & last_touch_index/age_commits refuses dormancy
const legacyFallback = classifyModuleHotspotDormancy(
  { churn: 2, complexity_max: 12, loc: 220, docstring_coverage: 0.1 },
  commit,
  0,
  rules
);
assert.strictEqual(legacyFallback.category, "active_normal");
assert.ok(legacyFallback.caveat.includes("All-time churn fallback (rebuild for recency)"));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave18a_css_selectors() -> None:
    """Verify Wave 18a CSS selectors for Forest, Hotspots & Dormancy, Attention, and Lineage."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".tree-match",
        ".tree-kind-chips",
        ".hotspot-map-layout",
        ".hotspot-candidates",
        ".hotspot-candidate-card",
        ".hotspot-controls",
        ".lineage-sort-btn",
        ".lineage-pagination",
        ".attention-badge",
        ".is-dimmed-attention",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 18a CSS selector: {sel}"


def test_wave18b_template_size_metric_lenses_repertoire_disclosure_and_play() -> None:
    """Confirm Wave 18b template hooks for A5, ATLAS-C12, C14, C15, C16, and C17."""
    html = _read_asset(TEMPLATE_PATH)

    a5_tokens = (
        'id="graph-size-metric"',
        'aria-label="Blueprint node size metric"',
        'value="uniform"',
        'value="loc"',
        'value="complexity_max"',
        'value="churn"',
        'value="recent_churn"',
        'value="symbols"',
        'value="fan_in"',
        'value="fan_out"',
        'value="doc_coverage"',
        'value="mapped_tests"',
    )
    for token in a5_tokens:
        assert token in html, f"Missing Wave 18b A5 template hook: {token}"

    assert '<option value="hotspots">Hotspots</option>' in html
    assert "Hotspots &amp; Operational Dormancy Map" in html

    c15_tokens = (
        "/path/to/local/repo",
        "https://github.com/owner/repo",
        "git@github.com:owner/repo.git",
        'id="repertoire-clone-disclosure"',
        "never stores credentials",
    )
    for token in c15_tokens:
        assert token in html, f"Missing Wave 18b ATLAS-C15 template hook: {token}"

    c17_tokens = (
        "Rebuild: re-walk Git history and re-parse AST snapshots from scratch",
        'id="play-speed-select"',
        'value="0.5"',
        'value="1"',
        'value="2"',
        'id="btn-timeline-first"',
        'id="btn-timeline-last"',
    )
    for token in c17_tokens:
        assert token in html, f"Missing Wave 18b ATLAS-C17 template hook: {token}"


def test_wave18b_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 18b JS helper names, API endpoints, labels, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function computeNodeSizeScale(",
        "function validateRepoInput(",
        "function formatByteSize(",
        "function collectExportLegendEntries(",
        "metric-unavailable",
        "graphSizeMetric",
        "playSpeed",
        "Symbols (",
        "Files / Modules (",
        "ADRs / SPECs (",
        "search-match",
        "Home",
        "End",
        "ACTIVE",
        "Cached snapshot ready",
        "Not built yet — click to analyze",
        "Remote repo cached locally",
        "/rename",
        "/remove",
        "Your Git repository files at",
        "will NOT be deleted.",
        "Hotspots · Where do change frequency and complexity collide?",
        "Size =",
        "btn-timeline-last",
        "play-speed-select",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 18b JS token: {token}"

    assert "innerHTML" not in js


def test_wave18b_js_compute_node_size_scale_unit() -> None:
    """Execute `computeNodeSizeScale` via Node.js verifying bounds and unavailable handling."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function computeNodeSizeScale\(items, metric, commit, edges\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "computeNodeSizeScale not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");

const items = [
  { id: "a", loc: 100, complexity_max: 2, churn: 5, docstring_coverage: 0.2 },
  { id: "b", loc: 500, complexity_max: 14, churn: 20, docstring_coverage: 0.8 },
  { id: "c", loc: 300, complexity_max: 8 },
];

// Uniform mode returns fixed legible dimensions.
const uniform = computeNodeSizeScale(items, "uniform", {}, []);
assert.strictEqual(uniform.metric, "uniform");
assert.strictEqual(uniform.available, true);
assert.strictEqual(uniform.valuesById.get("a").unavailable, false);
assert.strictEqual(uniform.valuesById.get("a").width, 215);
assert.strictEqual(uniform.valuesById.get("a").height, 68);

// LOC scales smoothly within 195..310 x 62..112.
const locScale = computeNodeSizeScale(items, "loc", {}, []);
assert.strictEqual(locScale.available, true);
assert.strictEqual(locScale.min, 100);
assert.strictEqual(locScale.max, 500);
assert.strictEqual(locScale.unit, "LOC");
const aLoc = locScale.valuesById.get("a");
const bLoc = locScale.valuesById.get("b");
const cLoc = locScale.valuesById.get("c");
assert.strictEqual(aLoc.width, 195);
assert.strictEqual(aLoc.height, 62);
assert.strictEqual(bLoc.width, 310);
assert.strictEqual(bLoc.height, 112);
assert.ok(cLoc.width > aLoc.width && cLoc.width < bLoc.width);
assert.ok(cLoc.height > aLoc.height && cLoc.height < bLoc.height);

// Missing churn on "c" MUST be marked unavailable, never coerced to 0!
const churnScale = computeNodeSizeScale(items, "churn", {}, []);
assert.strictEqual(churnScale.available, true);
assert.strictEqual(churnScale.min, 5);
assert.strictEqual(churnScale.max, 20);
assert.strictEqual(churnScale.valuesById.get("c").value, null);
assert.strictEqual(churnScale.valuesById.get("c").unavailable, true);
assert.strictEqual(churnScale.valuesById.get("c").width, 215);
assert.strictEqual(churnScale.valuesById.get("c").height, 68);

// Fan-in / Fan-out derive counts from edges.
const edges = [
  { source: "a", target: "b" },
  { source: "c", target: "b" },
  { source: "b", target: "a" },
];
const fanIn = computeNodeSizeScale(items, "fan_in", {}, edges);
assert.strictEqual(fanIn.valuesById.get("b").value, 2);
assert.strictEqual(fanIn.valuesById.get("a").value, 1);
assert.strictEqual(fanIn.valuesById.get("c").value, 0);

const fanOut = computeNodeSizeScale(items, "fan_out", {}, edges);
assert.strictEqual(fanOut.valuesById.get("a").value, 1);
assert.strictEqual(fanOut.valuesById.get("b").value, 1);
assert.strictEqual(fanOut.valuesById.get("c").value, 1);

// Doc coverage missing on "c" is unavailable.
const docScale = computeNodeSizeScale(items, "doc_coverage", {}, []);
assert.strictEqual(docScale.valuesById.get("c").unavailable, true);
assert.strictEqual(docScale.valuesById.get("a").value, 20);
assert.strictEqual(docScale.valuesById.get("b").value, 80);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave18b_js_validate_repo_input_unit() -> None:
    """Execute `validateRepoInput` via Node.js verifying valid and rejected inputs."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function validateRepoInput\(raw\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "validateRepoInput not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");

assert.strictEqual(validateRepoInput("/home/user/repo").ok, true);
assert.strictEqual(validateRepoInput("./relative/repo").ok, true);
assert.strictEqual(validateRepoInput("https://github.com/owner/repo").ok, true);
assert.strictEqual(validateRepoInput("https://github.com/owner/repo.git").ok, true);
assert.strictEqual(validateRepoInput("git@github.com:owner/repo.git").ok, true);
assert.strictEqual(validateRepoInput("ssh://git@github.com/owner/repo.git").ok, true);

assert.strictEqual(validateRepoInput("").ok, false);
assert.strictEqual(validateRepoInput("   ").ok, false);
assert.strictEqual(validateRepoInput("--upload-pack=evil").ok, false);
assert.strictEqual(validateRepoInput("-flag").ok, false);
assert.strictEqual(validateRepoInput("file:///etc/passwd").ok, false);
assert.strictEqual(validateRepoInput("ext::sh -c id").ok, false);
assert.strictEqual(validateRepoInput("https://github.com/owner/repo\\nfoo").ok, false);
assert.strictEqual(validateRepoInput("https://github.com/only-owner").ok, false);
assert.strictEqual(validateRepoInput("http://").ok, false);
assert.strictEqual(validateRepoInput("repo with\\x00null").ok, false);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave18b_js_format_byte_size_unit() -> None:
    """Execute `formatByteSize` via Node.js verifying deterministic formatting."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function formatByteSize\(bytes\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "formatByteSize not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");

assert.strictEqual(formatByteSize(0), "0 B");
assert.strictEqual(formatByteSize(null), "0 B");
assert.strictEqual(formatByteSize(512), "512 B");
assert.strictEqual(formatByteSize(1024), "1.0 KB");
assert.strictEqual(formatByteSize(1536), "1.5 KB");
assert.strictEqual(formatByteSize(2 * 1024 * 1024), "2.0 MB");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave18b_css_selectors() -> None:
    """Verify Wave 18b CSS selectors for sizing, search, repertoire, and play controls."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".metric-unavailable",
        ".search-group-header",
        ".search-match",
        ".repertoire-examples",
        ".repertoire-disclosure",
        ".repertoire-validation-msg",
        ".project-card-rename-form",
        ".play-speed-select",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 18b CSS selector: {sel}"


def test_wave19a_template_rules_dsm_and_commits_hooks() -> None:
    """Confirm Wave 19a template hooks for A2/ATLAS-D01 and P2-04/ATLAS-D04."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="rules-status-pill"',
        'id="dsm-rules-status-pill"',
        'id="chk-dsm-violations-only"',
        "Violations only",
        'id="commits-panel"',
        'id="commits-filter"',
        'id="commits-author-filter"',
        'id="commits-list"',
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 19a template hook: {token}"


def test_wave19a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 19a JS helper names, labels, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function getRuleEvaluationSummary(",
        "function getRuleClassificationForEdge(",
        "function renderRulesStatusPills(",
        "function renderArchitectureRulesInspector(",
        "function getCoverageMetadata(",
        "function classifyModuleQualityState(",
        "function getCommitChangedFiles(",
        "function filterCommitsList(",
        "function renderCommitsList(",
        "No rules declared",
        "Rules: 0 violations (",
        "Forbidden Violation",
        "Expected Present",
        "No rule declared",
        "[VIOLATION]",
        "[MISSING]",
        "Missing tests",
        "Missing docs",
        "Missing both",
        "N/A (Stub / Generated)",
        "No coverage report — static test mapping only",
        "Line Coverage:",
        "Coverage: not measured",
        "Jump to snapshot",
        "Changed Files (",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 19a JS token: {token}"

    assert "innerHTML" not in js


def test_wave19a_js_rule_evaluation_summary_unit() -> None:
    """Execute `getRuleEvaluationSummary` and `getRuleClassificationForEdge` via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    summary_match = re.search(
        r"function getRuleEvaluationSummary\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    classify_match = re.search(
        r"function getRuleClassificationForEdge\(edgeKey, ruleEval\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert summary_match is not None, "getRuleEvaluationSummary not found in atlas.js"
    assert classify_match is not None, "getRuleClassificationForEdge not found in atlas.js"

    script = (
        summary_match.group(0)
        + "\n"
        + classify_match.group(0)
        + """
const assert = require("assert");
const payload = {};

// 1. No rules declared
const none = getRuleEvaluationSummary({});
assert.strictEqual(none.hasRules, false);
assert.strictEqual(none.pillText, "No rules declared");
assert.ok(none.pillClass.includes("pill-slate"));

// 2. Rules declared with 0 violations and 2 undeclared
const clean = getRuleEvaluationSummary({
  rule_evaluation: {
    status: "ok",
    sources: [".atl-rules.json"],
    violations: [],
    expected_missing: [],
    undeclared_edges: [{ source: "a", target: "b" }, { source: "b", target: "c" }],
  },
});
assert.strictEqual(clean.hasRules, true);
assert.strictEqual(clean.pillText, "Rules: 0 violations (2 undeclared)");
assert.ok(clean.pillClass.includes("pill-green"));

// 3. Violations and missing expected present
const bad = getRuleEvaluationSummary({
  rule_evaluation: {
    status: "violations",
    sources: [".atl-rules.json", "pyproject.toml"],
    violations: [
      {
        source: "api",
        target: "infra",
        rule_name: "no-api-infra",
        rule_source: ".atl-rules.json",
        evidences: [{ source_path: "src/api.py", lineno: 4 }],
      },
    ],
    expected_missing: [
      {
        source: "app",
        target: "ports",
        rule_name: "app-uses-ports",
        rule_source: ".atl-rules.json",
      },
    ],
    undeclared_edges: [],
    edge_classifications: {
      "api->infra": {
        state: "forbidden",
        rule_name: "no-api-infra",
        rule_source: ".atl-rules.json",
      },
      "app->domain": {
        state: "allowed",
        rule_name: "app-domain",
        rule_source: ".atl-rules.json",
      },
      "app->core": {
        state: "expected_present",
        rule_name: "exp-core",
        rule_source: ".atl-rules.json",
      },
    },
  },
});
assert.strictEqual(bad.hasRules, true);
assert.strictEqual(bad.pillText, "⚠ 1 violation · 1 missing");
assert.ok(bad.pillClass.includes("pill-rose"));

assert.strictEqual(getRuleClassificationForEdge("api->infra", bad).label, "Forbidden Violation");
assert.strictEqual(getRuleClassificationForEdge("app->domain", bad).label, "Allowed");
assert.strictEqual(getRuleClassificationForEdge("app->core", bad).label, "Expected Present");
assert.strictEqual(getRuleClassificationForEdge("x->y", bad).label, "No rule declared");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave19a_js_quality_states_and_coverage_unit() -> None:
    """Execute `classifyModuleQualityState` and `getCoverageMetadata` via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    qual_match = re.search(
        r"function classifyModuleQualityState\(mod\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    cov_match = re.search(
        r"function getCoverageMetadata\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert qual_match is not None, "classifyModuleQualityState not found in atlas.js"
    assert cov_match is not None, "getCoverageMetadata not found in atlas.js"

    script = (
        "const payload = {};\n"
        "function formatHumanDate(iso) { return String(iso || ''); }\n"
        + qual_match.group(0)
        + "\n"
        + cov_match.group(0)
        + """
const assert = require("assert");

assert.strictEqual(
  classifyModuleQualityState({ is_populated: false }).state,
  "not_applicable"
);
assert.strictEqual(
  classifyModuleQualityState({
    is_populated: true,
    mapped_tests: ["t.py"],
    docstring_coverage: 0.8,
  }).state,
  "complete"
);
assert.strictEqual(
  classifyModuleQualityState({
    is_populated: true,
    mapped_tests: [],
    docstring_coverage: 0.5,
  }).state,
  "missing_tests"
);
assert.strictEqual(
  classifyModuleQualityState({
    is_populated: true,
    mapped_tests: ["t.py"],
    docstring_coverage: 0.2,
  }).state,
  "missing_docs"
);
assert.strictEqual(
  classifyModuleQualityState({
    is_populated: true,
    mapped_tests: [],
    docstring_coverage: 0.1,
  }).state,
  "missing_both"
);
assert.strictEqual(
  classifyModuleQualityState({
    is_populated: true,
    quality_state: "missing_docs",
  }).state,
  "missing_docs"
);

const absent = getCoverageMetadata({});
assert.strictEqual(absent.available, false);
assert.strictEqual(absent.noteText, "No coverage report — static test mapping only");

const present = getCoverageMetadata({
  coverage: { status: "available", source: "coverage.xml", measured_at: "2027-01-01T12:00:00Z" },
});
assert.strictEqual(present.available, true);
assert.ok(present.noteText.includes("coverage.xml"));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave19a_js_commits_filter_unit() -> None:
    """Execute `filterCommitsList` via Node.js verifying multi-field search and author filter."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    files_match = re.search(
        r"function getCommitChangedFiles\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    filter_match = re.search(
        r"function filterCommitsList\(commitRows, query, author\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert files_match is not None, "getCommitChangedFiles not found in atlas.js"
    assert filter_match is not None, "filterCommitsList not found in atlas.js"

    script = (
        files_match.group(0)
        + "\n"
        + filter_match.group(0)
        + """
const assert = require("assert");
const rows = [
  {
    short_sha: "abc1234",
    author: "Alice",
    subject: "feat: add rules parser",
    refs: ["ADR-0015"],
    changed_files: [{ path: "src/atl/rules.py", status: "A" }],
  },
  {
    short_sha: "def5678",
    author: "Bob",
    subject: "fix: coverage xml",
    refs: ["SPEC-0015"],
    changed_files: [{ path: "src/atl/cov.py", status: "M" }],
  },
];

assert.strictEqual(filterCommitsList(rows, "", "all").length, 2);
assert.strictEqual(filterCommitsList(rows, "", "Alice").length, 1);
assert.strictEqual(filterCommitsList(rows, "rules.py", "all").length, 1);
assert.strictEqual(filterCommitsList(rows, "SPEC-0015", "all").length, 1);
assert.strictEqual(filterCommitsList(rows, "def5678", "all").length, 1);
assert.strictEqual(filterCommitsList(rows, "missing", "all").length, 0);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave19a_css_selectors() -> None:
    """Verify Wave 19a CSS selectors for rules, DSM violations, quality, and commits."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".rules-status-pill",
        ".dsm-violation-cell",
        ".commits-card",
        ".commits-controls",
        ".commit-row",
        ".commit-files-details",
        ".change-badge-a",
        ".change-badge-m",
        ".change-badge-d",
        ".change-badge-r",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 19a CSS selector: {sel}"


def test_wave19b_template_nav_saved_views_help_and_a11y_tables() -> None:
    """Verify Wave 19b template controls for nav history, notice, saved views, help, tables."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="url-restore-notice"',
        'id="btn-saved-views"',
        'id="saved-views-popover"',
        'id="saved-view-name-input"',
        'id="btn-save-current-view"',
        'id="saved-views-list"',
        'id="btn-open-help"',
        '<dialog id="help-dialog"',
        'id="editor-uri-preset"',
        'id="editor-uri-custom"',
        'id="editor-uri-status"',
        'class="a11y-table-fallback"',
        'id="evolution-a11y-table"',
        'id="hotspot-a11y-table"',
        'id="dsm-a11y-table"',
        "VS Code",
        "Cursor",
        "PyCharm",
        "Zed",
        "Windsurf",
        "Custom",
        'data-shortcut-label="quick-search"',
        "Alt+←",
        "Alt+→",
    )
    for token in required_tokens:
        assert token in html, f"Missing Wave 19b template token: {token}"

    notice_match = re.search(r'<div[^>]*id="url-restore-notice"[^>]*>', html)
    assert notice_match is not None
    assert "hidden" in notice_match.group(0)


def test_wave19b_js_contracts_and_zero_inner_html() -> None:
    """Verify Wave 19b JS symbols, storage keys, listeners, and zero innerHTML invariant."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "atl_editor_uri_template",
        "atl_saved_views_v1",
        "navHistory",
        "navCursor",
        "function pushNavHistory(",
        "function stepNavHistory(",
        "function serializeAtlasHashState(",
        "function parseAtlasHashState(",
        "function syncAtlasHashState(",
        "function restoreAtlasHashState(",
        "function renderSourcePreview(",
        "function initHelpDialog(",
        "function initSavedViewsMenu(",
        "function renderEvolutionA11yTable(",
        "function renderHotspotA11yTable(",
        "function renderDsmA11yTable(",
        "source_preview",
        "history.replaceState",
        "hashchange",
        "Copy shareable link",
    )
    for token in required_tokens:
        assert token in js, f"Missing Wave 19b JS token: {token}"

    assert "innerHTML" not in js


def test_wave19b_js_editor_uri_allowlist_node() -> None:
    """Execute `buildSafeEditorHref` via Node.js verifying Wave 19b allowlisted schemes."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    templates_decl = re.search(
        r"const SAFE_EDITOR_URI_TEMPLATES = \[.*?\];",
        js,
        re.DOTALL,
    )
    rel_fn = re.search(
        r"function isSafeRepoRelativePath\(rawPath\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    href_fn = re.search(
        r"function buildSafeEditorHref\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert templates_decl is not None, "SAFE_EDITOR_URI_TEMPLATES not found"
    assert rel_fn is not None, "isSafeRepoRelativePath not found"
    assert href_fn is not None, "buildSafeEditorHref not found"

    script = (
        templates_decl.group(0)
        + "\n"
        + rel_fn.group(0)
        + "\n"
        + href_fn.group(0)
        + """
const assert = require("assert");
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 10, "windsurf://file/{path}:{line}"),
  "windsurf://file//repo/src/a.py:10"
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 5, "zed://file/{path}:{line}"),
  "zed://file//repo/src/a.py:5"
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 8, "pycharm://open?file={path}&line={line}"),
  "pycharm://open?file=/repo/src/a.py&line=8"
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 3, "vscode://file/{path}?line={line}"),
  "vscode://file//repo/src/a.py?line=3"
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 1, "javascript:alert(1)"),
  ""
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 1, "data:text/html,{path}"),
  ""
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 1, "file://{path}:{line}"),
  ""
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 1, "https://evil.example/{path}"),
  ""
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "src/a.py", 1, "vscode://file/no-placeholder"),
  ""
);
assert.strictEqual(
  buildSafeEditorHref("/repo", "../escape.py", 1, "vscode://file/{path}:{line}"),
  ""
);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave19b_js_hash_state_roundtrip_node() -> None:
    """Execute `serializeAtlasHashState` and `parseAtlasHashState` round-trip via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    ser_fn = re.search(
        r"function serializeAtlasHashState\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    parse_fn = re.search(
        r"function parseAtlasHashState\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert ser_fn is not None, "serializeAtlasHashState not found in atlas.js"
    assert parse_fn is not None, "parseAtlasHashState not found in atlas.js"

    script = (
        ser_fn.group(0)
        + "\n"
        + parse_fn.group(0)
        + """
const assert = require("assert");
const inputState = {
  activeTab: "panel-dsm",
  lens: "quality",
  zoomLevel: 2,
  scope: { context: "atlas_synthesis", module: "mod.payload", cls: "ClsBuilder" },
  activeBranch: "feature/wave-19",
  selected: { id: "sym.build" },
  graphSizeMetric: "complexity_max",
  attentionFilter: "hotspots",
  includeGenerated: true,
  showStubs: false,
  mode: "diff",
  diffBase: "1111111",
  diffTarget: "2222222",
  showExternalBoundary: true,
  z1DepFilter: "cross",
  legendCategoryFilter: "cycle-edge",
};
const hash = serializeAtlasHashState(inputState, { short_sha: "abc1234", sha: "abc1234deadbeef" });
assert.ok(hash.startsWith("#v=1&"), "Hash must start with #v=1&, got: " + hash);
assert.ok(hash.includes("tab=panel-dsm"));
assert.ok(hash.includes("lens=quality"));
assert.ok(hash.includes("z=2"));
assert.ok(hash.includes("ctx=atlas_synthesis"));
assert.ok(hash.includes("mod=mod.payload"));
assert.ok(hash.includes("cls=ClsBuilder"));
assert.ok(hash.includes("branch=feature%2Fwave-19"));
assert.ok(hash.includes("sha=abc1234"));
assert.ok(hash.includes("sel=sym.build"));
assert.ok(hash.includes("size=complexity_max"));
assert.ok(hash.includes("attn=hotspots"));
assert.ok(hash.includes("gen=1"));
assert.ok(hash.includes("stubs=0"));
assert.ok(hash.includes("mode=diff"));
assert.ok(hash.includes("base=1111111"));
assert.ok(hash.includes("target=2222222"));
assert.ok(hash.includes("ext=1"));
assert.ok(hash.includes("dep=cross"));
assert.ok(hash.includes("lfilt=cycle-edge"));

const parsed = parseAtlasHashState(hash);
assert.strictEqual(parsed.v, "1");
assert.strictEqual(parsed.tab, "panel-dsm");
assert.strictEqual(parsed.lens, "quality");
assert.strictEqual(parsed.z, 2);
assert.strictEqual(parsed.ctx, "atlas_synthesis");
assert.strictEqual(parsed.mod, "mod.payload");
assert.strictEqual(parsed.cls, "ClsBuilder");
assert.strictEqual(parsed.branch, "feature/wave-19");
assert.strictEqual(parsed.sha, "abc1234");
assert.strictEqual(parsed.sel, "sym.build");
assert.strictEqual(parsed.size, "complexity_max");
assert.strictEqual(parsed.attn, "hotspots");
assert.strictEqual(parsed.gen, true);
assert.strictEqual(parsed.stubs, false);
assert.strictEqual(parsed.mode, "diff");
assert.strictEqual(parsed.base, "1111111");
assert.strictEqual(parsed.target, "2222222");
assert.strictEqual(parsed.ext, true);
assert.strictEqual(parsed.dep, "cross");
assert.strictEqual(parsed.lfilt, "cycle-edge");

const invalidDep = parseAtlasHashState("#v=1&dep=nonsense&ext=0&mode=weird");
assert.strictEqual(invalidDep.dep, "all");
assert.strictEqual(invalidDep.ext, false);
assert.strictEqual(invalidDep.mode, "snapshot");

const bad = parseAtlasHashState("#invalid-junk=%%%");
assert.strictEqual(typeof bad, "object");
assert.strictEqual(parseAtlasHashState(""), null);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave19b_css_selectors() -> None:
    """Verify Wave 19b CSS selectors for preview, notice, saved views, help, and tables."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".source-preview-lines",
        ".source-preview-line",
        ".source-preview-lineno",
        ".source-preview-code",
        ".url-restore-notice",
        ".saved-views-popover",
        ".help-dialog",
        ".shortcuts-table",
        ".a11y-table-fallback",
        ".editor-uri-config",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 19b CSS selector: {sel}"


def test_wave20a_template_investigate_workbench_and_panes() -> None:
    """Verify Wave 20a template adds 6th Investigate tab, sub-modes, query & compare panes."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="tab-investigate"',
        'data-panel="panel-investigate"',
        'id="panel-investigate"',
        'id="investigate-mode-bar"',
        'data-mode="query"',
        'data-mode="compare"',
        'data-mode="paths"',
        'data-mode="simulate"',
        'data-mode="notebook"',
        'id="inv-pane-query"',
        'id="inv-pane-compare"',
        'id="inv-pane-paths"',
        'id="inv-pane-simulate"',
        'id="inv-pane-notebook"',
        'id="query-entity-kind"',
        'id="query-combinator"',
        'id="btn-add-query-clause"',
        'id="btn-run-query"',
        'id="btn-save-query"',
        'id="saved-queries-select"',
        'id="btn-export-query-csv"',
        'id="query-warnings"',
        'id="query-summary"',
        'id="query-results-table"',
        'id="compare-select-a"',
        'id="compare-select-b"',
        'id="btn-compare-swap"',
        'id="btn-export-compare-md"',
        'id="btn-export-compare-json"',
        'id="btn-inspector-compare"',
        "Query &amp; Table",
        "Path Finder",
        "What-If Cut",
        "Notebook",
        "6",
    )
    for token in required_tokens:
        assert token in html, f"Missing Wave 20a template token: {token}"

    panel_match = re.search(r'<section[^>]*id="panel-investigate"[^>]*>', html)
    assert panel_match is not None
    assert "hidden" in panel_match.group(0)


def test_wave20a_js_contracts_and_security_invariants() -> None:
    """Verify Wave 20a JS functions, storage keys, zero innerHTML, and zero eval."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "atl_saved_queries_v1",
        "panel-investigate",
        "function evaluateDeterministicQuery(",
        "function buildQueryCsv(",
        "function buildEntityComparisonModel(",
        "function buildComparisonMarkdown(",
        "function buildComparisonJson(",
        "function renderInvestigateWorkbench(",
        "function syncQueryTableSelection(",
        "function setInvestigateMode(",
        "btn-inspector-compare",
        "Absent / Not declared",
    )
    for token in required_tokens:
        assert token in js, f"Missing Wave 20a JS token: {token}"

    assert "innerHTML" not in js
    assert re.search(r"\beval\s*\(", js) is None, "eval() is forbidden in atlas.js"
    assert re.search(r"\bnew\s+Function\s*\(", js) is None, "new Function() forbidden"
    assert "SCX" not in js


def test_wave20a_js_evaluate_deterministic_query_node() -> None:
    """Execute evaluateDeterministicQuery via Node.js verifying AND/OR/NOT & absence honesty."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    churn_fn = re.search(
        r"function getCommitChurnState\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    query_fn = re.search(
        r"function evaluateDeterministicQuery\(commit, querySpec\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert churn_fn is not None, "getCommitChurnState not found in atlas.js"
    assert query_fn is not None, "evaluateDeterministicQuery not found in atlas.js"

    script = (
        "const commits = [{}, {}];\n"
        + churn_fn.group(0)
        + "\n"
        + query_fn.group(0)
        + """
const assert = require("assert");
const commit = {
  modules: [
    {
      id: "m.core",
      module_name: "pkg.core",
      context: "core",
      layer: "domain",
      loc: 120,
      complexity_max: 8,
      complexity_sum: 15,
      churn: 0,
      recent_churn_20: 0,
      docstring_coverage: 0.85,
      mapped_tests: ["t1", "t2"],
      age_commits: 10,
      commits_since_last_touch: 2,
      quality_state: "complete",
      is_generated: false,
      is_populated: true,
    },
    {
      id: "m.api",
      module_name: "pkg.api",
      context: "api",
      layer: "adapters",
      loc: 40,
      complexity_max: 3,
      complexity_sum: 6,
      churn: 0,
      recent_churn_20: 0,
      docstring_coverage: null,
      mapped_tests: [],
      age_commits: 4,
      commits_since_last_touch: 1,
      quality_state: "missing_docs",
      is_generated: false,
      is_populated: true,
    },
  ],
  contexts: [
    { id: "core", name: "core", loc: 120, complexity_max: 8, complexity_sum: 15, churn: 0 },
  ],
  edges: {
    module_deps: [{ source: "m.api", target: "m.core" }],
    context_deps: [],
  },
};

// AND query with numeric filter; null docstring_coverage must NOT coerce to 0.
const resDocLt = evaluateDeterministicQuery(commit, {
  entityKind: "module",
  combinator: "AND",
  clauses: [{ field: "docstring_coverage", op: "<", value: "0.5", negate: false }],
});
assert.strictEqual(resDocLt.totalEvaluated, 2);
assert.strictEqual(resDocLt.matchedCount, 0);
assert.ok(resDocLt.missingFields.some((m) => m.field === "docstring_coverage"));

// NOT on absent field must NOT turn missing value into a match.
const resDocNotLt = evaluateDeterministicQuery(commit, {
  entityKind: "module",
  combinator: "AND",
  clauses: [{ field: "docstring_coverage", op: "<", value: "0.5", negate: true }],
});
assert.strictEqual(resDocNotLt.matchedCount, 1);
assert.strictEqual(resDocNotLt.rows[0].id, "m.core");

// Churn unavailable on snapshot records explicit missingFields warning and excludes rows.
const resChurn = evaluateDeterministicQuery(commit, {
  entityKind: "module",
  combinator: "AND",
  clauses: [{ field: "churn", op: "<", value: "5", negate: false }],
});
assert.strictEqual(resChurn.matchedCount, 0);
assert.ok(resChurn.missingFields.some((m) => m.field === "churn"));

// OR query combining context and dependents_count.
const resOr = evaluateDeterministicQuery(commit, {
  entityKind: "module",
  combinator: "OR",
  clauses: [
    { field: "context", op: "=", value: "api", negate: false },
    { field: "dependents_count", op: ">=", value: "1", negate: false },
  ],
});
assert.strictEqual(resOr.matchedCount, 2);

// is_absent and is_present operators.
const resAbsent = evaluateDeterministicQuery(commit, {
  entityKind: "module",
  combinator: "AND",
  clauses: [{ field: "docstring_coverage", op: "is_absent", value: "", negate: false }],
});
assert.strictEqual(resAbsent.matchedCount, 1);
assert.strictEqual(resAbsent.rows[0].id, "m.api");
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20a_js_build_query_csv_node() -> None:
    """Execute buildQueryCsv via Node.js verifying provenance comments & formula neutralization."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    csv_fn = re.search(
        r"function buildQueryCsv\(result, meta\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert csv_fn is not None, "buildQueryCsv not found in atlas.js"

    script = (
        csv_fn.group(0)
        + """
const assert = require("assert");
const result = {
  matchedCount: 2,
  totalEvaluated: 5,
  conditionsText: "name contains =CMD",
  rows: [
    { id: "m1", name: '=HYPERLINK("http://evil")', context: "+ctx", layer: "-dom", loc: 10 },
    { id: "m2", name: "@at_name", context: "ok,ctx", layer: 'quoted"layer', loc: 20 },
  ],
};
const csv = buildQueryCsv(result, {
  repo: "atl",
  branch: "main",
  commit_sha: "abc1234",
  commit_date: "2027-01-01",
  exported_at: "2027-01-01T12:00:00Z",
});
assert.ok(csv.includes("# repo: atl"));
assert.ok(csv.includes("# branch: main"));
assert.ok(csv.includes("# commit_sha: abc1234"));
assert.ok(csv.includes("# commit_date: 2027-01-01"));
assert.ok(csv.includes("# exported_at: 2027-01-01T12:00:00Z"));
assert.ok(csv.includes("# conditions: name contains =CMD"));
assert.ok(csv.includes("# matched_of_total: 2 of 5"));
assert.ok(csv.includes("'=HYPERLINK("));
assert.ok(csv.includes("'+ctx"));
assert.ok(csv.includes("'-dom"));
assert.ok(csv.includes("'@at_name"));
assert.ok(csv.includes('"ok,ctx"'));
assert.ok(csv.includes('"quoted""layer"'));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20a_js_build_entity_comparison_model_node() -> None:
    """Execute buildEntityComparisonModel via Node.js verifying cross-kind & absence honesty."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    cmp_fn = re.search(
        r"function buildEntityComparisonModel\(entityA, entityB, commitA, commitB\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert cmp_fn is not None, "buildEntityComparisonModel not found in atlas.js"

    script = (
        cmp_fn.group(0)
        + """
const assert = require("assert");
const commit = {
  modules: [],
  contexts: [],
  edges: {
    module_deps: [{ source: "m.a", target: "m.b" }],
    context_deps: [],
  },
};
const modA = {
  kind: "module",
  id: "m.a",
  name: "alpha",
  context: "core",
  data: {
    layer: "domain",
    loc: 100,
    complexity_max: 5,
    complexity_sum: 12,
    churn: 0,
    recent_churn_20: 0,
    mapped_tests: [],
    docstring_coverage: 0.5,
    line_coverage: null,
    quality_state: "missing_tests",
    symbols_count: 4,
  },
};
const modB = {
  kind: "module",
  id: "m.b",
  name: "beta",
  context: "core",
  data: {
    layer: "domain",
    loc: 80,
    complexity_max: 3,
    complexity_sum: 8,
    churn: 4,
    recent_churn_20: 2,
    mapped_tests: ["t1"],
    docstring_coverage: 0.75,
    line_coverage: 90,
    quality_state: "complete",
    symbols_count: 3,
  },
};
const model = buildEntityComparisonModel(modA, modB, commit, commit);
const byMetric = Object.fromEntries(model.rows.map((r) => [r.metric, r]));

// Numeric 0 is distinct from absence.
assert.strictEqual(byMetric["All-Time Churn"].valA, 0);
assert.strictEqual(byMetric["All-Time Churn"].absentA, false);
assert.strictEqual(byMetric["Line Coverage"].absentA, true);
assert.strictEqual(byMetric["Line Coverage"].valA, "Absent / Not declared");
assert.strictEqual(byMetric["LOC"].deltaText, "+20 LOC");
assert.strictEqual(byMetric["Max CC"].deltaText, "+2 CC");

// No winner declaration anywhere in serialized output.
const lowered = JSON.stringify(model).toLowerCase();
assert.ok(!lowered.includes("winner"));
assert.ok(!lowered.includes("better"));

// Cross-kind comparison marks type-specific rows applicable: false.
const ctxA = {
  kind: "context",
  id: "core",
  name: "core",
  data: { responsibility: "Core domain logic", loc: 180 },
};
const cross = buildEntityComparisonModel(ctxA, modB, commit, commit);
const crossByMetric = Object.fromEntries(cross.rows.map((r) => [r.metric, r]));
assert.strictEqual(crossByMetric["Layer"].applicable, false);
assert.strictEqual(crossByMetric["Declared Responsibility"].applicable, false);
assert.strictEqual(crossByMetric["Line Coverage"].applicable, false);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20a_css_selectors() -> None:
    """Verify Wave 20a CSS selectors for Investigate workbench, query table, and comparator."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        "#panel-investigate",
        ".investigate-mode-bar",
        ".inv-pane",
        ".query-clauses-list",
        ".query-clause-row",
        ".query-warnings",
        ".query-results-table",
        ".compare-controls",
        ".compare-table",
        ".compare-side-actions",
        ".compare-na-cell",
        ".compare-absent-cell",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 20a CSS selector: {sel}"


# ── Wave 20b: Path Finder (A6), Cut Simulation (A7), Investigation Notebook (N13) ──


def test_wave20b_template_structure_and_ids() -> None:
    """Verify Wave 20b Path Finder, Cut Simulation, and Notebook HTML structure."""
    html = _read_asset(TEMPLATE_PATH)

    required_ids = (
        'id="inv-pane-paths"',
        'id="path-source-select"',
        'id="path-target-select"',
        'id="btn-path-swap"',
        'id="path-scope-select"',
        'id="path-mode-select"',
        'id="path-direction-select"',
        'id="path-max-depth"',
        'id="btn-find-paths"',
        'id="btn-highlight-path"',
        'id="path-results-list"',
        'id="inv-pane-simulate"',
        'id="sim-scope-select"',
        'id="sim-op-select"',
        'id="sim-node-select"',
        'id="sim-edge-source-select"',
        'id="sim-edge-target-select"',
        'id="sim-replace-target-select"',
        'id="btn-run-sim"',
        'id="btn-discard-sim"',
        'id="sim-disclaimer"',
        'id="sim-results-grid"',
        'id="inv-pane-notebook"',
        'id="nb-title"',
        'id="nb-question"',
        'id="nb-notes"',
        'id="nb-pins-list"',
        'id="btn-save-investigation"',
        'id="btn-export-nb-md"',
        'id="btn-export-nb-json"',
        'id="nb-drift-banner"',
        'id="nb-saved-list"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 20b HTML token: {token}"


def test_wave20b_js_find_deterministic_paths_node() -> None:
    """Execute findDeterministicPaths via Node.js verifying BFS, DFS, direction, and emptyReason."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function findDeterministicPaths\(commit, options\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "findDeterministicPaths not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
const commit = {
  contexts: [{ id: "api" }, { id: "app" }, { id: "dom" }, { id: "iso" }],
  modules: [{ id: "m.a" }, { id: "m.b" }, { id: "m.c" }],
  edges: {
    context_deps: [
      {
        source: "api", target: "app", weight: 2,
        evidences: [{ source_path: "api.py", lineno: 10 }], is_cycle: false,
      },
      {
        source: "app", target: "dom", weight: 3,
        evidences: [{ source_path: "app.py", lineno: 20 }], is_cycle: false,
      },
      {
        source: "api", target: "dom", weight: 1,
        evidences: [{ source_path: "api.py", lineno: 5 }], is_cycle: false,
      },
      {
        source: "dom", target: "api", weight: 1,
        evidences: [{ source_path: "dom.py", lineno: 1 }], is_cycle: true,
      },
    ],
    module_deps: [
      { source: "m.a", target: "m.b", weight: 1, evidences: [{ source_path: "a.py", lineno: 2 }] },
      { source: "m.b", target: "m.c", weight: 1, evidences: [{ source_path: "b.py", lineno: 4 }] },
    ],
    calls: [
      { source: "fn.1", target: "fn.2", weight: 1, evidences: [] },
      { source: "fn.2", target: "fn.3", weight: 1, evidences: [] },
    ],
  },
};

// Shortest BFS path api -> dom is direct 1-hop.
const shortest = findDeterministicPaths(commit, {
  sourceId: "api",
  targetId: "dom",
  scope: "contexts",
  mode: "shortest",
  direction: "forward",
  maxPaths: 10,
  maxDepth: 5,
});
assert.strictEqual(shortest.found, true);
assert.strictEqual(shortest.paths.length, 1);
assert.deepStrictEqual(shortest.paths[0].nodes, ["api", "dom"]);
assert.strictEqual(shortest.paths[0].hops.length, 1);
assert.strictEqual(shortest.paths[0].hops[0].evidences[0].lineno, 5);

// All simple DFS paths api -> dom finds both api->dom and api->app->dom without cycling.
const allSimple = findDeterministicPaths(commit, {
  sourceId: "api",
  targetId: "dom",
  scope: "contexts",
  mode: "all_simple",
  direction: "forward",
  maxPaths: 10,
  maxDepth: 5,
});
assert.strictEqual(allSimple.found, true);
assert.strictEqual(allSimple.paths.length, 2);
assert.ok(allSimple.paths.every((p) => new Set(p.nodes).size === p.nodes.length));

// Reverse direction from dom -> api follows incoming edges back to api.
const rev = findDeterministicPaths(commit, {
  sourceId: "dom",
  targetId: "api",
  scope: "contexts",
  mode: "shortest",
  direction: "reverse",
  maxPaths: 5,
  maxDepth: 4,
});
assert.strictEqual(rev.found, true);
assert.deepStrictEqual(rev.paths[0].nodes, ["dom", "api"]);

// Module scope respects maxDepth cutoff and cites source, target, scope, direction, maxDepth.
const tooShort = findDeterministicPaths(commit, {
  sourceId: "m.a",
  targetId: "m.c",
  scope: "modules",
  mode: "shortest",
  direction: "forward",
  maxPaths: 5,
  maxDepth: 1,
});
assert.strictEqual(tooShort.found, false);
assert.strictEqual(tooShort.paths.length, 0);
assert.ok(tooShort.emptyReason.includes("m.a"));
assert.ok(tooShort.emptyReason.includes("m.c"));
assert.ok(tooShort.emptyReason.includes("modules"));
assert.ok(tooShort.emptyReason.includes("forward"));
assert.ok(tooShort.emptyReason.includes("1"));

// Disconnected context iso produces explicit emptyReason.
const noPath = findDeterministicPaths(commit, {
  sourceId: "api",
  targetId: "iso",
  scope: "contexts",
  mode: "all_simple",
  direction: "forward",
  maxPaths: 5,
  maxDepth: 4,
});
assert.strictEqual(noPath.found, false);
assert.ok(noPath.emptyReason.includes("iso"));
assert.ok(noPath.emptyReason.includes("contexts"));

// Calls scope works.
const callsRes = findDeterministicPaths(commit, {
  sourceId: "fn.1",
  targetId: "fn.3",
  scope: "calls",
  mode: "shortest",
  direction: "forward",
  maxPaths: 5,
  maxDepth: 4,
});
assert.strictEqual(callsRes.found, true);
assert.deepStrictEqual(callsRes.paths[0].nodes, ["fn.1", "fn.2", "fn.3"]);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20b_js_cut_simulation_and_cycles_node() -> None:
    """Execute detectJsCycles and simulateStructuralCut via Node.js verifying purity & deltas."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    cyc_fn = re.search(
        r"function detectJsCycles\(edgePairs\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    sim_fn = re.search(
        r"function simulateStructuralCut\(commit, simSpec\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert cyc_fn is not None, "detectJsCycles not found in atlas.js"
    assert sim_fn is not None, "simulateStructuralCut not found in atlas.js"

    script = (
        cyc_fn.group(0)
        + "\n"
        + sim_fn.group(0)
        + """
const assert = require("assert");
const cycles = detectJsCycles([["a", "b"], ["b", "a"], ["c", "d"]]);
assert.strictEqual(cycles.length, 1);
assert.deepStrictEqual(cycles[0], ["a", "b"]);

const commit = {
  contexts: [{ id: "ui" }, { id: "app" }, { id: "dom" }, { id: "util" }],
  modules: [],
  edges: {
    context_deps: [
      { source: "ui", target: "app" },
      { source: "app", target: "dom" },
      { source: "dom", target: "app" },
      { source: "app", target: "util" },
    ],
    module_deps: [],
  },
  architecture_rules: {
    violations: [
      { source: "dom", target: "app", rule_name: "domain-no-app" },
    ],
  },
};
const snapshot = JSON.stringify(commit);

// Cut edge dom -> app resolves cycle and violation without mutating commit.
const cutRes = simulateStructuralCut(commit, {
  scope: "contexts",
  op: "cut_edge",
  edgeSource: "dom",
  edgeTarget: "app",
});
assert.strictEqual(JSON.stringify(commit), snapshot, "simulateStructuralCut must be strictly pure");
assert.strictEqual(cutRes.cyclesBefore.length, 1);
assert.strictEqual(cutRes.cyclesAfter.length, 0);
assert.strictEqual(cutRes.cyclesResolved.length, 1);
assert.strictEqual(cutRes.cyclesCreated.length, 0);
assert.strictEqual(cutRes.violationsBefore.length, 1);
assert.strictEqual(cutRes.violationsAfter.length, 0);
assert.strictEqual(cutRes.violationsResolved.length, 1);
assert.strictEqual(
  cutRes.disclaimer,
  "Structural impact calculated strictly over collected static relations."
    + " Does not prove runtime correctness."
);

// Remove node app identifies direct dependent (ui, dom) and newly orphaned node (util).
const rmRes = simulateStructuralCut(commit, {
  scope: "contexts",
  op: "remove_node",
  nodeId: "app",
});
assert.strictEqual(JSON.stringify(commit), snapshot);
assert.ok(rmRes.affectedDirectDependents.includes("ui"));
assert.ok(rmRes.affectedDirectDependents.includes("dom"));
assert.ok(rmRes.newOrphans.includes("util"));

// Replace edge ui -> app with ui -> dom keeps dom reachable and stays pure.
const repRes = simulateStructuralCut(commit, {
  scope: "contexts",
  op: "replace_edge",
  edgeSource: "ui",
  edgeTarget: "app",
  replacementTarget: "dom",
});
assert.strictEqual(JSON.stringify(commit), snapshot);
assert.strictEqual(repRes.error, null);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20b_js_investigation_notebook_and_drift_node() -> None:
    """Execute buildInvestigationPack, formatInvestigationMarkdown, and checkInvestigationDrift."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    pack_fn = re.search(
        r"function buildInvestigationPack\(args\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    md_fn = re.search(
        r"function formatInvestigationMarkdown\(pack\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    drift_fn = re.search(
        r"function checkInvestigationDrift\(pack, currentCommit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert pack_fn is not None, "buildInvestigationPack not found in atlas.js"
    assert md_fn is not None, "formatInvestigationMarkdown not found in atlas.js"
    assert drift_fn is not None, "checkInvestigationDrift not found in atlas.js"

    script = (
        pack_fn.group(0)
        + "\n"
        + md_fn.group(0)
        + "\n"
        + drift_fn.group(0)
        + """
const assert = require("assert");
const commit1 = {
  sha: "1111111aaaa",
  short_sha: "1111111",
  timestamp: "2027-01-01",
  contexts: [{ id: "core" }],
  modules: [{ id: "m.old", loc: 120 }, { id: "m.keep", loc: 50 }],
  edges: {
    context_deps: [],
    module_deps: [{ source: "m.keep", target: "m.old" }],
  },
};
const pack = buildInvestigationPack({
  title: "Cycle review",
  question: "Why does core couple to billing?",
  userNotes: "Hypothesis: extract shared port.",
  pins: [
    { kind: "entity", id: "m.old", label: "m.old", metrics: { loc: 120 } },
    { kind: "edge", source: "m.keep", target: "m.old", scope: "modules", label: "m.keep -> m.old" },
    { kind: "entity", id: "m.keep", label: "m.keep", metrics: { loc: 50 } },
  ],
  stateObj: { activeTab: "panel-investigate", zoomLevel: 1, lens: "architecture" },
  commit: commit1,
  payloadObj: { repo_name: "atl" },
});
assert.strictEqual(pack.author_declared.title, "Cycle review");
assert.strictEqual(pack.author_declared.question, "Why does core couple to billing?");
assert.strictEqual(pack.author_declared.user_notes, "Hypothesis: extract shared port.");
assert.strictEqual(pack.collected_facts.repo_name, "atl");
assert.strictEqual(pack.collected_facts.commit_sha, "1111111");
assert.ok(!("user_notes" in pack.collected_facts));

const md = formatInvestigationMarkdown(pack);
assert.ok(md.includes("## Author-Declared Notes"));
assert.ok(md.includes("## Collected Facts & Pinned Evidences"));
assert.ok(md.includes("1111111"));
assert.ok(md.includes("Hypothesis: extract shared port."));

const noDrift = checkInvestigationDrift(pack, commit1);
assert.strictEqual(noDrift.hasDrift, false);
assert.strictEqual(noDrift.commitChanged, false);

const commit2 = {
  sha: "2222222bbbb",
  short_sha: "2222222",
  timestamp: "2027-01-02",
  contexts: [{ id: "core" }],
  modules: [{ id: "m.keep", loc: 80 }],
  edges: { context_deps: [], module_deps: [] },
};
const drift = checkInvestigationDrift(pack, commit2);
assert.strictEqual(drift.hasDrift, true);
assert.strictEqual(drift.commitChanged, true);
assert.ok(drift.missingEntities.includes("m.old"));
assert.ok(drift.removedEdges.some((e) => e.includes("m.keep") && e.includes("m.old")));
assert.ok(drift.changedMetrics.some(
  (m) => m.id === "m.keep" && m.metric === "loc" && m.before === 50 && m.after === 80
));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave20b_css_selectors() -> None:
    """Verify Wave 20b CSS selectors for Path Finder, Cut Simulation, and Notebook."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".path-hop-btn",
        ".path-result-card",
        ".sim-disclaimer",
        ".sim-results-grid",
        ".sim-summary-card",
        ".nb-section-author",
        ".nb-section-facts",
        ".nb-drift-banner",
        ".nb-saved-card",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 20b CSS selector: {sel}"


def test_wave21a_template_effects_lens_and_investigate_modes() -> None:
    """Confirm Wave 21a template hooks for Effects lens, #inv-pane-effects, and #inv-pane-config."""
    html = _read_asset(TEMPLATE_PATH)

    assert '<option value="effects">Effects &amp; Purity</option>' in html
    assert 'data-mode="effects"' in html
    assert 'data-mode="config"' in html

    required_ids = (
        'id="inv-pane-effects"',
        'id="inv-pane-config"',
        'id="effects-table-version-badge"',
        'id="effects-repo-summary"',
        'id="effects-context-summary"',
        'id="effects-kind-filter"',
        'id="effects-category-filter"',
        'id="effects-purity-filter"',
        'id="effects-search-input"',
        'id="effects-table"',
        'id="effects-tbody"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 21a template hook: {token}"


def test_wave21a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 21a JS tokens, honest purity labels, table version, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const EFFECT_CATEGORY_META =",
        "const PURITY_STATE_META =",
        "function getEffectsTableVersion(",
        "function classifyEntityEffectsVisual(",
        "function renderEffectsInspectorSection(",
        "function collectEffectsExplorerRows(",
        "function renderEffectsPane(",
        "Effects Table v",
        "No known effect collected",
        "Declared Pure",
        "Unknown dynamic effect",
        "Purity conflict",
        "Boundary Call Paths",
        "📖",
        "✎",
        "🌐",
        "⚙",
        "⏱",
        "🎲",
        "🔧",
        "🖥",
        "🗄",
        "📨",
        "inv-pane-${id}",
        '"effects", "config"',
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 21a JS token: {token}"

    assert "innerHTML" not in js


def test_wave21a_js_classify_entity_effects_visual_unit() -> None:
    """Execute `classifyEntityEffectsVisual` via Node.js verifying non-color & honest purity."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    cat_meta = re.search(
        r"const EFFECT_CATEGORY_META = \{.*?\n  \};",
        js,
        re.DOTALL,
    )
    pur_meta = re.search(
        r"const PURITY_STATE_META = \{.*?\n  \};",
        js,
        re.DOTALL,
    )
    ver_fn = re.search(
        r"function getEffectsTableVersion\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    cls_fn = re.search(
        r"function classifyEntityEffectsVisual\(entity, kind\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert cat_meta is not None, "EFFECT_CATEGORY_META not found in atlas.js"
    assert pur_meta is not None, "PURITY_STATE_META not found in atlas.js"
    assert ver_fn is not None, "getEffectsTableVersion not found in atlas.js"
    assert cls_fn is not None, "classifyEntityEffectsVisual not found in atlas.js"

    script = (
        cat_meta.group(0)
        + "\n"
        + pur_meta.group(0)
        + "\n"
        + ver_fn.group(0)
        + "\n"
        + cls_fn.group(0)
        + """
const assert = require("assert");

// Declared pure -> solid emerald, checkmark icon.
const dp = classifyEntityEffectsVisual({ purity_state: "declared_pure", effects: [] }, "function");
assert.strictEqual(dp.state, "declared_pure");
assert.strictEqual(dp.icon, "✓");
assert.strictEqual(dp.label, "Declared Pure");
assert.strictEqual(dp.borderStyle, "solid");

// No known effect collected -> neutral slate, NEVER labeled bare "Pure".
const nk = classifyEntityEffectsVisual(
  { purity_state: "no_known_effect_collected", effects: [] },
  "function"
);
assert.strictEqual(nk.state, "no_known_effect_collected");
assert.strictEqual(nk.icon, "○");
assert.strictEqual(nk.label, "No known effect collected");
assert.notStrictEqual(nk.label, "Pure");
assert.notStrictEqual(nk.shortLabel, "Pure");

// Missing effects metadata defaults honestly to no_known_effect_collected.
const missing = classifyEntityEffectsVisual({}, "function");
assert.strictEqual(missing.state, "no_known_effect_collected");
assert.notStrictEqual(missing.label, "Pure");

// Unknown dynamic effect -> dashed violet.
const ud = classifyEntityEffectsVisual({
  purity_state: "unknown_dynamic_effect",
  unknown_calls: [{ api: "eval", line: 10 }],
}, "function");
assert.strictEqual(ud.state, "unknown_dynamic_effect");
assert.strictEqual(ud.icon, "?");
assert.strictEqual(ud.borderStyle, "dashed");
assert.strictEqual(ud.hasUnknown, true);

// Purity conflict -> crimson thick border.
const cf = classifyEntityEffectsVisual({
  purity_state: "declared_pure_conflict",
  effects: [{ api: "requests.get", category: "network", line: 42 }],
}, "function");
assert.strictEqual(cf.state, "declared_pure_conflict");
assert.strictEqual(cf.icon, "⚠");
assert.strictEqual(cf.label, "Purity conflict");
assert.ok(cf.borderWidth >= 3);
assert.ok(cf.categories.includes("network"));
assert.ok(cf.categoryIconsText.includes("🌐"));

// Module rollup picks up categories and conflict priority.
const modVis = classifyEntityEffectsVisual({
  effects: {
    table_version: "1.0.0",
    category_counts: { read: 2, db: 1 },
    purity_summary: {
      declared_pure: 1,
      no_known_effect_collected: 3,
      has_known_effects: 1,
      unknown_dynamic_effect: 0,
      declared_pure_conflict: 1,
    },
  },
}, "module");
assert.strictEqual(modVis.state, "declared_pure_conflict");
assert.strictEqual(modVis.tableVersion, "1.0.0");
assert.ok(modVis.categories.includes("read"));
assert.ok(modVis.categories.includes("db"));
assert.ok(modVis.categoryIconsText.includes("📖"));
assert.ok(modVis.categoryIconsText.includes("🗄"));

// Context rollup picks up has_known_effects and categories.
const ctxVis = classifyEntityEffectsVisual({
  effects: {
    table_version: "1.0.0",
    analyzed_modules: 2,
    total_modules: 2,
    analyzed_functions: 5,
    total_functions: 5,
    category_counts: { queue: 1, env: 2 },
    purity_counts: { has_known_effects: 2, no_known_effect_collected: 3 },
  },
}, "context");
assert.strictEqual(ctxVis.state, "has_known_effects");
assert.ok(ctxVis.categoryIconsText.includes("📨"));
assert.ok(ctxVis.categoryIconsText.includes("🔧"));

// Table version fallback.
assert.strictEqual(getEffectsTableVersion({}), "1.0.0");
assert.strictEqual(
  getEffectsTableVersion({ effects_summary: { table_version: "1.2.3" } }),
  "1.2.3"
);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave21a_css_selectors() -> None:
    """Verify Wave 21a CSS selectors for Effects lens, purity badges, and explorer."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".effects-version-badge",
        ".effects-summary-strip",
        ".effects-context-grid",
        ".effects-filters",
        ".effects-ev-row",
        ".effects-boundary-path",
        ".purity-badge",
        ".purity-declared-pure",
        ".purity-no-known-effect",
        ".purity-has-known-effects",
        ".purity-unknown-dynamic",
        ".purity-conflict",
        ".effects-cat-chip",
        ".config-placeholder-card",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 21a CSS selector: {sel}"


def test_wave21b_template_config_lens_and_inv_pane_config() -> None:
    """Confirm Wave 21b template hooks for Configuration lens and #inv-pane-config."""
    html = _read_asset(TEMPLATE_PATH)

    assert '<option value="config">Configuration</option>' in html
    assert "Checkpoint 21b" not in html
    assert (
        "Secret References show logical names and code locations only. "
        "No secret values or local .env files are ever collected."
    ) in html

    required_ids = (
        'id="config-security-banner"',
        'id="config-summary-pills"',
        'id="config-filter-select"',
        'id="config-search-input"',
        'id="config-table"',
        'id="config-tbody"',
        'id="config-dynamic-section"',
        'id="config-dynamic-tbody"',
        'id="config-versioned-files-list"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 21b template hook: {token}"

    filter_values = (
        'value="all"',
        'value="required"',
        'value="doc_gaps"',
        'value="secret_only"',
    )
    for fv in filter_values:
        assert fv in html, f"Missing required Wave 21b filter option: {fv}"


def test_wave21b_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 21b JS tokens, security notices, non-color labels, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const CONFIG_ROLE_META =",
        "function classifyEntityConfigVisual(",
        "function collectConfigMapSummary(",
        "function renderConfigInspectorSection(",
        "function renderConfigPane(",
        "Which modules define or read configuration and secret references?",
        "No default declared",
        "Doc gap",
        "Secret Ref",
        "0 dynamic configuration lookups detected",
        "Config Definition",
        "Secret Reference",
        "Config Reader",
        "Value Receiver",
        "No direct config read",
        'new Set(["architecture", "diff", "hotspots", "quality", "adr", "effects", "config"])',
        'else if (next === "config") renderConfigPane();',
        "[REDACTED_SECRET_DEFAULT]",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 21b JS token: {token}"

    assert "innerHTML" not in js


def test_wave21b_js_classify_entity_config_visual_unit() -> None:
    """Execute `classifyEntityConfigVisual` via Node.js verifying roles and labels."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    role_meta = re.search(
        r"const CONFIG_ROLE_META = \{.*?\n  \};",
        js,
        re.DOTALL,
    )
    cls_fn = re.search(
        r"function classifyEntityConfigVisual\(entity, kind, commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert role_meta is not None, "CONFIG_ROLE_META not found in atlas.js"
    assert cls_fn is not None, "classifyEntityConfigVisual not found in atlas.js"

    script = (
        role_meta.group(0)
        + "\n"
        + cls_fn.group(0)
        + """
const assert = require("assert");

const defVis = classifyEntityConfigVisual(
  { config_role: "definition", config_refs: ["API_URL"] },
  "module",
  null
);
assert.strictEqual(defVis.role, "definition");
assert.strictEqual(defVis.icon, "⚙");
assert.strictEqual(defVis.label, "Config Definition");
assert.strictEqual(defVis.refCount, 1);

const secVis = classifyEntityConfigVisual(
  { config_role: "secret_reader", config_refs: ["API_TOKEN"] },
  "module",
  null
);
assert.strictEqual(secVis.role, "secret_reader");
assert.strictEqual(secVis.icon, "🔑");
assert.strictEqual(secVis.label, "Secret Reference");
assert.ok(secVis.borderWidth >= 2.2);

const readVis = classifyEntityConfigVisual({ config_role: "reader" }, "module", null);
assert.strictEqual(readVis.role, "reader");
assert.strictEqual(readVis.icon, "📥");
assert.strictEqual(readVis.label, "Config Reader");

const recvVis = classifyEntityConfigVisual({ config_role: "receiver" }, "module", null);
assert.strictEqual(recvVis.role, "receiver");
assert.strictEqual(recvVis.icon, "↗");
assert.strictEqual(recvVis.label, "Value Receiver");

const noneVis = classifyEntityConfigVisual({}, "module", null);
assert.strictEqual(noneVis.role, "none");
assert.strictEqual(noneVis.icon, "·");
assert.strictEqual(noneVis.label, "No direct config read");

const ctxVis = classifyEntityConfigVisual(
  { id: "auth" },
  "context",
  {
    modules: [
      { id: "auth.a", context: "auth", config_role: "reader", config_refs: ["TIMEOUT"] },
      { id: "auth.b", context: "auth", config_role: "secret_reader", config_refs: ["API_KEY"] },
    ],
  }
);
assert.strictEqual(ctxVis.role, "secret_reader");
assert.strictEqual(ctxVis.icon, "🔑");
assert.strictEqual(ctxVis.refCount, 2);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave21b_css_selectors() -> None:
    """Verify Wave 21b CSS selectors for Configuration lens, badges, and explorer."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".config-security-banner",
        ".config-summary-pills",
        ".config-filters",
        ".config-table-wrap",
        ".config-role-badge",
        ".config-role-definition",
        ".config-role-secret-reader",
        ".config-role-reader",
        ".config-role-receiver",
        ".config-role-none",
        ".config-secret-pill",
        ".config-doc-gap-pill",
        ".config-versioned-list",
        ".config-dynamic-wrap",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 21b CSS selector: {sel}"


def test_wave22a_template_surface_and_deps_panes() -> None:
    """Confirm Wave 22a template hooks for #inv-pane-surface and #inv-pane-deps."""
    html = _read_asset(TEMPLATE_PATH)

    # Investigate mode bar buttons
    assert 'data-mode="surface"' in html
    assert "Public Surface" in html
    assert 'data-mode="deps"' in html
    assert "External Deps" in html

    required_ids = (
        'id="inv-pane-surface"',
        'id="surface-rules-version-badge"',
        'id="surface-policy-banner"',
        'id="surface-base-select"',
        'id="surface-target-select"',
        'id="surface-summary-pills"',
        'id="surface-filter-select"',
        'id="surface-search-input"',
        'id="surface-changes-table"',
        'id="surface-changes-tbody"',
        'id="surface-inventory-table"',
        'id="surface-inventory-tbody"',
        'id="inv-pane-deps"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 22a template hook: {token}"

    assert "Rules v1.0.0" in html

    filter_values = (
        'value="all"',
        'value="potentially_incompatible"',
        'value="additive"',
        'value="cli"',
        'value="dto_enum"',
    )
    for fv in filter_values:
        assert fv in html, f"Missing required Wave 22a filter option: {fv}"

    # Verify clean placeholder #inv-pane-deps exists and starts hidden.
    deps_match = re.search(r'<div[^>]*id="inv-pane-deps"[^>]*>', html)
    assert deps_match is not None
    assert "hidden" in deps_match.group(0)


def test_wave22a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 22a JS tokens, safe DOM rules, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        'const COMPAT_RULES_VERSION = "1.0.0";',
        "function diffPublicSurfacesJs(",
        "function renderSurfacePane(",
        "function renderDepsPane(",
        'else if (next === "surface") renderSurfacePane();',
        'else if (next === "deps") renderDepsPane();',
        "Exported Symbols",
        "Potentially Incompatible",
        "Structural Changes",
        "Additive",
        "CLI / Scripts",
        "Structural change (versioning policy undeclared)",
        "potentially incompatible under rule ",
        "PS001",
        "PS002",
        "PS003",
        "PS004",
        "PS005",
        "PS006",
        "PS007",
        "PS008",
        "PS009",
        "PS010",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 22a JS token: {token}"

    assert "innerHTML" not in js


def test_wave22a_js_diff_public_surfaces_unit() -> None:
    """Execute pure `diffPublicSurfacesJs` via Node.js verifying PS001..PS010 and policy honesty."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    ver_decl = re.search(r'const COMPAT_RULES_VERSION = "[^"]+";', js)
    fn_match = re.search(
        r"function diffPublicSurfacesJs\(baseSurface, targetSurface\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert ver_decl is not None, "COMPAT_RULES_VERSION not found in atlas.js"
    assert fn_match is not None, "diffPublicSurfacesJs not found in atlas.js"

    script = (
        ver_decl.group(0)
        + "\n"
        + fn_match.group(0)
        + """
const assert = require("assert");

// Declared policy: test PS001..PS010 + additive changes
const baseDeclared = {
  rules_version: "1.0.0",
  versioning_policy: "declared",
  entries: [
    {
      symbol: "pkg.gone",
      kind: "export",
      export_source: "__all__",
      file: "src/pkg/__init__.py",
      line: 3,
      signature: "pkg.gone",
    },
    {
      symbol: "pkg.fetch",
      kind: "callable",
      export_source: "__all__",
      file: "src/pkg/client.py",
      line: 12,
      signature: "(url: str, timeout: int = 30, mode: str = 'fast') -> Response",
      params: [
        { name: "url", kind: "POSITIONAL_OR_KEYWORD", has_default: false, annotation: "str" },
        {
          name: "timeout",
          kind: "POSITIONAL_OR_KEYWORD",
          has_default: true,
          default: "30",
          annotation: "int",
        },
        {
          name: "mode",
          kind: "POSITIONAL_OR_KEYWORD",
          has_default: true,
          default: "'fast'",
          annotation: "str",
        },
      ],
      return_annotation: "Response",
    },
    {
      symbol: "pkg.ConfigDTO",
      kind: "dto",
      export_source: "__all__",
      file: "src/pkg/dto.py",
      line: 10,
      signature: "dataclass ConfigDTO",
      fields: [
        { name: "host", annotation: "str", required: true, has_default: false },
        { name: "port", annotation: "int", required: false, has_default: true, default: "8080" },
        { name: "old_field", annotation: "str", required: false, has_default: true, default: "''" },
      ],
    },
    {
      symbol: "pkg.Status",
      kind: "enum",
      export_source: "__all__",
      file: "src/pkg/enums.py",
      line: 5,
      signature: "Enum Status",
      members: [
        { name: "OK", value: "ok" },
        { name: "FAIL", value: "fail" },
        { name: "PENDING", value: "pending" },
      ],
    },
    {
      symbol: "atl-old",
      kind: "project_script",
      export_source: "cli_script",
      file: "pyproject.toml",
      line: 40,
      signature: "atl.cli:old_main",
    },
  ],
};

const targetDeclared = {
  rules_version: "1.0.0",
  versioning_policy: "declared",
  entries: [
    {
      symbol: "pkg.fetch",
      kind: "callable",
      export_source: "__all__",
      file: "src/pkg/client.py",
      line: 14,
      signature: "(timeout: int, url: bytes, *, retries: int, note: str = '') -> dict",
      params: [
        {
          name: "timeout",
          kind: "POSITIONAL_OR_KEYWORD",
          has_default: false,
          annotation: "int",
        },
        {
          name: "url",
          kind: "POSITIONAL_OR_KEYWORD",
          has_default: false,
          annotation: "bytes",
        },
        { name: "retries", kind: "KEYWORD_ONLY", has_default: false, annotation: "int" },
        {
          name: "note",
          kind: "KEYWORD_ONLY",
          has_default: true,
          default: "''",
          annotation: "str",
        },
      ],
      return_annotation: "dict",
    },
    {
      symbol: "pkg.ConfigDTO",
      kind: "dto",
      export_source: "__all__",
      file: "src/pkg/dto.py",
      line: 11,
      signature: "dataclass ConfigDTO",
      fields: [
        { name: "host", annotation: "str", required: true, has_default: false },
        { name: "port", annotation: "str", required: true, has_default: false },
        { name: "extra", annotation: "bool", required: false, has_default: true, default: "False" },
      ],
    },
    {
      symbol: "pkg.Status",
      kind: "enum",
      export_source: "__all__",
      file: "src/pkg/enums.py",
      line: 6,
      signature: "Enum Status",
      members: [
        { name: "OK", value: "success" },
        { name: "PENDING", value: "pending" },
        { name: "WARN", value: "warn" },
      ],
    },
    {
      symbol: "pkg.new_helper",
      kind: "callable",
      export_source: "public_convention",
      file: "src/pkg/helpers.py",
      line: 1,
      signature: "() -> None",
      params: [],
      return_annotation: "None",
    },
  ],
};

const res = diffPublicSurfacesJs(baseDeclared, targetDeclared);
assert.strictEqual(res.rules_version, "1.0.0");
assert.strictEqual(res.versioning_policy, "declared");

const ruleIds = new Set(res.changes.map((c) => c.rule_id).filter(Boolean));
const expectedRules = [
  "PS001", "PS002", "PS003", "PS004", "PS005",
  "PS006", "PS007", "PS008", "PS009", "PS010",
];
for (const expected of expectedRules) {
  assert.ok(
    ruleIds.has(expected),
    "Expected rule " + expected + " in " + JSON.stringify([...ruleIds])
  );
}

const ps001 = res.changes.find((c) => c.rule_id === "PS001");
assert.strictEqual(ps001.classification, "potentially incompatible under rule PS001");
assert.strictEqual(ps001.before_loc, "src/pkg/__init__.py:3");
assert.strictEqual(ps001.is_potentially_incompatible, true);

const ps002 = res.changes.find((c) => c.rule_id === "PS002" && c.symbol === "pkg.fetch");
assert.strictEqual(ps002.before_loc, "src/pkg/client.py:12");
assert.strictEqual(ps002.after_loc, "src/pkg/client.py:14");

const addedSym = res.changes.find(
  (c) => c.symbol === "pkg.new_helper" && c.change_type === "added"
);
assert.ok(addedSym);
assert.strictEqual(addedSym.is_additive, true);
assert.ok(res.summary.exported_symbols === 4);
assert.ok(res.summary.potentially_incompatible >= 10);
assert.ok(res.summary.additive >= 1);

// Determinism check
const res2 = diffPublicSurfacesJs(baseDeclared, targetDeclared);
assert.strictEqual(JSON.stringify(res), JSON.stringify(res2));

// Undeclared policy: ZERO "potentially incompatible" or "breaking" verdicts
const baseUndecl = Object.assign({}, baseDeclared, { versioning_policy: "undeclared" });
const targetUndecl = Object.assign({}, targetDeclared, { versioning_policy: "undeclared" });
const resUndecl = diffPublicSurfacesJs(baseUndecl, targetUndecl);
assert.strictEqual(resUndecl.versioning_policy, "undeclared");
assert.strictEqual(resUndecl.summary.potentially_incompatible, 0);
for (const c of resUndecl.changes) {
  assert.ok(
    !/potentially incompatible|breaking/i.test(c.classification),
    "Unexpected verdict: " + c.classification
  );
}
assert.ok(resUndecl.changes.some((c) => c.rule_id === "PS001"));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave22a_css_selectors_and_inv_pane_card_flex_shrink() -> None:
    """Verify `.inv-pane > .card { flex-shrink: 0; }` fix and Wave 22a CSS selectors."""
    css = _read_asset(CSS_PATH)

    flex_match = re.search(r"\.inv-pane\s*>\s*\.card\s*\{[^}]*\}", css)
    assert flex_match is not None, "Missing .inv-pane > .card rule in atlas.css"
    assert "flex-shrink: 0;" in flex_match.group(0)

    required_selectors = (
        ".surface-version-badge",
        ".surface-policy-banner",
        ".surface-controls",
        ".surface-summary-pills",
        ".surface-filters",
        ".surface-table-wrap",
        ".surface-badge-incompat",
        ".surface-badge-structural",
        ".surface-badge-additive",
        ".surface-rule-pill",
        ".deps-vuln-banner",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 22a CSS selector: {sel}"


def test_wave22b_template_deps_pane_and_external_boundary_toggle() -> None:
    """Confirm Wave 22b template hooks for #inv-pane-deps and #chk-show-external-boundary."""
    html = _read_asset(TEMPLATE_PATH)

    required_ids = (
        'id="chk-show-external-boundary"',
        'id="external-boundary-wrap"',
        'id="inv-pane-deps"',
        'id="deps-vulnerability-badge"',
        'id="deps-vulnerability-banner"',
        'id="deps-base-select"',
        'id="deps-summary-pills"',
        'id="deps-filter-select"',
        'id="deps-search-input"',
        'id="deps-table"',
        'id="deps-tbody"',
        'id="deps-unresolved-section"',
        'id="deps-unresolved-table"',
        'id="deps-unresolved-tbody"',
        'id="deps-diff-section"',
        'id="deps-diff-table"',
        'id="deps-diff-tbody"',
    )
    for token in required_ids:
        assert token in html, f"Missing required Wave 22b template hook: {token}"

    assert "No vulnerability assessment" in html
    assert "External Boundary" in html

    filter_values = (
        'value="all"',
        'value="direct"',
        'value="transitive"',
        'value="production"',
        'value="dev"',
        'value="vendored"',
        'value="missing_license"',
        'value="changed"',
    )
    for fv in filter_values:
        assert fv in html, f"Missing required Wave 22b filter option: {fv}"

    # Verify #inv-pane-deps starts hidden and no longer carries placeholder card class.
    deps_match = re.search(r'<div[^>]*id="inv-pane-deps"[^>]*>', html)
    assert deps_match is not None
    assert "hidden" in deps_match.group(0)
    assert "deps-placeholder-card" not in html


def test_wave22b_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 22b JS tokens, honesty states, external boundary logic, and zero innerHTML."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function diffExternalDepsJs(",
        "function renderDepsPane(",
        'else if (next === "deps") renderDepsPane();',
        "showExternalBoundary",
        "chk-show-external-boundary",
        "ext:",
        "No vulnerability assessment",
        "License missing",
        "Total Packages",
        "Direct",
        "Transitive",
        "Missing License",
        "Unresolved Imports",
        "Version Changes",
        "isExternalBoundary",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 22b JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js
    assert "SCX" not in js


def test_wave22b_js_diff_external_deps_unit() -> None:
    """Execute pure `diffExternalDepsJs` via Node.js verifying added, removed, changed deltas."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function diffExternalDepsJs\(baseDeps, targetDeps\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "diffExternalDepsJs not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");

const baseDeps = {
  packages: [
    {
      name: "httpx",
      ecosystem: "pypi",
      resolved_version: "0.26.0",
      scope: "production",
      direct: true,
      license: "BSD-3-Clause",
    },
    {
      name: "oldpkg",
      ecosystem: "pypi",
      resolved_version: "1.0.0",
      scope: "dev",
      direct: true,
      license: "",
    },
    {
      name: "click",
      ecosystem: "pypi",
      resolved_version: "8.1.7",
      scope: "production",
      direct: true,
      license: "BSD-3-Clause",
    },
  ],
};
const targetDeps = {
  packages: [
    {
      name: "httpx",
      ecosystem: "pypi",
      resolved_version: "0.27.0",
      scope: "production",
      direct: true,
      license: "BSD-3-Clause",
    },
    {
      name: "newpkg",
      ecosystem: "pypi",
      resolved_version: "0.1.0",
      scope: "transitive",
      direct: false,
      license: "",
    },
    {
      name: "click",
      ecosystem: "pypi",
      resolved_version: "8.1.7",
      scope: "production",
      direct: true,
      license: "BSD-3-Clause",
    },
  ],
};

const changes = diffExternalDepsJs(baseDeps, targetDeps);
assert.strictEqual(changes.length, 3);

const byName = new Map(changes.map((c) => [c.name, c]));
assert.strictEqual(byName.get("httpx").change_type, "changed");
assert.strictEqual(byName.get("httpx").before_version, "0.26.0");
assert.strictEqual(byName.get("httpx").after_version, "0.27.0");

assert.strictEqual(byName.get("oldpkg").change_type, "removed");
assert.strictEqual(byName.get("oldpkg").before_version, "1.0.0");
assert.strictEqual(byName.get("oldpkg").after_version, "");

assert.strictEqual(byName.get("newpkg").change_type, "added");
assert.strictEqual(byName.get("newpkg").before_version, "");
assert.strictEqual(byName.get("newpkg").after_version, "0.1.0");

// Determinism check
assert.strictEqual(
  JSON.stringify(changes),
  JSON.stringify(diffExternalDepsJs(baseDeps, targetDeps))
);

// Null/empty resilience
assert.deepStrictEqual(diffExternalDepsJs(null, null), []);
assert.strictEqual(diffExternalDepsJs(null, targetDeps).length, 3);
assert.strictEqual(diffExternalDepsJs(baseDeps, null).length, 3);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave22b_css_selectors() -> None:
    """Verify Wave 22b CSS selectors for External Dependencies, licenses, paths, and diffs."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".deps-vuln-banner",
        ".deps-vuln-banner-assessed",
        ".deps-controls",
        ".deps-summary-pills",
        ".deps-filters",
        ".deps-table-wrap",
        ".deps-license-missing",
        ".deps-path-badge",
        ".deps-consumer-links",
        ".deps-diff-added",
        ".deps-diff-removed",
        ".deps-diff-changed",
        ".deps-unresolved-wrap",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 22b CSS selector: {sel}"


def test_wave23a_template_persistence_lens_and_investigate_panes() -> None:
    """Confirm Wave 23a template hooks for Persistence lens, N3, N4, and 23b placeholders."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        '<option value="persistence">Persistence</option>',
        'data-mode="persistence"',
        'data-mode="events"',
        'data-mode="errors"',
        'data-mode="concurrency"',
        'id="inv-pane-persistence"',
        'id="inv-pane-events"',
        'id="inv-pane-errors"',
        'id="inv-pane-concurrency"',
        'id="persistence-security-banner"',
        'id="persistence-summary-pills"',
        'id="persistence-stores-table"',
        'id="persistence-stores-tbody"',
        'id="persistence-schema-diffs-table"',
        'id="persistence-schema-diffs-tbody"',
        'id="persistence-dynamic-table"',
        'id="persistence-dynamic-tbody"',
        'id="events-delivery-banner"',
        'id="events-summary-pills"',
        'id="events-flows-table"',
        'id="events-flows-tbody"',
        'id="events-dynamic-table"',
        'id="events-dynamic-tbody"',
        "zero persisted user data",
        "Schema Diffs",
        "Unresolved Dynamic Paths",
        "Unresolved Dynamic Topics",
        "Producers",
        "Channel / Event (DTO)",
        "Handlers",
        "Cache Invalidation",
        "Asymmetry",
    )
    for token in required_tokens:
        assert token.lower() in html.lower(), f"Missing required Wave 23a template hook: {token}"


def test_wave23a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 23a JS helpers, lens hooks, banners, and strict safe DOM invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const PERSISTENCE_ROLE_META =",
        "function classifyEntityPersistenceVisual(",
        "function collectPersistenceMapSummary(",
        "function collectEventsMapSummary(",
        "function renderPersistencePane(",
        "function renderEventsPane(",
        'lens === "persistence"',
        'next === "persistence"',
        'next === "events"',
        "persistence_map",
        "events_map",
        "persistence_role",
        "undeclared",
        "external repositor",
        "zero persisted user data",
    )
    for token in required_tokens:
        assert token.lower() in js.lower(), f"Missing required Wave 23a JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function" not in js


def test_wave23a_js_persistence_visual_and_summaries_unit() -> None:
    """Execute Wave 23a pure helpers via Node.js for exact contract and role rollup checks."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    meta_match = re.search(
        r"const PERSISTENCE_ROLE_META = \{.*?\n  \};",
        js,
        re.DOTALL,
    )
    vis_match = re.search(
        r"function classifyEntityPersistenceVisual\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    scope_match = re.search(
        r"function normalizeAnalysisScope\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    pers_match = re.search(
        r"function collectPersistenceMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    ev_match = re.search(
        r"function collectEventsMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert meta_match is not None, "PERSISTENCE_ROLE_META not found in atlas.js"
    assert vis_match is not None, "classifyEntityPersistenceVisual not found in atlas.js"
    assert scope_match is not None, "normalizeAnalysisScope not found in atlas.js"
    assert pers_match is not None, "collectPersistenceMapSummary not found in atlas.js"
    assert ev_match is not None, "collectEventsMapSummary not found in atlas.js"

    script = (
        meta_match.group(0)
        + "\n"
        + vis_match.group(0)
        + "\n"
        + scope_match.group(0)
        + "\n"
        + pers_match.group(0)
        + "\n"
        + ev_match.group(0)
        + """
const assert = require("assert");

const rw = classifyEntityPersistenceVisual({ persistence_role: "read_write" }, "module", null);
assert.strictEqual(rw.role, "read_write");
assert.strictEqual(rw.shortLabel, "Read+Write");
assert.ok(rw.icon && rw.icon.length > 0);

const writer = classifyEntityPersistenceVisual({ persistence_role: "writer" }, "module", null);
assert.strictEqual(writer.role, "writer");
assert.strictEqual(writer.shortLabel, "Writer");

const reader = classifyEntityPersistenceVisual({ persistence_role: "reader" }, "module", null);
assert.strictEqual(reader.role, "reader");
assert.strictEqual(reader.shortLabel, "Reader");

const none = classifyEntityPersistenceVisual({ persistence_role: "none" }, "module", null);
assert.strictEqual(none.role, "none");
assert.strictEqual(none.shortLabel, "None");

const ctxRollup = classifyEntityPersistenceVisual(
  { id: "billing" },
  "context",
  {
    modules: [
      { context: "billing", persistence_role: "reader" },
      { context: "billing", persistence_role: "writer" },
    ],
  }
);
assert.strictEqual(ctxRollup.role, "read_write");

const emptyPers = collectPersistenceMapSummary(null);
assert.strictEqual(emptyPers.available, false);
assert.deepStrictEqual(emptyPers.stores, []);
assert.deepStrictEqual(emptyPers.unresolvedDynamic, []);
assert.deepStrictEqual(emptyPers.schemaDiffs, []);
assert.strictEqual(emptyPers.summary.total_stores, 0);
assert.ok(emptyPers.securityNotice.toLowerCase().includes("zero persisted user data"));

const fullPers = collectPersistenceMapSummary({
  persistence_map: {
    stores: [
      {
        id: "s1",
        name: "sessions",
        kind: "cache",
        asymmetry: "write_only",
        cache_invalidation_declared: false,
      },
      {
        id: "s2",
        name: "users",
        kind: "table",
        asymmetry: "balanced",
        cache_invalidation_declared: true,
      },
    ],
    unresolved_dynamic: [{ file: "a.py", line: 10, expression: "tbl_name" }],
    schema_diffs: [
      {
        store_id: "s2",
        store_name: "users",
        added_fields: ["email"],
        removed_fields: [],
        changed_fields: [],
      },
    ],
    summary: {
      total_stores: 2,
      balanced_count: 1,
      write_only_count: 1,
      read_only_count: 0,
      schema_mismatch_count: 0,
      caches_without_invalidation: 1,
      unresolved_dynamic_count: 1,
      schema_diff_count: 1,
    },
    security_notice: "Static AST only. Zero persisted user data read.",
  },
});
assert.strictEqual(fullPers.available, true);
assert.strictEqual(fullPers.stores.length, 2);
assert.strictEqual(fullPers.summary.write_only_count, 1);
assert.strictEqual(fullPers.summary.caches_without_invalidation, 1);
assert.strictEqual(fullPers.summary.schema_diff_count, 1);

const emptyEv = collectEventsMapSummary(null);
assert.strictEqual(emptyEv.available, false);
assert.deepStrictEqual(emptyEv.events, []);
assert.deepStrictEqual(emptyEv.unresolvedDynamic, []);
assert.strictEqual(emptyEv.summary.total_events, 0);
assert.ok(emptyEv.deliveryNotice.toLowerCase().includes("undeclared"));

const fullEv = collectEventsMapSummary({
  events_map: {
    events: [
      { channel: "order.created", orphan_state: "producer_only", delivery_guarantee: "undeclared" },
      { channel: "user.updated", orphan_state: "paired", delivery_guarantee: "undeclared" },
    ],
    unresolved_dynamic: [{ file: "bus.py", line: 9, expression: "topic" }],
    summary: {
      total_events: 2,
      paired_count: 1,
      producer_only_count: 1,
      handler_only_count: 0,
      undeclared_delivery_count: 2,
      unresolved_dynamic_count: 1,
    },
    delivery_notice: "Delivery guarantees are undeclared unless specified.",
  },
});
assert.strictEqual(fullEv.available, true);
assert.strictEqual(fullEv.events.length, 2);
assert.strictEqual(fullEv.summary.producer_only_count, 1);
assert.strictEqual(fullEv.summary.undeclared_delivery_count, 2);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave23a_css_selectors() -> None:
    """Verify Wave 23a CSS selectors for Persistence lens, N3 pane, N4 pane, and placeholders."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".persistence-security-banner",
        ".persistence-summary-pills",
        ".persistence-table-wrap",
        ".persistence-role-badge",
        ".persistence-role-read-write",
        ".persistence-role-writer",
        ".persistence-role-reader",
        ".persistence-role-none",
        ".persistence-asymmetry-badge",
        ".persistence-cache-badge",
        ".events-delivery-banner",
        ".events-summary-pills",
        ".events-table-wrap",
        ".events-orphan-badge",
        ".events-delivery-badge",
        ".events-flow-cell",
        ".inv-placeholder-card",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 23a CSS selector: {sel}"


def test_wave23b_template_errors_and_concurrency_lenses_and_panes() -> None:
    """Confirm Wave 23b template hooks for Errors/Concurrency lenses, N10, and N11 panes."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        '<option value="errors">Errors</option>',
        '<option value="concurrency">Concurrency</option>',
        'id="inv-pane-errors"',
        'id="inv-pane-concurrency"',
        'id="errors-caveat-banner"',
        'id="errors-summary-pills"',
        'id="errors-filter-select"',
        'id="errors-search-input"',
        'id="errors-functions-table"',
        'id="errors-functions-tbody"',
        'id="errors-hierarchy-table"',
        'id="errors-hierarchy-tbody"',
        'id="errors-broad-table"',
        'id="errors-broad-tbody"',
        'id="errors-unresolved-table"',
        'id="errors-unresolved-tbody"',
        "Broad Catches",
        "Conversions",
        "Docstring vs AST",
        "Exception Hierarchy",
        'id="concurrency-caveat-banner"',
        'id="concurrency-summary-pills"',
        'id="chk-conc-async"',
        'id="chk-conc-threads"',
        'id="chk-conc-processes"',
        'id="chk-conc-locks"',
        'id="chk-conc-shared"',
        'id="concurrency-search-input"',
        'id="concurrency-markers-table"',
        'id="concurrency-markers-tbody"',
        'id="concurrency-shared-table"',
        'id="concurrency-shared-tbody"',
        "Shared Mutable State",
        "never proves code is race-free",
    )
    for token in required_tokens:
        assert token.lower() in html.lower(), f"Missing required Wave 23b template hook: {token}"

    # Verify Checkpoint 23b placeholder text was replaced.
    assert "will be populated in Checkpoint 23b" not in html


def test_wave23b_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 23b JS helpers, lens hooks, inspector sections, and safe DOM invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const ERROR_VISUAL_META =",
        "const CONCURRENCY_VISUAL_META =",
        "function classifyEntityErrorVisual(",
        "function classifyEntityConcurrencyVisual(",
        "function collectErrorsMapSummary(",
        "function collectConcurrencyMapSummary(",
        "function renderErrorsPane(",
        "function renderConcurrencyPane(",
        "function renderErrorPropagationInspectorSection(",
        "function renderConcurrencyInspectorSection(",
        'lens === "errors"',
        'lens === "concurrency"',
        'next === "errors"',
        'next === "concurrency"',
        "errors_map",
        "concurrency_map",
        "error_summary",
        "concurrency_summary",
        "AST Raises",
        "Docstring Raises",
        "called_declared_raises",
        "broad_catches",
        "exception_hierarchy",
        "unresolved_external",
        "shared_states",
        "nearby_sync",
        "race-free",
    )
    for token in required_tokens:
        assert token.lower() in js.lower(), f"Missing required Wave 23b JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function" not in js


def test_wave23b_js_visual_and_summary_helpers_unit() -> None:
    """Execute Wave 23b pure helpers via Node.js for exact contract and Z0..Z3 rollup checks."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    err_meta = re.search(r"const ERROR_VISUAL_META = \{.*?\n  \};", js, re.DOTALL)
    conc_meta = re.search(r"const CONCURRENCY_VISUAL_META = \{.*?\n  \};", js, re.DOTALL)
    err_vis = re.search(
        r"function classifyEntityErrorVisual\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    conc_vis = re.search(
        r"function classifyEntityConcurrencyVisual\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    scope_match = re.search(
        r"function normalizeAnalysisScope\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    err_sum = re.search(
        r"function collectErrorsMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    conc_sum = re.search(
        r"function collectConcurrencyMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert err_meta is not None, "ERROR_VISUAL_META not found in atlas.js"
    assert conc_meta is not None, "CONCURRENCY_VISUAL_META not found in atlas.js"
    assert err_vis is not None, "classifyEntityErrorVisual not found in atlas.js"
    assert conc_vis is not None, "classifyEntityConcurrencyVisual not found in atlas.js"
    assert scope_match is not None, "normalizeAnalysisScope not found in atlas.js"
    assert err_sum is not None, "collectErrorsMapSummary not found in atlas.js"
    assert conc_sum is not None, "collectConcurrencyMapSummary not found in atlas.js"

    script = (
        err_meta.group(0)
        + "\n"
        + conc_meta.group(0)
        + "\n"
        + err_vis.group(0)
        + "\n"
        + conc_vis.group(0)
        + "\n"
        + scope_match.group(0)
        + "\n"
        + err_sum.group(0)
        + "\n"
        + conc_sum.group(0)
        + """
const assert = require("assert");

// Error visual classification across module/context/function.
const errBroad = classifyEntityErrorVisual(
  { error_summary: { raise_count: 1, catch_count: 2, broad_catch_count: 1 } },
  "module",
  null
);
assert.strictEqual(errBroad.category, "broad_catch");
assert.ok(errBroad.icon && errBroad.icon.length > 0);

const errBoth = classifyEntityErrorVisual(
  { error_summary: { raise_count: 1, catch_count: 1, broad_catch_count: 0 } },
  "module",
  null
);
assert.strictEqual(errBoth.category, "raises_and_catches");

const errNone = classifyEntityErrorVisual({ error_summary: {} }, "module", null);
assert.strictEqual(errNone.category, "none");

const errCtx = classifyEntityErrorVisual(
  { id: "core" },
  "context",
  {
    modules: [
      { context: "core", error_summary: { raise_count: 2, catch_count: 0, broad_catch_count: 0 } },
      { context: "core", error_summary: { raise_count: 0, catch_count: 1, broad_catch_count: 1 } },
    ],
  }
);
assert.strictEqual(errCtx.category, "broad_catch");

// Concurrency visual classification across module/context.
const cShared = classifyEntityConcurrencyVisual(
  { concurrency_summary: { has_shared_mutable_state: true, has_threads: true } },
  "module",
  null
);
assert.strictEqual(cShared.category, "shared_state");
assert.ok(cShared.icon && cShared.icon.length > 0);

const cAsync = classifyEntityConcurrencyVisual(
  { concurrency_summary: { has_async: true } },
  "module",
  null
);
assert.strictEqual(cAsync.category, "async");

const cNone = classifyEntityConcurrencyVisual({ concurrency_summary: {} }, "module", null);
assert.strictEqual(cNone.category, "none");

const cCtx = classifyEntityConcurrencyVisual(
  { id: "worker" },
  "context",
  {
    modules: [
      { context: "worker", concurrency_summary: { has_locks: true } },
      { context: "worker", concurrency_summary: { has_processes: true } },
    ],
  }
);
assert.strictEqual(cCtx.category, "parallel");

// Summary helpers handle null/legacy snapshots honestly.
const emptyErr = collectErrorsMapSummary(null);
assert.strictEqual(emptyErr.available, false);
assert.deepStrictEqual(emptyErr.byFunction, {});
assert.deepStrictEqual(emptyErr.exceptionHierarchy, {});
assert.deepStrictEqual(emptyErr.broadCatches, []);
assert.deepStrictEqual(emptyErr.unresolvedExternal, []);
assert.strictEqual(emptyErr.summary.broad_catch_count, 0);
assert.ok(emptyErr.caveat.toLowerCase().includes("static analysis"));

const emptyConc = collectConcurrencyMapSummary(null);
assert.strictEqual(emptyConc.available, false);
assert.deepStrictEqual(emptyConc.byModule, {});
assert.strictEqual(emptyConc.summary.total_shared_states, 0);
assert.ok(emptyConc.caveat.toLowerCase().includes("race-free"));
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave23b_css_selectors() -> None:
    """Verify Wave 23b CSS selectors for Errors lens, N10 pane, Concurrency lens, and N11 pane."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".errors-caveat-banner",
        ".errors-summary-pills",
        ".errors-filters",
        ".errors-table-wrap",
        ".errors-badge-broad",
        ".errors-badge-ast",
        ".errors-badge-doc",
        ".concurrency-caveat-banner",
        ".concurrency-summary-pills",
        ".concurrency-filters",
        ".concurrency-table-wrap",
        ".concurrency-flag-badge",
        ".concurrency-shared-badge",
        ".insp-error-subsection",
        ".insp-conc-subsection",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 23b CSS selector: {sel}"


def test_wave24a_css_mode_bar_wrap_and_selectors() -> None:
    """Verify `.investigate-mode-bar` wraps cleanly and Wave 24a CSS selectors exist."""
    css = _read_asset(CSS_PATH)

    mode_bar_match = re.search(r"\.investigate-mode-bar\s*\{[^}]*\}", css)
    assert mode_bar_match is not None
    block = mode_bar_match.group(0)
    assert "flex-wrap: wrap;" in block
    assert "flex-shrink: 1;" in block
    assert "max-width: 100%;" in block

    required_selectors = (
        ".ownership-caveat-banner",
        ".ownership-summary-pills",
        ".ownership-maintainers-card",
        ".ownership-filters",
        ".ownership-table-wrap",
        ".ownership-badge-declared",
        ".ownership-badge-undeclared",
        ".insp-ownership-subsection",
        ".duplication-caveat-banner",
        ".duplication-thresholds-info",
        ".duplication-summary-pills",
        ".duplication-filters",
        ".duplication-table-wrap",
        ".duplication-kind-badge",
        ".duplication-tag-badge",
        ".duplication-compare-card",
        ".duplication-compare-grid",
        ".duplication-code-pre",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 24a CSS selector: {sel}"


def test_wave24a_template_ownership_and_duplication_hooks() -> None:
    """Confirm Wave 24a HTML hooks for Ownership lens, N9 pane, N12 pane, and Glossary."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        '<option value="ownership">Ownership</option>',
        'data-mode="ownership"',
        'data-mode="duplication"',
        'id="inv-pane-ownership"',
        'id="ownership-caveat-banner"',
        'id="ownership-summary-pills"',
        'id="ownership-maintainers-card"',
        'id="ownership-maintainers-list"',
        'id="ownership-period-select"',
        'value="recent_20"',
        'value="recent_90d"',
        'id="ownership-filter-select"',
        'id="ownership-search-input"',
        'id="ownership-table"',
        'id="ownership-tbody"',
        "Entity (Module / Context)",
        "Declared Owner",
        "Historical Authorship (Period &amp; Denominator)",
        "Last Author",
        "Caveats",
        'id="inv-pane-duplication"',
        'id="duplication-caveat-banner"',
        'id="duplication-thresholds-info"',
        'id="duplication-summary-pills"',
        'id="duplication-kind-select"',
        'value="renamed_identifiers"',
        'value="structural_approx"',
        'id="chk-dup-hide-generated"',
        'id="chk-dup-hide-test"',
        'id="chk-dup-hide-adapter"',
        'id="duplication-excluded-summary"',
        'id="duplication-groups-table"',
        'id="duplication-groups-tbody"',
        'id="duplication-compare-card"',
        'id="dup-occ-select-a"',
        'id="dup-occ-select-b"',
        'id="dup-code-left"',
        'id="dup-code-right"',
        "Declared Ownership vs Authorship",
        "Structural Clones / Duplication",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 24a template hook: {token}"


def test_wave24a_js_contracts_and_zero_innerhtml() -> None:
    """Verify Wave 24a JS helpers, lens hooks, panes, inspector section, and safe DOM rules."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const OWNERSHIP_VISUAL_META =",
        "function classifyEntityOwnershipVisual(",
        "function formatAuthorshipWindowSummary(",
        "function collectOwnershipMapSummary(",
        "function collectDuplicationMapSummary(",
        "function renderOwnershipInspectorSection(",
        "function renderOwnershipPane(",
        "function renderDuplicationCompareViewer(",
        "function renderDuplicationPane(",
        'lens === "ownership"',
        'next === "ownership"',
        'next === "duplication"',
        "ownership_map",
        "duplication_map",
        "authorship_all",
        "authorship_recent_20",
        "authorship_recent_90d",
        "package_maintainers",
        "approx_similarity_threshold",
        "min_ast_nodes",
        "Ownership (N9)",
        "Recent Historical Authors",
        "[OWNED]",
        "[UNDECLARED]",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 24a JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave24a_js_ownership_and_duplication_helpers_unit() -> None:
    """Execute Wave 24a pure helpers via Node.js verifying exact contract keys and fallbacks."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    own_meta = re.search(r"const OWNERSHIP_VISUAL_META = \{.*?\n  \};", js, re.DOTALL)
    own_vis = re.search(
        r"function classifyEntityOwnershipVisual\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    auth_fmt = re.search(
        r"function formatAuthorshipWindowSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    own_sum = re.search(
        r"function collectOwnershipMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    dup_sum = re.search(
        r"function collectDuplicationMapSummary\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert own_meta is not None
    assert own_vis is not None
    assert auth_fmt is not None
    assert own_sum is not None
    assert dup_sum is not None

    script = (
        own_meta.group(0)
        + "\n"
        + own_vis.group(0)
        + "\n"
        + auth_fmt.group(0)
        + "\n"
        + own_sum.group(0)
        + "\n"
        + dup_sum.group(0)
        + """
const assert = require("assert");

const declared = classifyEntityOwnershipVisual(
  { ownership: { has_declared_owner: true, declared_owners: ["@team-core"] } },
  "module",
  null
);
assert.strictEqual(declared.category, "declared");
assert.strictEqual(declared.icon, "[OWNED]");
assert.strictEqual(declared.borderStyle, "solid");

const undeclared = classifyEntityOwnershipVisual(
  { ownership: { has_declared_owner: false, declared_owners: [] } },
  "module",
  null
);
assert.strictEqual(undeclared.category, "undeclared");
assert.strictEqual(undeclared.icon, "[UNDECLARED]");
assert.strictEqual(undeclared.borderStyle, "dashed");

const fallbackCtx = classifyEntityOwnershipVisual(
  { id: "billing" },
  "context",
  {
    ownership_map: {
      by_context: {
        billing: { has_declared_owner: true, declared_owners: ["@billing-owners"] },
      },
    },
  }
);
assert.strictEqual(fallbackCtx.category, "declared");

const win = formatAuthorshipWindowSummary({
  period_label: "recent_20",
  denominator: 10,
  top_author: "Alice",
  top_share_pct: 60,
  authors: [{ author: "Alice", commits: 6, share_pct: 60, is_bot: false }],
});
assert.strictEqual(win.text, "Alice: 6/10 (60%) · recent_20");
assert.strictEqual(win.denominator, 10);

const emptyOwn = collectOwnershipMapSummary(null);
assert.strictEqual(emptyOwn.available, false);
assert.strictEqual(emptyOwn.summary.total_modules, 0);
assert.ok(emptyOwn.caveat.includes("NOT declared ownership"));

const emptyDup = collectDuplicationMapSummary(null);
assert.strictEqual(emptyDup.available, false);
assert.strictEqual(emptyDup.summary.total_groups, 0);
assert.strictEqual(emptyDup.thresholds.min_lines, 6);
assert.ok(emptyDup.caveat.includes("NOT an automatic defect"));

const dupWithData = collectDuplicationMapSummary({
  duplication_map: {
    rules_version: "1.0.0",
    thresholds: { min_lines: 8, min_ast_nodes: 30, approx_similarity_threshold: 0.9 },
    groups: [
      { group_id: "g1", clone_kind: "exact", occurrences: [{}, {}] },
      { group_id: "g2", clone_kind: "renamed_identifiers", occurrences: [{}, {}] },
    ],
  },
});
assert.strictEqual(dupWithData.available, true);
assert.strictEqual(dupWithData.summary.total_groups, 2);
assert.strictEqual(dupWithData.summary.exact_groups, 1);
assert.strictEqual(dupWithData.summary.renamed_groups, 1);
assert.strictEqual(dupWithData.summary.total_occurrences, 4);
assert.strictEqual(dupWithData.thresholds.min_lines, 8);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave24b_template_delivery_and_runtime_hooks() -> None:
    """Confirm Wave 24b HTML hooks for Runtime lens, N14 Delivery, A8 Runtime, and Glossary."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        '<option value="runtime">Runtime Overlay</option>',
        'data-mode="delivery"',
        'data-mode="runtime"',
        'id="inv-pane-delivery"',
        'id="delivery-caveat-banner"',
        'id="delivery-summary-pills"',
        'id="delivery-execution-card"',
        'id="delivery-execution-body"',
        'id="delivery-workflows-container"',
        'id="delivery-stages-container"',
        'id="delivery-artifacts-table"',
        'id="delivery-artifacts-tbody"',
        'id="delivery-targets-table"',
        'id="delivery-targets-tbody"',
        'id="delivery-secrets-table"',
        'id="delivery-secrets-tbody"',
        'id="inv-pane-runtime"',
        'id="runtime-caveat-banner"',
        "Unobserved in a runtime artifact does not mean dead, unused, or safe to remove.",
        'id="runtime-artifact-file-input"',
        'id="btn-clear-runtime-artifact"',
        'id="runtime-upload-status"',
        'id="runtime-provenance-card"',
        'id="runtime-provenance-body"',
        'id="runtime-summary-pills"',
        'id="runtime-status-filter"',
        'value="static_and_observed"',
        'value="static_only_unobserved"',
        'value="observed_only_unmatched"',
        'id="runtime-search-input"',
        'id="runtime-edges-table"',
        'id="runtime-edges-tbody"',
        'id="runtime-modules-table"',
        'id="runtime-modules-tbody"',
        "Delivery Map (Static CI)",
        "Runtime Artifact Overlay",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 24b template hook: {token}"


def test_wave24b_css_selectors() -> None:
    """Verify Wave 24b CSS selectors for Delivery Map and Runtime Artifact Overlay."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".delivery-caveat-banner",
        ".delivery-summary-pills",
        ".delivery-execution-card",
        ".delivery-workflows-container",
        ".delivery-workflow-card",
        ".delivery-job-row",
        ".delivery-needs-badge",
        ".delivery-stages-container",
        ".delivery-stage-card",
        ".delivery-step-item",
        ".delivery-step-cmd",
        ".delivery-table-wrap",
        ".runtime-caveat-banner",
        ".runtime-controls-row",
        ".runtime-provenance-card",
        ".runtime-summary-pills",
        ".runtime-filters",
        ".runtime-table-wrap",
        ".runtime-status-badge",
        ".runtime-status-observed",
        ".runtime-status-unobserved",
        ".runtime-status-unmatched",
        ".runtime-match-badge",
        ".runtime-match-exact",
        ".runtime-match-mismatch",
        ".runtime-match-undeclared",
        ".runtime-match-none",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 24b CSS selector: {sel}"


def test_wave24b_js_contracts_and_zero_unsafe_patterns() -> None:
    """Verify Wave 24b JS helpers, lens/mode wiring, and strict safety invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "const RUNTIME_VISUAL_META =",
        "function reconcileRuntimeArtifactJs(",
        "function getActiveRuntimeOverlay(",
        "function classifyEntityRuntimeVisual(",
        "function collectDeliveryMapSummary(",
        "function renderDeliveryPane(",
        "function renderRuntimePane(",
        "uploadedRuntimeArtifact",
        'lens === "runtime"',
        'next === "delivery"',
        'next === "runtime"',
        "delivery_map",
        "runtime_overlay",
        "[OBS]",
        "[UNOBS]",
        "[DYN-OBS]",
        "new FileReader()",
        "JSON.parse(",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 24b JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js
    expected_valid_lenses = (
        'const validLenses = new Set(["architecture", "diff", "hotspots", '
        '"quality", "adr", "effects", "config"])'
    )
    assert expected_valid_lenses in js


def test_wave24b_js_runtime_reconciliation_and_delivery_helpers() -> None:
    """Execute `reconcileRuntimeArtifactJs` and `collectDeliveryMapSummary` via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    caveat_decl = re.search(r"const DEFAULT_RUNTIME_CAVEAT = .*?;", js)
    rec_fn = re.search(
        r"function reconcileRuntimeArtifactJs\(rawJson, commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    del_fn = re.search(
        r"function collectDeliveryMapSummary\(commit\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert caveat_decl is not None, "DEFAULT_RUNTIME_CAVEAT not found"
    assert rec_fn is not None, "reconcileRuntimeArtifactJs not found"
    assert del_fn is not None, "collectDeliveryMapSummary not found"

    script = (
        caveat_decl.group(0)
        + "\n"
        + rec_fn.group(0)
        + "\n"
        + del_fn.group(0)
        + """
const assert = require("assert");
const commit = {
  sha: "abcdef1234567890",
  modules: [
    { id: "pkg.a", module_name: "pkg.a" },
    { id: "pkg.b", module_name: "pkg.b" },
    { id: "pkg.c", module_name: "pkg.c" },
  ],
  edges: {
    module_edges: [
      { source: "pkg.a", target: "pkg.b", kind: "import" },
      { source: "pkg.b", target: "pkg.c", kind: "import" },
    ],
  },
};

const rec = reconcileRuntimeArtifactJs({
  schema_version: "1.0",
  provenance: {
    source: "pytest-trace",
    commit_sha: "abcdef1",
    collected_at: "2027-01-01T00:00:00Z",
    command_or_env: "pytest -q",
  },
  edges: [
    { source: "pkg.a", target: "pkg.b", observed_count: 5 },
    { source: "pkg.a", target: "pkg.dyn", observed_count: 2 },
  ],
  modules: [{ module: "pkg.a", observed_count: 5 }],
}, commit);

assert.strictEqual(rec.available, true);
assert.strictEqual(rec.commit_match, "exact");
assert.strictEqual(rec.summary.static_edge_count, 2);
assert.strictEqual(rec.summary.static_and_observed_count, 1);
assert.strictEqual(rec.summary.static_only_unobserved_count, 1);
assert.strictEqual(rec.summary.observed_only_count, 1);
assert.ok(rec.edges.some(
  (e) => e.source === "pkg.a" && e.target === "pkg.b"
    && e.status === "static_and_observed" && e.observed_count === 5
));
assert.ok(rec.edges.some(
  (e) => e.source === "pkg.b" && e.target === "pkg.c"
    && e.status === "static_only_unobserved" && e.observed_count === 0
));
assert.ok(rec.edges.some(
  (e) => e.source === "pkg.a" && e.target === "pkg.dyn"
    && e.status === "observed_only_unmatched" && e.observed_count === 2
));

const mismatch = reconcileRuntimeArtifactJs({ provenance: { commit_sha: "9999999" } }, commit);
assert.strictEqual(mismatch.commit_match, "mismatch");

const undeclared = reconcileRuntimeArtifactJs({ provenance: {} }, commit);
assert.strictEqual(undeclared.commit_match, "undeclared");

const emptyDel = collectDeliveryMapSummary(null);
assert.strictEqual(emptyDel.available, false);
assert.strictEqual(emptyDel.executionResults.available, false);
assert.deepStrictEqual(
  emptyDel.stageOrder,
  ["setup", "install", "verify", "test", "build", "package", "publish"]
);
"""
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave25_template_git_graph_timeline_and_single_diff_toggle() -> None:
    """Confirm Wave 25 template uses Git-graph timeline and single Diff toggle."""
    html = _read_asset(TEMPLATE_PATH)

    # Removed legacy controls from timeline strip & transport.
    assert 'id="time-slider"' not in html
    assert 'id="mode-snapshot"' not in html
    assert 'id="mode-diff"' not in html
    assert 'id="btn-return-latest"' not in html
    assert 'id="btn-commits-list"' not in html
    assert 'id="timeline-markers"' not in html

    required_tokens = (
        'id="timeline-graph-shell"',
        'id="btn-timeline-first"',
        'id="timeline-graph-viewport"',
        'id="timeline-graph-svg"',
        'id="btn-timeline-last"',
        'id="timeline-zoom-controls"',
        'id="btn-timeline-zoom-out"',
        'id="btn-timeline-zoom-in"',
        'id="btn-timeline-zoom-reset"',
        'id="timeline-node-tooltip"',
        'id="timeline-controls-row"',
        'id="timeline-transport"',
        'id="btn-prev-commit"',
        'id="btn-next-commit"',
        'id="btn-play-toggle"',
        'id="play-speed-select"',
        'id="timeline-playback-status"',
        'id="commit-sha"',
        'id="commit-hash-popover"',
        'id="btn-diff-toggle"',
        'aria-pressed="false"',
        'id="diff-pickers"',
        'id="diff-card-a"',
        'id="diff-card-b"',
        'id="btn-diff-swap"',
        'id="diff-summary-badge"',
        'id="commits-panel"',
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 25 template hook: {token}"

    # Verify #btn-prev-commit and #btn-next-commit are adjacent inside #timeline-transport.
    transport_match = re.search(
        r'<div[^>]*id="timeline-transport"[^>]*>(.*?)</div>',
        html,
        re.DOTALL,
    )
    assert transport_match is not None
    transport_html = transport_match.group(1)
    assert 'id="btn-return-latest"' not in transport_html
    assert 'id="btn-commits-list"' not in transport_html
    prev_idx = transport_html.index('id="btn-prev-commit"')
    next_idx = transport_html.index('id="btn-next-commit"')
    play_idx = transport_html.index('id="btn-play-toggle"')
    speed_idx = transport_html.index('id="play-speed-select"')
    assert prev_idx < next_idx < play_idx < speed_idx


def test_wave25_js_contracts_and_zero_unsafe_patterns() -> None:
    """Verify Wave 25 JS functions, Home/End keys, and zero unsafe DOM/code execution patterns."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function getCommitIngestionState(",
        "function formatDiffOptionLabel(",
        "function normalizeBranchesForPayload(",
        "function computeGitGraphLayout(",
        "function renderGitGraphTimeline(",
        "function showTimelineNodeTooltip(",
        "function showCommitHashPopover(",
        "function evaluateNextPlaybackStep(",
        "function jumpToBranchEndpoint(",
        "function setTimelineZoom(",
        'e.key === "Home"',
        'e.key === "End"',
        "Delta A → B:",
        "Waiting for commit ",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 25 JS token: {token}"

    assert "time-slider" not in js
    assert "mode-snapshot" not in js
    assert "mode-diff" not in js
    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave25_js_branch_numbering_ingestion_and_graph_layout_unit() -> None:
    """Execute Wave 25 pure JS helpers via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)

    def _extract_fn(signature_prefix: str) -> str:
        match = re.search(
            rf"{re.escape(signature_prefix)}[^\n]*\{{.*?\n  \}}",
            js,
            re.DOTALL,
        )
        assert match is not None, f"Function not found: {signature_prefix}"
        return match.group(0)

    clamp_fn = _extract_fn("function clamp(")
    trunc_fn = _extract_fn("function trunc(")
    ing_fn = _extract_fn("function getCommitIngestionState(")
    diff_lbl_fn = _extract_fn("function formatDiffOptionLabel(")
    norm_fn = _extract_fn("function normalizeBranchesForPayload(")
    layout_fn = _extract_fn("function computeGitGraphLayout(")
    play_fn = _extract_fn("function evaluateNextPlaybackStep(")

    script = "\n".join(
        [
            'const VALID_INGESTION_STATES = new Set(["ready", "queued", "partial", "failed"]);',
            'const TIMELINE_LANE_COLORS = ["#1d4ed8", "#0f766e", "#7c3aed", "#b45309"];',
            clamp_fn,
            trunc_fn,
            ing_fn,
            diff_lbl_fn,
            norm_fn,
            layout_fn,
            play_fn,
            """
const assert = require("assert");

// T25-1: Deterministic branch numbering fallback with timestamp tie-break.
const sampleCommits = [
  {
    index: 0,
    sha: "aaaaaaa1",
    short_sha: "aaaaaaa",
    subject: "init",
    file_ts: 100,
    branches: ["main", "feat/alpha"],
    ingestion_state: "ready",
    parents: [],
  },
  {
    index: 1,
    sha: "bbbbbbb2",
    short_sha: "bbbbbbb",
    subject: "queued work",
    file_ts: 150,
    branches: ["feat/new"],
    ingestion_state: "queued",
    parents: ["aaaaaaa1"],
  },
  {
    index: 2,
    sha: "ccccccc3",
    short_sha: "ccccccc",
    subject: "done",
    file_ts: 200,
    branches: ["feat/new"],
    ingestion_state: "ready",
    parents: ["bbbbbbb2"],
  },
];
const normBranches = normalizeBranchesForPayload({
  branches: [
    { name: "feat/alpha", is_default: false, commit_indices: [0] },
    { name: "main", is_default: true, commit_indices: [0] },
    { name: "feat/new", is_default: false, commit_indices: [0, 1, 2] },
  ],
}, sampleCommits);

assert.strictEqual(normBranches[0].name, "feat/new");
assert.strictEqual(normBranches[0].branch_number, 1);
assert.strictEqual(normBranches[0].branch_code, "#b1");
assert.strictEqual(normBranches[1].name, "main");
assert.strictEqual(normBranches[1].branch_number, 2);
assert.strictEqual(normBranches[1].branch_code, "#b2");
assert.strictEqual(normBranches[2].name, "feat/alpha");
assert.strictEqual(normBranches[2].branch_number, 3);
assert.strictEqual(normBranches[2].branch_code, "#b3");

// T25-2: Ingestion state defaults to ready when absent or invalid.
assert.strictEqual(getCommitIngestionState({}), "ready");
assert.strictEqual(getCommitIngestionState({ ingestion_state: "invalid" }), "ready");
assert.strictEqual(getCommitIngestionState({ ingestion_state: "partial" }), "partial");
assert.strictEqual(getCommitIngestionState({ ingestion_state: "failed" }), "failed");

// T25-4: Commit-first, numbered-branch-second diff option label.
const label = formatDiffOptionLabel(sampleCommits[2], normBranches[0], 3);
assert.strictEqual(label, "ccccccc · #3 · #b1 feat/new · done");

// T25-6/T25-7: Deterministic Git-graph layout.
const layout = computeGitGraphLayout(sampleCommits, normBranches, 1);
assert.strictEqual(layout.nodes.length, 3);
assert.strictEqual(layout.edges.length, 2);
assert.strictEqual(layout.tipFlags.length, 3);
assert.strictEqual(layout.tipFlags[0].label, "#b1 feat/new");

// T25-9: Playback gating pauses on queued/partial and skips failed.
const waitDecision = evaluateNextPlaybackStep([0, 1, 2], 0, sampleCommits);
assert.strictEqual(waitDecision.action, "wait");
assert.ok(waitDecision.message.includes("bbbbbbb"));
assert.ok(waitDecision.message.includes("ETA unknown"));

const mixedCommits = [
  { index: 0, short_sha: "c0", ingestion_state: "ready" },
  { index: 1, short_sha: "c1", ingestion_state: "failed" },
  { index: 2, short_sha: "c2", ingestion_state: "ready" },
];
const skipDecision = evaluateNextPlaybackStep([0, 1, 2], 0, mixedCommits);
assert.strictEqual(skipDecision.action, "advance");
assert.strictEqual(skipDecision.targetPos, 2);
""",
        ]
    )
    result = subprocess.run(
        [node_bin, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_wave26_template_config_content_header_lens_left_and_permanent_inspector() -> None:
    """Verify Wave 26 DOM contract: removals, header order, config strip, menus, dialogs."""
    html = _read_asset(TEMPLATE_PATH)

    # Removed legacy controls (ADR-0022 / SPEC-0022 §3.1)
    for forbidden_id in (
        'id="btn-nav-back"',
        'id="btn-nav-fwd"',
        'id="btn-close-inspector"',
        'id="btn-toggle-inspector"',
    ):
        assert forbidden_id not in html, f"Legacy control must be removed: {forbidden_id}"

    # Required Wave 26 elements (SPEC-0022 §3.2)
    required_tokens = (
        'id="btn-viewer-identity"',
        'id="header-commit-pill"',
        'id="reading-status-btn"',
        'id="cache-status-popover"',
        'id="btn-project-actions-menu"',
        'id="project-actions-popover"',
        'id="btn-tools-menu"',
        'id="tools-popover"',
        'id="btn-exports-menu"',
        'id="exports-popover"',
        'id="btn-atlas-menu"',
        'id="atlas-popover"',
        'id="config-strip"',
        'id="btn-toggle-config-strip"',
        'id="config-collapsed-summary"',
        'id="content-stage"',
        'id="content-view-header"',
        'id="lens-label-trigger"',
        'id="lens-guide-popover"',
        'id="inspector-resizer"',
        '<dialog id="static-mode-dialog"',
        'data-config-group="object"',
        'data-config-group="time"',
        'data-config-group="question"',
        'data-config-group="scale"',
        'data-config-group="status"',
        "atl serve",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 26 token: {token}"

    # Strict ordered identity inside Object group: Project -> Commit -> Branch
    proj_idx = html.index('id="atlas-title"')
    commit_idx = html.index('id="header-commit-pill"')
    branch_idx = html.index('id="branch-select"')
    assert proj_idx < commit_idx < branch_idx, "Header must order Project -> Commit -> Branch"

    # Config strip precedes Content stage
    assert html.index('id="config-strip"') < html.index('id="content-stage"')
    assert html.index('id="content-stage"') < html.index('id="content-view-header"')

    # Lens + Guide placed on LEFT of .axis-bar before main .tablist
    lens_idx = html.index('id="lens-select"')
    guide_idx = html.index('id="lens-label-trigger"')
    tablist_idx = html.index('role="tablist"')
    assert guide_idx < lens_idx < tablist_idx, "Lens trigger and select must be left of .tablist"

    # Native dialog accessibility rule
    assert 'role="dialog"' not in html
    assert "aria-modal" not in html


def test_wave26_js_project_home_lens_guide_and_security_invariants() -> None:
    """Verify Wave 26 JS functions, Project Home README contract, and hard invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function isProjectDocAvailable(",
        "function renderLensGuideTable(",
        "function renderCacheStatusPopover(",
        "function openStaticModeDialog(",
        "function syncWave26Chrome(",
        "function initWave26Chrome(",
        "function renderProjectDocPreviewPanel(",
        "function renderProjectHomeInspector(",
        "No README.md found in this commit.",
        "Document body unavailable in this cached snapshot.",
        "CONTEXT-MAP.md",
        "docs/GLOSSARY.md",
        "Open Z0 Territories",
        "Explore Hotspots",
        "Inspect Delivery Map",
        "Open Quick Search",
        "LENS_GUIDE_ROWS",
        "Showing first ",
        "cache_sha",
        "active_sha",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 26 JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js

    node_bin = shutil.which("node")
    if node_bin is not None:
        fn_match = re.search(
            r"function isProjectDocAvailable\(entry\)\s*\{[^}]*\}",
            js,
        )
        assert fn_match is not None
        script = (
            fn_match.group(0)
            + """
const assert = require("assert");
assert.strictEqual(isProjectDocAvailable({ status: "available", body: "# Hi" }), true);
assert.strictEqual(isProjectDocAvailable({ status: "present", body: "# Hi" }), true);
assert.strictEqual(isProjectDocAvailable({ status: "absent", body: "" }), false);
assert.strictEqual(isProjectDocAvailable(null), false);
assert.strictEqual(isProjectDocAvailable(undefined), false);
"""
        )
        res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
        assert res.returncode == 0, res.stderr or res.stdout


def test_wave26_css_config_content_stage_and_permanent_inspector_styles() -> None:
    """Verify Wave 26 CSS selectors and permanent inspector visibility rule."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".btn-viewer-identity",
        ".config-strip",
        ".config-collapsed-summary",
        ".config-group-object",
        ".config-group-time",
        ".config-group-question",
        ".config-group-scale",
        ".config-group-status",
        ".content-stage",
        ".content-view-header",
        ".lens-controls-left",
        ".lens-guide-popover",
        ".cache-status-popover",
        ".project-home",
        ".ph-doc-preview",
        ".static-mode-dialog",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 26 CSS selector: {sel}"


def test_wave27_template_lens_labels_filter_ref_and_settings_table() -> None:
    """Verify Wave 27 template renames Hotspots lens, Filter by Ref, and Settings table."""
    html = _read_asset(TEMPLATE_PATH)

    assert '<option value="hotspots">Hotspots</option>' in html
    assert '<option value="hotspots">Hotspots &amp; Dormancy</option>' not in html
    assert "Hotspots &amp; Operational Dormancy Map" in html
    assert 'id="adr-select-label" hidden>Filter by Ref</label>' in html
    assert 'id="config-settings-table"' in html
    assert 'id="config-settings-tbody"' in html
    assert 'id="config-settings-count-pill"' in html
    assert 'id="config-scope-summary"' in html


def test_wave27_js_lens_truth_ref_evidences_and_natural_levels() -> None:
    """Verify Wave 27 JS contracts, zero-CC guard, natural levels, and hard invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function classifyHotspotBand(",
        "function normalizeAnalysisScope(",
        "function formatAnalysisScopeText(",
        "function renderRefEvidencesSection(",
        (
            "Base structural lens · Zones from declared ZonePolicy / architecture rules "
            "(undeclared contexts remain Undeclared; names never infer layers)"
        ),
        "No comparison base (root commit)",
        "Base: parent[0]",
        "zero_cc_or_low_mass",
        "Hotspot Score =",
        "Min-mass rule: LOC >= 10, Max CC >= 1",
        "Complete: mapped tests > 0 AND docstring coverage >= 80%",
        "N/A (Stub / Generated)",
        "Insufficient mass (< 2 populated modules)",
        "Document body unavailable in this cached snapshot",
        "0 known effects collected across",
        "definition_stub",
        "Natural level:",
        "modules analyzed",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 27 JS token: {token}"

    assert "Cohesion 100%" not in js
    assert "Stable Healthy" not in js
    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave27_js_classify_hotspot_band_unit() -> None:
    """Verify `classifyHotspotBand` via Node.js: zero-CC and low-mass never return critical."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    clamp_fn = re.search(r"function clamp\([^)]*\)\s*\{.*?\n  \}", js, re.DOTALL)
    band_fn = re.search(r"function classifyHotspotBand\([^)]*\)\s*\{.*?\n  \}", js, re.DOTALL)
    assert clamp_fn is not None, "clamp not found in atlas.js"
    assert band_fn is not None, "classifyHotspotBand not found in atlas.js"

    script = (
        clamp_fn.group(0)
        + "\n"
        + band_fn.group(0)
        + """
const assert = require("assert");
// Stub with zero CC and low LOC: never critical.
assert.strictEqual(classifyHotspotBand(2, 0, 3, true), "zero_cc_or_low_mass");
assert.notStrictEqual(classifyHotspotBand(2, 0, 3, true), "critical");

// Non-stub with zero CC and sufficient LOC: never critical.
assert.strictEqual(classifyHotspotBand(2, 0, 50, false), "zero_cc_or_low_mass");
assert.notStrictEqual(classifyHotspotBand(2, 0, 50, false), "critical");

// High churn with zero CC: never critical.
assert.strictEqual(classifyHotspotBand(25, 0, 40, false, 100), "zero_cc_or_low_mass");

// Low LOC (< 10) with positive CC: guarded as zero_cc_or_low_mass.
assert.strictEqual(classifyHotspotBand(10, 5, 9, false, 50), "zero_cc_or_low_mass");

// Stub with positive CC and LOC >= 10: guarded as zero_cc_or_low_mass.
assert.strictEqual(classifyHotspotBand(10, 5, 50, true, 50), "zero_cc_or_low_mass");

// Populated non-stub meeting min-mass guard scales into cool/warm/hot/critical.
assert.strictEqual(classifyHotspotBand(1, 1, 50, false, 100), "cool");
assert.strictEqual(classifyHotspotBand(4, 10, 50, false, 100), "warm");
assert.strictEqual(classifyHotspotBand(6, 10, 50, false, 100), "hot");
assert.strictEqual(classifyHotspotBand(10, 10, 100, false, 100), "critical");
"""
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave27_css_status_wrapping_and_ref_evidence_styles() -> None:
    """Verify Wave 27 CSS selectors for status wrapping, ref evidences, and definition stubs."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".config-group-status .config-group-body",
        ".ref-evidence-list",
        ".ref-evidence-card",
        ".ref-evidence-excerpt",
        ".config-role-definition-stub",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 27 CSS selector: {sel}"


def test_wave28_template_reorganized_modal_and_multiphase_progress_hooks() -> None:
    """Confirm Wave 28 template hooks for 4-section repertoire modal and multiphase progress."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="project-card-search"',
        'id="project-sort-select"',
        'id="btn-rescan-projects"',
        'id="repertoire-continue-section"',
        'id="repertoire-continue-list"',
        '<details id="repertoire-discovered-details"',
        'id="repertoire-discovered-summary"',
        'id="repertoire-discovered-list"',
        'id="repertoire-remote-section"',
        'id="repertoire-remote-list"',
        'id="repertoire-add-section"',
        'id="repertoire-add-form"',
        'id="repertoire-git-form"',
        'id="repertoire-workspace-form"',
        'id="atlas-loading-current-item"',
        'id="atlas-loading-eta"',
        'id="atlas-loading-errors-details"',
        'id="atlas-loading-skipped-details"',
        'id="staged-banner-stages"',
        'id="staged-banner-current-item"',
        'id="staged-banner-eta"',
        'id="staged-banner-errors-details"',
        'id="staged-banner-skipped-details"',
        'id="provisional-metrics-badge"',
        "Provisional metrics — historical backfill in progress",
        "Discovered locally (0)",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 28 template hook: {token}"


def test_wave28_js_contracts_and_hard_invariants() -> None:
    """Verify Wave 28 JS helpers, endpoints, overflow scopes, and zero unsafe DOM APIs."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function formatCacheSize(",
        "function renderMultiphaseStages(",
        "function renderProgressDisclosure(",
        "function updateProvisionalMetricsBadge(",
        "function prioritizeWorkspaceCommit(",
        "delete_cache: purgeCache",
        "/prioritize",
        "Remove from list",
        "Remove list & cache",
        "ETA unknown",
        "Provisional metrics — historical backfill in progress",
        "parent_dir",
        "cache_state",
        "last_checked_at",
        "last_error",
        "payload_size_bytes",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 28 JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave28_js_format_cache_size_unit() -> None:
    """Execute `formatCacheSize` via Node.js confirming honest size labels and no 0.0 MB."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function formatCacheSize\(bytes,\s*isCached\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "formatCacheSize not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
assert.strictEqual(formatCacheSize(0, false), "Not built");
assert.strictEqual(formatCacheSize(0, true), "Metadata missing");
assert.strictEqual(formatCacheSize(null, false), "Not built");
assert.strictEqual(formatCacheSize(null, true), "Metadata missing");
assert.strictEqual(formatCacheSize(512, true), "512 B");
assert.strictEqual(formatCacheSize(1536, true), "1.5 KB");
assert.strictEqual(formatCacheSize(2 * 1024 * 1024, true), "2.0 MB");
assert.notStrictEqual(formatCacheSize(0, false), "0.0 MB");
assert.notStrictEqual(formatCacheSize(0, true), "0.0 MB");
assert.notStrictEqual(formatCacheSize(null, true), "0.0 MB");
"""
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave28_css_repertoire_sections_and_progress_styles() -> None:
    """Verify Wave 28 CSS rules for repertoire sections, overflow menu, and stage progress."""
    css = _read_asset(CSS_PATH)

    required_selectors = (
        ".repertoire-sections-scroll",
        ".repertoire-section",
        ".repertoire-row",
        ".repertoire-overflow-menu",
        ".staged-banner-stages",
        ".progress-stage-row",
        ".progress-disclosure",
        ".provisional-metrics-badge",
    )
    for sel in required_selectors:
        assert sel in css, f"Missing required Wave 28 CSS selector: {sel}"


def test_wave29_template_and_css_selection_clear_direction_and_truncation() -> None:
    """Confirm Wave 29 template and CSS hooks for expandable commit subject and direction copy."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)

    assert 'id="commit-subject" role="button" tabindex="0" aria-expanded="false"' in html
    assert "Arrow A → B means A depends on B" in html
    assert "Dependents reach selected" in html
    assert "Dependencies are relied on by selected" in html
    assert "upstream dependents" not in html.lower()
    assert "downstream dependencies" not in html.lower()

    assert ".commit-subject.is-expanded" in css
    assert "white-space: normal;" in css


def test_wave29_js_selection_clear_gestures_and_direction_terminology() -> None:
    """Verify Wave 29 clearSelectionAndBlastRadius wiring, labels, tooltips, and invariants."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function clearSelectionAndBlastRadius(",
        "function formatMetricWithDenominator(",
        "clearSelectionAndBlastRadius();",
        "evt.target === cyInstance",
        'document.querySelector("dialog[open]")',
        ":popover-open",
        '["upstream", "Dependents (↑)"]',
        '["downstream", "Dependencies (↓)"]',
        "Dependents (↑) — Entities that import/reach selected",
        "Dependencies (↓) — Entities that selected imports/relies on",
        (
            "Arrow A → B means A depends on B · "
            "↑ Dependents reach selected · "
            "↓ Dependencies are relied on by selected"
        ),
        'commitSubjectEl.classList.toggle("is-expanded")',
        'commitSubjectEl.setAttribute("aria-expanded", String(expanded))',
        "baseSel.title =",
        "targetSel.title =",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 29 JS token: {token}"

    assert "Upstream ↑" not in js
    assert "Downstream ↓" not in js
    assert "Upstream Dependents (↑)" not in js
    assert "Downstream Dependencies (↓)" not in js
    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave29_js_format_metric_with_denominator_unit() -> None:
    """Execute `formatMetricWithDenominator` via Node.js verifying zero/low-mass honesty."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    fn_match = re.search(
        r"function formatMetricWithDenominator\(numerator,\s*denominator,\s*"
        r"unitLabel,\s*minMass\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert fn_match is not None, "formatMetricWithDenominator not found in atlas.js"

    script = (
        fn_match.group(0)
        + """
const assert = require("assert");
assert.strictEqual(formatMetricWithDenominator(0, 0, "files"), "No denominator (0)");
assert.strictEqual(formatMetricWithDenominator(5, 0, "modules", 2), "No denominator (0)");
assert.strictEqual(formatMetricWithDenominator(1, -3, "files"), "No denominator (0)");
assert.strictEqual(formatMetricWithDenominator(1, 1, "modules", 2), "Insufficient mass (< 2)");
assert.strictEqual(formatMetricWithDenominator(3, 4, "files"), "75% (3/4 files)");
assert.strictEqual(formatMetricWithDenominator(2, 2, "", 2), "100% (2/2)");
assert.strictEqual(formatMetricWithDenominator(1, 4, "modules", 2), "25% (1/4 modules)");
"""
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave30_template_css_and_js_hooks() -> None:
    """Confirm Wave 30 template, CSS, and JS hooks for overlay, SSOT, and hotspots."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    assert 'id="atlas-loading-prev-project"' in html
    assert ".atlas-loading-prev-project" in css

    required_js_tokens = (
        "DEFAULT_QUALITY_RULES",
        "function getQualityRules(",
        "function getModuleCoveragePct(",
        "function getCoverageSourceLabel(",
        "function getHotspotChurnValue(",
        "function getHotspotMaxCc(",
        "function computeHotspotScore(",
        "function formatMaxCcOwner(",
        "function updateLoadingPrevProject(",
        "function resetMonotonicProgress(",
        "Loading ${nextName}...",
        "Provisional (",
        "Score = Recent Churn (20 commits) \u00d7 Max CC",
        "Last 20 commits",
        "All-time churn fallback (recent_churn_20 unavailable)",
        "stageMaxProgress",
        "maxProgressPct",
        "maxProgressCurrent",
        "previous_project",
    )
    for token in required_js_tokens:
        assert token in js, f"Missing required Wave 30 JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave30_coverage_ssot_contract() -> None:
    """Verify `atlas.js` DEFAULT_QUALITY_RULES matches `coverage.py` SSOT constants."""
    import importlib

    js = _read_asset(JS_PATH)
    assert 'coverage_field: "coverage_pct"' in js
    assert "docstring_threshold: 0.8" in js
    assert "coverage_threshold_pct: 80.0" in js

    coverage_mod = importlib.import_module("atl.atlas_synthesis.domain.coverage")
    doc_threshold = getattr(coverage_mod, "QUALITY_DOCSTRING_THRESHOLD", None)
    cov_threshold_pct = getattr(coverage_mod, "QUALITY_COVERAGE_THRESHOLD_PCT", None)
    if doc_threshold is None or cov_threshold_pct is None:
        pytest.skip("Backend QUALITY_DOCSTRING_THRESHOLD not yet merged into this worktree")

    doc_match = re.search(r"docstring_threshold:\s*([0-9.]+)", js)
    cov_match = re.search(r"coverage_threshold_pct:\s*([0-9.]+)", js)
    assert doc_match is not None
    assert cov_match is not None
    assert float(doc_match.group(1)) == float(doc_threshold)
    assert float(cov_match.group(1)) == float(cov_threshold_pct)


def test_wave30_js_hotspots_context_max_cc_and_recent_churn_unit() -> None:
    """Execute Wave 30 Hotspot helpers via Node.js verifying true Max CC and recent_churn_20."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    churn_fn = re.search(r"function getHotspotChurnValue\(entity\)\s*\{.*?\n  \}", js, re.DOTALL)
    maxcc_fn = re.search(r"function getHotspotMaxCc\(entity,\s*kind\)\s*\{.*?\n  \}", js, re.DOTALL)
    score_fn = re.search(
        r"function computeHotspotScore\(entity,\s*kind\)\s*\{.*?\n  \}", js, re.DOTALL
    )
    owner_fn = re.search(r"function formatMaxCcOwner\(owner\)\s*\{.*?\n  \}", js, re.DOTALL)
    assert churn_fn is not None
    assert maxcc_fn is not None
    assert score_fn is not None
    assert owner_fn is not None

    script = "\n".join(
        [
            churn_fn.group(0),
            maxcc_fn.group(0),
            score_fn.group(0),
            owner_fn.group(0),
            """
const assert = require("assert");

// Context must use complexity_max (never complexity_sum) and recent_churn_20.
const ctx = {
  id: "core",
  complexity_max: 9,
  complexity_sum: 42,
  recent_churn_20: 4,
  churn: 15,
  max_cc_owner: {
    module: "atl.core.engine",
    symbol: "run_cycle",
    file: "src/atl/core/engine.py",
    line: 88,
    cc: 9,
  },
};
const ctxScore = computeHotspotScore(ctx, "context");
assert.strictEqual(ctxScore.maxCc, 9);
assert.notStrictEqual(ctxScore.maxCc, 42);
assert.strictEqual(ctxScore.churn, 4);
assert.strictEqual(ctxScore.score, 36);
assert.strictEqual(ctxScore.isFallback, false);
assert.strictEqual(ctxScore.windowLabel, "Last 20 commits");

// Fallback when recent_churn_20 is undefined uses all-time churn explicitly.
const fallbackCtx = {
  id: "legacy",
  complexity_max: 7,
  complexity_sum: 30,
  churn: 10,
};
const fbScore = computeHotspotScore(fallbackCtx, "context");
assert.strictEqual(fbScore.maxCc, 7);
assert.strictEqual(fbScore.churn, 10);
assert.strictEqual(fbScore.score, 70);
assert.strictEqual(fbScore.isFallback, true);
assert.ok(fbScore.windowLabel.includes("fallback"));

// Missing max_cc_owner returns empty string; valid owner formats symbol, file:line, CC.
assert.strictEqual(formatMaxCcOwner(null), "");
assert.strictEqual(
  formatMaxCcOwner(ctx.max_cc_owner),
  "run_cycle · src/atl/core/engine.py:88 · CC 9"
);
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave30_effective_contexts_excludes_hidden_assets_max_cc_node() -> None:
    """Verify getEffectiveContexts filters complexity_max and max_cc_owner for visible modules."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    pick_fn = re.search(
        r"function pickMaxCcOwnerCandidate\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    eff_fn = re.search(
        r"function getEffectiveContexts\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert pick_fn is not None, "pickMaxCcOwnerCandidate not found"
    assert eff_fn is not None, "getEffectiveContexts not found"

    script = "\n".join(
        [
            "const state = { includeGenerated: false };",
            "const normCtx = (s) => String(s || '').replace(/^ctx:/, '');",
            "const getVisibleModules = (c) => (c.modules || []).filter("
            "(m) => state.includeGenerated || !m.is_generated);",
            pick_fn.group(0),
            eff_fn.group(0),
            """
const assert = require("assert");
const jsOwner = {
  module: "atlas.js",
  symbol: "buildCytoscapeElements",
  file: "atlas.js",
  line: 6799,
  cc: 327,
};
const commit = {
  contexts: [
    {
      id: "ctx:publishing",
      loc: 22764,
      files: 18,
      populated_files: 14,
      complexity_sum: 626,
      complexity_max: 327,
      max_cc_owner: jsOwner,
    },
  ],
  modules: [
    {
      id: "mod:py1",
      context: "ctx:publishing",
      loc: 100,
      is_populated: true,
      is_generated: false,
      complexity_sum: 18,
      complexity_max: 7,
      max_cc_owner: { module: "mod:py1", symbol: "render", file: "render.py", line: 12, cc: 7 },
    },
    {
      id: "mod:js1",
      context: "ctx:publishing",
      loc: 20000,
      is_populated: true,
      is_generated: true,
      complexity_sum: 327,
      complexity_max: 327,
      max_cc_owner: jsOwner,
    },
  ],
};
const filtered = getEffectiveContexts(commit);
assert.strictEqual(filtered[0].complexity_sum, 18);
assert.strictEqual(filtered[0].complexity_max, 7);
assert.strictEqual(filtered[0].max_cc_owner.symbol, "render");
state.includeGenerated = true;
const unfiltered = getEffectiveContexts(commit);
assert.strictEqual(unfiltered[0].complexity_max, 327);
assert.strictEqual(unfiltered[0].max_cc_owner.symbol, "buildCytoscapeElements");
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave30b_template_backfill_strip_and_timeline_legend() -> None:
    """Confirm Wave 30b non-blocking backfill status strip and timeline state legend hooks."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    strip_match = re.search(r'<div[^>]*id="backfill-status-strip"[^>]*>', html)
    assert strip_match is not None
    strip_tag = strip_match.group(0)
    assert "hidden" in strip_tag
    assert 'role="status"' in strip_tag
    assert 'aria-live="polite"' in strip_tag

    for required_id in (
        'id="backfill-project-label"',
        'id="backfill-branch-label"',
        'id="backfill-target-sha"',
        'id="backfill-counter"',
        'id="backfill-current-item"',
        'id="backfill-elapsed"',
        'id="backfill-eta"',
        'id="backfill-cache-hits"',
        'id="backfill-provisional-pill"',
        'id="backfill-wait-notice"',
        'id="timeline-state-legend"',
    ):
        assert required_id in html, f"Missing Wave 30b template hook: {required_id}"

    assert ".backfill-status-strip" in css
    assert ".backfill-status-strip[hidden]" in css
    assert "contain: layout style;" in css
    assert ".atlas-loading-overlay.is-switching-project" in css
    assert ".timeline-state-legend" in css

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js
    assert "SCX" not in html.upper()
    assert "SCX" not in css.upper()
    assert "SCX" not in js.upper()


def test_wave30b_js_eta_provisional_and_generation_guard_helpers() -> None:
    """Execute Wave 30b pure helpers via Node.js to verify honest ETA and stale guards."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    eta_fn = re.search(
        r"function formatEtaSeconds\(etaSeconds\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    prov_fn = re.search(
        r"function formatProvisionalHistoricalSuffix\(rawPayload\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    gen_fn = re.search(
        r"function shouldAcceptPayloadGeneration\([^)]*\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert eta_fn is not None, "formatEtaSeconds not found in atlas.js"
    assert prov_fn is not None, "formatProvisionalHistoricalSuffix not found in atlas.js"
    assert gen_fn is not None, "shouldAcceptPayloadGeneration not found in atlas.js"

    script = "\n".join(
        [
            eta_fn.group(0),
            prov_fn.group(0),
            gen_fn.group(0),
            """
const assert = require("assert");
// Honest ETA: never invent a value when missing or invalid.
assert.strictEqual(formatEtaSeconds(null), "ETA: measuring...");
assert.strictEqual(formatEtaSeconds(undefined), "ETA: measuring...");
assert.strictEqual(formatEtaSeconds(NaN), "ETA: measuring...");
assert.strictEqual(formatEtaSeconds(-1), "ETA: measuring...");
assert.strictEqual(formatEtaSeconds(false), "ETA: measuring...");
assert.strictEqual(formatEtaSeconds(42), "ETA: 42s");
assert.strictEqual(formatEtaSeconds(125), "ETA: 2m 5s");
assert.strictEqual(formatEtaSeconds(3660), "ETA: 1h 1m");

// Provisional historical metric suffix.
assert.strictEqual(
  formatProvisionalHistoricalSuffix({
    provisional_metrics: true,
    ingestion_summary: { ready_commits: 1, known_commits: 456 },
  }),
  "Provisional (1/456 commits)"
);
assert.strictEqual(
  formatProvisionalHistoricalSuffix({
    provisional_metrics: false,
    ingestion_summary: { ready_commits: 456, known_commits: 456 },
  }),
  ""
);
assert.strictEqual(
  formatProvisionalHistoricalSuffix({
    provisional_metrics: true,
    commits: [
      { ingestion_state: "ready" },
      { ingestion_state: "queued" },
      { ingestion_state: "partial" },
    ],
  }),
  "Provisional (1/3 commits)"
);

// Stale-slug and non-monotonic generation guards.
assert.strictEqual(shouldAcceptPayloadGeneration("repo-a", 1, "repo-a", 2), true);
assert.strictEqual(shouldAcceptPayloadGeneration("repo-a", 2, "repo-a", 2), false);
assert.strictEqual(shouldAcceptPayloadGeneration("repo-a", 3, "repo-a", 2), false);
assert.strictEqual(shouldAcceptPayloadGeneration("repo-a", 1, "repo-b", 5), false);
assert.strictEqual(shouldAcceptPayloadGeneration("", 0, "repo-a", 1), false);
assert.strictEqual(shouldAcceptPayloadGeneration("repo-a", 0, "repo-a", 0), false);
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave31_template_hover_engine_and_wcag_1_4_13_ids() -> None:
    """Verify Wave 31 required DOM IDs and removal of legacy #btn-lens-guide."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="atlas-hover-card"',
        'role="tooltip"',
        'id="lens-label-trigger"',
        'aria-controls="lens-guide-popover"',
        'id="lens-guide-popover"',
        'id="lens-guide-active-summary"',
        'id="lens-guide-options"',
        'id="lens-preview-badge"',
        'id="config-preview-popover"',
        'id="config-preview-grid"',
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 31 template token: {token}"

    assert 'id="btn-lens-guide"' not in html
    assert "Guide ?" not in html


def test_wave31_css_hover_engine_and_zero_legacy_lens_guide_btn() -> None:
    """Verify Wave 31 CSS selectors and removal of .btn-lens-guide."""
    css = _read_asset(CSS_PATH)

    for sel in (
        ".atlas-hover-card",
        ".lens-label-trigger",
        ".lens-preview-badge",
        ".lens-guide-active-summary",
        ".lens-guide-options",
        ".lens-guide-option-row",
        ".config-preview-popover",
        ".config-preview-grid",
    ):
        assert sel in css, f"Missing required Wave 31 CSS selector: {sel}"

    assert ".btn-lens-guide" not in css


def test_wave31_js_hover_timings_contracts_and_controller_unit() -> None:
    """Verify Wave 31 timing constants, invariants, and execute createHoverIntentController."""
    js = _read_asset(JS_PATH)

    for token in (
        "const HOVER_TIMINGS = Object.freeze({",
        "relationMs: 0",
        "cardMs: 150",
        "menuMs: 300",
        "lensPreviewMs: 400",
        "exitGraceMs: 200",
        "function createHoverIntentController(",
        "function buildGraphAdjacencyIndex(",
        "function applyCanvasNodeHoverHighlight(",
        "function applyCanvasEdgeHoverHighlight(",
        "function activateLensPreview(",
        "function revertLensPreview(",
        "function renderConfigPreviewPopover(",
        "function cancelAllHoverPreviews(",
        "function dismissTopHoverSurface(",
        "function initWave31HoverEngine(",
    ):
        assert token in js, f"Missing required Wave 31 JS token: {token}"

    assert "btn-lens-guide" not in js
    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js

    node_bin = shutil.which("node")
    if node_bin is None:
        return

    timings_match = re.search(
        r"const HOVER_TIMINGS = Object\.freeze\(\{[\s\S]*?\}\);",
        js,
    )
    ctrl_match = re.search(
        r"function createHoverIntentController\(options\) \{[\s\S]*?\n  \}",
        js,
    )
    assert timings_match is not None, "HOVER_TIMINGS not found in atlas.js"
    assert ctrl_match is not None, "createHoverIntentController not found in atlas.js"

    script = "\n".join(
        [
            timings_match.group(0),
            ctrl_match.group(0),
            """
const assert = require("assert");

// Verify canonical timing constants match SPEC-0028.
assert.strictEqual(HOVER_TIMINGS.relationMs, 0);
assert.strictEqual(HOVER_TIMINGS.cardMs, 150);
assert.strictEqual(HOVER_TIMINGS.menuMs, 300);
assert.strictEqual(HOVER_TIMINGS.lensPreviewMs, 400);
assert.strictEqual(HOVER_TIMINGS.exitGraceMs, 200);

function makeFakeClock() {
  let nextId = 1;
  const timers = new Map();
  return {
    setTimer(fn, ms) {
      const id = nextId++;
      timers.set(id, { fn, ms });
      return id;
    },
    clearTimer(id) {
      timers.delete(id);
    },
    pendingCount() {
      return timers.size;
    },
    fireAll() {
      const list = Array.from(timers.entries());
      timers.clear();
      for (const [, entry] of list) entry.fn();
    },
    firstDelay() {
      const first = timers.values().next();
      return first.done ? null : first.value.ms;
    },
  };
}

// 1. Fast pass-through cancels timer before open fires.
{
  const clock = makeFakeClock();
  let opened = 0;
  let closed = 0;
  const ctrl = createHoverIntentController({
    delayMs: HOVER_TIMINGS.cardMs,
    exitGraceMs: HOVER_TIMINGS.exitGraceMs,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    onOpen: () => { opened += 1; },
    onClose: () => { closed += 1; },
  });
  assert.strictEqual(ctrl.getState(), "IDLE");
  assert.strictEqual(ctrl.enter("node-a"), "DWELLING");
  assert.strictEqual(clock.firstDelay(), 150);
  assert.strictEqual(ctrl.leave(), "IDLE");
  assert.strictEqual(clock.pendingCount(), 0);
  clock.fireAll();
  assert.strictEqual(opened, 0);
  assert.strictEqual(closed, 0);
}

// 2. Intent fires after configured delay and safe pointer bridge cancels close.
{
  const clock = makeFakeClock();
  let opened = 0;
  let closed = 0;
  let lastPayload = null;
  const ctrl = createHoverIntentController({
    delayMs: HOVER_TIMINGS.menuMs,
    exitGraceMs: HOVER_TIMINGS.exitGraceMs,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    onOpen: (p) => { opened += 1; lastPayload = p; },
    onClose: () => { closed += 1; },
  });
  ctrl.enter("tools-menu");
  assert.strictEqual(clock.firstDelay(), 300);
  clock.fireAll();
  assert.strictEqual(ctrl.getState(), "OPEN");
  assert.strictEqual(opened, 1);
  assert.strictEqual(lastPayload, "tools-menu");

  // Pointer leaves trigger into bridge.
  assert.strictEqual(ctrl.leave(), "EXIT_GRACE");
  assert.strictEqual(clock.firstDelay(), 200);
  // Pointer enters panel inside exit grace window -> cancels close.
  assert.strictEqual(ctrl.panelEnter(), "OPEN");
  assert.strictEqual(clock.pendingCount(), 0);
  assert.strictEqual(closed, 0);

  // Leaving panel closes after grace period.
  assert.strictEqual(ctrl.panelLeave(), "EXIT_GRACE");
  clock.fireAll();
  assert.strictEqual(ctrl.getState(), "IDLE");
  assert.strictEqual(closed, 1);
}

// 3. Escape/dismiss clears active preview cleanly; pin ignores leave.
{
  const clock = makeFakeClock();
  let opened = 0;
  let closed = 0;
  const ctrl = createHoverIntentController({
    delayMs: HOVER_TIMINGS.lensPreviewMs,
    exitGraceMs: HOVER_TIMINGS.exitGraceMs,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    onOpen: () => { opened += 1; },
    onClose: () => { closed += 1; },
  });
  assert.strictEqual(ctrl.dismiss(), false);
  ctrl.pin("hotspots");
  assert.strictEqual(ctrl.getState(), "PINNED");
  assert.strictEqual(opened, 1);
  assert.strictEqual(ctrl.leave(), "PINNED");
  assert.strictEqual(closed, 0);
  assert.strictEqual(ctrl.dismiss(), true);
  assert.strictEqual(ctrl.getState(), "IDLE");
  assert.strictEqual(closed, 1);
  assert.strictEqual(ctrl.dismiss(), false);
}

// 4. Relation / sibling menu instant switch (delay 0ms).
{
  const clock = makeFakeClock();
  let opened = 0;
  const ctrl = createHoverIntentController({
    delayMs: HOVER_TIMINGS.menuMs,
    exitGraceMs: HOVER_TIMINGS.exitGraceMs,
    setTimer: clock.setTimer,
    clearTimer: clock.clearTimer,
    onOpen: () => { opened += 1; },
    onClose: () => {},
  });
  assert.strictEqual(ctrl.enter("sibling", 0), "OPEN");
  assert.strictEqual(opened, 1);
  assert.strictEqual(clock.pendingCount(), 0);
}
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave32_template_twin_tables_live_status_and_shortcut_guard() -> None:
    """Confirm Wave 32 template hooks for twin tables, status role, and SC 2.1.4 toggle."""
    html = _read_asset(TEMPLATE_PATH)

    required_tokens = (
        'id="live-status" class="visually-hidden" role="status" aria-live="polite"',
        'id="graph-frame" aria-busy="false"',
        'id="graph-a11y-details"',
        'id="graph-a11y-table"',
        'id="treemap-a11y-details"',
        'id="treemap-a11y-table"',
        'id="chk-disable-single-key-shortcuts"',
        'data-shortcut-label="quick-search"',
        '<kbd class="kbd">Alt+1</kbd>\u2013<kbd class="kbd">Alt+6</kbd>',
        "Accessible Blueprint Graph Data Table",
        "Accessible Treemap Data Table",
    )
    for token in required_tokens:
        assert token in html, f"Missing required Wave 32 template token: {token}"


def test_wave32_js_worker_refetch_restyle_and_escape_contracts() -> None:
    """Verify Wave 32 Web Worker, non-destructive refetch, twin tables, and Escape fix."""
    js = _read_asset(JS_PATH)

    required_tokens = (
        "function runElkLayoutInWorker(",
        "function restyleBlueprintForLens(",
        "function buildElkGraphFromElements(",
        "function renderGraphA11yTable(",
        "function renderTreemapA11yTable(",
        "function getQuickSearchShortcutLabel(",
        "function resolveCockpitShortcutAction(",
        "atl_disable_single_key_shortcuts_v1",
        "is-refetching",
        "aria-busy",
        "Updating view...",
        "isLensPopOpen",
        "new Blob([workerSource]",
        "URL.createObjectURL",
        "URL.revokeObjectURL",
    )
    for token in required_tokens:
        assert token in js, f"Missing required Wave 32 JS token: {token}"

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js


def test_wave32_css_refetch_container_queries_reflow_targets_and_contrast() -> None:
    """Verify Wave 32 CSS rules for refetch, container queries, reflow, targets, and contrast."""
    css = _read_asset(CSS_PATH)

    required_tokens = (
        "is-refetching",
        "container-type: inline-size",
        "scroll-padding-top: 64px",
        "@media (pointer: coarse)",
        "min-width: 44px;",
        "min-height: 44px;",
        "min-width: 24px;",
        "min-height: 24px;",
        "prefers-contrast: more",
        "@media (max-width: 640px)",
        "@media (max-width: 390px)",
        "@media (max-width: 320px)",
    )
    for token in required_tokens:
        assert token in css, f"Missing required Wave 32 CSS token: {token}"


def test_wave32_js_shortcut_collision_and_platform_label_unit() -> None:
    """Execute `resolveCockpitShortcutAction` and `getQuickSearchShortcutLabel` via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    label_match = re.search(
        r"function getQuickSearchShortcutLabel\(nav\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    shortcut_match = re.search(
        r"function resolveCockpitShortcutAction\(e, activeTab, disableSingleKey\)\s*\{.*?\n  \}",
        js,
        re.DOTALL,
    )
    assert label_match is not None, "getQuickSearchShortcutLabel not found in atlas.js"
    assert shortcut_match is not None, "resolveCockpitShortcutAction not found in atlas.js"

    script = (
        label_match.group(0)
        + "\n"
        + shortcut_match.group(0)
        + """
const assert = require("assert");

// Platform-adaptive Quick Search labels
assert.strictEqual(getQuickSearchShortcutLabel({ platform: "MacIntel" }), "Cmd+K");
assert.strictEqual(getQuickSearchShortcutLabel({ userAgentData: { platform: "macOS" } }), "Cmd+K");
assert.strictEqual(getQuickSearchShortcutLabel({ platform: "Linux x86_64" }), "Ctrl+K");
assert.strictEqual(getQuickSearchShortcutLabel({ platform: "Win32" }), "Ctrl+K");

// Alt+1..6 switches projection tabs regardless of single-key guard
assert.deepStrictEqual(
  resolveCockpitShortcutAction({ key: "1", altKey: true }, "panel-dsm", false),
  { type: "tab", panel: "panel-graph" }
);
assert.deepStrictEqual(
  resolveCockpitShortcutAction({ key: "6", altKey: true }, "panel-graph", true),
  { type: "tab", panel: "panel-investigate" }
);

// Bare 0..3 switches semantic zoom Z0..Z3 on panel-graph when single-key enabled
for (let z = 0; z <= 3; z += 1) {
  assert.deepStrictEqual(
    resolveCockpitShortcutAction({ key: String(z) }, "panel-graph", false),
    { type: "zoom", level: z }
  );
}

// Bare 0..3 does nothing on non-graph tabs
assert.strictEqual(resolveCockpitShortcutAction({ key: "1" }, "panel-dsm", false), null);

// SC 2.1.4 guard disables single-key shortcuts while keeping modifier shortcuts active
assert.strictEqual(resolveCockpitShortcutAction({ key: "1" }, "panel-graph", true), null);
assert.strictEqual(resolveCockpitShortcutAction({ key: "2" }, "panel-graph", true), null);
assert.strictEqual(resolveCockpitShortcutAction({ key: "3" }, "panel-graph", true), null);
assert.strictEqual(resolveCockpitShortcutAction({ key: "/" }, "panel-graph", true), null);
assert.strictEqual(resolveCockpitShortcutAction({ key: "?" }, "panel-graph", true), null);
assert.strictEqual(resolveCockpitShortcutAction({ key: " " }, "panel-graph", true), null);
assert.deepStrictEqual(
  resolveCockpitShortcutAction({ key: "k", ctrlKey: true }, "panel-graph", true),
  { type: "search" }
);
assert.deepStrictEqual(
  resolveCockpitShortcutAction({ key: "k", metaKey: true }, "panel-graph", true),
  { type: "search" }
);
"""
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave33_ooux_chrome_scented_widgets_global_legend_and_url_ssot() -> None:
    """Verify Wave 33 template hooks, removed Self-view/Blast button, and CSS invariants."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    required_html_tokens = (
        'id="btn-graph-filters"',
        'id="graph-filters-popover"',
        'id="btn-expand-graph"',
        'id="btn-global-legend"',
        'id="global-legend-dialog"',
        'id="global-legend-body"',
        "subbar-3block",
        "Z0 Territories",
        "Z1 Modules",
        "Z2 Types",
        "Z3 Calls",
        "Filters (0 active)",
        "Expand graph",
    )
    for token in required_html_tokens:
        assert token in html, f"Missing Wave 33 HTML token: {token}"

    assert "Self-view" not in html
    assert 'id="identity-self-badge"' not in html
    assert "Self-view" not in js
    assert "btn-blast-active" not in js
    assert "Blast Radius ON" not in js
    assert "Declared Documentation (B1)" not in js
    assert "Relational Summary (B4)" not in js
    assert "Error Propagation (N10)" not in js
    assert "Concurrency (N11)" not in js
    assert "Snapshot Identity" not in js

    for token in (
        "function updateGraphFilterCounts(",
        "function renderGlobalLegendDialog(",
        "function applyLegendCategoryFilterToCy(",
        "legendCategoryFilter",
        "graph-viewport-expanded",
        "window.innerHeight <= 900",
        "scrollTop = 0",
        "insp-metrics-table",
        "insp-zero-line",
        "Calls:",
    ):
        assert token in js, f"Missing Wave 33 JS token: {token}"

    for css_token in (
        ".subbar-3block",
        ".graph-viewport-expanded",
        ".graph-filters-popover",
        ".legend-filter-btn",
        ".global-legend-dialog",
        ".insp-metrics-table",
        ".insp-zero-line",
    ):
        assert css_token in css, f"Missing Wave 33 CSS token: {css_token}"


def _hex_to_relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.2 relative luminance for a #rrggbb hex color."""
    cleaned = hex_color.lstrip("#")
    assert len(cleaned) == 6, f"Expected 6-digit hex color, got {hex_color!r}"
    channels = [int(cleaned[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.2 contrast ratio between two #rrggbb colors."""
    l1 = _hex_to_relative_luminance(fg_hex)
    l2 = _hex_to_relative_luminance(bg_hex)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    return (lighter + 0.05) / (darker + 0.05)


def test_wave34_wcag_aa_contrast_audit() -> None:
    """Enforce WCAG 2.2 AA contrast ratios on atlas.css custom properties and focus ring."""
    css = _read_asset(CSS_PATH)
    root_match = re.search(r":root\s*\{([^}]+)\}", css)
    assert root_match is not None, "Missing :root block in atlas.css"
    tokens = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*;", root_match.group(1)))

    for required in (
        "--bg-canvas",
        "--bg-surface",
        "--surface",
        "--surface-subtle",
        "--bg-subtle",
        "--text-primary",
        "--text-secondary",
        "--text-muted",
        "--border-strong",
    ):
        assert required in tokens, f"Missing CSS token {required}"

    # Verify hover card uses light surface with dark ink instead of dark-on-dark fallback.
    hover_card_match = re.search(r"\.atlas-hover-card\s*\{([^}]+)\}", css)
    assert hover_card_match is not None, "Missing .atlas-hover-card rule in atlas.css"
    hover_card_block = hover_card_match.group(1)
    assert "var(--surface, #0f172a)" not in hover_card_block
    assert "--bg-surface" in hover_card_block
    assert _contrast_ratio(tokens["--text-primary"], tokens["--surface"]) >= 4.5

    # Verify core text tokens achieve >= 4.5:1 against canvas and surface.
    for fg in ("--text-primary", "--text-secondary", "--text-muted"):
        for bg in ("--bg-surface", "--bg-canvas"):
            ratio = _contrast_ratio(tokens[fg], tokens[bg])
            assert ratio >= 4.5, f"{fg} on {bg} contrast {ratio:.2f}:1 < 4.5:1"

    sec_subtle = _contrast_ratio(tokens["--text-secondary"], tokens["--bg-subtle"])
    assert sec_subtle >= 4.5, f"--text-secondary on --bg-subtle contrast {sec_subtle:.2f}:1 < 4.5:1"

    # Verify semantic pill text/fill pairs achieve >= 4.5:1.
    for family in ("hero", "amber", "purple", "blue", "green", "teal", "rose", "slate"):
        fg_key = f"--{family}-text"
        bg_key = f"--{family}-fill"
        ratio = _contrast_ratio(tokens[fg_key], tokens[bg_key])
        assert ratio >= 4.5, f"{fg_key} on {bg_key} contrast {ratio:.2f}:1 < 4.5:1"

    # Verify functional UI boundary (--border-strong) achieves >= 3.0:1 (SC 1.4.11).
    for bg in ("--bg-surface", "--bg-canvas"):
        border_ratio = _contrast_ratio(tokens["--border-strong"], tokens[bg])
        assert border_ratio >= 3.0, f"--border-strong on {bg} contrast {border_ratio:.2f}:1 < 3.0:1"

    # Verify :focus-visible outline color achieves >= 3.0:1.
    focus_match = re.search(
        r":where\(button,[^)]+\):focus-visible\s*\{[^}]*outline:\s*[\d.]+px\s+solid\s+(#[0-9a-fA-F]{6})",
        css,
    )
    assert focus_match is not None, "Missing :focus-visible outline hex color"
    focus_hex = focus_match.group(1)
    for bg in ("--bg-surface", "--bg-canvas"):
        focus_ratio = _contrast_ratio(focus_hex, tokens[bg])
        assert focus_ratio >= 3.0, f":focus-visible on {bg} contrast {focus_ratio:.2f}:1 < 3.0:1"


def test_wave34_doi_banner_and_hover_detail_template_contract() -> None:
    """Verify #doi-density-banner, #btn-doi-show-all, and migrated data-hover-detail pills."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    banner_match = re.search(r'<div[^>]*id="doi-density-banner"[^>]*>', html)
    assert banner_match is not None, "Missing #doi-density-banner in template"
    banner_tag = banner_match.group(0)
    assert 'class="doi-density-banner"' in banner_tag
    assert 'role="status"' in banner_tag
    assert "hidden" in banner_tag
    assert 'id="btn-doi-show-all"' in html
    assert ".doi-density-banner" in css

    # Migrated analytical status pills must carry data-hover-detail and no native title.
    for pill_id in (
        "identity-languages-pill",
        "header-commit-pill",
        "cycle-status-pill",
        "rules-status-pill",
        "dsm-rules-status-pill",
    ):
        pill_match = re.search(rf'<[^>]*id="{pill_id}"[^>]*>', html)
        assert pill_match is not None, f"Missing #{pill_id}"
        tag = pill_match.group(0)
        assert "data-hover-detail=" in tag, f"#{pill_id} missing data-hover-detail"
        assert "title=" not in tag, f"#{pill_id} still has competing native title"

    for token in (
        "const DENSE_GRAPH_DOI_THRESHOLD = 200;",
        "function computeSemanticZoomTier(",
        "function applySemanticLabelZoom(",
        "function computeDoiNeighborhood(",
        "hideEdgesOnMove",
        "requestAnimationFrame",
        "DOI 2-hop neighborhood",
        "Use DOI focus",
        "data-hover-detail",
    ):
        assert token in js, f"Missing Wave 34 JS token: {token}"


def test_wave34_semantic_zoom_and_doi_neighborhood_node() -> None:
    """Verify computeSemanticZoomTier and computeDoiNeighborhood behavior via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    start = js.index("  const DENSE_GRAPH_DOI_THRESHOLD = 200;")
    end = js.index("  // Update the explicit DOI density disclosure banner")
    extracted = js[start:end]

    script = (
        'const assert = require("node:assert/strict");\n'
        + extracted
        + """
assert.equal(computeSemanticZoomTier(0.2), "minimal");
assert.equal(computeSemanticZoomTier(0), "minimal");
assert.equal(computeSemanticZoomTier(Number.NaN), "minimal");
assert.equal(computeSemanticZoomTier(0.35), "compact");
assert.equal(computeSemanticZoomTier(0.5), "compact");
assert.equal(computeSemanticZoomTier(0.74), "compact");
assert.equal(computeSemanticZoomTier(0.75), "full");
assert.equal(computeSemanticZoomTier(1.0), "full");

const sampleNode = { origLabel: "ModA\\nLOC: 42\\n3 classes" };
assert.equal(formatLabelForZoomTier(sampleNode, "minimal"), "ModA");
assert.equal(formatLabelForZoomTier(sampleNode, "compact"), "ModA\\nLOC: 42");
assert.equal(formatLabelForZoomTier(sampleNode, "full"), "ModA\\nLOC: 42\\n3 classes");

// Small graph (<= 200 nodes): DOI mode stays inactive and all nodes remain visible.
const smallNodes = Array.from({ length: 10 }, (_, i) => ({ data: { id: "n" + i } }));
const smallEdges = [{ data: { source: "n0", target: "n1" } }];
const smallDoi = computeDoiNeighborhood(smallNodes, smallEdges, "n0", 2);
assert.equal(smallDoi.active, false);
assert.equal(smallDoi.totalCount, 10);
assert.equal(smallDoi.visibleCount, 10);
assert.equal(smallDoi.focusId, "n0");

// Dense graph (> 200 nodes): explicit focusId yields exact 2-hop BFS neighborhood.
const denseNodes = Array.from({ length: 210 }, (_, i) => ({ data: { id: "n" + i } }));
const denseEdges = [];
for (let i = 0; i < 209; i += 1) {
  denseEdges.push({ data: { source: "n" + i, target: "n" + (i + 1) } });
}
// Connect n50 to 4 extra nodes so n50 is the highest-degree hub.
denseEdges.push({ data: { source: "n50", target: "n200" } });
denseEdges.push({ data: { source: "n50", target: "n201" } });
denseEdges.push({ data: { source: "n50", target: "n202" } });

const focusedDoi = computeDoiNeighborhood(denseNodes, denseEdges, "n0", 2);
assert.equal(focusedDoi.active, true);
assert.equal(focusedDoi.focusId, "n0");
assert.equal(focusedDoi.totalCount, 210);
assert.equal(focusedDoi.visibleCount, 3);
assert.deepEqual([...focusedDoi.visibleIds].sort(), ["n0", "n1", "n2"]);

// Dense graph without focusId selects highest-degree hub (n50) and returns its 2-hop neighborhood.
const hubDoi = computeDoiNeighborhood(denseNodes, denseEdges, null, 2);
assert.equal(hubDoi.active, true);
assert.equal(hubDoi.focusId, "n50");
assert.equal(hubDoi.totalCount, 210);
assert.ok(hubDoi.visibleIds.has("n50"));
assert.ok(hubDoi.visibleIds.has("n48"));
assert.ok(hubDoi.visibleIds.has("n52"));
assert.ok(hubDoi.visibleIds.has("n200"));
assert.ok(!hubDoi.visibleIds.has("n0"));
"""
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def _wcag_relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.2 relative luminance from a 6-digit hex color string."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def _lin(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def _wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Compute WCAG 2.2 contrast ratio between foreground and background hex colors."""
    l1 = _wcag_relative_luminance(fg_hex)
    l2 = _wcag_relative_luminance(bg_hex)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def test_urgent_hover_card_wcag_aa_contrast_typography_and_content() -> None:
    """Verify hover card uses defined surface tokens, WCAG 2.2 AA contrast, and human content."""
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    # Hover card must use --bg-surface (never undefined --surface with dark fallback on light text).
    hover_block = re.search(r"\.atlas-hover-card\s*\{[^}]+\}", css)
    assert hover_block is not None
    block_text = hover_block.group(0)
    assert "var(--bg-surface, #ffffff)" in block_text
    assert "var(--text-primary, #0f172a)" in block_text
    assert "var(--surface, #0f172a)" not in block_text
    assert "opacity: 1;" in block_text
    assert "font-size: 12px;" in block_text

    # Typography floors: title >= 14px, body >= 12px, footer >= 11px.
    title_block = re.search(r"\.hover-card-title\s*\{[^}]+\}", css)
    limit_block = re.search(r"\.hover-card-limit\s*\{[^}]+\}", css)
    assert title_block is not None
    assert "font-size: 14px;" in title_block.group(0)
    assert limit_block is not None
    assert "font-size: 11px;" in limit_block.group(0)

    # Light theme WCAG 2.2 AA contrast ratios (>= 4.5:1 text, >= 3.0:1 borders).
    assert _wcag_contrast_ratio("#0f172a", "#ffffff") >= 4.5
    assert _wcag_contrast_ratio("#334155", "#ffffff") >= 4.5
    assert _wcag_contrast_ratio("#0f172a", "#f1f5f9") >= 4.5
    assert _wcag_contrast_ratio("#64748b", "#ffffff") >= 3.0

    # Dark theme WCAG 2.2 AA contrast ratios (>= 4.5:1 text, >= 3.0:1 borders).
    assert "@media (prefers-color-scheme: dark)" in css
    assert _wcag_contrast_ratio("#f8fafc", "#0f172a") >= 4.5
    assert _wcag_contrast_ratio("#cbd5e1", "#0f172a") >= 4.5
    assert _wcag_contrast_ratio("#f8fafc", "#1e293b") >= 4.5
    assert _wcag_contrast_ratio("#94a3b8", "#0f172a") >= 3.0

    # JS humanizes entity names, uses explicit Used by / Uses, and never renders empty rows/badges.
    for token in (
        "function humanizeHoverEntityName(",
        "function formatHoverKindBadge(",
        "function formatHoverRelationCount(",
        "function summarizeHoverNodeInventory(",
        "function formatHoverLocSummary(",
        "function appendHoverCardRow(",
        '"Used by (↑)"',
        '"Uses (↓)"',
        '"Context Z0"',
        "Unavailable (not collected)",
    ):
        assert token in js, f"Missing hover card helper/token: {token}"

    node_bin = shutil.which("node")
    if node_bin is None:
        return

    helpers = []
    for name in (
        "humanizeHoverEntityName",
        "formatHoverKindBadge",
        "formatHoverRelationCount",
    ):
        m = re.search(rf"function {name}\([^)]*\)\s*\{{[\s\S]*?\n  \}}", js)
        assert m is not None, f"{name} not found in atlas.js"
        helpers.append(m.group(0))

    script = "\n".join(
        [
            *helpers,
            """
const assert = require("assert");
assert.strictEqual(humanizeHoverEntityName("ctx:presentation"), "presentation");
assert.strictEqual(humanizeHoverEntityName("mod:atl.cli"), "atl.cli");
assert.strictEqual(formatHoverKindBadge("context"), "Context Z0");
assert.strictEqual(formatHoverKindBadge("module"), "Module Z1");
assert.strictEqual(formatHoverRelationCount(2, 2), "2 direct");
assert.strictEqual(formatHoverRelationCount(2, 5), "2 direct · 5 total");
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave34_hover_card_contrast_token_check() -> None:
    """Verify atlas.css defines light --surface fallback and hover card contrast."""
    css = _read_asset(CSS_PATH)
    hover_card_match = re.search(r"\.atlas-hover-card\s*\{([^}]+)\}", css)
    assert hover_card_match is not None
    block = hover_card_match.group(1)
    assert "var(--bg-surface, #ffffff)" in block
    assert "var(--text-primary, #0f172a)" in block
    assert "var(--surface, #0f172a)" not in block


def test_relation_hue_invariant_hover_selection_and_url_sel_sync() -> None:
    """Verify orange=Used-by/dependents and purple=Uses/dependencies in both hover and selection."""
    js = _read_asset(JS_PATH)

    # Extract Cytoscape selector style blocks for blast and hover edges.
    def _selector_block(selector: str) -> str:
        pattern = rf'selector:\s*"{re.escape(selector)}",\s*style:\s*\{{[^}}]+\}}'
        match = re.search(pattern, js)
        assert match is not None, f"Missing Cytoscape selector block: {selector}"
        return match.group(0)

    blast_up = _selector_block(".blast-edge-up")
    blast_down = _selector_block(".blast-edge-down")
    hover_in = _selector_block(".hover-edge-in")
    hover_out = _selector_block(".hover-edge-out")

    # Orange (#d97706) is exclusively Used by / Dependents in both selection and hover.
    assert "#d97706" in blast_up
    assert "#d97706" in hover_in

    # Purple (#6d28d9) is exclusively Uses / Dependencies in both selection and hover.
    assert "#6d28d9" in blast_down
    assert "#6d28d9" in hover_out

    # Hover distinguishes provisional preview via dashed style, never flipping semantic hue.
    assert '"line-style": "dashed"' in hover_in
    assert '"line-style": "dashed"' in hover_out

    # Active selection stays un-dimmed during hover on another box, and card declares preview.
    assert 'cy.nodes(".is-selected").removeClass("hover-dim")' in js
    assert "Temporary preview · Selected:" in js

    # Escape announces Preview dismissed (not Selection cleared) when closing preview.
    assert 'announce("Preview dismissed.")' in js
    assert (
        'if (hadSelection && typeof announce === "function") announce("Selection cleared.")' in js
    )

    # Node tap selection syncs URL hash so sel=<id> reflects committed selection.
    tap_block = re.search(
        r"state\.selectedIds = \[entity\.id\];\s*"
        r"state\.blastRadius = true;\s*"
        r"state\.blastScope = \{ entityId: entity\.id, zoomLevel: state\.zoomLevel \};"
        r"[\s\S]{0,220}applyBlastRadiusToCy\(\);[\s\S]{0,120}",
        js,
    )
    assert tap_block is not None
    assert "syncAtlasHashState()" in tap_block.group(0)


def test_wave35_frontend_tokens_legend_and_safe_dom() -> None:
    """Verify Wave 35 Inspector sections, Global Legend entries, and safe DOM invariants."""
    js = _read_asset(JS_PATH)
    css = _read_asset(CSS_PATH)

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js

    for token in (
        "function formatMaxCcOwnerDetail(",
        "function formatCcBucketsSummary(",
        "function formatInstability(",
        "function formatCohesionStatusLabel(",
        "function formatTemporalInterval(",
        "function formatSnapshotDays(",
        "function formatHistoryCompleteness(",
        "CC Distribution & Top Functions",
        "Movement, Time & Fan",
        "Age at snapshot",
        "Median change interval",
        "Max silence",
        "History completeness",
        "Partial history: dormancy badges are blocked until backfill completes.",
        "Dependents (Fan-In)",
        "Dependencies (Fan-Out)",
        "Instability",
        "Resolved Calls",
        "Call occurrences",
        "Distinct call targets",
        "CC Distribution Buckets",
        "Class Cohesion (Z2)",
        "insp-cohesion-badge-neutral",
        "insp-owner-link",
        "insp-top-cc-row",
    ):
        assert token in js, f"Missing Wave 35 JS token: {token}"

    for css_token in (
        ".insp-owner-link",
        ".insp-cc-buckets",
        ".insp-top-cc-row",
        ".insp-history-notice",
        ".insp-cohesion-badge-neutral",
        ".insp-cohesion-group",
    ):
        assert css_token in css, f"Missing Wave 35 CSS token: {css_token}"


def test_wave35_format_helpers_node() -> None:
    """Verify Wave 35 formatting helpers via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    helpers = []
    for name in (
        "formatMaxCcOwnerDetail",
        "formatCcBucketsSummary",
        "formatInstability",
        "formatCohesionStatusLabel",
        "formatTemporalInterval",
    ):
        match = re.search(rf"function {name}\([^)]*\)\s*\{{[\s\S]*?\n  \}}", js)
        assert match is not None, f"{name} not found in atlas.js"
        helpers.append(match.group(0))

    script = "\n".join(
        [
            'const assert = require("node:assert/strict");',
            *helpers,
            """
// formatCcBucketsSummary
assert.equal(formatCcBucketsSummary(null), "N/A");
assert.equal(formatCcBucketsSummary({}), "N/A");
assert.equal(
  formatCcBucketsSummary({ "1_5": 4, "6_10": 2, "11_20": 1, "21_30": 0, gt_30: 3 }),
  "1\u20135: 4 · 6\u201310: 2 · 11\u201320: 1 · 21\u201330: 0 · >30: 3"
);

// formatInstability
assert.equal(formatInstability(null), "N/A");
assert.equal(formatInstability(undefined), "N/A");
assert.equal(formatInstability(Number.NaN), "N/A");
assert.equal(formatInstability(0), "0.00");
assert.equal(formatInstability(1), "1.00");
assert.equal(formatInstability(0.625), "0.63");

// formatCohesionStatusLabel (neutral labels, never error)
assert.equal(formatCohesionStatusLabel("measured"), "Measured");
assert.equal(formatCohesionStatusLabel("na_dataclass"), "N/A · Dataclass / data container");
assert.equal(formatCohesionStatusLabel("na_protocol_or_abc"), "N/A · Protocol / ABC");
assert.equal(formatCohesionStatusLabel("na_enum"), "N/A · Enum");
assert.equal(
  formatCohesionStatusLabel("na_insufficient_methods"),
  "N/A · Insufficient methods (< 2)"
);
assert.equal(formatCohesionStatusLabel("na_stub_or_generated"), "N/A · Stub / generated");
assert.equal(formatCohesionStatusLabel("partial_dynamic"), "N/A · Dynamic attribute access");
assert.ok(!/error|alert|bad|fail/i.test(formatCohesionStatusLabel("na_dataclass")));

// formatTemporalInterval (< 2 touches -> N/A)
assert.equal(formatTemporalInterval(null, 0), "N/A (< 2 touches)");
assert.equal(formatTemporalInterval(5.2, 0), "N/A (< 2 touches)");
assert.equal(formatTemporalInterval(undefined, 3), "N/A (< 2 touches)");
assert.equal(formatTemporalInterval(1, 1), "1.0 d (1 interval)");
assert.equal(formatTemporalInterval(4.56, 7), "4.6 d (7 intervals)");

// formatMaxCcOwnerDetail
assert.equal(formatMaxCcOwnerDetail(null), "");
assert.equal(
  formatMaxCcOwnerDetail({
    symbol: "run",
    max_nesting_depth: 3,
    loc: 42,
    churn: 5,
    last_touch_date: "2027-01-01",
  }),
  "run · nesting 3 · LOC 42 · churn 5 · 2027-01-01"
);
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave36_template_live_risk_and_safe_dom() -> None:
    """Verify Wave 36 Live Risk template hooks, Inspector tokens, legend, and safe DOM rules."""
    html = _read_asset(TEMPLATE_PATH)
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    assert 'data-mode="live-risk"' in html
    assert 'id="inv-pane-live-risk"' in html
    assert 'id="live-risk-table"' in html
    assert 'id="live-risk-filter-input"' in html
    assert 'id="live-risk-tbody"' in html
    assert "No composite score" in html

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js

    for token in (
        "function formatAdequacyRatio(",
        "function formatBranchCoverageStatus(",
        "function formatCasesPerPath(",
        "function renderLiveRiskPane(",
        "Test Adequacy",
        "Test Adequacy & Freshness",
        "Not measured (no artifact)",
        "Statically mapped",
        "Controlled double",
        "Public functions",
        "Public entrypoints",
        "Declared errors",
        "Side effects",
        "Branch coverage",
        "Cases per path",
        "High CC untested",
        "Public functions missing",
        "Declared errors missing",
        "Side effects missing",
        "Uncovered branches",
        "live-risk",
    ):
        assert token in js, f"Missing Wave 36 JS token: {token}"

    for css_token in (
        ".insp-adequacy-missing-group",
        ".insp-adequacy-missing-row",
        ".live-risk-table",
        ".live-risk-branch-badge",
        ".live-risk-reason-chip",
    ):
        assert css_token in css, f"Missing Wave 36 CSS token: {css_token}"


def test_wave36_adequacy_format_helpers_node() -> None:
    """Verify Wave 36 adequacy formatting helpers via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    helpers = []
    for name in (
        "formatAdequacyRatio",
        "formatBranchCoverageStatus",
        "formatCasesPerPath",
    ):
        match = re.search(rf"function {name}\([^)]*\)\s*\{{[\s\S]*?\n  \}}", js)
        assert match is not None, f"{name} not found in atlas.js"
        helpers.append(match.group(0))

    script = "\n".join(
        [
            'const assert = require("node:assert/strict");',
            *helpers,
            """
// formatAdequacyRatio
assert.equal(formatAdequacyRatio(3, 5), "3/5");
assert.equal(formatAdequacyRatio(0, 0), "0/0 (N/A)");
assert.equal(formatAdequacyRatio(0, 4), "0/4");
assert.equal(formatAdequacyRatio(2, null), "N/A");
assert.equal(formatAdequacyRatio(2, undefined), "N/A");

// formatBranchCoverageStatus
assert.equal(formatBranchCoverageStatus(null), "Not measured (no artifact)");
assert.equal(
  formatBranchCoverageStatus({
    status: "not_measured",
    freshness: "none",
    covered: null,
    total: null,
  }),
  "Not measured (no artifact)"
);
assert.equal(
  formatBranchCoverageStatus({
    status: "measured",
    freshness: "same_commit",
    covered: 18,
    total: 20,
    artifact_commit: "abcdef1234567890",
  }),
  "18/20 · same_commit"
);
const staleOut = formatBranchCoverageStatus({
  status: "stale",
  freshness: "ancestor",
  covered: 14,
  total: 20,
  artifact_commit: "deadbeef12345678",
});
assert.equal(staleOut, "14/20 · stale (ancestor · deadbee)");
assert.ok(staleOut.includes("deadbee"));
assert.equal(
  formatBranchCoverageStatus({
    status: "stale",
    freshness: "unknown",
    covered: null,
    total: null,
    artifact_commit: "",
  }),
  "stale (unknown · unknown commit)"
);
assert.equal(
  formatBranchCoverageStatus({
    status: "partial",
    freshness: "same_commit",
    covered: null,
    total: null,
    line_covered: 40,
    line_total: 50,
  }),
  "line 40/50 · partial (same_commit)"
);

// formatCasesPerPath
assert.equal(formatCasesPerPath(0.5, 4, 8), "0.50 (4/8)");
assert.equal(formatCasesPerPath(0.25), "0.25");
assert.equal(formatCasesPerPath(null, 0, 0), "N/A (0 paths)");
assert.equal(formatCasesPerPath(null, 1, 5), "N/A");
assert.equal(formatCasesPerPath(Number.NaN, 1, 5), "N/A");
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout


def test_wave37_mutation_suite_markers_and_contrast_tokens() -> None:
    """Verify Wave 37 JS/CSS tokens, legend entries, and safe DOM invariants."""
    css = _read_asset(CSS_PATH)
    js = _read_asset(JS_PATH)

    assert "innerHTML" not in js
    assert "eval(" not in js
    assert "new Function(" not in js

    for token in (
        "function formatMutationStatus(",
        "function formatSuiteExecutionStatus(",
        "function collectSourceLineMarkers(",
        "function focusSourcePreviewLine(",
        "Mutation & Suite Execution",
        "Surviving mutant",
        "Uncovered branch",
        "Stale execution artifact",
        "Surviving mutants (",
        "Suite execution",
        "Slowest tests",
        "Flaky tests",
        "Skipped tests",
        "source-preview-marker-mutant",
        "source-preview-marker-branch",
        "data-mutant-count",
        "data-uncovered-branch",
        "survivor-row-btn",
    ):
        assert token in js, f"Missing Wave 37 JS token: {token}"

    for css_token in (
        ".source-preview-line.is-surviving-mutant",
        ".source-preview-line.is-uncovered-branch",
        ".source-preview-line.is-marker-focused",
        ".source-preview-marker-mutant",
        ".source-preview-marker-branch",
        ".source-preview-out-of-window",
        ".suite-exec-row",
        ".axis-tab.is-active",
        '.tab-btn[aria-selected="true"]',
    ):
        assert css_token in css, f"Missing Wave 37 CSS token: {css_token}"

    # Verify Wave 36 active axis-tab contrast fix avoids var(--text-primary) trap with #ffffff.
    assert "background: #0f172a;\n  color: #f8fafc;" in css
    assert "background: #e2e8f0;\n    color: #0f172a;" in css


def test_wave37_mutation_suite_and_marker_helpers_node() -> None:
    """Verify Wave 37 formatting and Source Preview marker helpers via Node.js."""
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node binary not installed in environment")

    js = _read_asset(JS_PATH)
    helpers = []
    for name in (
        "formatMutationStatus",
        "formatSuiteExecutionStatus",
        "collectSourceLineMarkers",
    ):
        match = re.search(rf"function {name}\([^)]*\)\s*\{{[\s\S]*?\n  \}}", js)
        assert match is not None, f"{name} not found in atlas.js"
        helpers.append(match.group(0))

    script = "\n".join(
        [
            'const assert = require("node:assert/strict");',
            *helpers,
            """
// formatMutationStatus
assert.equal(formatMutationStatus(null), "Not measured (no artifact)");
assert.equal(
  formatMutationStatus({
    status: "not_measured",
    freshness: "none",
    killed: null,
    generated: null,
    survived: null,
  }),
  "Not measured (no artifact)"
);
assert.equal(
  formatMutationStatus({
    status: "measured",
    freshness: "same_commit",
    killed: 8,
    generated: 10,
    survived: 2,
  }),
  "8/10 killed (2 survived) · same_commit"
);
assert.equal(
  formatMutationStatus({
    status: "stale",
    freshness: "ancestor",
    killed: 7,
    generated: 10,
    survived: 3,
    artifact_commit: "abcdef1234567890",
  }),
  "7/10 killed (3 survived) · stale (ancestor · abcdef1)"
);
assert.equal(
  formatMutationStatus({
    status: "partial",
    freshness: "same_commit",
    killed: 3,
    generated: 4,
    survived: 1,
    scope_files_included: 2,
    scope_files_total: 5,
  }),
  "3/4 killed (1 survived) · partial (same_commit · 2/5 files)"
);

// formatSuiteExecutionStatus
assert.equal(formatSuiteExecutionStatus(null), "Not measured (no artifact)");
assert.equal(
  formatSuiteExecutionStatus({
    status: "not_measured",
    freshness: "none",
    total: null,
    passed: null,
  }),
  "Not measured (no artifact)"
);
assert.equal(
  formatSuiteExecutionStatus({
    status: "measured",
    freshness: "same_commit",
    total: 50,
    passed: 48,
    failed: 1,
    skipped: 1,
    duration_seconds: 12.34,
  }),
  "48/50 passed · 1 failed · 1 skipped · 12.3s · same_commit"
);
assert.equal(
  formatSuiteExecutionStatus({
    status: "stale",
    freshness: "divergent",
    total: 20,
    passed: 20,
    failed: 0,
    skipped: 0,
    duration_seconds: 3.0,
    artifact_commit: "1234567890abcdef",
  }),
  "20/20 passed · 0 failed · 0 skipped · 3.0s · stale (divergent · 1234567)"
);

// collectSourceLineMarkers
const markers = collectSourceLineMarkers(
  {
    mutation_adequacy: {
      survivors: [
        {
          id: "m1",
          file: "src/app.py",
          line: 12,
          operator: "negate_cond",
          symbol: "run",
          diff_hint: "if x -> if not x",
        },
        {
          id: "m2",
          file: "src/other.py",
          line: 5,
          operator: "const",
          symbol: "other",
          diff_hint: "1 -> 2",
        },
      ],
    },
    test_adequacy: {
      branch_coverage: {
        uncovered_branches: [
          { file: "./src/app.py", line: 12, condition: "x > 0", cc: 3 },
          { file: "src/app.py", line: 20, condition: "y is None", cc: 2 },
        ],
      },
    },
  },
  "src/app.py"
);
assert.equal(markers instanceof Map, true);
assert.equal(markers.size, 2);
const line12 = markers.get(12);
assert.equal(line12.length, 2);
assert.equal(line12[0].kind, "survivor");
assert.equal(line12[0].label, "Survivor: negate_cond");
assert.ok(line12[0].detail.includes("if x -> if not x"));
assert.equal(line12[1].kind, "uncovered_branch");
assert.equal(line12[1].label, "Uncovered branch");
assert.ok(line12[1].detail.includes("x > 0"));
assert.equal(markers.get(20).length, 1);
assert.equal(markers.has(5), false);
assert.equal(collectSourceLineMarkers(null, "src/app.py").size, 0);
""",
        ]
    )
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr or res.stdout
