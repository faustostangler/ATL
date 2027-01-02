# SPEC-0025: Selection Clear Gestures, Unified Direction Terminology, Denominator Honesty, Accessible Truncation Expansion, and Persistence Store Audit

**Linked ADR:** [ADR-0025](../adr/ADR-0025-selection-direction-denominators-and-store-audit.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 29** of ATL (Code Atlas), implementing [ADR-0025](../adr/ADR-0025-selection-direction-denominators-and-store-audit.md):

- **Selection Clear Gestures**: Re-clicking the single currently selected node, pressing `Escape` (when no modal/popover is open), or clicking empty canvas background ALL clear selection, multi-selection, and Blast Radius, restoring the Permanent Inspector to Project Home.
- **Unified Direction Terminology**: Replace ambiguous/inverted `Upstream` / `Downstream` labels across Graph, Inspector, Blast Radius, and Legend with **`Dependents (↑)`** (entities that import/reach selected) and **`Dependencies (↓)`** (entities that selected imports/relies on), with `A → B` defined uniformly as "`A` depends on `B`".
- **Insufficient-Mass & Missing-Denominator Honesty**: Metrics with denominator `0` display `"No denominator (0)"`; context-level ratios with `< 2` populated modules display `"Insufficient mass"` instead of theatrical `100%` or `0%`.
- **Accessible Truncation Expansion**: `#commit-subject`, context descriptions, A/B selectors, and table cells expose full untruncated text via `title` tooltips; `#commit-subject` adds a click-to-expand toggle.
- **Persistence Store Audit**: `src/atl/atlas_synthesis/domain/persistence_analyzer.py` requires actual read/write call evidence or explicit mutable cache constructor/decorator (`{}`, `dict()`, `OrderedDict()`, `defaultdict()`, `TTLCache()`, `LRUCache()`, `LFUCache()`, `Cache()`, `@lru_cache`, `@cache`). Bare immutable constants (`STATE_CACHE_FILENAME`, `_CACHE_HAS_INV_NOTE`, `_CACHE_INVALIDATION_HINTS`, string/tuple/frozenset literals) are NEVER classified as stores. `summary["total_stores"] == len(stores)`.

### Exit Criteria
1. Frontend/DOM tests verify all three selection-clear gestures restore Project Home and clear Blast Radius and multi-selection, while `Escape` with an open modal/popover closes only the overlay.
2. Frontend/DOM tests confirm Graph, Inspector, Blast Radius, and Legend use `Dependents (↑)`, `Dependencies (↓)`, and `A → B` = "`A` depends on `B`" with zero ambiguous `Upstream`/`Downstream` labels remaining in those surfaces.
3. Frontend/DOM tests verify denominator `0` renders `"No denominator (0)"` and `< 2` populated modules renders `"Insufficient mass"` instead of `100%` or `0%`.
4. Frontend/DOM tests verify `title` tooltips exist on `#commit-subject`, context descriptions, A/B selectors, and table cells, and `#commit-subject` toggles expanded/collapsed state on click with `aria-expanded`.
5. `atlas_synthesis` unit tests verify `persistence_analyzer.py` excludes bare immutable constants, accepts each mutable cache constructor/decorator or read/write-evidenced store, and enforces `summary["total_stores"] == len(stores)`.

## 2. Behavioral & Data Contracts

### 2.1 Selection Clear Gestures (`publishing`)

| Gesture | Precondition | Required Effect |
| :--- | :--- | :--- |
| Click node `X` | `selectedIds.size === 1 && selectedIds.has(X)` | Clear selection, multi-selection, and Blast Radius; restore Permanent Inspector to Project Home. |
| Click node `X` | `selectedIds.size === 0` or `selectedIds.has(X)` is `false` | Select `X` (existing behavior preserved). |
| Press `Escape` | No modal, popover, or dialog is open | Clear selection, multi-selection, and Blast Radius; restore Permanent Inspector to Project Home. |
| Press `Escape` | A modal, popover, or dialog is open | Close only the open overlay; preserve underlying selection and Inspector state. |
| Click empty canvas background | Any selection or Blast Radius state | Clear selection, multi-selection, and Blast Radius; restore Permanent Inspector to Project Home. |

### 2.2 Unified Direction Terminology (`publishing`)

| Concept | Canonical Label | Exact Definition |
| :--- | :--- | :--- |
| Incoming dependency edges into selected | `Dependents (↑)` | Entities that import or reach the selected entity. |
| Outgoing dependency edges from selected | `Dependencies (↓)` | Entities that the selected entity imports or relies on. |
| Directed edge notation | `A → B` | "`A` depends on `B`". |

Applies uniformly to:
- Blueprint Graph controls, tooltips, and highlights
- Permanent Inspector dependency sections
- Blast Radius summary, counts, and labels
- Universal Legend entries

### 2.3 Insufficient-Mass & Missing-Denominator Honesty (`publishing`)

| Condition | Forbidden Output | Required Output |
| :--- | :--- | :--- |
| Ratio denominator is `0` | `100%`, `0%`, `NaN%` | `"No denominator (0)"` |
| Context-level ratio has `< 2` populated modules | `100%`, `0%`, `"Stable Healthy"` | `"Insufficient mass"` |

### 2.4 Accessible Truncation Expansion (`publishing`)

| Surface | Required Accessibility Mechanism |
| :--- | :--- |
| `#commit-subject` | `title` attribute containing full untruncated commit subject **and** click-to-expand toggle flipping `aria-expanded` (`"false"` ↔ `"true"`) and CSS expansion class. |
| Context descriptions | `title` attribute containing full untruncated description text. |
| Diff A/B selectors | `title` attribute containing full untruncated branch/commit/entity label. |
| Truncated table cells | `title` attribute containing full untruncated cell text. |

All dynamic values MUST be applied via `setAttribute("title", ...)` / `textContent` with zero `innerHTML`.

### 2.5 Persistence Store Audit (`atlas_synthesis`)

File: `src/atl/atlas_synthesis/domain/persistence_analyzer.py`

**Accepted Evidence (at least one required for store classification):**
1. Actual read/write call evidence referencing the symbol or target path/table/collection.
2. Explicit mutable cache constructor or decorator:
   - Dict literal `{}` (empty or populated)
   - `dict()`
   - `OrderedDict()`
   - `defaultdict()`
   - `TTLCache()`
   - `LRUCache()`
   - `LFUCache()`
   - `Cache()`
   - `@lru_cache`
   - `@cache`

**Explicitly Rejected (never classified as a store without read/write call evidence):**
- `STATE_CACHE_FILENAME`
- `_CACHE_HAS_INV_NOTE`
- `_CACHE_INVALIDATION_HINTS`
- Any bare string literal (`"..."`)
- Any bare tuple literal (`(..., ...)`)
- Any bare `frozenset` literal (`frozenset(...)`)

**Summary Invariant:**
```python
assert persistence_map["summary"]["total_stores"] == len(persistence_map["stores"])
```

## 3. Domain Invariants & Vacuity Check

- **Selection Restore Invariant**: Every clear gesture produces `selectedIds.size === 0`, inactive Blast Radius, and visible Project Home view in the Permanent Inspector.
- **Direction Symmetry Invariant**: For any directed edge `A → B` (`A` depends on `B`), `A` appears in `B`'s `Dependents (↑)` and `B` appears in `A`'s `Dependencies (↓)`.
- **No Theatrical Ratio Invariant**: No UI metric renders `100%` or `0%` when denominator is `0` or context-level populated module count is `< 2`.
- **Full-Text Reachability Invariant**: Truncated `#commit-subject`, context descriptions, A/B selectors, and table cells always carry full untruncated text in `title`.
- **Store Evidence & Count Invariant**: Every emitted store in `persistence_map["stores"]` satisfies the Store Evidence Threshold, and `summary["total_stores"] == len(stores)`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover single-node re-click, multi-select clear, `Escape` with and without open overlay, canvas background click, denominator `0`, context with `0` or `1` populated module, long truncated strings, bare immutable `CACHE`-named constants, mutable cache constructors/decorators, and I/O-backed stores.
  - [x] Every postcondition fails on defective implementations (sticky selection, inverted `Upstream`/`Downstream`, `100%`/`0%` on empty/low-mass ratios, missing `title` or non-toggleable `#commit-subject`, bare constants in `stores`, or mismatched `summary["total_stores"]`).
  - [x] Zero unreachable acceptance IDs.

## 4. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T29-1` | Clicking single currently selected node, pressing `Escape` (when no modal/popover is open), or clicking empty canvas background clears selection, multi-selection, and Blast Radius and restores Permanent Inspector to Project Home | `publishing` DOM tests |
| `T29-2` | Pressing `Escape` while a modal/popover is open closes only the overlay and preserves selection | `publishing` DOM tests |
| `T29-3` | Graph, Inspector, Blast Radius, and Legend replace ambiguous `Upstream`/`Downstream` labels with `Dependents (↑)` and `Dependencies (↓)` and define `A → B` as "`A` depends on `B`" | `publishing` DOM tests |
| `T29-4` | Metrics with denominator `0` display `"No denominator (0)"`; context-level ratios with `< 2` populated modules display `"Insufficient mass"` instead of `100%` or `0%` | `publishing` DOM tests |
| `T29-5` | `#commit-subject`, context descriptions, A/B selectors, and table cells expose full text via `title` tooltips; `#commit-subject` toggles expansion on click with `aria-expanded` | `publishing` DOM tests |
| `T29-6` | `persistence_analyzer.py` rejects bare immutable constants (`STATE_CACHE_FILENAME`, `_CACHE_HAS_INV_NOTE`, `_CACHE_INVALIDATION_HINTS`, string/tuple/frozenset literals) lacking read/write evidence | `atlas_synthesis` unit tests |
| `T29-7` | `persistence_analyzer.py` classifies explicit mutable cache constructors/decorators (`{}`, `dict()`, `OrderedDict()`, `defaultdict()`, `TTLCache()`, `LRUCache()`, `LFUCache()`, `Cache()`, `@lru_cache`, `@cache`) and read/write-evidenced targets as stores | `atlas_synthesis` unit tests |
| `T29-8` | `persistence_map["summary"]["total_stores"] == len(persistence_map["stores"])` holds across all analyzed commits | `atlas_synthesis` unit tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T29-1`: Re-Click Clears Single Selection
- **Given**: Node `atl.code_analysis` is the sole selected node with active Blast Radius and Inspector showing its details.
- **When**: User clicks `atl.code_analysis` again.
- **Then**: Selection clears, multi-selection is empty, Blast Radius clears, and Permanent Inspector renders Project Home.

#### `T29-3`: Direction Terminology Consistency
- **Given**: Edge `A → B` exists (`A` imports `B`).
- **When**: User inspects `A` and `B` across Graph, Inspector, Blast Radius, and Legend.
- **Then**: `B` is listed under `A`'s `Dependencies (↓)`, `A` is listed under `B`'s `Dependents (↑)`, and the legend states `A → B` means "`A` depends on `B`".

#### `T29-6`: Bare Immutable Cache Constants Excluded
- **Given**: A Python module defines `STATE_CACHE_FILENAME = "state.json"`, `_CACHE_HAS_INV_NOTE = "note"`, `_CACHE_INVALIDATION_HINTS = ("ttl",)`, and `CACHE_TAGS = frozenset({"a"})` with zero read/write calls referencing them.
- **When**: `analyze_commit_persistence` analyzes the module.
- **Then**: None of those four symbols appear in `persistence_map["stores"]`, and `summary["total_stores"] == len(stores)`.

#### `T29-7`: Explicit Mutable Cache Accepted
- **Given**: A Python module defines `_BLOB_CACHE: dict[str, str] = {}`, `lru = LRUCache(maxsize=128)`, and `@lru_cache def compute(x): return x`.
- **When**: `analyze_commit_persistence` analyzes the module.
- **Then**: Each explicit mutable cache is recognized as a store and `summary["total_stores"] == len(stores)`.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| Re-click clear | `selectedIds.size === 1` | Clears selection; does not affect multi-select toggle when `selectedIds.size > 1` with `Ctrl`/`Cmd`. |
| `Escape` clear | Modal/popover closed vs open | Clears selection only when no modal/popover is open. |
| Denominator `0` | `denom === 0` | `"No denominator (0)"` (never `100%` or `0%`). |
| Context ratio mass | `populated_modules < 2` | `"Insufficient mass"` (never `100%` or `0%`). |
| `#commit-subject` toggle | `aria-expanded` | Closed set `"false"` / `"true"`. |
| `total_stores` | Non-negative integer | Always strictly equal to `len(stores)`. |

## 6. Resilience & Failure Mode Scenarios

- **Missing Tooltip Text**: When full text is empty or null, omit misleading placeholder tooltip and display standard absence state.
- **Dynamic Cache Wrapper**: Unknown wrapper calls with no recognized mutable cache constructor or read/write evidence are excluded from `stores` rather than guessed.

## 7. Regression Anchors

- Wave 26 Permanent Inspector / Project Home rendering ([ADR-0022](../adr/ADR-0022-config-content-chrome-and-permanent-inspector.md)) remains intact.
- Wave 27 Insufficient Mass Guard for Hotspots and Quality ([ADR-0023](../adr/ADR-0023-lens-truth-and-natural-levels.md)) extends cleanly to all missing-denominator and low-mass ratios.
- Wave 28 Project Repertoire Modal and Progressive Ingestion ([ADR-0024](../adr/ADR-0024-project-modal-and-progressive-ingestion.md)) are unaffected.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external telemetry; purely local deterministic AST analysis and Cockpit DOM rendering.
- **Security (TMaC)**: Safe DOM APIs (`setAttribute`, `textContent`) for tooltips and `#commit-subject` expansion; zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 29.
