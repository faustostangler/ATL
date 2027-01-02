---
id: ADR-0029
title: "ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # strictly client-side rendering, layout execution, accessibility, and reflow inside publishing web_assets
  cross_context: false # confined to publishing web_assets (atlas_template.html, atlas.css, atlas.js) with zero backend schema change
  sre: true            # INP protection via Web Worker offload, generation cancellation, graceful sync fallback, zero CLS on refetch
  tmac: true           # zero eval/new Function, inline Blob worker scoped to ELK graph layout, safe pure-DOM twin table rendering
  formal: false        # deterministic generation counter protocol and non-colliding shortcut state rules
  llm: false           # strictly deterministic layout, metrics, and DOM/ARIA contracts
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0022
  - ADR-0023
  - ADR-0027
  - ADR-0028
pre_yadr_minutes: []
---

# ADR-0029: ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow

## Context

The canonical UX and accessibility audit in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md) identified four P0 gaps in the live Cockpit (`src/atl/publishing/infrastructure/web_assets/`):

1. **`AP-13` (Main-Thread Synchronous Layout)**: `renderBlueprintGraph()` runs `elk.bundled.js` (`BRANDES_KOEPF` + `ORTHOGONAL`) directly on the browser main thread with zero `Worker` instances. On large repositories, synchronous layout creates long tasks that stall pointer interaction, degrade Interaction to Next Paint (INP) well beyond `200ms`, and trigger queued duplicate renders when users switch scopes or commits quickly.
2. **`AP-17` (Destructive Refetch Clearing and Missing Busy State)**: `renderBlueprintGraph()` calls `cy.elements().remove(); cy.add(elements);` before layout completion, erasing the previous spatial map on every topology update or lens switch. No `aria-busy` state or `role="status"` transition message is emitted on `#graph-frame`, and lens-only changes pay full relayout cost unnecessarily.
3. **`AP-22` (Keyboard Collision, Missing Accessible Twin Tables, and Reflow Gap)**:
   - In `atlas.js` (`L4143-L4156`), the `/^[1-6]$/` tab-switch handler precedes `/^[0-3]$/` semantic zoom, making `Z1`, `Z2`, and `Z3` unreachable via keyboard (`0` is the sole key reaching `setSemanticZoom`). No toggle exists to disable single-key shortcuts for **WCAG 2.2 SC 2.1.4 (Character Key Shortcuts)**.
   - The Quick Search shortcut label does not adapt to platform modifier conventions (`Cmd+K` on macOS vs `Ctrl+K` on Linux/Windows).
   - While `#panel-dsm` and `#panel-analytics` already provide semantic twin tables (`#dsm-a11y-table`, `#evolution-a11y-table`, `#hotspot-a11y-table`), `#panel-graph` and `#panel-treemap` lack `<details class="a11y-table-fallback">` twin tables exposing canvas nodes, metrics, and edges to screen readers.
   - `atlas.css` stops responsive breakpoints at `max-width: 900px`, omitting CSS Container Queries, `640px` / `320px` reflow stacking (SC 1.4.10), and `scroll-padding-top` protection for sticky chrome (SC 2.4.11).
4. **`AP-21` (Target Size and Contrast Preferences)**: `atlas.css` lacks `44x44px` coarse-pointer sizing (`@media (pointer: coarse)`), needs enforced `>= 24x24px` minimum hit targets on compact buttons/controls (SC 2.5.8), and defines zero `@media (prefers-contrast: more)` token overrides.

Additionally, the Wave 31 Chrome audit noted a residual Escape-key defect on `#lens-guide-popover`: when opened by click via `bindPopoverMenu`, `lensGuideController.getState()` remains `"IDLE"`, so `dismissTopHoverSurface()` skips closing the popover before checking DOM openness.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will resolve `AP-13`, `AP-17`, `AP-21`, `AP-22`, and the `#lens-guide-popover` Escape residual inside `atl.publishing` (`atlas_template.html`, `atlas.css`, `atlas.js`) with zero backend schema changes, keeping full offline single-file `atlas.html` compatibility and strict CSP-safe hygiene (zero `eval(` or `new Function(`)."

### 1. Inline `Blob` Web Worker for ELK Layout (`AP-13`)

- Offload ELK layered graph layout computation from the main thread into a dedicated Web Worker instantiated from an inline `Blob` URL (`URL.createObjectURL`), preserving zero-CDN compatibility for both offline `atlas.html` and live Server Shell modes.
- Guard every layout request with a monotonically increasing **Worker Layout Generation** (`graphRenderGen`). Whenever a new render, scope change, commit switch, or unmount begins:
  - Increment `graphRenderGen`.
  - Terminate or ignore any in-flight worker response whose `gen !== graphRenderGen`.
  - Never apply stale coordinates to a newer topology.
- Provide a graceful synchronous fallback path (`breadthfirst` or `grid` layout, or main-thread ELK if Worker construction is blocked by environment or CSP) so graphs remain renderable even when `Worker` or `Blob` URLs are unavailable.
- Forbidden constructs: zero `eval(`, zero `new Function(`, zero remote CDN worker URLs.

### 2. Pure Lens Restyle and Non-Destructive Refetch Transitions (`AP-17`)

- Introduce `restyleBlueprintForLens()` for committed lens-only switches on an unchanged topology: update node/edge style classes, lens data attributes, legend metadata, and `#atlas-hover-card` context in place without calling `cy.elements().remove()` or triggering ELK relayout.
- For topology changes (scope, Z-level, commit, diff mode, or rule changes) that require relayout, execute a **Non-Destructive Refetch Transition**:
  - Retain the previously rendered graph visible at reduced opacity (`opacity: 0.55` via `.is-refetching` on `#graph-frame` / `#cy-container`).
  - Set `aria-busy="true"` on `#graph-frame`.
  - Announce `"Updating view..."` in `#live-status` (`role="status"`, `aria-live="polite"`).
  - Perform the atomic scene swap, clear `.is-refetching`, remove/reset `aria-busy="false"`, and announce completion only when the matching `graphRenderGen` result arrives.
  - On cold start (no previous graph rendered), display the standard structured empty/loading container rather than a stale project graph.

### 3. Collision-Free Shortcuts, Single-Key Guard, Platform Labels, Twin Tables, and Reflow (`AP-22`)

- **Shortcut Separation**:
  - Assign `Alt+1` through `Alt+6` to switch the six projection tabs (`Blueprint`, `Treemap`, `DSM Matrix`, `Forest Tree`, `Analytics`, `Investigate`).
  - Reserve unmodified `0` through `3` exclusively for semantic zoom levels `Z0` through `Z3` on `panel-graph`, gated by the **Single-Key Shortcut Guard**.
- **Single-Key Shortcut Guard (WCAG 2.2 SC 2.1.4)**:
  - Add checkbox `#chk-disable-single-key-shortcuts` inside `#help-dialog`, persisted in `localStorage` under a deterministic key (default `false`, i.e., single-key shortcuts enabled).
  - When enabled, suppress all unmodified single-character shortcuts (`/`, `?`, `0..3`, `Space` play/pause) outside dialogs while keeping modifier shortcuts (`Ctrl+K`/`Cmd+K`, `Alt+1..6`, `Alt+ArrowLeft/Right`) and Escape active.
- **Platform-Adaptive Shortcut Label**:
  - Detect macOS (`navigator.userAgentData?.platform` or `navigator.platform` / `navigator.userAgent`) and display `Cmd+K` on Apple platforms and `Ctrl+K` elsewhere across `#tools-popover`, `#search-dialog`, and `#help-dialog`. The key handler continues to accept both `e.ctrlKey || e.metaKey`.
- **Accessible Twin Tables (WCAG 2.2 SC 1.1.1, SC 4.1.2)**:
  - Add `#graph-a11y-table` inside `<details class="a11y-table-fallback" id="graph-a11y-details">` under `#panel-graph`, exposing visible Blueprint nodes (name, kind, zone, primary lens metric, `Dependents (↑)`, `Dependencies (↓)`) and edge summary counts via safe pure-DOM rendering (`textContent`, zero `innerHTML`).
  - Add `#treemap-a11y-table` inside `<details class="a11y-table-fallback" id="treemap-a11y-details">` under `#panel-treemap`, exposing visible tiles (name, kind, context/parent, active size metric, share/unit) via safe pure-DOM rendering.
- **Container Queries and Reflow (WCAG 2.2 SC 1.4.10, SC 2.4.11)**:
  - Apply `container-type: inline-size` on primary workspace/panel containers so component layout adapts to available pane width.
  - Add responsive breakpoints at `max-width: 640px` and `max-width: 320px` that stack Stage and Permanent Inspector vertically with zero horizontal page scroll (`overflow-x: clip` / wrapping controls).
  - Apply `scroll-padding-top: 64px` on scrollable root/containers so sticky top chrome never obscures keyboard-focused elements.

### 4. Hit Targets and High-Contrast Overrides (`AP-21`)

- Enforce minimum interactive target size of `24x24px` (`min-width: 24px; min-height: 24px`) across buttons, icon controls, segmented tabs, and compact controls (WCAG 2.2 SC 2.5.8).
- Under `@media (pointer: coarse)`, scale primary interactive controls, icon buttons, and segmented buttons to `44x44px` (`min-width: 44px; min-height: 44px`) for touch ergonomics (SC 2.5.5).
- Add `@media (prefers-contrast: more)` token overrides strengthening borders, primary/secondary text ink contrast, focus rings, and selection outlines in both light and dark themes.

### 5. `#lens-guide-popover` Escape Dismiss Fix (Wave 31 Residual)

- Update `dismissTopHoverSurface()` to check actual DOM openness of `#lens-guide-popover` (`matches(":popover-open") || classList.contains("is-open")`) in addition to `lensGuideController` state, ensuring `Escape` always closes the popover whether opened by pointer hover, keyboard focus, or click, resets `aria-expanded="false"` on `#lens-label-trigger`, and restores focus cleanly without deselecting the active entity.

## Alternatives Considered

### Alternative A: External Worker Script File Only (`/assets/vendor/elk-worker.js`)
Rejected. Single-file offline `atlas.html` exports must work from `file://` with zero external script dependencies. An inline `Blob` worker with graceful fallback works in both offline exports and Server Shell deployments.

### Alternative B: Disable ELK on Large Graphs Instead of Using a Worker
Rejected. Dropping orthogonal hierarchical layout abruptly degrades readability and spatial consistency for medium/large architecture graphs. Offloading computation keeps layout fidelity while protecting INP.

### Alternative C: Keep `1..6` Unmodified and Move Z-Levels to `Alt+0..3`
Rejected. `0..3` directly mirrors the four zoom levels (`Z0..Z3`) used throughout the Blueprint subbar and legend, while `Alt+1..6` follows standard browser/editor modifier conventions for top-level projection tab switching and resolves the `1..3` collision cleanly.

## Consequences

- **Positive**: Main thread stays responsive during heavy ELK layouts (`INP` protected), spatial memory persists across refetches with accessible busy announcements, keyboard users gain collision-free tab and Z-level navigation plus SC 2.1.4 opt-out, screen readers gain structured twin tables for Blueprint and Treemap, narrow/400%-zoom viewports reflow cleanly down to `320px`, touch users get `44x44px` targets, and high-contrast users receive stronger tokens.
- **Negative**: Slightly more client-side state coordination around `Blob` worker lifecycle, `graphRenderGen` fencing, and twin table synchronization on render updates.
- **Risk & Mitigation**: Restrictive CSP environments that forbid `blob:` workers fall back gracefully to synchronous layout without throwing unhandled errors. Stale worker callbacks are fenced deterministically by `gen !== graphRenderGen`.

## Related Documents

- [SPEC-0029: ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow](../specs/SPEC-0029-elk-web-worker-refetch-transitions-and-wcag-reflow.md)
- [ADR-0028: Hover Reading Engine and WCAG 2.2 SC 1.4.13](ADR-0028-hover-reading-engine-and-wcag-1-4-13.md)
- [ADR-0022: Config/Content Chrome and Permanent Inspector](ADR-0022-config-content-chrome-and-permanent-inspector.md)
- [ADR-0023: Lens Truth and Natural Levels](ADR-0023-lens-truth-and-natural-levels.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
