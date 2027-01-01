# SPEC-0021: Horizontal Git-Graph SVG Timeline, Deterministic Branch Numbering, Single Diff Toggle, and Commit Ingestion State

**Linked ADR:** [ADR-0021](../adr/ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 25** of ATL (Code Atlas), implementing [ADR-0021](../adr/ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md):

- **Horizontal Git-Graph SVG Timeline**: Replaces `<input type="range" id="time-slider">` with `#timeline-graph-svg` inside `#timeline-graph-viewport` with zero overlapping controls on the timeline track.
- **Deterministic Branch Numbering (`#b1`, `#b2`, ...)**: Adds `tip_ts`, `branch_number`, and `branch_code` to every item in `payload.branches[]`, ordered by `tip_ts` descending, `is_default` descending, then `name` ascending.
- **Commit Ingestion State**: Adds `ingestion_state` (`"ready"` | `"queued"` | `"partial"` | `"failed"`) to every item in `payload.commits[]` (defaults to `"ready"` on synchronous complete synthesis) and gates playback strictly to `"ready"` commits.
- **Single `Diff` Toggle & Compact A/B Cards**: Removes legacy `#mode-snapshot` and `#mode-diff` buttons above the track; introduces `#btn-diff-toggle` (`aria-pressed="false"` = Snapshot, `"true"` = Diff), compact commit-first branch-numbered cards `#diff-card-a` and `#diff-card-b`, and labeled delta `#diff-summary-badge` (`Delta A → B: +A added · ~M modified · -R removed`).
- **Minimal Transport & Full Navigation**: Trims `#timeline-transport` to adjacent `#btn-prev-commit` (`←`) / `#btn-next-commit` (`→`), `#btn-play-toggle` (`▶`/`⏸`), and `#play-speed-select`, removing `#btn-return-latest` and `#btn-commits-list` from transport (Commits list stays in `Analytics & Lineage`). Adds endpoint buttons (`#btn-timeline-first`, `#btn-timeline-last`), `Home`/`End` keyboard jumps, zoom controls (`#btn-timeline-zoom-in`, `#btn-timeline-zoom-out`, `#btn-timeline-zoom-reset`, wheel), horizontal pan, `#timeline-node-tooltip`, and `#commit-hash-popover`.

### Exit Criteria
1. Backend synthesis tests confirm exact `branches[].tip_ts`, `branches[].branch_number`, `branches[].branch_code`, and `commits[].ingestion_state` ordering, formatting, and default values.
2. Frontend/DOM verification tests confirm removal of `#time-slider`, `#mode-snapshot`, `#mode-diff`, `#btn-return-latest`, and `#btn-commits-list` from transport, presence of all Wave 25 DOM IDs, and zero `innerHTML`.
3. Interaction checks verify node click navigation, `Home`/`End` & endpoint jumps, zoom/pan controls, `#timeline-node-tooltip` full message display, `#commit-hash-popover` metadata display, `#btn-diff-toggle` card formatting, and playback wait-state gating on non-`"ready"` commits.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces (such as full backend progressive ingestion streaming, deferred to Wave 28).

## 2. Exact JSON Payload Contract Additions

### 2.1 Branch Entries (`payload.branches[]`)

Each branch object in `payload.branches[]` retains existing fields and adds:

```json
{
  "name": "main",
  "is_default": true,
  "tip_ts": 1735771601,
  "branch_number": 1,
  "branch_code": "#b1"
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `tip_ts` | `int` | Unix timestamp (`file_ts`) of the branch's tip commit; `0` when tip commit timestamp is unavailable. |
| `branch_number` | `int` | 1-based ordinal assigned after sorting all branches by `(-tip_ts, not is_default, name)`. |
| `branch_code` | `str` | Exact canonical label `f"#b{branch_number}"` (matches `^#b[1-9][0-9]*$`). |

Deterministic tie-breaking sort key (Python reference):

```python
key=lambda b: (-int(b["tip_ts"]), 0 if b["is_default"] else 1, str(b["name"]))
```

### 2.2 Commit Entries (`payload.commits[]`)

Each commit object in `payload.commits[]` retains existing fields and adds:

```json
{
  "short_sha": "ae5c0f6",
  "file_ts": 1735771601,
  "ingestion_state": "ready"
}
```

| Field | Type | Allowed Values | Default |
| :--- | :--- | :--- | :--- |
| `ingestion_state` | `str` | `"ready"`, `"queued"`, `"partial"`, `"failed"` | `"ready"` (synchronous complete synthesis) |

## 3. UI DOM Contract

### 3.1 Removed Legacy Elements

The following elements MUST be absent from the rendered timeline strip and transport bar:
- `<input type="range" id="time-slider">`
- `#mode-snapshot`
- `#mode-diff`
- `#btn-return-latest` (inside `#timeline-transport`)
- `#btn-commits-list` (inside `#timeline-transport`; Commits & Authorship list remains in `Analytics & Lineage`)

### 3.2 Required Wave 25 Elements

| Selector | Element / Role | Mandatory Behavior & Attributes |
| :--- | :--- | :--- |
| `#timeline-graph-viewport` | `div` (scrollable / pannable viewport) | Hosts `#timeline-graph-svg`; supports pointer wheel zoom and horizontal drag/scroll pan without overlapping controls. |
| `#timeline-graph-svg` | `svg` (`role="img"` or interactive graph group) | Renders horizontal Git-graph lanes, parent/merge edges, and clickable/focusable commit nodes styled by `ingestion_state` and active selection. Zero `innerHTML`. |
| `#btn-timeline-first` | `button` | Jumps active snapshot to the first commit in the active timeline view. Disabled when already at index `0`. |
| `#btn-timeline-last` | `button` | Jumps active snapshot to the last commit in the active timeline view. Disabled when already at last index. |
| `#btn-timeline-zoom-in` | `button` | Increases graph zoom scale (`+`) within clamped bounds. |
| `#btn-timeline-zoom-out` | `button` | Decreases graph zoom scale (`-`) within clamped bounds. |
| `#btn-timeline-zoom-reset` | `button` | Resets graph zoom scale to `1:1` default. |
| `#timeline-node-tooltip` | `div` (`role="tooltip"`) | Shown on hover or keyboard focus of any commit node; displays full commit message (plus SHA, timestamp, `#bN`, and non-ready `ingestion_state` notice when applicable). |
| `#timeline-transport` | `div` (transport control group) | Positioned immediately after the timeline viewport; contains **only** `#btn-prev-commit` (`←`), `#btn-next-commit` (`→`) adjacent, `#btn-play-toggle` (`▶`/`⏸`), and `#play-speed-select`. |
| `#commit-hash-popover` | `div` (`role="tooltip"` / popover) | Shown on hover or keyboard focus of `#commit-sha`; displays parent SHA(s), snapshot symbols count, and tests count for the active commit. |
| `#btn-diff-toggle` | `button` (`aria-pressed`) | Single toggle: `aria-pressed="false"` = Snapshot mode, `aria-pressed="true"` = Diff mode. |
| `#diff-card-a` | `div` / compact card | Visible in Diff mode; formats selected Base A **commit-first, branch-numbered second** (e.g., `<short_sha> · #b1 (<branch_name>)`). |
| `#diff-card-b` | `div` / compact card | Visible in Diff mode; formats selected Target B **commit-first, branch-numbered second** (e.g., `<short_sha> · #b2 (<branch_name>)`). |
| `#diff-summary-badge` | `span` / pill | Visible in Diff mode; exact format `Delta A → B: +<A> added · ~<M> modified · -<R> removed`. |

### 3.3 Keyboard & Pointer Contract

- **Node Click**: Moves active snapshot to clicked commit node.
- **`Home` Key** (when timeline focused): Jumps to first commit (equivalent to `#btn-timeline-first`).
- **`End` Key** (when timeline focused): Jumps to last commit (equivalent to `#btn-timeline-last`).
- **Wheel Zoom**: Pointer wheel over `#timeline-graph-viewport` adjusts zoom scale within clamped bounds.
- **Horizontal Pan**: Dragging or scrolling horizontally in `#timeline-graph-viewport` pans across wide commit histories.
- **Hover / Focus**: Hovering or focusing a graph node opens `#timeline-node-tooltip`; hovering or focusing `#commit-sha` opens `#commit-hash-popover`.

### 3.4 Playback Gating Contract (`ingestion_state`)

- When `#btn-play-toggle` is active (`aria-pressed="true"`), playback advances only to commits where `ingestion_state === "ready"`.
- If the next commit along the active sequence has `ingestion_state === "queued"` or `ingestion_state === "partial"`:
  - Playback pauses automatically (`aria-pressed="false"`, button glyph returns to `▶`).
  - An explicit wait-state status notice is displayed stating playback is waiting for commit ingestion (including ETA when supplied).
- Legacy payloads where `ingestion_state` is omitted treat commits as `"ready"`.

## 4. Domain Invariants & Vacuity Check

- **Branch Numbering Invariant**: `branch_number` values form the exact contiguous sequence `1..len(branches)` with no duplicates or gaps, and `branch_code == f"#b{branch_number}"` for every branch.
- **Sort Stability Invariant**: Ordering by `(-tip_ts, not is_default, name)` guarantees total deterministic order even when multiple branches share an identical `tip_ts`.
- **Ingestion State Invariant**: Every `commits[].ingestion_state` belongs strictly to `{"ready", "queued", "partial", "failed"}`.
- **Transport Minimality Invariant**: `#timeline-transport` contains no `Latest` (`#btn-return-latest`) or `Commits` (`#btn-commits-list`) buttons; `#btn-prev-commit` and `#btn-next-commit` are adjacent siblings.
- **Zero `innerHTML` Invariant**: All SVG nodes, tooltips, popovers, and Diff A/B cards are constructed purely via DOM/SVG creation APIs and `textContent`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable with single-branch and multi-branch repositories containing tied timestamps, merge commits, and mixed `ingestion_state` fixtures.
  - [x] Every postcondition fails on a defective implementation (wrong branch tie-break, missing `#b` prefix, invalid `ingestion_state`, legacy `#time-slider` remaining, overlapping controls, wrong delta format, or playback stepping into `"queued"`/`"partial"`).
  - [x] Zero dead or unreachable acceptance IDs across payload and UI contracts.

## 5. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T25-1` | `payload.branches[]` emits `tip_ts`, contiguous 1-based `branch_number`, and `branch_code = "#bN"` sorted by `tip_ts` desc, `is_default` desc, `name` asc | `atlas_synthesis` unit & contract tests |
| `T25-2` | `payload.commits[]` emits `ingestion_state` in `{"ready", "queued", "partial", "failed"}`, defaulting to `"ready"` on synchronous synthesis | `atlas_synthesis` unit & contract tests |
| `T25-3` | `#timeline-graph-svg` inside `#timeline-graph-viewport` replaces `#time-slider` with zero overlapping controls on the track | `publishing` template/JS/CSS tests & browser check |
| `T25-4` | `#mode-snapshot` and `#mode-diff` removed; `#btn-diff-toggle` toggles `aria-pressed` between Snapshot (`false`) and Diff (`true`), displaying `#diff-card-a`, `#diff-card-b` (commit-first, branch-numbered second), and `#diff-summary-badge` (`Delta A → B: +A added · ~M modified · -R removed`) | `publishing` DOM tests & browser check |
| `T25-5` | `#timeline-transport` contains only adjacent `#btn-prev-commit`/`#btn-next-commit`, `#btn-play-toggle`, and `#play-speed-select`; `#btn-return-latest` and `#btn-commits-list` removed from transport (Commits stays in `Analytics & Lineage`) | `publishing` template/DOM tests |
| `T25-6` | Node click moves snapshot; `#btn-timeline-first`/`#btn-timeline-last` and `Home`/`End` jump to first/last commit | `publishing` interaction tests |
| `T25-7` | Zoom (`#btn-timeline-zoom-in`, `#btn-timeline-zoom-out`, `#btn-timeline-zoom-reset`, wheel) and horizontal pan operate within clamped bounds | `publishing` interaction tests |
| `T25-8` | Hover/focus on node displays full commit message in `#timeline-node-tooltip`; hover/focus on `#commit-sha` displays parent SHA(s), symbols count, and tests count in `#commit-hash-popover` | `publishing` DOM & accessibility tests |
| `T25-9` | Playback advances only through `ingestion_state === "ready"` commits and pauses with explicit wait state & ETA notice on `"queued"`/`"partial"` | `publishing` playback state tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T25-1`: Deterministic Branch Numbering With Timestamp Tie-Break
- **Given**: Three branches: `feat/new` (`tip_ts = 200`, `is_default = false`), `main` (`tip_ts = 100`, `is_default = true`), and `feat/alpha` (`tip_ts = 100`, `is_default = false`).
- **When**: `atlas_synthesis` builds `payload.branches[]`.
- **Then**: `feat/new` gets `branch_number = 1, branch_code = "#b1"`; `main` gets `branch_number = 2, branch_code = "#b2"` (`is_default` breaks tie); `feat/alpha` gets `branch_number = 3, branch_code = "#b3"`.

#### `T25-4`: Single Diff Toggle & Delta Format
- **Given**: Snapshot mode is active (`#btn-diff-toggle` has `aria-pressed="false"`).
- **When**: User activates `#btn-diff-toggle`.
- **Then**: `aria-pressed` becomes `"true"`, `#diff-card-a` and `#diff-card-b` render commit-first with `#bN` second, and `#diff-summary-badge` displays `Delta A → B: +A added · ~M modified · -R removed`.

#### `T25-9`: Playback Wait State on `queued` Commit
- **Given**: Commit index `i` has `ingestion_state = "ready"` and commit index `i + 1` has `ingestion_state = "queued"`.
- **When**: Auto-play attempts to advance from `i` to `i + 1`.
- **Then**: Active snapshot remains at `i`, playback pauses (`aria-pressed="false"`), and an explicit wait-state notice (with ETA when present) is shown.

## 6. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `branches[].branch_number` | `1 .. len(branches)` | Contiguous 1-based integers, no gaps |
| `branches[].branch_code` | `^#b[1-9][0-9]*$` | Exact string `f"#b{branch_number}"` |
| `branches[].tip_ts` | `>= 0` | `0` fallback when tip timestamp unavailable |
| `commits[].ingestion_state` | Closed set | `"ready"`, `"queued"`, `"partial"`, `"failed"` |
| `#timeline-graph-viewport` zoom | Clamped `[minZoom, maxZoom]` | `1:1` reset (`#btn-timeline-zoom-reset`) restores default scale |
| `#btn-diff-toggle` | `aria-pressed` | `"false"` (Snapshot) or `"true"` (Diff) |

## 7. Resilience & Failure Mode Scenarios

- **Legacy Cached Payload (Missing Wave 25 Fields)**: Defaults `ingestion_state` to `"ready"` and computes branch numbering client-side using `(-tip_ts, not is_default, name)`.
- **Single-Commit Repository**: `#btn-timeline-first`, `#btn-timeline-last`, `#btn-prev-commit`, and `#btn-next-commit` are disabled gracefully; graph renders single centered node.
- **Zero-Commit / Empty Payload**: Renders empty SVG state safely without runtime exceptions.
- **Commit With `ingestion_state = "failed"`**: Styled distinctly in the graph, tooltip surfaces failure state, and auto-play never treats it as ready.

## 8. Regression Anchors

- Active branch selection (`#branch-select`), snapshot diff computation, URL state serialization, and `Analytics & Lineage` commits list remain functional.
- All Wave 24 lenses (`Ownership`, `Runtime Overlay`) and `#inv-pane-*` panes remain intact.

## 9. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; offline/loopback execution only.
- **Security (TMaC)**: Zero `innerHTML` in SVG nodes, tooltips, popovers, and Diff cards; commit messages and branch names rendered strictly as inert text nodes.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 25.
