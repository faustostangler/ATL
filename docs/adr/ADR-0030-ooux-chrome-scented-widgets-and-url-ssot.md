---
id: ADR-0030
title: "OOUX Chrome Consolidation, Scented Widgets, Interactive Legend, Inspector Clarity, and Complete URL SSOT"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # strictly client-side OOUX layout, legend filtering, inspector presentation, and URL hash state in publishing web_assets
  cross_context: false # confined to publishing web_assets (atlas_template.html, atlas.css, atlas.js) with zero backend schema change
  sre: false           # zero new network calls, zero worker protocol changes; preserves Wave 32 Worker/Refetch contracts
  tmac: true           # zero eval/new Function, safe pure-DOM rendering for legend chips, popovers, inventory, and URL validation
  formal: false        # deterministic URL hash schema and single-source state synchronization
  llm: false           # strictly deterministic counts, formulas, and visual encodings
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0022
  - ADR-0023
  - ADR-0025
  - ADR-0028
  - ADR-0029
pre_yadr_minutes: []
---

# ADR-0030: OOUX Chrome Consolidation, Scented Widgets, Interactive Legend, Inspector Clarity, and Complete URL SSOT

## Context

The canonical UX and OOUX audit in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md) and the Doc 01 review queue identified the remaining P1 gaps in the live Cockpit (`src/atl/publishing/infrastructure/web_assets/`):

1. **`AP-01` (Redundant `Project Home` Identity Card)**: `renderProjectHomeInspector()` renders Identity Card 1 repeating `Project`, `Commit`, `Branch`, and `Languages` that are already displayed in the single Cockpit header (`#identity-strip`, `#config-collapsed-summary`, and `#content-view-header`). This pushes high-value denominators and documentation below the fold.
2. **`AP-08` & Chrome `#7` (Unstructured `.subbar`, Expanded Config Strip, `Self-view` Badge, `320px` Wrap)**:
   - `#config-strip` starts expanded (`aria-expanded="true"`), reducing canvas height on laptop viewports (`window.innerHeight <= 900`).
   - `#panel-graph .subbar` mixes 12+ controls across scale, filters, status pills, and camera controls without visual grouping, causing wrapping on `1280px` screens.
   - A `Self-view` badge/tag still appears in identity UI and export headers.
   - On `320px` viewports, topbar buttons and `OBJECT` pills can overflow or wrap awkwardly against the right edge.
3. **`AP-12` & Legend `#6` (Silent Filters, Passive Color-Only Legend, Missing Global Legend)**:
   - Stubs, External Boundary, Attention, and Z1 dependency filters omit live item counts (*Scented Widgets*).
   - `#universal-legend-bar` renders passive `<span class="legend-swatch">` color squares without redundant shape/icon encoding, counts, or interactive filtering (`aria-pressed`).
   - No single global reference dialog explains all visual encodings, formulas, and limits organized by section.
4. **`AP-11` & Inspector `#6` (Competing Metric Pills, Blast Radius Mode, Internal Codes, Zero-Section Clutter)**:
   - A dedicated `"Blast Radius"` button/mode repaints lens fill on selection instead of keeping lens truth intact while outlining/badging reach.
   - Inspector metrics use multiple competing colored pills rather than a neutral tabular 1-metric-per-row table reserving color strictly for declared exceptions/buckets.
   - Internal codes (`B1`, `B4`, `N10`, `N11`) and duplicate `Imported By` headings leak into user-visible Inspector headers.
   - Empty Inspector sections (`Effects`, `Configuration`, `Concurrency`, `Errors`) expand to verbose blocks instead of collapsing to a single line with analyzed denominator.
   - Selecting a different entity leaves the Inspector scrolled to the previous entity's offset.
5. **Box Inventory `#5` (Opaque Compound Boxes and Z-Level Naming)**:
   - Z0/Z1/Z2 compound boxes do not expose clickable next-level child inventory with `+N more` overflow.
   - Z-level buttons use bare `Z0 Contexts` / `Z1 Modules` / `Z2 Classes` / `Z3 Call Graph` labels instead of canonical `Territories` / `Modules` / `Types` / `Calls` names.
   - Z3 lacks an explicit plotted/total denominator.
6. **`AP-18` (Incomplete URL Hash SSOT)**: `serializeAtlasHashState()` omits `mode` (`diff`), `base`, `target`, `ext` (`external-boundary`), `dep` (`z1-dep-filter`), and `lfilt` (active legend category filter), breaking shareable deep links and `Saved Views` fidelity.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will execute Wave 33 inside `atl.publishing` (`atlas_template.html`, `atlas.css`, `atlas.js`) with zero backend schema changes, unifying OOUX clarity, scented filtering, interactive colorblind-safe legends, neutral Inspector hierarchy, clickable compound box inventory, and complete `#v=1&...` URL state serialization."

### 1. Deduplicated `Project Home` (`AP-01`)
- Remove redundant Identity Card 1 from `renderProjectHomeInspector()`.
- Open `Project Home` directly on actionable **Quick Map Denominators**, versioned documentation links (`README.md`, `CONTEXT-MAP.md`, `GLOSSARY.md` with `path @ sha`), and Recent ADRs/SPECs.

### 2. Height-Aware Chrome, 3-Block `.subbar`, Viewport Expand, and `320px` Hygiene (`AP-08`, Chrome `#7`)
- Auto-collapse `#config-strip` on initialization when `window.innerHeight <= 900` (unless user explicitly persisted an override), showing the 1-line `#config-collapsed-summary` with `#config-preview-popover` on hover so the canvas retains `>= 75%` vertical viewport height.
- Regroup `#panel-graph .subbar` into 3 visually separated blocks:
  1. **Scale & Scope**: `Territories` (`Z0`), `Modules` (`Z1`), `Types` (`Z2`), `Calls` (`Z3`) buttons + scope breadcrumb.
  2. **Filters & Encoding**: `Size` selector + `#btn-graph-filters` popover (`Filters (N active)`) consolidating Stubs, External Boundary, Attention, and Z1 dependency filters.
  3. **Camera**: Zoom readout/controls (`-`, `+`, `Fit`) + **Viewport Expand Graph** toggle (`#btn-expand-graph`) with `Escape` exit.
- Remove the `"Self-view"` badge and `"Self-view"` text tags from identity UI, legend/tooltips, and export labels everywhere (retaining root package disambiguation only where needed for naming clarity).
- Fix `320px` right-edge wrapping on topbar buttons and `OBJECT` pills so controls fit cleanly without horizontal overflow.

### 3. Scented Widgets, Interactive Legend Filter, and Global Sectioned Legend (`AP-12`, Legend `#6`)
- Attach live visible/total counts (*Scented Widgets*) to Stubs, External Boundary, Attention, and Z1 dependency filters inside the graph controls/popover.
- Convert `#universal-legend-bar` items from passive `<span>` swatches into interactive `<button type="button" aria-pressed="true|false">` **Interactive Legend Filter** chips displaying shape/icon + label + live count (colorblind-safe redundant coding per WCAG 2.2 SC 1.4.1).
- Add `#btn-global-legend` opening `#global-legend-dialog`, a **Global Sectioned Legend** organized by section with real rendered swatches, formulas, units, and declared limits.

### 4. Neutral Inspector, Reach Outlines, Clean Headings, and Auto-Scroll (`AP-11`, Inspector `#6`)
- Remove the `"Blast Radius"` button/mode from the Inspector. When an entity is selected, keep active lens fill intact and denote upstream/downstream reach purely via node outlines and badges.
- Render Inspector metrics as a neutral 1-metric-per-row tabular table (`font-variant-numeric: tabular-nums`), reserving saturated color strictly for declared exceptions or buckets.
- Strip internal implementation codes (`B1`, `B4`, `N10`, `N11`) and duplicate `Imported By` headings from all user-visible Inspector headers.
- Collapse zero-count analytical sections (`Effects`, `Configuration`, `Concurrency`, `Errors`) to a single summary line showing the analyzed denominator (e.g., `0 collected · N analyzed`).
- Reset the Inspector scroll container (`scrollTop = 0`) whenever the selected entity changes.

### 5. Clickable Box Inventory & Z-Level Naming (Box Inventory `#5`)
- Display clickable next-level child inventory inside `Z0` (`Territories`), `Z1` (`Modules`), and `Z2` (`Types`) compound boxes, capped with a `+N more` overflow trigger that drills into the parent box.
- Rename semantic zoom buttons to `Territories`, `Modules`, `Types`, and `Calls` (preserving `data-zoom="0..3"` and accessible Z-level context).
- Display an explicit plotted/total denominator for `Z3` (`Calls`).

### 6. Complete URL Hash SSOT (`AP-18`)
- Extend `serializeAtlasHashState()` and `parseAtlasHashState()` for `#v=1&...` to include:
  - `mode` (`""` or `"diff"`)
  - `base` (diff base commit SHA)
  - `target` (diff target commit SHA)
  - `ext` (`"1"` / `"0"` for external boundary overlay)
  - `dep` (`all` | `internal` | `cross` | `cycles` for Z1 dependency filter)
  - `lfilt` (comma-separated or single active legend category filter key(s))
- Route changes to these controls through `syncAtlasHashState()` and restore them defensively on load and `hashchange`.

## Alternatives Considered

### Alternative A: Keep `"Blast Radius"` Mode as a Separate Color Override
Rejected. Overriding lens fill color destroys the active lens encoding on selection (violating dual-channel readability). Outlines and badges communicate reach without erasing lens values.

### Alternative B: Keep `#config-strip` Expanded Always and Rely Only on Scrolling
Rejected. On `1280x720` or `1280x800` viewports, an expanded config strip pushes the canvas well below the `75%` vertical budget, violating sovereign-posture visual hierarchy.

### Alternative C: Store Filter State Only in `localStorage` Instead of URL Hash
Rejected. `localStorage` cannot be shared via link or restored reliably across browser Back/Forward navigation. URL `#v=1&...` remains the single source of truth for shareable view state.

## Consequences

- **Positive**: Canvas dominates first fold (`>= 75%` height on `<= 900px` screens), filters expose honest live counts, legend becomes accessible and interactive, Inspector stops competing with the active lens, compound boxes support instant visual scanning and drill-down, `320px` reflow stays clean, and URLs faithfully encode full analytical state.
- **Negative**: Slightly denser state coordination between legend filter buttons, `#btn-graph-filters` popover, and URL hash serialization.
- **Risk & Mitigation**: Invalid or stale URL hash parameters (`dep`, `lfilt`, `base`, `target`) are defensively validated and ignored with non-blocking fallback notices.

## Related Documents

- [SPEC-0030: OOUX Chrome Consolidation, Scented Widgets, Interactive Legend, Inspector Clarity, and Complete URL SSOT](../specs/SPEC-0030-ooux-chrome-scented-widgets-and-url-ssot.md)
- [ADR-0029: ELK Web Worker Layout, Non-Destructive Refetch Transitions, and WCAG 2.2 AA Keyboard/Reflow](ADR-0029-elk-web-worker-refetch-transitions-and-wcag-reflow.md)
- [ADR-0022: Config/Content Chrome and Permanent Inspector](ADR-0022-config-content-chrome-and-permanent-inspector.md)
- [ADR-0023: Lens Truth and Natural Levels](ADR-0023-lens-truth-and-natural-levels.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
