# SPEC-0030: OOUX Chrome Consolidation, Scented Widgets, Interactive Legend, Inspector Clarity, and Complete URL SSOT

**Linked ADR:** [ADR-0030](../adr/ADR-0030-ooux-chrome-scented-widgets-and-url-ssot.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `publishing` (`src/atl/publishing/infrastructure/web_assets/atlas_template.html`, `atlas.css`, `atlas.js`)

## 1. Overview & Objectives

This specification defines the executable contract, DOM identifiers, interaction behaviors, URL hash schema, CSS layout rules, and acceptance criteria for **Wave 33 (P1 UI/UX from `design-and-ooux-reference-guide.md`: `AP-01`, `AP-08`, `AP-11`, `AP-12`, `AP-18` + Doc 01 items `#5`, `#6`, `#7` + minor `320px` topbar/pill wrap)** implementing [ADR-0030](../adr/ADR-0030-ooux-chrome-scented-widgets-and-url-ssot.md).

### Exit Criteria
1. `Project Home` omits redundant Identity Card 1 and opens directly on Quick Map Denominators, `README`/`CONTEXT-MAP`/`GLOSSARY` links, and Recent ADRs/SPECs (`AP-01`).
2. `#config-strip` auto-collapses when `window.innerHeight <= 900` showing 1-line `#config-collapsed-summary` with `#config-preview-popover` on hover (canvas `>= 75%` vertical height); `#panel-graph .subbar` is regrouped into 3 visual blocks with `#btn-graph-filters` popover (`Filters (N active)`) and `#btn-expand-graph` viewport expand toggle (`Escape` exits); `"Self-view"` badge is removed everywhere; `320px` topbar buttons and `OBJECT` pills wrap without overflow (`AP-08`, Chrome `#7`).
3. Stubs, External Boundary, Attention, and Z1 dependency filters display live counts (**Scented Widgets**); `#universal-legend-bar` renders interactive `<button aria-pressed>` filter chips with shape/icon + label + count; `#btn-global-legend` opens `#global-legend-dialog` with rendered swatches, formulas, and limits (`AP-12`, Legend `#6`).
4. `"Blast Radius"` button/mode is removed (selected reach stays outlined/badged without repainting lens fill); Inspector metrics render in a neutral 1-metric-per-row table (color strictly on declared exception/bucket); internal codes (`B1`, `B4`, `N10`, `N11`) and duplicate `Imported By` headings are removed; zero-count sections (`Effects`, `Configuration`, `Concurrency`, `Errors`) collapse to 1 line with analyzed denominator; Inspector scrolls to top on entity change (`AP-11`, Inspector `#6`).
5. Z0/Z1/Z2 compound boxes render clickable next-level inventory with `+N more` overflow; Z-level buttons use `Territories` / `Modules` / `Types` / `Calls`; Z3 displays plotted/total denominator (Box Inventory `#5`).
6. `#v=1&...` URL hash SSOT serializes and restores `mode` (`diff`), `base`, `target`, `ext`, `dep`, and `lfilt` (`AP-18`).
7. All acceptance criteria (`AC-01` through `AC-12`) pass automated verification.

## 2. Exact DOM Identifiers & Markup Contracts

| DOM ID / Selector | Element / Location | Contract |
| :--- | :--- | :--- |
| `#config-strip` | Config header shell | Starts collapsed (`hidden` + `aria-expanded="false"` on `#btn-toggle-config-strip`) when `window.innerHeight <= 900` unless overridden by saved user toggle. |
| `#config-collapsed-summary` | Inside `.config-strip-bar` | Visible 1-line summary when `#config-strip` is collapsed; triggers `#config-preview-popover` on hover/focus (`300ms` Hover Intent Delay). |
| `#config-preview-popover` | Bound to `#config-collapsed-summary` | Safe, read-only popover showing project, branch, commit, scope, and active lens summary on hover without mutating state. |
| `#btn-graph-filters` | `#panel-graph .subbar` Block 2 | `<button type="button">` labeled `Filters (N active)` (or `Filters (0 active)`) toggling the graph filters popover containing `#chk-show-stubs`, `#chk-show-external-boundary`, `#attention-filter-select`, and `#z1-dep-filter`. |
| `#graph-filters-popover` | Bound to `#btn-graph-filters` | Consolidates secondary graph filters with Scented Widget live counts. Dismissible with `Escape`. |
| `#btn-expand-graph` | `#panel-graph .subbar` Block 3 | `<button type="button" aria-pressed="false|true">` toggling **Viewport Expand Graph** mode (canvas fills viewport above toolbar); `Escape` exits expanded mode cleanly. |
| `#btn-global-legend` | Beside `#universal-legend-bar` | `<button type="button">` opening `#global-legend-dialog`. |
| `#global-legend-dialog` | Root dialog container | `<dialog id="global-legend-dialog">` (**Global Sectioned Legend**) organized by section (Node Shapes/Kinds, Edge Styles, Active Lens Scale & Formula, Limits & Absence Rules) with real rendered swatches. |
| `#universal-legend-bar` | Above active canvas panel | Contains interactive `<button type="button" class="legend-item legend-filter-btn" aria-pressed="true|false">` chips (**Interactive Legend Filter**) with shape/icon + label + live count. |
| `#identity-self-badge` | Removed from UI | `"Self-view"` badge MUST NOT render in identity header, tooltips, or export strings. |

## 3. `Project Home` Deduplication Contract (`AP-01`)

- `renderProjectHomeInspector(body, commit)` MUST NOT render Identity Card 1 duplicating `Project`, `Commit`, `Branch`, or `Languages` already present in the top bar/header.
- First visible section of `Project Home` is **Quick Map Denominators** (actionable counts linking into Blueprint/Treemap/DSM/Analytics).
- Immediately followed by versioned documentation entries (`README.md`, `CONTEXT-MAP.md`, `GLOSSARY.md` displaying `path @ sha` when present, or honest absence state) and **Recent ADRs/SPECs**.

## 4. Chrome Consolidation & `320px` Wrap Contract (`AP-08`, Chrome `#7`)

### 4.1 Auto-Collapse on `window.innerHeight <= 900`
- On Cockpit initialization, if `window.innerHeight <= 900` and no explicit user preference overrides it, collapse `#config-strip` (`hidden = true`, `#btn-toggle-config-strip` `aria-expanded="false"`, `#config-collapsed-summary` visible).
- Target canvas budget: `#graph-frame` / active canvas retains `>= 75%` of vertical viewport height when collapsed.
- Hovering/focusing `#config-collapsed-summary` reveals `#config-preview-popover` honoring WCAG 2.2 SC 1.4.13 (`ADR-0028`).

### 4.2 3-Block `#panel-graph .subbar`
Group `.subbar` children inside three semantic `<div class="subbar-group">` blocks separated by subtle hairline dividers:
1. **Block 1 — Scale & Scope**:
   - Semantic zoom segmented buttons (`data-zoom="0..3"`) labeled `Territories`, `Modules`, `Types`, `Calls`.
   - `#graph-breadcrumb` (`#scope-context-select`, `#scope-module-select`, `#scope-class-select`).
   - Compact `#scope-status-pill`, `#cycle-status-pill`, `#rules-status-pill`.
2. **Block 2 — Filters & Encoding**:
   - `Size` selector (`#graph-size-metric`).
   - `#btn-graph-filters` (`Filters (N active)`) opening `#graph-filters-popover` containing:
     - `#chk-show-stubs` + `#show-stubs-label` with live count.
     - `#chk-show-external-boundary` + `#show-external-boundary-label` with live count.
     - `#attention-filter-select` options with live counts.
     - `#z1-dep-filter` options with live counts + `#btn-z1-collapse-all` / `#btn-z1-expand-all`.
3. **Block 3 — Camera**:
   - `#graph-zoom-pct`, `#btn-zoom-out`, `#btn-zoom-in`, `#btn-zoom-fit`.
   - `#btn-expand-graph` toggling `.graph-viewport-expanded` on `#panel-graph` / workspace shell; `Escape` restores normal layout and sets `aria-pressed="false"`.

### 4.3 `"Self-view"` Removal & `320px` Reflow
- Remove `"Self-view"` badge HTML (`#identity-self-badge`) and `"Self-view"` / `"(Self-view)"` / `"· Self-view"` tags from `atlas.js` runtime rendering and SVG/PNG/Markdown exports.
- Under `@media (max-width: 320px)`, topbar action buttons and `OBJECT` pills MUST wrap cleanly (`flex-wrap: wrap; max-width: 100%; min-width: 0`) with zero horizontal page overflow (`document.documentElement.scrollWidth <= window.innerWidth`).

## 5. Scented Widgets & Legend Contract (`AP-12`, Legend `#6`)

### 5.1 Scented Widget Counts
- Update live count text on filter controls whenever commit, scope, Z-level, or filter state changes:
  - Stubs: `Show Stubs (<N>)` (or `Show Stubs (<N> hidden)` when unchecked).
  - External Boundary: `External Boundary (<N>)`.
  - Attention filter options: `All entities (<N>)`, `Hotspots (<N>)`, `All Dormant (<N>)`, `Risk Dormancy (<N>)`, `Structural Orphans (<N>)`, `Hide Frozen (<N>)`.
  - Z1 dependency filter options: `All dependencies (<N>)`, `Internal to context (<N>)`, `Cross-context only (<N>)`, `Cycles only (<N>)`.
- `#btn-graph-filters` updates its label dynamically to `Filters (<activeCount> active)` where `activeCount` counts non-default filter states (stubs hidden, external shown, attention `!== "all"`, Z1 dep `!== "all"`).

### 5.2 Interactive Legend Filter (`#universal-legend-bar`)
- Each swatch item rendered by `renderUniversalLegend()` MUST be a `<button type="button" class="legend-item legend-filter-btn" aria-pressed="true|false">` (not a passive `<span>`).
- Each button renders **shape/icon + label + live count** (colorblind-safe redundant coding; dashed border for dashed encodings).
- Clicking a legend button toggles filtering for that category (updating `state.legendFilter`), updates `aria-pressed`, refreshes visible canvas elements or styling without losing lens scale, and calls `syncAtlasHashState()`.

### 5.3 Global Sectioned Legend (`#btn-global-legend` → `#global-legend-dialog`)
- Add `#btn-global-legend` button beside `#universal-legend-bar` (or right end of legend strip) opening `<dialog id="global-legend-dialog">`.
- Render sections with pure safe DOM (`el`/`textContent`, zero `innerHTML`):
  1. **Node Types & Shapes** (real rendered swatches/icons for Territory/Context, Module, Class/Type, Function/Method, Stub, External Package).
  2. **Edge & Relationship Styles** (solid, dashed, cycle SCC, forbidden/violation, expected missing).
  3. **Active Lens Encoding & Formula** (color scale, min/max/unit, formula text).
  4. **Limits & Absence Semantics** (`N/A` vs `0`, static analysis disclaimers, versioned rule/effect tables).

## 6. Neutral Inspector & Reach Outline Contract (`AP-11`, Inspector `#6`)

- **Remove `"Blast Radius"` button/mode**: Remove the Inspector `"Blast Radius"` toggle button (`btn-blast-active`). Selecting an entity keeps the active lens fill color intact and highlights upstream/downstream reach purely via node border outlines and directional badges.
- **Neutral 1-Metric-Per-Row Table**: Render Inspector metrics in a clean `<table>` (1 metric per row, label | tabular value | unit/denominator). Use neutral text/border tokens for standard metrics; reserve saturated color badges exclusively for declared exceptions or classification buckets (e.g., cycle, violation, risk dormancy, conflict).
- **Clean Headings**: Remove internal implementation codes (`B1`, `B4`, `N10`, `N11`) and duplicate `Imported By` headings from all user-visible Inspector titles and section headers.
- **Collapsed Zero Sections**: When `Effects`, `Configuration`, `Concurrency`, or `Errors` has zero collected items for the selected entity, collapse the section to a single line displaying the honest analyzed denominator (e.g., `Effects: 0 collected · 14 calls analyzed`).
- **Auto-Scroll to Top**: Whenever `renderInspector()` renders a different entity ID than the previous render, reset the Inspector scroll container's `scrollTop = 0`.

## 7. Clickable Box Inventory & Z-Level Contract (Box Inventory `#5`)

- Semantic zoom button labels:
  - `data-zoom="0"` → `Territories`
  - `data-zoom="1"` → `Modules`
  - `data-zoom="2"` → `Types`
  - `data-zoom="3"` → `Calls`
- **Next-Level Inventory Inside Z0/Z1/Z2 Boxes**:
  - Render clickable child items inside Z0 (`Territories` listing child modules), Z1 (`Modules` listing child types/functions), and Z2 (`Types` listing child methods/fields) boxes (or equivalent interactive canvas/overlay list).
  - Cap visible inline entries to keep boxes legible and append a clickable `+N more` overflow item that drills into the parent entity at the next Z-level.
- **Z3 Denominator**: When viewing `Z3` (`Calls`), display an explicit `plotted / total` denominator (e.g., `Calls: 42 / 128 plotted`) in `#scope-status-pill` or the subbar status area.

## 8. Complete URL Hash SSOT Contract (`AP-18`)

Extend `serializeAtlasHashState(stateObj, commit)` and `parseAtlasHashState(hashStr)` for `#v=1&...` with the following keys:

| Hash Key | State Field | Valid Values | Default |
| :--- | :--- | :--- | :--- |
| `mode` | `state.diffMode` | `""` \| `"diff"` | `""` |
| `base` | `state.diffBase` | commit SHA string (`[0-9a-f]{7,40}`) or `""` | `""` |
| `target` | `state.diffTarget` | commit SHA string (`[0-9a-f]{7,40}`) or `""` | `""` |
| `ext` | `state.showExternalBoundary` | `"1"` \| `"0"` | `"0"` |
| `dep` | `state.z1DepFilter` | `"all"` \| `"internal"` \| `"cross"` \| `"cycles"` | `"all"` |
| `lfilt` | `state.legendFilter` | category key string (or comma-separated keys) or `""` | `""` |

- `applyParsedStateFields()` validates each parameter defensively, updates the corresponding DOM control (`#chk-show-external-boundary`, `#z1-dep-filter`, diff pickers, legend button `aria-pressed`), and records missing references without throwing.
- Every user interaction modifying Diff mode/base/target, External Boundary, Z1 dependency filter, or Legend category filter calls `syncAtlasHashState()`.

## 9. Acceptance Criteria Matrix

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | `renderProjectHomeInspector()` omits redundant Identity Card 1 and opens on Quick Map Denominators + `README`/`CONTEXT-MAP`/`GLOSSARY` + Recent ADRs/SPECs. | DOM / unit test |
| `AC-02` | `#config-strip` auto-collapses when `window.innerHeight <= 900`, showing `#config-collapsed-summary` with `#config-preview-popover` on hover. | Layout / interaction test |
| `AC-03` | `#panel-graph .subbar` has 3 visual blocks (Scale & Scope, Filters & Encoding with `#btn-graph-filters` popover `Filters (N active)`, Camera with `#btn-expand-graph` + `Escape` exit). | DOM / keyboard test |
| `AC-04` | `"Self-view"` badge/label is absent from identity UI, templates, and export labels. | Static / DOM test |
| `AC-05` | At `320px` viewport width, topbar buttons and `OBJECT` pills wrap with zero horizontal page overflow. | CSS / reflow test |
| `AC-06` | Stubs, External Boundary, Attention, and Z1-dep filters display live counts (**Scented Widgets**); `#btn-graph-filters` displays active count. | DOM / unit test |
| `AC-07` | `#universal-legend-bar` renders interactive `<button aria-pressed>` chips with shape/icon + label + count; clicking toggles filtering and syncs URL hash. | DOM / interaction test |
| `AC-08` | `#btn-global-legend` opens `#global-legend-dialog` organized by section with rendered swatches, formulas, and limits. | DOM / interaction test |
| `AC-09` | `"Blast Radius"` button/mode is removed; selecting an entity preserves lens fill and highlights reach with outlines/badges. | DOM / style test |
| `AC-10` | Inspector metrics use neutral 1-metric-per-row table; internal codes (`B1`, `B4`, `N10`, `N11`) and duplicate `Imported By` headings are absent; zero sections collapse to 1 line with denominator; Inspector scrolls to top on entity change. | DOM / unit test |
| `AC-11` | Z-level buttons use `Territories` / `Modules` / `Types` / `Calls`; Z0/Z1/Z2 boxes show clickable next-level inventory with `+N more` overflow; Z3 displays plotted/total denominator. | DOM / interaction test |
| `AC-12` | `serializeAtlasHashState` / `parseAtlasHashState` round-trip `mode`, `base`, `target`, `ext`, `dep`, and `lfilt` cleanly with defensive validation. | Unit / round-trip test |

## 10. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] Every acceptance criterion fails against baseline `45cc3ac` (`Project Home` still renders Identity Card 1, `#config-strip` starts expanded, `.subbar` is ungrouped without `#btn-graph-filters` or `#btn-expand-graph`, `"Self-view"` badge/tags exist, legend renders passive `<span>` swatches without `#btn-global-legend`, `"Blast Radius"` button exists, internal codes/uncollapsed zero sections exist, Z buttons use old labels, and `serializeAtlasHashState` lacks `mode`/`base`/`target`/`ext`/`dep`/`lfilt`).
  - [x] Zero backend Python schema or API endpoint changes required.
- **Out of Scope**:
  - Backend synthesis changes, new ELK worker protocols (covered in Wave 32 `ADR-0029`/`SPEC-0029`), and Sigma.js/WebGL migration.
