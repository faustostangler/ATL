---
id: ADR-0025
title: "Selection Clear Gestures, Unified Direction Terminology, Denominator Honesty, Accessible Truncation Expansion, and Persistence Store Audit"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # tightens Persistence Map store classification and summary["total_stores"] == len(stores) invariant
  cross_context: true  # atlas_synthesis enforces Store Evidence Threshold in persistence_analyzer.py; publishing enforces selection clear, direction terminology, denominator honesty, and accessible truncation expansion
  sre: false           # pure client-side UX interaction and deterministic static AST filter tightening
  tmac: true           # pure-DOM rendering with zero innerHTML for tooltips, expanded commit subjects, and state notices
  formal: false        # deterministic AST predicates and local UI state transitions
  llm: false           # zero LLM inference; strictly deterministic AST classification and UI rendering
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0013
  - ADR-0019
  - ADR-0021
  - ADR-0022
  - ADR-0023
  - ADR-0024
pre_yadr_minutes: []
---

# ADR-0025: Selection Clear Gestures, Unified Direction Terminology, Denominator Honesty, Accessible Truncation Expansion, and Persistence Store Audit

## Context

Following Wave 28 ([ADR-0024](./ADR-0024-project-modal-and-progressive-ingestion.md)), project repertoire organization and progressive ingestion are ratified. Five remaining usability and truthfulness gaps erode trust during daily repository inspection:

1. **Sticky Node Selection**: Clicking the single already-selected node, pressing `Escape` outside any modal/popover, or clicking empty canvas background does not consistently clear selection, multi-selection, and Blast Radius to restore the Permanent Inspector to Project Home.
2. **Ambiguous Direction Labels**: `Upstream` and `Downstream` labels appear inconsistently or inverted across Graph, Inspector, Blast Radius, and Legend, leaving readers unsure whether an arrow `A → B` indicates imports or callers.
3. **Theatrical Ratios on Empty or Sparse Denominators**: Metrics whose denominator is `0` or that lack sufficient mass (`< 2` populated modules for context-level ratios) can still render `100%` or `0%` instead of explicitly stating missing denominator or insufficient mass.
4. **Inaccessible Truncated Text**: Ellipsized `#commit-subject`, context descriptions, A/B selectors, and table cells withhold full strings from keyboard and mouse users.
5. **False-Positive Persistence Stores**: `src/atl/atlas_synthesis/domain/persistence_analyzer.py` can classify bare immutable constants whose names contain `CACHE` (such as `STATE_CACHE_FILENAME`, `_CACHE_HAS_INV_NOTE`, `_CACHE_INVALIDATION_HINTS`, or string/tuple/frozenset literals) as persistence stores without mutable container construction or read/write call evidence.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will standardize **Selection Clear Gestures** across canvas click, re-click, and `Escape` restoring the Permanent Inspector to Project Home; unify direction terminology across Graph, Inspector, Blast Radius, and Legend to **`Dependents (↑)`** and **`Dependencies (↓)`** with `A → B` strictly meaning '`A` depends on `B`'; enforce **Insufficient-Mass & Missing-Denominator Honesty** displaying `'No denominator (0)'` or `'Insufficient mass'` instead of `100%` or `0%`; expose full untruncated text via `title` tooltips and click-to-expand toggle on `#commit-subject`; and enforce a **Store Evidence Threshold** in `persistence_analyzer.py` so bare immutable constants are never classified as stores and `summary['total_stores'] == len(stores)` always holds."

### 1. Selection Clear Gestures

- The following three user gestures MUST all clear single selection, multi-selection, and active Blast Radius, and restore the Permanent Inspector to Project Home:
  1. **Re-clicking the single currently selected node** (when `selectedIds.size === 1` and the clicked node is that sole selected node).
  2. **Pressing `Escape`** when no modal, popover, or dialog is currently open. When a modal or popover is open, `Escape` closes only that topmost overlay without discarding the underlying selection.
  3. **Clicking empty canvas background** outside any node or edge hit target.
- All three paths converge on a single shared clear handler so Graph highlighting, Blast Radius overlays, multi-select state, and Inspector content never drift out of sync.

### 2. Unified Direction Terminology

- Replace ambiguous or inverted `Upstream` / `Downstream` labels across **Graph**, **Inspector**, **Blast Radius**, and **Legend** with:
  - **`Dependents (↑)`**: entities that import, call, or depend on the selected entity (incoming dependency edges into selected).
  - **`Dependencies (↓)`**: entities that the selected entity imports, calls, or relies on (outgoing dependency edges from selected).
- Edge direction contract: `A → B` is defined uniformly as **"`A` depends on `B`"** everywhere in the Cockpit, tooltips, legends, and Blast Radius summaries.

### 3. Insufficient-Mass & Missing-Denominator Honesty

- Any percentage or ratio metric whose denominator equals `0` MUST display **`"No denominator (0)"`** rather than `100%` or `0%`.
- Any context-level ratio computed over fewer than `2` populated modules (`populated_modules < 2`) MUST display **`"Insufficient mass"`** rather than a theatrical `100%` or `0%`.
- Both states preserve underlying null/absent semantics in exported data and avoid styling sparse or zero-denominator entries as passing green or failing red verdicts.

### 4. Accessible Truncation Expansion

- Full untruncated text MUST be exposed via the native `title` attribute on:
  - `#commit-subject`
  - Context descriptions
  - Diff A/B selectors (`<option>` / trigger labels)
  - Truncated table cells
- `#commit-subject` additionally supports a **click-to-expand toggle** (`aria-expanded` updated between `"false"` and `"true"`) that switches between single-line truncated display and full wrapped subject text in place.
- All tooltip and expanded text bindings use pure DOM APIs (`setAttribute("title", ...)`, `textContent`) with zero `innerHTML`.

### 5. Persistence Store Audit (`persistence_analyzer.py`)

- Enforce the **Store Evidence Threshold** in `src/atl/atlas_synthesis/domain/persistence_analyzer.py`:
  - A candidate cache or persistence symbol is classified as a store **only** when backed by either:
    1. Actual read/write call evidence, **or**
    2. An explicit mutable cache constructor or decorator:
       - `{}` (empty or populated dict literal used as mutable container)
       - `dict()`
       - `OrderedDict()`
       - `defaultdict()`
       - `TTLCache()`
       - `LRUCache()`
       - `LFUCache()`
       - `Cache()`
       - `@lru_cache`
       - `@cache`
  - Bare immutable constants — including `STATE_CACHE_FILENAME`, `_CACHE_HAS_INV_NOTE`, `_CACHE_INVALIDATION_HINTS`, and any bare string, tuple, or frozenset literal — MUST **never** be classified as stores.
  - **Summary Count Invariant**: `summary["total_stores"] == len(stores)` MUST hold on every emitted `persistence_map` payload.

## Alternatives Considered

### Alternative A: Keep `Upstream` / `Downstream` With a Legend Note
- **Pros:** Fewer label edits across existing views.
- **Cons:** Engineers routinely disagree whether `Upstream` means callers or dependencies, especially when alternating between dataflow and import-graph mental models.
- **Why rejected:** `Dependents (↑)` and `Dependencies (↓)` encode exact dependency ownership directly in the label with zero mental translation.

### Alternative B: Display `0%` or `100%` With a Small Footnote
- **Pros:** Preserves purely numeric table columns.
- **Cons:** Visual scanning still registers `100%` as perfection and `0%` as total failure even when denominator is `0` or mass is `< 2` populated modules.
- **Why rejected:** Explicit `"No denominator (0)"` and `"Insufficient mass"` strings prevent false certainty at the point of reading.

### Alternative C: Maintain a Name-Based Blocklist in `persistence_analyzer.py`
- **Pros:** Suppresses the three reported constants quickly.
- **Cons:** Fails on every new repository constant ending in `_FILENAME`, `_NOTE`, or `_HINTS`.
- **Why rejected:** Requiring positive evidence (read/write call evidence or explicit mutable cache constructor/decorator) eliminates the entire class of false-positive immutable constants.

## Consequences

### Positive
- Users exit node selection and Blast Radius predictably with re-click, `Escape`, or background click.
- Graph, Inspector, Blast Radius, and Legend speak one consistent dependency direction vocabulary (`Dependents (↑)`, `Dependencies (↓)`, `A → B` = "`A` depends on `B`").
- Zero-denominator and low-mass metrics stop masquerading as `100%` or `0%`.
- Truncated commit subjects, descriptions, A/B selectors, and table cells remain completely readable without leaving the view.
- Persistence Store counts reflect real mutable caches and I/O-backed stores instead of string or tuple constants.

### Negative
- Legacy UI tests asserting `"Upstream"` / `"Downstream"` or expecting bare `CACHE`-named constants in `stores` must be updated to the unified contract.

### Neutral
- All existing modal-close `Escape` handlers retain priority over selection clearing.
- `persistence_analyzer.py` remains pure stdlib with zero runtime I/O.

---

## Domain Model & Data Classification

- **`Dependents (↑)` / `Dependencies (↓)`**: Canonical UI direction labels derived from existing directed edge sets where `A → B` means `A` depends on `B`.
- **Store Evidence Threshold**: Classification predicate requiring read/write call evidence or explicit mutable cache constructor/decorator before emitting a store entry into `persistence_map["stores"]`.
- **Summary Reconciliation**: `summary["total_stores"] == len(stores)` invariant across every snapshot.

## Resilience, SRE & Capacity

- Zero added network calls, background tasks, or memory overhead.
- Centralized selection-clear handler prevents partial state cleanup bugs.
- **SLO Bucket**: `NO_SLO` (local developer tooling and loopback Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via full commit subjects, descriptions, or table cell text in tooltips/expansion | Populate `title` attributes and expanded `#commit-subject` via safe DOM APIs (`setAttribute`, `textContent`); zero `innerHTML`. |
| Unbounded modal/selection conflict on `Escape` | Guard `Escape` selection clear behind `!isAnyModalOrPopoverOpen()` so overlays dismiss cleanly without unexpected state loss. |
| False persistence store inflation | Positive evidence requirement prevents static metadata constants from misrepresenting attack surface or storage inventory. |

## Compliance Gate

- [x] Selection clear gestures cover re-click single selected node, `Escape` (when no modal/popover open), and empty canvas background click, restoring Permanent Inspector to Project Home
- [x] Direction terminology unified to `Dependents (↑)` and `Dependencies (↓)` with `A → B` defined as "`A` depends on `B`" across Graph, Inspector, Blast Radius, and Legend
- [x] Missing-denominator (`0`) displays `"No denominator (0)"` and low-mass context-level ratios (`< 2` populated modules) display `"Insufficient mass"`
- [x] Full text exposed via `title` tooltips on `#commit-subject`, context descriptions, A/B selectors, and table cells, plus click-to-expand toggle on `#commit-subject`
- [x] `persistence_analyzer.py` requires read/write call evidence or explicit mutable cache constructor/decorator (`{}`, `dict()`, `OrderedDict()`, `defaultdict()`, `TTLCache()`, `LRUCache()`, `LFUCache()`, `Cache()`, `@lru_cache`, `@cache`), excludes bare immutable constants (`STATE_CACHE_FILENAME`, `_CACHE_HAS_INV_NOTE`, `_CACHE_INVALIDATION_HINTS`, string/tuple/frozenset literals), and guarantees `summary["total_stores"] == len(stores)`
- [x] Aligned with [SPEC-0025](../specs/SPEC-0025-selection-direction-denominators-and-store-audit.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0019](./ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md), [ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md), [ADR-0022](./ADR-0022-config-content-chrome-and-permanent-inspector.md), [ADR-0023](./ADR-0023-lens-truth-and-natural-levels.md), [ADR-0024](./ADR-0024-project-modal-and-progressive-ingestion.md)
- Related Specs: [SPEC-0025](../specs/SPEC-0025-selection-direction-denominators-and-store-audit.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
