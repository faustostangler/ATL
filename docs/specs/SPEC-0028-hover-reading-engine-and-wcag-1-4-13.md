# SPEC-0028: Hover Reading Engine and WCAG 2.2 SC 1.4.13

**Linked ADR:** [ADR-0028](../adr/ADR-0028-hover-reading-engine-and-wcag-1-4-13.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `publishing` (`src/atl/publishing/infrastructure/web_assets/atlas_template.html`, `atlas.css`, `atlas.js`)

## 1. Overview & Objectives

This specification defines the executable acceptance contract, timing constants, DOM identifiers, WCAG 2.2 SC 1.4.13 invariants, non-mutation rules, and performance constraints for **Wave 31 (P1: Hover Reading Engine & KBB Chapter 4 WCAG 2.2 SC 1.4.13)** implementing [ADR-0028](../adr/ADR-0028-hover-reading-engine-and-wcag-1-4-13.md).

Core objective: establish hover (and mirrored keyboard focus) as the primary non-destructive reading engine across Canvas, Lens, Configuration, Top Menus, Timeline, Permanent Inspector, Tables, and Global Legend, while click remains the exclusive gesture for selection, navigation, pinning, execution, and confirmation.

### Exit Criteria
1. All canonical timing constants and DOM IDs match Section 2 and Section 3 verbatim.
2. `#btn-lens-guide` is removed from `atlas_template.html`, `atlas.css`, and `atlas.js`; `#lens-label-trigger` owns `#lens-guide-popover`.
3. Every floating hover/focus surface satisfies WCAG 2.2 SC 1.4.13 (Dismissible, Hoverable, Persistent), `CLS = 0`, zero focus theft, and non-color redundancy.
4. Zero URL, selection, scope, lens, commit, camera, or permanent Inspector mutations and zero network fetches occur on hover.
5. All 12 acceptance criteria (`AC-01` through `AC-12`) pass with automated interaction verification across safe pure-DOM rendering (`textContent`/`setAttribute`, zero `innerHTML`).

## 2. Timing Constants & State Machine Contract

### 2.1 Canonical Timing Constants

| Key | Value | Allowed Band | Applies To |
| :--- | :--- | :--- | :--- |
| `RELATION_HIGHLIGHT_MS` | `0ms` | `0ms` (immediate) | Canvas `in`/`out` edge and direct neighbor highlight via precomputed adjacency index. |
| `QUICK_CARD_DELAY_MS` | `150ms` | `120ms` to `200ms` | `#atlas-hover-card` for canvas boxes, inventory items, edges, and area containers. |
| `MENU_INTENT_DELAY_MS` | `300ms` | `250ms` to `400ms` | Topbar menus (`Project actions`, `Tools`, `Export`, `Atlas`), `#lens-guide-popover`, and `#config-preview-popover`. |
| `LENS_PREVIEW_DELAY_MS` | `400ms` | `350ms` to `450ms` | **Reversible Lens Preview** recoloring with `#lens-preview-badge`. |
| `EXIT_GRACE_MS` | `200ms` | `150ms` to `300ms` | **Safe Pointer Bridge** exit tolerance between trigger and revealed panel. |

### 2.2 Surface State Machine

Every hover-triggered surface implements the deterministic states:

- `IDLE`: Surface hidden, timers cleared, zero visual highlight residue.
- `DWELLING`: Pointer entered trigger (or keyboard focused trigger); pending **Hover Intent Delay** timer active; cancelled immediately on pointer exit or blur (or suppressed when pointer velocity indicates rapid sweep).
- `OPEN`: Surface visible in floating overlay layer; no focus theft; reversible preview active if applicable.
- `EXIT_GRACE`: Pointer left trigger or panel; `200ms` **Safe Pointer Bridge** timer running; re-entering trigger, bridge corridor, or panel cancels exit timer and returns to `OPEN` without flicker.
- `PINNED`: User clicked trigger to commit/pin surface open (menus, `#lens-guide-popover`, `#config-strip`). Remains open until explicit close toggle, outside click, or `Escape`.

Transitions:
- `Escape` from `OPEN`, `EXIT_GRACE`, or `DWELLING` returns immediately to `IDLE` without moving pointer/focus and without clearing committed entity selection.
- `Escape` from `PINNED` returns to `IDLE` and restores focus to the originating trigger.
- Switching project, branch, commit, lens, or Z-level invokes `cancelAllHoverPreviews()`, resetting all ephemeral surfaces to `IDLE`.

## 3. Exact DOM Identifiers & WCAG 2.2 SC 1.4.13 Contract

### 3.1 Required DOM IDs

| DOM ID | Element Contract |
| :--- | :--- |
| `#atlas-hover-card` | Singleton floating container (`role="tooltip"` or `role="region"`, `popover="manual"` or fixed overlay) rendered strictly via safe DOM APIs. Clamped inside viewport; never covers hovered entity, read edge, or full Inspector. |
| `#lens-label-trigger` | Interactive focusable/hoverable trigger (`tabindex="0"` or `<button type="button">`) wrapping the `LENS` label beside `#lens-select`, with `aria-controls="lens-guide-popover"` and `aria-expanded`. |
| `#lens-guide-popover` | Anchored popover bound to `#lens-label-trigger`. Displays active lens name, question answered, color legend/buckets, formula, denominator, deterministic source, limit, and current-view category counts. Never covers entire canvas or Inspector. |
| `#lens-preview-badge` | Temporary visible status badge displaying `Preview <LensName>` during **Reversible Lens Preview** (and `Preview` for commit ghost previews). Hidden when no preview is active without shifting layout (`CLS = 0`). |
| `#config-preview-popover` | Anchored, height-bounded floating preview triggered by hover/focus on `#btn-toggle-config-strip` (`300ms`). Displays project, branch, commit, timeline summary, Diff, projection, lens, Z-level, scope, and filters. |
| `#btn-lens-guide` | **MUST NOT EXIST** in DOM, CSS, or JS bindings. Removed completely. |

### 3.2 WCAG 2.2 SC 1.4.13 Compliance Rules

1. **Dismissible**: Pressing `Escape` dismisses `#atlas-hover-card`, `#lens-guide-popover`, `#config-preview-popover`, topbar menu popovers, and any active **Reversible Lens Preview** without relocating pointer or focus.
2. **Hoverable**: Pointer moving from trigger to `#atlas-hover-card`, `#lens-guide-popover`, `#config-preview-popover`, or any topbar menu crosses the **Safe Pointer Bridge** buffered by `200ms` exit grace without closing the surface.
3. **Persistent**: Open hover/focus surfaces stay visible indefinitely while hovered or focused and NEVER auto-close on a timer.
4. **Zero Layout Shift (`CLS = 0`)**: Hovering `#btn-toggle-config-strip`, `#lens-label-trigger`, nodes, edges, menu triggers, or truncated text MUST NOT change bounding boxes (`top`, `left`, `width`, `height`) of the canvas viewport or permanent Inspector (`Δlayout == 0px`).
5. **Zero Focus Theft**: `document.activeElement` before and after hover preview activation MUST remain identical.
6. **Non-Color Redundancy**: Hover never repaints a node's lens fill into another category color. Selection and temporary hover remain distinguishable via outline, elevation, badge, and text label.

## 4. Surface-by-Surface Behavioral Contracts

### 4.1 Canvas (Boxes, Inventory, Edges, Containers, Controls)

- **Box hover**: At `0ms`, apply strong neutral outline to hovered box, highlight direct `in`/`out` edges and direct neighbors, and lightly dim unrelated nodes while preserving legible labels and lens color. At `150ms`, open `#atlas-hover-card` showing: entity type, full name, parent/area, short declared description (untruncated when space allows), direct and transitive `in` count, direct and transitive `out` count, next-level inventory total, primary lens metric, and limit (when applicable). Pointer exit restores exact prior map and camera state.
- **Box click**: Selects box with `in`/`out` reach. Clicking another box transfers selection. Re-clicking the sole selected box clears selection and restores Project Home. `Ctrl`/`Cmd`+click toggles multi-select union. Double-click drills down preserving parent as area name and full breadcrumb.
- **In-box inventory item hover**: Highlights item and displays full name, type, and next-level count in `#atlas-hover-card`. If child is already visible elsewhere, highlights that occurrence without navigating. Click drills directly into child. Full list remains in Inspector when truncated (`+N more` and total).
- **Edge hover**: Thickens stroke, highlights source and target nodes, shows relation card with source, target, relation type, human-readable direction (`A depends on B`), weight, internal vs cross-territory scope, cycle/violation indicator (when present), and summarized `file:line` evidence. Arrowhead direction NEVER reverses under selection. Click pins evidence in Inspector; outside click or `Escape` clears pinned evidence without clearing box selection (unless explicitly clearing all).
- **Area container hover**: Outlines area and displays area name, total children, visible/total ratio, stubs, generated, and assets per active filter. Does NOT highlight all internal edges simultaneously on initial hover. Clicking area name selects parent territory or moves scope up with updated breadcrumb.
- **Zoom, Fit, minimap, Expand graph**: Hover reveals shortcut and effect only. Minimap hover shows viewport rectangle and approximate position. Pan remains drag-only.

### 4.2 LENS, Reversible Lens Preview, and Legend Swatches

- **Hover/focus on `#lens-label-trigger`**: Opens `#lens-guide-popover` (`300ms`). Closes on exit (`200ms` grace), `Escape`, or outside click. Click pins panel or toggles selector.
- **Hover on lens option**: Shows option question and activates **Reversible Lens Preview** after `400ms`, reusing existing graph nodes and edges (style and legend swap only) and showing `#lens-preview-badge` (`Preview <LensName>`). Rapid traversal across options produces zero map flicker. Pointer exit reverts to committed lens without changing selection, scope, camera, or Inspector. Click confirms lens, updating legend, URL, and saved state.
- **Hover on legend swatch**: Highlights entities matching that category and displays range, formula, denominator, and count without filtering. Click filters only when control declares filter behavior and displays a removable filter badge.

### 4.3 Expand Config (`#btn-toggle-config-strip`)

- Hover/focus opens `#config-preview-popover` (`300ms`) in an anchored, height-bounded overlay (`CLS = 0`). Displays project, branch, commit, timeline summary, Diff state, projection, lens, Z-level, scope, and active filters.
- Clicking `#btn-toggle-config-strip` pins `#config-strip` open for editing without jumping camera, selection, or Inspector scroll.
- Moving pointer into an input/menu inside `#config-preview-popover` keeps it open until pointer exits the entire region or `Escape` is pressed.
- Collapsing restores previous layout and shows `#config-collapsed-summary`.

### 4.4 Topbar Menus & Identity Controls

- Triggers: `#btn-project-actions-menu`, `#btn-tools-menu`, `#btn-exports-menu`, `#btn-atlas-menu`.
- Hover opens after `300ms` dwell with velocity gating and **Safe Pointer Bridge** (`200ms` exit grace). Moving across neighboring triggers switches menus immediately once any menu is already open.
- Hovering an item highlights it and reveals short consequence text when destructive or long-running. `Search` keeps `Ctrl+K` visible inside Tools.
- Click opens and pins menu; item click executes action; `Escape` closes and returns focus to trigger.
- Identity controls: `Atlas` explains project selector/home navigation; `Project` shows full path, cache state, freshness, completeness; `Branch` shows tip, divergence from main, exclusive commits when collected; `Commit` shows date, full SHA, message, delta against declared base, and `ingestion_state`.

### 4.5 Timeline & Branch Lanes

- **Commit hover**: Shows position, date, short/expanded full SHA, message, author (when collected), symbol/file delta against base, ADR/SPEC/wave/merge milestones, and `ingestion_state`. Already-ingested commits may display a reversible ghost preview with `Preview` badge without changing snapshot, selection, or Inspector. Unready commits declare `queued`, `partial`, or `failed` (with ETA only when grounded); hover never starts ingestion.
- **Commit click**: Travels to commit and updates map, Inspector, URL, and state.
- **Branch lane hover**: Highlights lane, tip, fork point, merges, and divergence without switching branch.
- **Controls (`Play`, `Pause`, speed, `Diff`, `Set A`, `Set B`)**: Click-only. Hover shows effect and shortcut. Active Diff labels A and B (commit before branch; branches numbered `#b1`, `#b2` descending by recency).

### 4.6 Permanent Object-Oriented Inspector & Project Home

- Inspector is permanent (no close button, no visibility toggle). Empty selection renders Project Home; entity selection renders entity details.
- **Header**: Hover title shows full name and ancestor path. Hover path shows full path, start/end lines, commit, and explicit `Open in Editor` icon (click-only). `Copy path`, `Find Path`, `Simulate Cut`, and `Pin to Notebook` stay in overflow or Investigate. Hover badge shows category, source, and legend entry.
- **Sections**: Human-readable question, short legend, denominator, and limit; zero internal codes (`B1`, `B4`, `N10`, `N11`). Hover section title shows question and deterministic source. Hover metric shows definition, formula, unit, denominator, bucket (if any), and limit. Metrics render in a neutral table (one metric per row; color only on declared buckets).
- **Relation items**: Hover highlights matching canvas box and edge without changing selection; exit removes temporary highlight. Click navigates preserving back path.
- **Zero-count sections (`Effects`, `Configuration`, `Concurrency`, `Errors`)**: Collapse to one line with analyzed denominator. Hover explains absence (analyzed without markers, not applicable, or not collected). Absence of markers never claims purity, security, or race-freedom.
- **Project Home**: Hover document shows source, commit, and initial excerpt. Hover suggested next click highlights target on map and states deterministic reason.
- **3-Way Deselection**: Re-clicking sole selected node, clicking empty canvas, or pressing `Escape` (when no ephemeral overlay is open) restores Project Home across map, URL, status, and Inspector simultaneously.
- **Entity Switch**: Clears prior entity residue and resets Inspector scroll to top (except explicit return to same entity).

### 4.7 Tables, Investigate, and Global Legend

- Row hover highlights row and matching canvas entity (or side preview); header hover shows definition, type, sortability, and filterability. Click row selects; click header sorts.
- `Query`, `Compare`, `Path Finder`, `What-If Cut`, and `Notebook` execute on click or `Enter`, never hover.
- Partial/truncated/sampled results declare numerator and denominator in the table header.
- Visible `Legend` button shows short active-view legend on hover and opens full auditable modal on click, organized by section: boxes/edges, active lens, Metrics/buckets, Effects, Configuration, Concurrency, Errors, `in`/`out` relations, type/role badges, timeline/ingestion. Every informative color on screen MUST appear in the global Legend.
- Truncated text expands full value in `#atlas-hover-card` on hover with zero permanent layout shift.

## 5. Non-Mutation, Security & Performance Contracts

- **Non-Mutation Invariant**: Across all hover/focus interactions, `window.location.hash`, committed `selectedNodeId`/`selectedIds`, `zoomLevel`, `scopeId`, committed `activeLens`, `currentCommitIdx`, camera pan/zoom, and permanent Inspector DOM content remain unchanged.
- **Zero Network on Hover**: Dispatching hover over any canvas node, edge, lens option, menu, config trigger, timeline commit, or Inspector item produces **0** `fetch` / `XMLHttpRequest` calls.
- **Precomputed Adjacency Index**: Canvas relation highlights read from precomputed maps (`directIn`, `directOut`, edge index) built once per payload/level render.
- **Timer Cancellation**: Continuous pointer movement cancels obsolete pending dwell/exit timers and never queues duplicate renders.
- **Dense-Graph Degradation**: Large graphs highlight direct neighbors first and defer transitive reachability to dwell or click, declaring the active denominator.
- **Safe Pure-DOM Rendering**: All hover card, badge, and popover updates MUST use `document.createElement`, `textContent`, `setAttribute`, and `classList`; zero `innerHTML` or inline event handlers.

## 6. Domain Invariants & Vacuity Check

- **WCAG 1.4.13 Invariant**: Every revealed hover/focus surface is Dismissible (`Escape`), Hoverable (**Safe Pointer Bridge** `200ms`), and Persistent while hovered/focused.
- **Zero Layout Shift Invariant**: `CLS == 0` on every hover open/update/close transition.
- **Zero Mutation Invariant**: Hover never alters URL, committed selection, committed lens, committed commit, camera, or permanent Inspector.
- **Legend Completeness Invariant**: `offLegendInformativeColors.length == 0`.
- **Single Guide Trigger Invariant**: `#btn-lens-guide` count in DOM is `0`; `#lens-label-trigger` count is `1`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover Z0/Z1 canvases, dense graphs, rapid mouse sweeps, lens selector traversal, config hover/pin/escape, unready timeline commits, Inspector metrics/relations, 3-way deselection, touch/keyboard-only flows, and legend audit.
  - [x] Every postcondition fails on missing `#atlas-hover-card`, lingering `#btn-lens-guide`, layout-shifting `#config-strip` hover, non-dismissible tooltips, broken pointer bridges, URL/selection mutation on hover, or network fetches on hover.
  - [x] All 12 acceptance IDs map directly to Doc 02 §16.

## 7. Acceptance Criteria Matrix (All 12 from Doc 02 §16)

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Canvas Z0: hovering `shared_kernel` highlights its relations (`0ms`) and displays `#atlas-hover-card` (`150ms`) without changing selection or Inspector; exiting restores exact prior map and camera state. | Interaction / E2E test |
| `AC-02` | Canvas Z1 `shared_kernel`: hovering `value_objects` highlights the edge to `_validation` as dependency `out`; hovering `_validation` highlights the same edge as dependent `in`. Arrowhead direction never inverts. | Interaction / E2E test |
| `AC-03` | Edge: hovering displays source, target, relation type, weight, human-readable direction, and summarized evidence inside `#atlas-hover-card`. Clicking pins full evidence with clickable `file:line` references in Inspector. | Interaction / E2E test |
| `AC-04` | LENS: `#btn-lens-guide` is removed; hovering/focusing `#lens-label-trigger` opens anchored `#lens-guide-popover` without covering the entire Inspector. Hovering a lens option triggers **Reversible Lens Preview** (`400ms`) with `#lens-preview-badge`; exiting reverts; clicking confirms. | Interaction / E2E test |
| `AC-05` | Expand config: hovering `#btn-toggle-config-strip` opens `#config-preview-popover` (`300ms`) with `CLS = 0` (no push of canvas or Inspector). Clicking pins `#config-strip` open. `Escape` collapses/dismisses and restores layout, camera, and selection. | Interaction / E2E test |
| `AC-06` | Top menus: sweeping rapidly across topbar triggers opens zero menus. Dwelling on `Tools` (`300ms`) opens its menu; moving down the **Safe Pointer Bridge** (`200ms` exit grace) onto an item keeps it open; exiting closes it; keyboard completes open/navigate/confirm/close without mouse. | Interaction / E2E test |
| `AC-07` | Timeline: hovering a ready commit displays its card and optional reversible ghost preview without switching snapshot; clicking travels to that commit. Hovering an unready commit declares `queued`, `partial`, or `failed` state (with ETA only when grounded) and never triggers ingestion. | Interaction / E2E test |
| `AC-08` | Inspector: hovering a metric shows definition, formula, unit, and denominator. Hovering a dependent/dependency relation highlights the matching canvas box and edge without switching selection; clicking navigates preserving back path. | Interaction / E2E test |
| `AC-09` | Deselection: selecting `shared_kernel` and deselecting via re-click, empty canvas click, and `Escape` restores Project Home identically across map, URL, status, and Inspector in all three paths. | Interaction / E2E test |
| `AC-10` | Legend: every informative color on screen has an entry in the global Legend organized by section. Hovering a legend swatch highlights entities of that category without filtering. | Visual / contract test |
| `AC-11` | Touch and keyboard: core reading, selection, drill-down, menu, lens, and timeline workflows operate completely without a mouse. | Accessibility / E2E test |
| `AC-12` | Performance: moving the pointer across a dense graph neither freezes UI, flickers menus, queues duplicate renders, triggers network requests, nor mutates the URL. | Performance / E2E test |

## 8. Out of Scope

- Backend payload schema changes (Wave 31 consumes existing Wave 25 through 30b payloads and precomputed client indices).
- Runtime execution of user-supplied queries or destructive operations via hover.
- Automated network fetching of uningested historical snapshots on commit hover.
