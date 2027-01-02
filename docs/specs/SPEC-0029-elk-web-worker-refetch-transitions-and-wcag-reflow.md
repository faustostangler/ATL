# SPEC-0029: ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow

**Linked ADR:** [ADR-0029](../adr/ADR-0029-elk-web-worker-refetch-transitions-and-wcag-reflow.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `publishing` (`src/atl/publishing/infrastructure/web_assets/atlas_template.html`, `atlas.css`, `atlas.js`)

## 1. Overview & Objectives

This specification defines the executable contract, DOM identifiers, CSS rules, keyboard bindings, worker message protocol, and acceptance criteria for **Wave 32 (P0 UI/UX: `AP-13`, `AP-17`, `AP-21`, `AP-22`, and Wave 31 `#lens-guide-popover` Escape residual)** implementing [ADR-0029](../adr/ADR-0029-elk-web-worker-refetch-transitions-and-wcag-reflow.md).

### Exit Criteria
1. ELK layout executes off the main thread in an inline `Blob` Web Worker fenced by `graphRenderGen`, with graceful synchronous fallback and zero `eval(` or `new Function(`.
2. Lens-only switches invoke `restyleBlueprintForLens()` with zero element removal and zero relayout; topology refetches keep previous graph visible at `opacity: 0.55` (`.is-refetching`), set `aria-busy="true"` on `#graph-frame`, and announce `"Updating view..."` in `#live-status` (`role="status"`).
3. Shortcut collision is resolved (`Alt+1..6` for projection tabs, `0..3` for Z0..Z3 gated by persisted `#chk-disable-single-key-shortcuts` in `#help-dialog`), and shortcut labels adapt between `Cmd+K` and `Ctrl+K`.
4. `#graph-a11y-table` and `#treemap-a11y-table` exist inside `<details class="a11y-table-fallback">` and populate via safe pure-DOM APIs.
5. CSS defines `container-type: inline-size`, `640px` and `320px` reflow stacking Stage + Inspector vertically, `scroll-padding-top: 64px`, `>= 24x24px` hit targets (`44x44px` under `@media (pointer: coarse)`), and `@media (prefers-contrast: more)` token overrides.
6. Pressing `Escape` closes `#lens-guide-popover` whether opened by hover, focus, or click without clearing committed entity selection.
7. All acceptance criteria (`AC-01` through `AC-10`) pass automated verification.

## 2. Exact DOM Identifiers & Markup Contracts

| DOM ID | Element / Location | Contract |
| :--- | :--- | :--- |
| `#live-status` | Root live region | Must carry `role="status"` and `aria-live="polite"`. Announces `"Updating view..."` when refetch begins. |
| `#graph-frame` | `#panel-graph` canvas wrapper | Receives `aria-busy="true"` and class `.is-refetching` during async worker relayout; resets to `aria-busy="false"` and removes `.is-refetching` on atomic swap or error fallback. |
| `#graph-a11y-details` | `#panel-graph` below `#graph-frame` | `<details class="a11y-table-fallback" id="graph-a11y-details">` wrapping summary and `#graph-a11y-table`. |
| `#graph-a11y-table` | Inside `#graph-a11y-details` | Semantic `<table>` with visually hidden `<caption>`, `<th scope="col">` headers (`Entity`, `Kind`, `Zone`, `Metric`, `Dependents (↑)`, `Dependencies (↓)`), and pure-DOM rows synced on Blueprint render/restyle. |
| `#treemap-a11y-details` | `#panel-treemap` below `#treemap-frame` | `<details class="a11y-table-fallback" id="treemap-a11y-details">` wrapping summary and `#treemap-a11y-table`. |
| `#treemap-a11y-table` | Inside `#treemap-a11y-details` | Semantic `<table>` with visually hidden `<caption>`, `<th scope="col">` headers (`Entity`, `Kind`, `Parent`, `Metric Value`, `Share`), and pure-DOM rows synced on Treemap render. |
| `#chk-disable-single-key-shortcuts` | Inside `#help-dialog` | `<input type="checkbox" id="chk-disable-single-key-shortcuts">` persisted in `localStorage`. When checked, disables unmodified single-key shortcuts (SC 2.1.4). |
| `#lens-guide-popover` | Bound to `#lens-label-trigger` | Dismissed cleanly on `Escape` regardless of whether opened via hover, focus, or click. |

## 3. Inline `Blob` Web Worker Contract (`AP-13`)

### 3.1 Worker Instantiation & Security Hygiene
- Construct worker source as a pure JavaScript string using `new Blob([source], { type: "application/javascript" })` and `URL.createObjectURL(blob)`.
- Release Blob URL cleanly once no longer needed or when worker creation fails (`URL.revokeObjectURL`).
- **Forbidden**: `eval(`, `new Function(`, external network/CDN worker scripts.

### 3.2 Message Protocol & `graphRenderGen` Cancellation
- Request message payload:
  ```json
  { "gen": 42, "graph": { "id": "root", "children": [], "edges": [], "layoutOptions": {} } }
  ```
- Success response payload:
  ```json
  { "gen": 42, "ok": true, "positions": { "<nodeId>": { "x": 0, "y": 0, "width": 0, "height": 0 } } }
  ```
- Error response payload:
  ```json
  { "gen": 42, "ok": false, "error": "<message>" }
  ```
- **Stale Response Guard**: Handler MUST immediately discard any message where `msg.gen !== graphRenderGen`.
- **Graceful Sync Fallback**: If `typeof Worker === "undefined"`, Blob creation throws, worker reports `ok: false`, or worker fires `error`, invoke `runFallbackLayout()` (`breadthfirst` / `grid` or synchronous ELK) only if `gen === graphRenderGen`, clearing `.is-refetching` and `aria-busy="false"`.

## 4. Refetch & Lens Restyle Contract (`AP-17`)

### 4.1 `restyleBlueprintForLens()`
- Invoked when ONLY `state.activeLens` changes while `panel-graph` is active and topology (commit, diff, scope, Z-level, filter inclusion, rules) is unchanged.
- MUST NOT call `cy.elements().remove()`.
- MUST NOT dispatch ELK layout or spawn a worker run.
- Updates Cytoscape node/edge style data (`lens` color/border/badge classes), universal legend, `#graph-a11y-table` metric column, and hover card data in place within a single `cy.batch(...)` pass.

### 4.2 Non-Destructive Refetch Transition
- On topology change when a previous graph is already mounted (`cyInstance.elements().length > 0`):
  1. Do NOT call `cy.elements().remove()` before layout finishes.
  2. Add `.is-refetching` (`opacity: 0.55`) to `#graph-frame` / `#cy-container`.
  3. Set `#graph-frame.setAttribute("aria-busy", "true")`.
  4. Call `announceStatus("Updating view...")` updating `#live-status` (`role="status"`).
  5. When worker returns matching `gen`, atomically remove old elements, add new elements with precomputed positions inside `cy.batch(...)`, remove `.is-refetching`, set `aria-busy="false"`, restore/fit viewport, update `#graph-a11y-table`, and update minimap.
- Zero continuous pulsing animation exceeding 3 cycles; respect `@media (prefers-reduced-motion: reduce)`.

## 5. Keyboard, Single-Key Guard & Platform Label Contract (`AP-22`)

### 5.1 Non-Colliding Shortcut Map

| Shortcut | Action | Gated by `#chk-disable-single-key-shortcuts`? |
| :--- | :--- | :--- |
| `Ctrl+K` / `Cmd+K` | Open Quick Search (`#search-dialog`) | No (modifier shortcut) |
| `Alt+1` .. `Alt+6` | Switch projection tabs (`panel-graph`, `panel-treemap`, `panel-dsm`, `panel-tree`, `panel-analytics`, `panel-investigate`) | No (modifier shortcut) |
| `Alt+ArrowLeft` / `Alt+ArrowRight` | Navigate history back / forward | No (modifier shortcut) |
| `0` .. `3` | Set semantic zoom `Z0` .. `Z3` on `panel-graph` | **Yes** |
| `/` | Open Quick Search | **Yes** |
| `?` | Open Help dialog | **Yes** |
| `Space` | Toggle timeline Play/Pause (when focus not on button/link/input) | **Yes** |
| `Escape` | Dismiss top hover/popover surface (including `#lens-guide-popover`) before deselection | No |

### 5.2 Persistence & Platform Label
- `#chk-disable-single-key-shortcuts` reads/writes `localStorage` key `"atl.disableSingleKeyShortcuts"` (`"true"` / `"false"`).
- Platform detection helper returns `"Cmd+K"` when platform matches Apple (`Mac`, `iPhone`, `iPad`, `iPod`) and `"Ctrl+K"` otherwise. Displayed shortcut hints in `#tools-popover`, `#search-dialog`, and `#help-dialog` update dynamically on init.

## 6. CSS Reflow, Hit Targets & High Contrast Contract (`AP-21`, `AP-22`)

- **Container Queries**: Apply `container-type: inline-size` on `.workspace-shell` / `.panel-inner` (or equivalent primary stage wrapper).
- **Reflow Breakpoints**:
  - `@media (max-width: 640px)`: stack `.content-split` / Stage + Permanent Inspector vertically (`flex-direction: column` or single-column grid), allow `.subbar` and `.axis-bar` controls to wrap without horizontal overflow.
  - `@media (max-width: 320px)`: ensure zero horizontal page scroll (`width: 100%; min-width: 0; overflow-wrap: anywhere` on text/headers; compact padding).
- **Focus Not Obscured (SC 2.4.11)**: Apply `scroll-padding-top: 64px` on `html` and primary scrollable containers.
- **Target Size Minimum (SC 2.5.8)**: Enforce `min-width: 24px; min-height: 24px` on interactive controls (`.btn`, `.btn-sm`, `.btn-icon`, `.seg-btn`, `.tab-btn`, popover triggers).
- **Coarse Pointer Touch Targets (SC 2.5.5)**: Under `@media (pointer: coarse)`, enforce `min-width: 44px; min-height: 44px` on `.btn`, `.btn-icon`, `.seg-btn`, `.tab-btn`, and primary icon buttons.
- **High Contrast Mode**: Under `@media (prefers-contrast: more)`, override `--border`, `--text-primary`, `--text-secondary`, and focus outline tokens for stronger luminance separation in both light and dark themes.
- **Refetch Visual Style**:
  ```css
  #graph-frame.is-refetching #cy-container,
  #graph-frame.is-refetching .cy-container {
    opacity: 0.55;
    transition: opacity 150ms ease;
  }
  ```

## 7. `#lens-guide-popover` Escape Dismiss Contract (Wave 31 Residual)

- In `dismissTopHoverSurface()`, after checking `lensGuideController.dismiss()`, check whether `#lens-guide-popover` is open in DOM (`matches(":popover-open") || classList.contains("is-open")`).
- If open: call `closeAllTopbarPopovers("")`, reset `lensGuideController`, set `aria-expanded="false"` on `#lens-label-trigger`, return focus to `#lens-label-trigger` if focus was inside the popover, and return `true` so `Escape` never falls through to deselecting the active graph entity.

## 8. Acceptance Criteria Matrix

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Inline `Blob` Web Worker helper exists in `atlas.js` with `graphRenderGen` stale-response guard and sync fallback; `eval(` and `new Function(` count is `0`. | Static / unit contract test |
| `AC-02` | `restyleBlueprintForLens()` updates node/edge styles and legend in place on lens-only switch without calling `cy.elements().remove()` or ELK layout. | Interaction / unit test |
| `AC-03` | Topology refetch preserves prior graph at `opacity: 0.55` (`.is-refetching`), sets `aria-busy="true"` on `#graph-frame`, announces `"Updating view..."` in `#live-status` (`role="status"`), and clears both upon atomic swap. | Interaction / contract test |
| `AC-04` | `Alt+1..6` switches projection tabs; unmodified `0..3` calls `setSemanticZoom(0..3)` on `panel-graph` with zero collision. | Keyboard contract test |
| `AC-05` | `#chk-disable-single-key-shortcuts` exists in `#help-dialog`, persists in `localStorage`, and suppresses single-key shortcuts (`/`, `?`, `0..3`, `Space`) when checked while `Ctrl+K`/`Cmd+K` and `Alt+1..6` remain active. | Keyboard / persistence test |
| `AC-06` | Quick Search label adapts to `Cmd+K` on Apple platforms and `Ctrl+K` elsewhere. | Unit / DOM test |
| `AC-07` | `#graph-a11y-table` and `#treemap-a11y-table` exist inside `<details class="a11y-table-fallback">` and render rows via safe pure-DOM APIs (`textContent`, zero `innerHTML`). | DOM / a11y contract test |
| `AC-08` | `atlas.css` includes `container-type: inline-size`, `@media (max-width: 640px)`, `@media (max-width: 320px)` stacking Stage + Inspector vertically, and `scroll-padding-top: 64px`. | CSS / reflow verification |
| `AC-09` | `atlas.css` enforces `>= 24px` hit targets, `@media (pointer: coarse)` `44px` targets, and `@media (prefers-contrast: more)` token overrides. | CSS / visual audit |
| `AC-10` | Pressing `Escape` dismisses `#lens-guide-popover` whether opened by hover, focus, or click without clearing committed entity selection. | Chrome / interaction test |

## 9. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] Every acceptance criterion fails against baseline `b95de90` (zero `Worker`, zero `restyleBlueprintForLens`, zero `aria-busy` transition in JS/CSS, `1..6` vs `0..3` collision, missing `#chk-disable-single-key-shortcuts`, missing `#graph-a11y-table` / `#treemap-a11y-table`, missing `640px`/`320px`/`prefers-contrast`/`pointer: coarse` CSS, and click-opened `#lens-guide-popover` Escape gap).
  - [x] Zero backend Python schema or API endpoint changes required.
- **Out of Scope**:
  - `AP-01` (Project Home Identity card deduplication), `AP-08` (`.subbar` regrouping), `AP-12` (interactive legend swatches & scented widget counts), `AP-18` (URL hash expansion), and Sigma.js/WebGL migration.
