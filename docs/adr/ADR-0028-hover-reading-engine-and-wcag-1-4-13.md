---
id: ADR-0028
title: "Hover Reading Engine and WCAG 2.2 SC 1.4.13"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # strictly client-side reading overlay over preloaded Atlas payloads and precomputed indices
  cross_context: false # confined to publishing web_assets (atlas_template.html, atlas.css, atlas.js) with zero backend schema change
  sre: true            # O(1) precomputed adjacency highlights, zero network fetches on hover, stale timer cancellation, dense-graph degradation
  tmac: true           # pure-DOM rendering via textContent/setAttribute (zero innerHTML), zero focus theft, non-destructive hover invariant
  formal: false        # deterministic finite state machine (IDLE, DWELLING, OPEN, EXIT_GRACE, PINNED)
  llm: false           # strictly deterministic payload facts, formulas, denominators, and AST evidence
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0021
  - ADR-0022
  - ADR-0023
  - ADR-0025
  - ADR-0027
pre_yadr_minutes: []
---

# ADR-0028: Hover Reading Engine and WCAG 2.2 SC 1.4.13

## Context

Waves 25 through 30 delivered the horizontal Git-Graph Timeline (`ADR-0021`), separated configuration and content chrome with a permanent Project Home Inspector (`ADR-0022`), lens truth and natural levels (`ADR-0023`), progressive ingestion (`ADR-0024`, `ADR-0027`), unified selection directions and denominators (`ADR-0025`), and coverage SSOT rules (`ADR-0026`).

Hover behavior remains incomplete across the Cockpit: native browser `title` attributes and a basic timeline commit tooltip exist, while structured quick cards for canvas boxes and edges, in-box inventory item previews, area container summaries, anchored `LENS` guide popovers, reversible lens previews, intent-gated topbar menus, and non-shifting `Expand config` previews are absent. Furthermore, the current `Guide ?` button (`#btn-lens-guide`) occupies permanent toolbar chrome even though `LENS` itself serves as the natural anchor for lens documentation.

Code Atlas is a visual syntactic tree browser for dense graphs. In a dense graph interface, the canvas demands direct manipulation and the permanent Inspector demands object-oriented organization (entity, attributes, relations, actions). Without a disciplined hover engine, users must click repeatedly just to read basic context, losing their committed selection, scroll position, and spatial orientation.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will implement a deterministic **Hover Reading Engine** inside `atl.publishing` (`atlas_template.html`, `atlas.css`, `atlas.js`) governed by KBB Chapter 4 **WCAG 2.2 SC 1.4.13 (Content on Hover or Focus)** invariants: every revealed surface is Dismissible via `Escape`, Hoverable via a **Safe Pointer Bridge** (`200ms` exit grace period), Persistent while hovered or focused, floating with zero layout shift (`CLS = 0`), non-focus-stealing, and strictly reversible with zero URL, selection, scope, lens, commit, camera, or permanent Inspector mutation. Hover reads, previews, highlights, and reveals; click selects, navigates, pins, executes, and confirms."

### 1. Core Interaction Contract

- **Hover reads, previews, highlights, and reveals**: displays metadata, relation highlights, reversible previews, and full text of truncated labels without changing committed application state.
- **Click selects, navigates, pins, executes, and confirms**: commits entity selection, drills down a level, pins menus or configuration panels, travels in timeline history, confirms a lens, or runs an action.
- **Action safety boundary**: hover never executes `Rebuild`, `Rename`, `Remove`, final `Export`, `Simulate Cut`, `Pin to Notebook`, `Open in Editor`, `Play`/`Pause`/speed, `Diff`, `Set A`/`Set B`, `Expand graph`, pinned configuration editing, or any project, branch, commit, lens, projection, Z-level, scope, or destructive mutation.
- **Keyboard and touch parity**: keyboard focus triggers the identical preview surface as pointer hover (`Escape` dismisses, `Enter` confirms). Touch devices provide explicit tap-to-preview when ambiguous and tap-to-confirm on the second tap; menus open and pin on tap. Hover is never the sole pathway to essential information.

### 2. Timing Constants (**Hover Intent Delay** & **Safe Pointer Bridge**)

All hover transitions MUST use the following canonical constants (single source of truth in `atlas.js` and verified identically in `SPEC-0028`):

| Interaction | Constant Value | Acceptable Band | Rationale |
| :--- | :--- | :--- | :--- |
| Canvas relation highlight | `0ms` | immediate | Uses precomputed adjacency indices (`O(deg(v))`) for instant spatial reading. |
| Quick card (box, edge, inventory item, container) | `150ms` | `120ms` to `200ms` | Suppresses flicker during rapid pointer traversal across Z0/Z1/Z2/Z3 nodes. |
| Top menus and `Expand config` preview | `300ms` | `250ms` to `400ms` | Prevents cascading menu opens when sweeping across topbar controls. |
| Reversible lens preview | `400ms` | `350ms` to `450ms` | Prevents disorienting whole-graph recoloring while scanning lens options. |
| Exit grace period (safe pointer bridge) | `200ms` | `150ms` to `300ms` | Keeps revealed panels open while moving pointer from trigger across gap into panel. |

Rapid pointer traversal across adjacent controls MUST be gated by dwell duration and pointer velocity rather than raw `pointerenter` events alone. Moving between neighboring topbar menus switches directly once the first menu is already open (by hover or click) without requiring an extra click.

### 3. WCAG 2.2 SC 1.4.13 (Content on Hover or Focus) Compliance

Every floating card, popover, badge, and preview introduced by this ADR MUST satisfy all three WCAG 2.2 SC 1.4.13 criteria plus Atlas framing invariants:

1. **Dismissible**: Pressing `Escape` dismisses any open hover or focus surface immediately without moving pointer location or keyboard focus and without clearing committed entity selection. Only when zero ephemeral surfaces are open does `Escape` execute the existing deselection/back action.
2. **Hoverable**: The pointer can move from the trigger onto the revealed content (including `#atlas-hover-card`, `#lens-guide-popover`, `#config-preview-popover`, and topbar menu popovers) across a **Safe Pointer Bridge** buffered by the `200ms` exit grace period without collapsing the surface.
3. **Persistent**: Revealed content remains visible until the hover or focus trigger is removed (exiting trigger + bridge + surface region after `200ms`), the user explicitly presses `Escape`, or the underlying information becomes invalid. Auto-dismiss timers are forbidden.
4. **Zero Layout Shift (`CLS = 0`)**: Floating surfaces render in top-layer popovers or `position: fixed`/`absolute` overlay layers with bounded `max-height` and internal scrolling. Hover previews never push, shrink, or reflow the canvas or permanent Inspector.
5. **Zero Focus Theft**: Showing or hiding any hover surface never invokes `.focus()` on the preview surface.
6. **Non-Color Redundancy**: Node fill belongs exclusively to the active Lens. Hover adds strong neutral outline, elevation, textual badge, and edge stroke weight without repainting fill into another category color. Committed selection and temporary hover remain simultaneously distinguishable via border style, badge, and text label. Every informative color has an entry in the global Legend organized by section.

### 4. Exact DOM Identifiers and Structural Changes

| DOM ID | Role | Change |
| :--- | :--- | :--- |
| `#atlas-hover-card` | Shared singleton floating quick card for canvas boxes, inventory items, edges, area containers, timeline commits/lanes, Inspector metrics/relations, table rows/headers, and truncated labels. | **Add** (anchored near target, viewport-clamped, never covers active entity, read edge, or full Inspector). |
| `#lens-label-trigger` | Hoverable and keyboard-focusable trigger wrapping the `LENS` label beside `#lens-select`. Opens `#lens-guide-popover` on hover/focus (`300ms` intent delay) and pins/toggles on click. | **Add** (replaces inert static `<label>` behavior). |
| `#lens-guide-popover` | Anchored popover panel on `#lens-label-trigger` showing current lens, question answered, color legend/buckets, formula, denominator, deterministic source, limit, and current-view category counts. Never overlays the full canvas or Inspector. | **Retain & Rebind** to `#lens-label-trigger`. |
| `#lens-preview-badge` | Visible temporary badge declaring `Preview <LensName>` during any **Reversible Lens Preview** (and analogous `Preview` state for commit ghost previews). Hidden when no preview is active (`CLS = 0` reserved/overlay placement). | **Add**. |
| `#config-preview-popover` | Anchored, height-bounded overlay preview of `#config-strip` triggered by hover/focus on `#btn-toggle-config-strip` (`300ms` intent delay). Shows project, branch, commit, timeline summary, Diff, projection, lens, Z, scope, and filters without pushing canvas or Inspector. | **Add**. |
| `#btn-lens-guide` | Former standalone `Guide ?` button beside `#lens-select`. | **Remove** completely from `atlas_template.html`, `atlas.css`, and `atlas.js`. |

### 5. Surface Scope

1. **Canvas (Direct Manipulation)**:
   - **Boxes** (territory, module, type, function): immediate neutral outline, incoming (`in`) and outgoing (`out`) edges plus direct neighbors highlighted, rest lightly dimmed while preserving readable text and lens color. Quick card (`150ms`) displays type, full name, parent/area, short declared description, direct/transitive `in` and `out` counts, next-level inventory total, primary lens metric, and limit. Click selects, re-click single selected clears to Project Home, `Ctrl`/`Cmd`+click toggles multi-select union, double-click drills down preserving breadcrumb and area name.
   - **Inventory items inside a box**: hover highlights item with full name, type, next-level count, and highlights visible sibling occurrence without navigating. Click drills directly into child. Full list remains in Inspector when truncated (`+N more` and total).
   - **Edges between boxes**: hover thickens stroke, highlights source and target, displays relation card with source, target, relation type, human-readable direction (`A depends on B`), weight, internal vs cross-territory scope, cycle/violation status, and summarized `file:line` evidence. Edge arrowhead direction NEVER inverts under selection. Click pins evidence in Inspector.
   - **Area containers**: hover outlines area and displays area name, total children, visible/total ratio, stubs, generated, and assets per filter without lighting up all internal edges at once. Click on area name selects parent territory or navigates scope up.
   - **Zoom, Fit, minimap, and Expand graph**: hover reveals shortcut and effect without executing; minimap hover shows viewport rectangle and approximate coordinates; pan remains drag-only.
2. **LENS, Reversible Preview, and Legend Swatches**:
   - Hover/focus on `#lens-label-trigger` opens `#lens-guide-popover` (no separate `#btn-lens-guide` button).
   - Hovering an option inside the lens selector shows that option's question and triggers a **Reversible Lens Preview** after `400ms` reusing existing nodes and edges (style and legend swap only) with `#lens-preview-badge` visible. Exit reverts to committed lens; click confirms.
   - Hovering a legend swatch highlights matching entities with range, formula, denominator, and count without filtering.
3. **Expand Config (`#btn-toggle-config-strip`)**:
   - Hover/focus opens `#config-preview-popover` (`300ms`) in an anchored, height-bounded overlay (`CLS = 0`).
   - Clicking `#btn-toggle-config-strip` pins `#config-strip` open for editing without camera, selection, or Inspector scroll jump. Collapsing restores prior layout and displays `#config-collapsed-summary`.
4. **Topbar Menus & Identity Controls**:
   - Controls: `#btn-project-actions-menu`, `#btn-tools-menu`, `#btn-exports-menu`, `#btn-atlas-menu`.
   - Open on `300ms` dwell with velocity suppression and **Safe Pointer Bridge** (`200ms` exit grace). Neighboring menu switching works once any menu is open. Items display short consequence text for destructive or long-running actions. `Search` keeps `Ctrl+K` visible inside Tools.
   - Identity controls (`Atlas`, `Project`, `Branch`, `Commit`) show full path, cache state, freshness, completeness, tip/divergence, SHA, message, delta, and ingestion state on hover without switching.
5. **Timeline & Branch Lanes**:
   - Hover on commit node shows position, date, short/expanded full SHA, message, author (when collected), symbol/file delta against base, ADR/SPEC/wave/merge milestones, and `ingestion_state`. May render a reversible ghost graph preview with `Preview` badge using already-ingested snapshots only. Unready commits declare `queued`, `partial`, or `failed` with ETA only when grounded; hover never triggers ingestion.
   - Hover on branch lane highlights lane, tip, fork point, merges, and divergence without switching branch.
6. **Permanent Object-Oriented Inspector**:
   - Inspector remains permanent (no close button, no toggle). Without selection, renders Project Home; with selection, renders entity details.
   - Header hover reveals full name and ancestor path; path hover shows full path, start/end lines, commit, and explicit `Open in Editor` icon click action. Secondary actions (`Copy path`, `Find Path`, `Simulate Cut`, `Pin to Notebook`) live in overflow or Investigate.
   - Section titles expose human-readable questions and deterministic sources without leaking internal codes (`B1`, `B4`, `N10`, `N11`). Metrics render in a neutral table (one metric per row; color only on declared buckets) with formula, unit, denominator, bucket, and limit on hover.
   - Relation items highlight matching canvas nodes and edges on hover without changing selection; click navigates preserving back path.
   - Zero-count sections (`Effects`, `Configuration`, `Concurrency`, `Errors`) collapse to one line with analyzed denominator; hover explains absence (analyzed without markers, not applicable, or not collected) without claiming purity or race-freedom.
   - Deselecting via re-click, empty canvas click, or `Escape` restores Project Home identically across map, URL, status, and Inspector.
7. **Tables, Investigate, and Global Legend**:
   - Table row hover highlights row and corresponding canvas entity; header hover shows definition, type, sortability, and filterability. Query, Compare, Path Finder, What-If Cut, and Notebook execute strictly on click or `Enter`.
   - Partial/truncated/sampled results declare numerator and denominator in the table header.
   - Visible `Legend` button reveals short current-view legend on hover and opens the auditable section-organized modal on click (boxes/edges, active lens, Metrics/buckets, Effects, Configuration, Concurrency, Errors, `in`/`out` relations, type/role badges, timeline/ingestion).
   - Truncated text expands its full value in `#atlas-hover-card` on hover with zero layout shift.

### 6. Performance & Synchronization Invariants

- Precomputed adjacency indices (`directIn`, `directOut`, transitive reachability) power `0ms` relation highlights without scanning the full graph on pointermove.
- Quick cards read exclusively from in-memory payload/cache state; **zero network requests** are dispatched on hover.
- **Reversible Lens Preview** reuses rendered graph nodes and edges, updating only style tokens and legend metadata.
- Continuous pointer movement cancels obsolete pending dwell/exit timers; no render queue accumulates.
- Dense graphs degrade explicitly with a declared denominator: highlight direct neighbors first, transitive reachability on dwell or click.
- Committed click updates map, URL, status, and Inspector together; hover updates none of them. Entity switches reset Inspector scroll to top (unless explicitly returning to the same entity). Background-updating values declare partiality and `payload_generation` version.

## Alternatives Considered

### Alternative A: Keep Native Browser `title` Tooltips Only
Rejected. Native `title` tooltips have uncontrollable OS delays, cannot be hovered (`WCAG 2.2 SC 1.4.13` violation), cannot be dismissed reliably without moving the pointer, cannot show structured metrics/denominators/evidence, and cannot trigger synchronized canvas highlights.

### Alternative B: Retain `#btn-lens-guide` Alongside `#lens-label-trigger`
Rejected. Keeping two triggers for the same `#lens-guide-popover` duplicates toolbar chrome, wastes horizontal space in the lens bar, and splits user attention between `LENS` and a separate `Guide ?` button.

### Alternative C: Expand `#config-strip` In-Flow on Hover
Rejected. Pushing canvas and Inspector down on hover causes severe layout shift (`CLS > 0`), breaks spatial memory while reading the graph, and destabilizes pointer targets beneath the user's cursor.

## Consequences

- **Positive**: Users read node metrics, edge evidence, lens formulas, config summaries, and truncated labels rapidly without losing selection, camera, or context. Full WCAG 2.2 SC 1.4.13 compliance improves accessibility for low-vision, keyboard, and screen-reader users. Removing `#btn-lens-guide` reclaims lens bar space.
- **Negative**: Introduces explicit timer management, safe pointer bridge geometry/grace tracking, and precomputed adjacency maps inside `atlas.js`. Requires thorough automated interaction tests across all 4 delivery checkpoints.
- **Risk & Mitigation**: Accidental menu flashing during fast sweeps is mitigated by `300ms` dwell + pointer velocity check. Stale preview state on rapid navigation or project switches is mitigated by a single centralized `cancelAllHoverPreviews()` hook invoked on route, commit, lens, project switch, and `Escape`.

## Delivery Checkpoints

1. **Checkpoint 1 (Canvas Reading)**: `#atlas-hover-card`, box/edge/inventory/container hover, short legend, and `0ms` `in`/`out` relation highlighting via precomputed indices.
2. **Checkpoint 2 (Lens & Config)**: remove `#btn-lens-guide`, add `#lens-label-trigger` -> `#lens-guide-popover`, reversible lens preview with `#lens-preview-badge` (`400ms`), `#config-preview-popover` (`300ms`), and intent-gated top menus with safe pointer bridge (`200ms`).
3. **Checkpoint 3 (Timeline & Inspector)**: commit/lane hover with reversible ghost preview, Inspector metrics definitions and formulas, relation-to-canvas highlight, zero-section explanations, Project Home, and 3-way deselection coherence.
4. **Checkpoint 4 (Tables & Polish)**: Investigate table sync, global Legend modal by section, keyboard/touch parity, dense-graph performance guardrails, and off-legend color verification.

## Related Documents

- [SPEC-0028: Hover Reading Engine and WCAG 2.2 SC 1.4.13](../specs/SPEC-0028-hover-reading-engine-and-wcag-1-4-13.md)
- [ADR-0021: Horizontal Git-Graph Timeline and Diff Toggle](ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md)
- [ADR-0022: Config/Content Chrome and Permanent Inspector](ADR-0022-config-content-chrome-and-permanent-inspector.md)
- [ADR-0023: Lens Truth and Natural Levels](ADR-0023-lens-truth-and-natural-levels.md)
- [ADR-0025: Selection Direction, Denominators, and Store Audit](ADR-0025-selection-direction-denominators-and-store-audit.md)
- [ADR-0027: Real HEAD-First Progressive Ingestion and Live Priority Backfill](ADR-0027-head-first-progressive-ingestion-and-live-backfill.md)
- [GLOSSARY.md](../GLOSSARY.md)
