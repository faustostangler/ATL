# SPEC-0031: Continuous Semantic Zoom, Degree-of-Interest Neighborhood Mode, Residual Tooltip Migration, and Automated WCAG 2.2 AA Contrast Audit

**Linked ADR:** [ADR-0031](../adr/ADR-0031-semantic-zoom-doi-and-wcag-contrast-audit.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `publishing` (`src/atl/publishing/infrastructure/web_assets/atlas_template.html`, `atlas.css`, `atlas.js`) + pytest contrast verification

## 1. Overview & Objectives

This specification defines the executable contracts, thresholds, DOM identifiers, WCAG 2.2 AA luminance rules, and acceptance criteria for **Wave 34 (P2 UI/UX from `design-and-ooux-reference-guide.md`: `AP-14`, `AP-20` residual, and WCAG 2.2 AA contrast audit)** implementing [ADR-0031](../adr/ADR-0031-semantic-zoom-doi-and-wcag-contrast-audit.md).

### Exit Criteria
1. Pure function `computeSemanticZoomTier(zoom)` drives continuous camera-scale label density across 3 tiers (`< 0.35`, `0.35..0.75`, `>= 0.75`) without triggering ELK relayout (`AP-14`).
2. **Hide-Edges-On-Move Guard** (`hideEdgesOnMove: true`) activates automatically above the density threshold to preserve pan/zoom responsiveness (`AP-14`).
3. When a Z-level exceeds `DENSE_GRAPH_DOI_THRESHOLD = 200` nodes, **Degree-of-Interest Neighborhood** mode renders the focal or top-degree hub plus its 2-hop neighborhood alongside an explicit `#doi-density-banner` (`"Showing K of N nodes (DOI 2-hop neighborhood)"`) and `"Show all N"` toggle button — zero silent filtering (`AP-14`).
4. Residual analytical `title` tooltips on Inspector metric rows, legend/status pills, and table headers are migrated to `#atlas-hover-card` / `data-hover-detail` triggers supporting both pointer hover and keyboard focus per WCAG 2.2 SC 1.4.13 (`AP-20` residual).
5. Automated WCAG 2.2 AA relative-luminance contrast test parses core CSS custom properties and focus tokens from `atlas.css` (`>= 4.5:1` for primary/secondary/muted text and semantic `*-text`/`*-fill` pairs, `>= 3.0:1` for `--border-strong` UI boundary and `:focus-visible` outline tokens).
6. All acceptance criteria (`AC-01` through `AC-08`) pass automated verification.

## 2. Continuous Semantic Zoom & `hideEdgesOnMove` Contract (`AP-14`)

### 2.1 `computeSemanticZoomTier(zoom)`
Define pure function `computeSemanticZoomTier(zoom)` in `atlas.js`:

| Input Camera Scale (`zoom`) | Returned Tier | Node Label Representation |
| :--- | :--- | :--- |
| `zoom < 0.35` (or non-finite / `<= 0` guarded to `"macro"`) | `"macro"` | Concise entity title only (no metric line, no child inventory). |
| `0.35 <= zoom < 0.75` | `"meso"` | Entity title + primary metric or kind badge (single compact subtitle). |
| `zoom >= 0.75` | `"micro"` | Full multi-line label including child inventory summary when available. |

- Track `lastSemanticZoomTier` on the active Cytoscape view.
- On Cytoscape `"zoom"` events, recompute `computeSemanticZoomTier(cy.zoom())`. Update node label styling **only when the tier changes** (`nextTier !== lastSemanticZoomTier`) to avoid redundant per-tick restyling.
- Tier changes MUST NOT invoke `runElkLayoutInWorker` or modify node coordinates, camera position, URL hash, or selection.

### 2.2 `hideEdgesOnMove` Density Guard
- Enable Cytoscape `hideEdgesOnMove` whenever the rendered graph exceeds the density threshold: `nodes.length >= DENSE_GRAPH_DOI_THRESHOLD || edges.length >= DENSE_GRAPH_EDGE_THRESHOLD` (with `DENSE_GRAPH_EDGE_THRESHOLD = 500`).
- Below the threshold, `hideEdgesOnMove` remains `false` so small graphs keep full edge visibility during panning.

## 3. Degree-of-Interest (DOI) Neighborhood Mode Contract (`AP-14`)

### 3.1 Constants & Subgraph Algorithm
- `const DENSE_GRAPH_DOI_THRESHOLD = 200;`
- `const DOI_NEIGHBORHOOD_HOPS = 2;`
- Pure helper `computeDoiNeighborhood(nodes, edges, anchorId, maxHops)`:
  1. If `nodes.length <= DENSE_GRAPH_DOI_THRESHOLD`, return all node IDs with `doiActive: false`.
  2. Choose anchor:
     - Use `anchorId` (currently selected entity) if it exists in `nodes`.
     - Otherwise pick the node with the highest undirected degree (`inDegree + outDegree`) within `edges`, breaking ties deterministically by ascending canonical `id`.
  3. Run BFS over undirected adjacency lists up to depth `maxHops = 2`, collecting visited node IDs (`K = visibleIds.size`, `N = nodes.length`).
  4. Return `{ doiActive: true, anchorId, visibleIds, shownCount: K, totalCount: N }`.

### 3.2 Explicit Disclosure Banner (`#doi-density-banner`)

| DOM ID / Selector | Element / Location | Contract |
| :--- | :--- | :--- |
| `#doi-density-banner` | Inside `#panel-graph`, above `#graph-frame` | `role="status"` banner, `hidden` when `nodes.length <= DENSE_GRAPH_DOI_THRESHOLD`. When DOI mode is active, displays exact copy: `Showing <K> of <N> nodes (DOI 2-hop neighborhood)`. When user expands to full view, displays: `Showing all <N> of <N> nodes (full graph)`. |
| `#btn-doi-show-all` | Inside `#doi-density-banner` | `<button type="button">` labeled `Show all <N>` when filtered; toggles to `Return to DOI neighborhood` when expanded. |

- Toggling `#btn-doi-show-all` flips `state.doiShowAll` (scoped to current graph view), re-renders the Blueprint graph with the updated node set, and preserves existing selection.
- When `nodes.length <= DENSE_GRAPH_DOI_THRESHOLD`, `#doi-density-banner` stays `hidden`.
- Zero silent node omission is permitted.

## 4. Residual `title` Tooltip Migration Contract (`AP-20`)

### 4.1 Scope of Migrated Surfaces
Replace residual native `title` attributes with `data-hover-detail` (and remove `title`) on analytical surfaces:
1. **Inspector Metric Rows**: Every metric row label or cell carrying an explanatory formula/denominator/note uses `data-hover-detail` and is keyboard-focusable (`tabindex="0"` when not already interactive).
2. **Legend & Status Pills**: `#identity-languages-pill`, `#header-commit-pill`, `#cycle-status-pill`, `#rules-status-pill`, `#dsm-rules-status-pill`, and dynamically rendered analytical status pills in Inspector/legend use `data-hover-detail`.
3. **Table Headers**: Analytical `<th>` headers carrying metric/column explanations in Inspector, Investigate, DSM/Analytics twin tables use `data-hover-detail` (with `tabindex="0"` when non-button).

### 4.2 Behavior & SC 1.4.13 Guarantees
- Hover (`mouseenter` after `150ms` Hover Intent Delay) and keyboard focus (`focusin`) on any `[data-hover-detail]` element display the text inside `#atlas-hover-card` using safe DOM (`textContent`, zero `innerHTML`).
- Leaving the element triggers the `200ms` Safe Pointer Bridge grace window so moving the pointer onto `#atlas-hover-card` keeps it open (**Hoverable**).
- Pressing `Escape` dismisses `#atlas-hover-card` without clearing entity selection (**Dismissible**).
- No auto-dismiss timer while hovered or focused (**Persistent**); zero focus theft; `CLS = 0`.
- Migrated elements MUST NOT retain a competing native `title` attribute.

## 5. Automated WCAG 2.2 AA Contrast Audit Contract

### 5.1 Relative Luminance & Contrast Formula
Implement deterministic pure helpers in pytest (e.g., `tests/publishing/test_wcag_contrast.py`):
- Parse `:root { ... }` CSS custom properties (`--name: #rrggbb;`) and `:focus-visible` outline hex color from `src/atl/publishing/infrastructure/web_assets/atlas.css`.
- Convert sRGB channel `c` in `[0, 1]`:
  - `c / 12.92` if `c <= 0.03928` else `((c + 0.055) / 1.055) ** 2.4`.
- Relative luminance: `L = 0.2126 * R + 0.7152 * G + 0.0722 * B`.
- Contrast ratio: `(max(L1, L2) + 0.05) / (min(L1, L2) + 0.05)`.

### 5.2 Enforced Token Pairs & Thresholds

| Category | Token Pair | Minimum Ratio | Baseline Status |
| :--- | :--- | :--- | :--- |
| Primary text | `--text-primary` on `--bg-surface` | `>= 4.5:1` | `17.85:1` (Pass) |
| Primary text | `--text-primary` on `--bg-canvas` | `>= 4.5:1` | `17.06:1` (Pass) |
| Secondary text | `--text-secondary` on `--bg-surface` | `>= 4.5:1` | `10.35:1` (Pass) |
| Secondary text | `--text-secondary` on `--bg-subtle` | `>= 4.5:1` | `9.45:1` (Pass) |
| Muted text | `--text-muted` on `--bg-surface` | `>= 4.5:1` | `7.58:1` (Pass) |
| Semantic pills | `--hero-text`/`--hero-fill`, `--amber-*`, `--purple-*`, `--blue-*`, `--green-*`, `--teal-*`, `--rose-*`, `--slate-*` | `>= 4.5:1` | All Pass (`7.24:1` to `15.56:1`) |
| UI boundary | `--border-strong` on `--bg-surface` | `>= 3.0:1` | `2.56:1` (Fail at `bc6b622` -> remediate to `#64748b` or darker) |
| UI boundary | `--border-strong` on `--bg-canvas` | `>= 3.0:1` | Remediate alongside `--border-strong` |
| Focus indicator | `:focus-visible` outline color on `--bg-surface` | `>= 3.0:1` | `6.70:1` (Pass) |

- Purely decorative hairline token `--border-subtle` (`#cbd5e1`) is excluded from the `>= 3.0:1` functional boundary gate because it never serves as the sole visual boundary of interactive controls.

## 6. Acceptance Criteria Matrix

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | `computeSemanticZoomTier(zoom)` returns `"macro"` for `< 0.35`, `"meso"` for `0.35 <= zoom < 0.75`, and `"micro"` for `>= 0.75` (with safe fallback on non-finite input). | JS/unit test |
| `AC-02` | Cytoscape `"zoom"` handler updates node label tier strictly when `nextTier !== lastSemanticZoomTier` without triggering ELK relayout. | Static / JS interaction test |
| `AC-03` | `hideEdgesOnMove` is enabled when `nodes.length >= DENSE_GRAPH_DOI_THRESHOLD` or `edges.length >= 500`. | Static / unit test |
| `AC-04` | `DENSE_GRAPH_DOI_THRESHOLD = 200` triggers `computeDoiNeighborhood` returning focal (or highest-degree hub) plus 2-hop neighborhood when `N > 200`. | JS/unit test |
| `AC-05` | `#doi-density-banner` displays `"Showing K of N nodes (DOI 2-hop neighborhood)"` and `#btn-doi-show-all` (`"Show all N"`) toggles full rendering transparently; hidden when `N <= 200`. | DOM / interaction test |
| `AC-06` | Residual analytical `title` attributes on Inspector metric rows, legend/status pills, and analytical table headers are replaced by `data-hover-detail` with zero competing `title`. | Static / DOM test |
| `AC-07` | `[data-hover-detail]` triggers open `#atlas-hover-card` on both hover (`150ms`) and keyboard focus, dismiss on `Escape`, stay hoverable (`200ms` bridge), and never steal focus. | DOM / interaction test |
| `AC-08` | Automated pytest WCAG 2.2 AA contrast test parses `atlas.css` custom properties and passes `>= 4.5:1` for text/semantic pairs and `>= 3.0:1` for `--border-strong` and `:focus-visible`. | Pytest contrast test |

## 7. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] `AC-01` through `AC-07` fail against baseline `bc6b622` (`computeSemanticZoomTier`, `DENSE_GRAPH_DOI_THRESHOLD`, `#doi-density-banner`, `#btn-doi-show-all`, `hideEdgesOnMove`, and `data-hover-detail` migration are absent).
  - [x] `AC-08` catches a real baseline defect (`--border-strong: #94a3b8` measures `2.56:1` against `#ffffff`, below `3.0:1`).
- **Out of Scope**:
  - Sigma.js/WebGL engine migration, dark-mode theme introduction, and backend Python synthesis/API changes.
