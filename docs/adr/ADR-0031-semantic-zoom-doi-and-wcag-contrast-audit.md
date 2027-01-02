---
id: ADR-0031
title: "Continuous Semantic Zoom, Degree-of-Interest Neighborhood Mode, Residual Tooltip Migration, and Automated WCAG 2.2 AA Contrast Audit"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # strictly client-side camera zoom tiers, DOI subgraph projection, hover-card migration, and static CSS contrast test
  cross_context: false # confined to publishing web_assets (atlas_template.html, atlas.css, atlas.js) and pytest contrast test
  sre: false           # zero new network calls; improves rendering frame rate on dense graphs via hideEdgesOnMove and DOI cap
  tmac: true           # pure DOM rendering for #doi-density-banner and #atlas-hover-card; zero innerHTML or eval
  formal: false        # deterministic pure thresholds for zoom tiers and BFS 2-hop neighborhood extraction
  llm: false           # strictly deterministic graph degree, distance, hover text, and WCAG luminance math
supersedes: []
related:
  - ADR-0023
  - ADR-0028
  - ADR-0029
  - ADR-0030
pre_yadr_minutes: []
---

# ADR-0031: Continuous Semantic Zoom, Degree-of-Interest Neighborhood Mode, Residual Tooltip Migration, and Automated WCAG 2.2 AA Contrast Audit

## Context

The canonical UX and OOUX audit in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md) identifies three remaining P2 items after Waves 31 through 33 (`ADR-0028`, `ADR-0029`, `ADR-0030`):

1. **`AP-14` (Hairball Density & Uniform Camera Labels)**:
   - Discrete `Z0..Z3` semantic zoom levels separate architectural scopes, yet inside any single level (`Z1`/`Z2`/`Z3`) node labels remain at fixed detail regardless of Cytoscape camera scale. Zoomed out, multi-line inventory labels clutter the canvas; zoomed in, compact labels waste available space.
   - Large repositories can exceed hundreds of nodes within a single Z-level, causing visual occlusion (*hairball*) and frame drops during pan/zoom gestures when all edges remain rendered during movement.
   - Rendering a subset without explicit disclosure would create a silent filter (`AP-12`), so any density guard must declare exactly how many nodes are shown and offer a one-click toggle to show all nodes.
2. **`AP-20` Residual (Remaining Native `title` Tooltips)**:
   - Wave 31 (`ADR-0028`) established the WCAG 2.2 SC 1.4.13 Hover Reading Engine (`#atlas-hover-card`, Safe Pointer Bridge, `Escape` dismissal, `CLS = 0`).
   - Residual native HTML `title` attributes still carry analytical explanations on Inspector metric rows, legend/status pills, and table headers. Native `title` tooltips are unreachable via keyboard focus, inaccessible to touch/zoom users, and non-compliant with SC 1.4.13 (`Hoverable`, `Dismissible`, `Persistent`).
3. **Automated WCAG 2.2 AA Relative-Luminance Contrast Verification**:
   - Manual inspection of `src/atl/publishing/infrastructure/web_assets/atlas.css` shows core text tokens (`--text-primary`, `--text-secondary`, `--text-muted`, and semantic `*-text` on `*-fill` pairs) already meet `>= 4.5:1`, and `:focus-visible` (`#1d4ed8` on `#ffffff`) meets `6.70:1`.
   - However, `--border-strong` (`#94a3b8` on `#ffffff`) measures `2.56:1` and `--border-subtle` (`#cbd5e1` on `#ffffff`) measures `1.48:1`, both below the `3.0:1` WCAG 2.2 SC 1.4.11 threshold for functional UI component boundaries.
   - Without an automated pytest audit parsing CSS custom properties directly from `atlas.css`, future palette edits can silently introduce contrast regressions.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will execute Wave 34 inside `atl.publishing` (`atlas_template.html`, `atlas.css`, `atlas.js`) plus a deterministic Python contrast audit test, delivering continuous camera-scale semantic zooming, explicit DOI Neighborhood Mode above 200 nodes, `hideEdgesOnMove` density protection, migration of residual analytical `title` tooltips to `#atlas-hover-card` / `data-hover-detail`, and an automated WCAG 2.2 AA CSS custom-property contrast gate."

### 1. Continuous Semantic Zoom & `hideEdgesOnMove` (`AP-14`)
- Introduce pure helper `computeSemanticZoomTier(zoom)` in `atlas.js`:
  - `zoom < 0.35` -> `"macro"` (concise entity title only).
  - `0.35 <= zoom < 0.75` -> `"meso"` (title plus primary metric or kind badge).
  - `zoom >= 0.75` -> `"micro"` (full multi-line label including child inventory summary).
- Update Cytoscape node label formatting on camera `zoom` events without triggering ELK relayout, coalescing updates via `requestAnimationFrame` when needed so pan/zoom remains responsive.
- Enable the **Hide-Edges-On-Move Guard** (`hideEdgesOnMove: true` on Cytoscape initialization) whenever the plotted graph exceeds the density threshold (e.g., `>= DENSE_GRAPH_DOI_THRESHOLD` nodes or `>= 500` edges) so continuous dragging and zooming preserve fluid frame rates.

### 2. Degree-of-Interest (DOI) Neighborhood Mode (`AP-14`)
- Define `DENSE_GRAPH_DOI_THRESHOLD = 200`.
- When the candidate node set for the active Z-level exceeds `DENSE_GRAPH_DOI_THRESHOLD` and the user has not opted to show all nodes:
  - Select the focal anchor node: the currently selected entity if present in the level, otherwise the highest total-degree hub (deterministic tie-break by canonical `id`).
  - Extract the **2-hop neighborhood** (`distance <= 2` via undirected BFS over level edges) centered on that anchor.
  - Render an explicit, non-blocking `#doi-density-banner` directly inside `#panel-graph` above the canvas showing exact disclosure copy: `"Showing K of N nodes (DOI 2-hop neighborhood)"` together with a `"Show all N"` toggle button (`#btn-doi-show-all`).
  - Clicking `"Show all N"` toggles full rendering of all `N` nodes and updates the button to `"Return to DOI neighborhood"`. Zero silent filtering occurs at any point.

### 3. Residual Analytical `title` Tooltip Migration (`AP-20`)
- Migrate residual analytical `title` attributes on:
  - Inspector metric rows,
  - Legend and status pills (`#identity-languages-pill`, `#header-commit-pill`, `#cycle-status-pill`, `#rules-status-pill`, `#dsm-rules-status-pill`, and dynamically rendered pill elements),
  - Data/twin table headers (`<th>` elements with analytical notes),
  to `data-hover-detail` triggers wired to `#atlas-hover-card`.
- Remove the replaced native `title` attribute on each migrated element so browsers never spawn a competing native tooltip alongside `#atlas-hover-card`.
- Ensure both pointer `mouseenter`/`mouseleave` and keyboard `focus`/`blur` activate `#atlas-hover-card`, preserving WCAG 2.2 SC 1.4.13 (`Dismissible` via `Escape`, `Hoverable` via Safe Pointer Bridge, `Persistent`, zero focus theft, `CLS = 0`).

### 4. Automated WCAG 2.2 AA Contrast Audit & Token Remediation
- Add an automated pytest test parsing `:root` CSS custom properties and `:focus-visible` outline color from `src/atl/publishing/infrastructure/web_assets/atlas.css` and computing exact WCAG 2.2 relative-luminance contrast ratios:
  - `>= 4.5:1` for primary/secondary/muted text tokens and semantic `*-text` on `*-fill` pairs.
  - `>= 3.0:1` for functional UI boundary/border tokens (`--border-strong`) and focus indicator (`:focus-visible` outline color) against `--bg-surface` and `--bg-canvas`.
- Darken `--border-strong` in `atlas.css` from `#94a3b8` (`2.56:1`) to a slate token achieving `>= 3.0:1` against both `#ffffff` and `#f8fafc` (e.g., `#64748b`, which measures `4.76:1` on `#ffffff` and `4.55:1` on `#f8fafc`) while explicitly documenting `--border-subtle` (`#cbd5e1`) as decorative hairline separation outside SC 1.4.11 active UI component boundaries.

## Alternatives Considered

### Alternative A: Remove Discrete `Z0..Z3` Levels in Favor of Pure Camera Zoom
Rejected. Discrete `Z0..Z3` levels (`ADR-0023`) provide deterministic architectural scopes (`Territories`, `Modules`, `Types`, `Calls`) aligned with lens natural levels. Continuous camera-scale label tiers complement discrete levels without erasing structural boundaries.

### Alternative B: Silently Truncate Graphs Above 200 Nodes
Rejected. Silent filtering violates `AP-12` and erodes trust in deterministic repository metrics. Explicit `#doi-density-banner` disclosure with a one-click `"Show all N"` toggle keeps scope transparent and reversible.

### Alternative C: Keep Native `title` Attributes Alongside `data-hover-detail`
Rejected. Dual tooltips cause overlapping visual popups and still leak inaccessible native hints on mouse hover. Migrated analytical elements replace `title` cleanly with `data-hover-detail`.

## Consequences

- **Positive**: Smooth visual density across zoom scales, hairball prevention above 200 nodes with honest disclosure, fluid pan/zoom via `hideEdgesOnMove`, complete keyboard-accessible hover explanations for residual analytical surfaces, and CI-enforced WCAG 2.2 AA contrast ratios.
- **Negative**: Additional camera-zoom event listener work and CSS border contrast tightening (`--border-strong` becomes visibly crisper).
- **Risk & Mitigation**: Changing zoom tier labels inside Cytoscape could cause minor label flicker if fired synchronously on every wheel tick; coalesce style updates on tier transitions only (re-style strictly when `nextTier !== prevTier`).

## Related Documents

- [SPEC-0031: Continuous Semantic Zoom, Degree-of-Interest Neighborhood Mode, Residual Tooltip Migration, and Automated WCAG 2.2 AA Contrast Audit](../specs/SPEC-0031-semantic-zoom-doi-and-wcag-contrast-audit.md)
- [ADR-0028: Hover Reading Engine and WCAG 2.2 SC 1.4.13](ADR-0028-hover-reading-engine-and-wcag-1-4-13.md)
- [ADR-0029: ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow](ADR-0029-elk-web-worker-refetch-transitions-and-wcag-reflow.md)
- [ADR-0030: OOUX Chrome Consolidation, Scented Widgets, Interactive Legend, Inspector Clarity, and Complete URL SSOT](ADR-0030-ooux-chrome-scented-widgets-and-url-ssot.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
