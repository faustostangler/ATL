# SPEC-0011: Data Truth, Metrics Semantics, and UI State Coherence

**Linked ADR:** [ADR-0011](../adr/ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** git_history / code_analysis / atlas_synthesis / publishing

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 15** of ATL (Code Atlas), organized into three sequential checkpoints implementing [ADR-0011](../adr/ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md):

- **Checkpoint 15a (Semantics, Churn & Quick Wins)**: `ATLAS-A01`, `ATLAS-A02`, `ATLAS-A03`, `ATLAS-A04`, `ATLAS-A05`, human dates (`iso_date`), and cached snapshot age badge (`ATLAS-A13` partial).
- **Checkpoint 15b (ADR Reader & Unified Diff)**: `ATLAS-A06`, `ATLAS-A07`, `ATLAS-A08`, `ATLAS-A09` (sanitized ADR/SPEC reader + single Base/Target Diff pair + clickable change list + identical notice).
- **Checkpoint 15c (View State Coherence & Reconciled Metrics)**: `ATLAS-A10`, `ATLAS-A11`, `ATLAS-A14`, `ATLAS-A15` (isolated `zoomByView`, scoped Blast Radius, Inspector resize+fit, JS IIFE CC unwrapping, `is_generated` toggle with hidden LOC disclosure, 3-scope symbol reconciliation).

Downstream roadmap waves (out of scope for Wave 15 implementation):
- **Wave 16**: Identity, Chrome, Inspector, Legends, Progress.
- **Wave 17**: Blueprint, Blast Radius list, Treemap, DSM + cycles.
- **Wave 18**: Forest, Analytics, Lenses, Search, Repertoire + Add Repo validation, Exports with visible PNG legend + identity, Rebuild + Play.
- **Wave 19**: Architecture rules, P2-05 coverage, Source/Editor, URL hash state vs `localStorage` saved views, Commits, Help `?`.

### Per-Checkpoint Exit Criteria (Mandatory for 15a, 15b, 15c)
1. Per-backlog-ID evidence table linking each completed ID to code diff and test output.
2. Passing automated semantic, unit, contract, and property tests.
3. Real Chrome verification with screenshots of all affected views.
4. Explicit `"not tested"` declaration listing any surfaces deferred or unverified.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **All-Reachable-Ancestor Churn & Rename Carry-Forward (`git_history`, `contracts`, `atlas_synthesis`)**:
  - Canonical traversal includes **all reachable ancestor commits** up to the selected commit snapshot (NOT a first-parent-only spine).
  - `SubprocessGitAdapter._list_commit_changed_files(sha, is_merge)` runs:
    - Non-merge commits: `git diff-tree --no-commit-id --name-status -r --root -M <sha>` (captures `previous_path` on renames `R*`).
    - Merge commits (2+ parents): `git diff-tree --no-commit-id --name-status -r -M --cc <sha>`. Clean merges emit empty `changed_files`; conflict-resolution merges emit only files modified directly by the merge commit itself.
  - `FileChange` adds backward-compatible `previous_path: str | None = None`.
  - `CumulativeState` maintains `mod_touch_shas: dict[str, set[str]]`, `ctx_touch_shas: dict[str, set[str]]`, `cls_touch_shas: dict[tuple[str, str], set[str]]` while keeping read-compatible `mod_churn`, `ctx_churn`, `cls_churn` integer dicts (`len(shas)`).
  - `CumulativeState.merge_from(parent_states)` computes exact set union across all parents (`mod_touch_shas`, `ctx_touch_shas`, `cls_touch_shas`, `mod_refs`, `ctx_refs`, `path_to_context`).
  - On rename (`change.previous_path` set), `mod_touch_shas[old_path]` and `mod_refs[old_path]` carry forward to `repo_path` before adding `commit.sha`.
  - When `max_churn == 0`, UI displays an explicit unavailable state with reason and action rather than a zero-stacked chart.
- **LOC & Disclosed Asset/Generated Exclusion (`contracts`, `code_analysis`, `publishing`)**:
  - `ModuleSnapshot` exposes `is_generated: bool = False` (and optional `asset_kind`).
  - Paths matching `web_assets/`, `vendor/`, `dist/`, `build/`, `.min.js`, and equivalent markers are tagged and serialized in `atlas_data.json`.
  - Because core product files such as `atlas.js` (`3,121 LOC`) are real authored code, the toggle excludes them by default AND explicitly discloses hidden count and LOC beside the toggle (e.g. `"Exclude assets/generated (1 file · 3,121 LOC hidden)"` -> `"Include assets/generated"`).
- **JavaScript IIFE Unwrapping & McCabe CC (`code_analysis`, `atlas_synthesis`, `publishing`)**:
  - `TypeScriptJsExtractor` unwraps top-level IIFE wrappers (`(() => { ... })()` and `(function() { ... })()`).
  - `complexity_sum` = sum of all callable complexities (`1 + branches`); `complexity_max` = max; `None`/`N/A` only when zero callables exist.
  - Identical values appear across labels, tooltips, ARIA titles, Inspector, and exports.
- **Three-Scope Symbol Reconciliation (`publishing`)**:
  - **Snapshot callables/types** (e.g. `370`): `classes + methods + functions + type_aliases` in the selected commit snapshot (`<N> snapshot sym` in header).
  - **Active branch lineage** (e.g. `~606`, `602 active / 4 removed` on `main`; eliminates silent 500-row cap discrepancy that previously displayed `496`): unique tracked entities (`class`, `method`, `function`, `field`, `constant`) along active branch history, displayed as `<active> active · <removed> removed · <shown>/<total> shown` when paginated/capped.
  - **All-branches lineage** (e.g. `628`): unique tracked entities across all repository branches combined (`Object.keys(lineageMap).length`).
- **Cached Snapshot Age Badge (`publishing`)**:
  - Project status displays `"Cached <YYYY-MM-DD HH:MM> · <short_sha>"` immediately on cached re-entry.
- **Diff Semantics (`publishing`)**:
  - Single Base A to Target B picker pair with swap control (`⇄`).
  - Zero diff displays `"Identical snapshots (Base and Target have the same tree)"`.
  - Clickable change list reconciles 1:1 with header badge count.
- **Sanitized ADR/SPEC Reader (`atlas_synthesis`, `publishing`)**:
  - Payload contains `documents: dict[str, {id, path, title, status, date, body}]` populated via `source_lookup` at latest commit and refreshed per commit if present.
  - Pure safe DOM rendering (zero `innerHTML`, zero raw HTML passthrough, all text via `document.createTextNode`, strict `http:`/`https:`/relative link allowlist rejecting `javascript:`/`data:`).
  - Back button restores previous projection, lens, and selection.
- **Editor URI Validation & Repertoire Remove Semantics (`publishing`)**:
  - Editor URI templates validate scheme against allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) or safe custom URI, sanitize POSIX repo-relative path (rejecting `..`, `\x00`, control chars), and enforce integer `line >= 1`. Zero shell execution.
  - Repertoire remove deletes only registry/cache entry and explicitly states `"Remove from Atlas list (repository files on disk are never deleted)"`.
- **UI State Coherence, Navigation Overflow, Dates & Accessibility (`publishing`)**:
  - Human-readable dates formatted from `iso_date` (never raw Unix epoch `file_ts`).
  - `.axis-bar` never clips or overflows horizontally at `1024px+`; lens controls wrap onto a dedicated contextual row.
  - Isolated `zoomByView`, Blast Radius bound to `(entityId, zoomLevel)`, Inspector collapse triggers `cyInstance.resize()` + `fit()`, selection preserved across tabs or contextual absence notice shown.
  - Active Blast Radius button contrast `>= 4.5:1`, visible `:focus-visible` outlines, and `>= 24x24px` targets.
- **Error Algebra**: Reuses existing typed error hierarchies (`GitHistoryError`, `CodeAnalysisError`, `SynthesisError`, `PublishingError`).
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across local git repos, `--no-ff` clean/conflict merges, file renames, 1-commit repos, GitHub API fallbacks, and polyglot JS/TS repos.
  - [x] Every postcondition fails on a defective implementation (dropped branch churn, double-counted shared ancestors, broken rename carry-forward, silent 500-row cap hiding lineage entries, unsafe `innerHTML` or `javascript:` link in ADR reader, unvalidated editor URI, undisclosed hidden `atlas.js` LOC, raw epoch timestamps, clipped `.axis-bar` at `1024px`, stale Blast Radius, unresized canvas, or a11y regression).
  - [x] Zero dead or unreachable acceptance items across `ATLAS-A01`..`ATLAS-A15`.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**:
  - `CumulativeState` SHA-set tracking, `merge_from(parent_states)` exact union, `previous_path` rename carry-forward, and backward-compatible `mod_churn` / `ctx_churn` / `cls_churn` counts.
  - McCabe CC (`complexity_sum`, `complexity_max`, `None`/`N/A` on zero callables).
  - `is_generated` / `asset_kind` classification and hidden LOC counting.
- **Required Churn Integration Tests (`git_history` + `atlas_synthesis`)**:
  - **(a) Root commit**: initial file receives `churn == 1`.
  - **(b) Clean `--no-ff` merge**: `--cc` emits empty `changed_files`; zero double counting of shared ancestors or branch commits; `main` inherits exact union of both branches.
  - **(c) Conflict-resolution merge**: `--cc` emits only the conflict-edited file; merge commit adds `+1` to that file only.
  - **(d) File rename (`R100`)**: `FileChange.previous_path` carries forward `mod_touch_shas` and `mod_refs` continuously to the new path.
- **Security Unit Tests (`publishing`)**:
  - ADR/SPEC markdown renderer rejects `innerHTML`, escapes raw `<script>`/`<img onerror=...>` via `createTextNode`, and blocks `javascript:`/`data:` link schemes while permitting `http:`, `https:`, and relative links.
  - Editor URI builder validates scheme allowlist, rejects `..`, `\x00`, and control characters in paths, and rejects `line < 1`.
- **Extractor Unit Tests (`code_analysis`)**:
  - `TypeScriptJsExtractor` unwraps arrow IIFE (`(() => { ... })()`) and function-expression IIFE (`(function() { ... })()`).
- **UI / DOM, Real Chrome & Accessibility Verification (`publishing`)**:
  - Automated checks plus real Chrome screenshots covering human dates, snapshot age badge, `.axis-bar` non-overflow at `1024px`, `zoomByView`, Blast Radius `(entityId, zoomLevel)`, Inspector collapse resize+fit, cross-tab selection notice, Diff swap + identical notice + drawer reconciliation, sanitized ADR/SPEC reader + Back restoration, asset toggle with hidden LOC disclosure, 3-scope symbol counts, Repertoire remove notice, contrast `>= 4.5:1`, `:focus-visible`, and `>= 24x24px` target geometry.
- **Property-Based (`Hypothesis`)**:
  - `CumulativeState.merge_from` is commutative and idempotent on SHA sets: `len(merge(A, B)) == len(merge(B, A))` and `merge(A, A) == A`.
  - Hidden asset disclosure satisfies `total_loc(include_assets=True) == total_loc(include_assets=False) + hidden_loc`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then) & Checkpoint Matrix

| ID | Checkpoint | Issue Ref | Requirement Summary | Verification Target |
| :--- | :--- | :--- | :--- | :--- |
| `ATLAS-A01` | 15a | `ATLAS-P0-01` | All-reachable-ancestor churn via `--root -M` (non-merge) / `-M --cc` (merge), `FileChange.previous_path`, `CumulativeState` SHA-set tracking & `merge_from` union (root, clean merge, conflict merge, `R100` rename tests) | `git_history` + `atlas_synthesis` |
| `ATLAS-A02` | 15a | `ATLAS-P0-01` | Explicit unavailable state with reason and action when `max_churn == 0` (1-commit repo or GitHub API fallback lacking per-commit diffs) | `publishing` UI state test |
| `ATLAS-A03` | 15a | `ATLAS-P0-08` | `is_generated: bool` (and optional `asset_kind`) classification on `ModuleSnapshot` and serialized in `atlas_data.json` | `contracts` + `code_analysis` + `atlas_synthesis` |
| `ATLAS-A04` | 15a | `ATLAS-P0-04` | All user-visible dates formatted human-readably from `iso_date`; raw Unix epoch `file_ts` never rendered | `publishing` date formatting test |
| `ATLAS-A05` | 15a | CC semantics | Module `complexity_sum`, `complexity_max`, and callable-free `None`/`N/A` match identically across labels, tooltips, ARIA titles, Inspector, and exports | `atlas_synthesis` + `publishing` |
| `ATLAS-A06` | 15b | `ATLAS-P0-03` | Payload includes `documents: dict[str, {id, path, title, status, date, body}]` populated via `source_lookup` at latest commit and refreshed per commit if present | `atlas_synthesis` payload test |
| `ATLAS-A07` | 15b | `ATLAS-P0-03` | Sanitized in-Inspector ADR/SPEC reader (zero `innerHTML`, `createTextNode`, strict link allowlist rejecting `javascript:`/`data:`), linked modules/contexts/commits, Back restores projection/lens/selection | `publishing` reader + XSS test |
| `ATLAS-A08` | 15b | `ATLAS-P0-02` | Single Base A to Target B picker pair with swap (`⇄`) and `"Identical snapshots (Base and Target have the same tree)"` notice on zero diff | `publishing` diff mode test |
| `ATLAS-A09` | 15b | `ATLAS-P0-02` | Clickable side/drawer diff change list reconciling 1:1 with header diff badge count | `publishing` diff drawer test |
| `ATLAS-A10` | 15c | `ATLAS-P0-05` | `.axis-bar` never clips or horizontally overflows tabs at `1024px+`; lens controls wrap cleanly onto dedicated contextual row | `publishing` layout test (`1024px`) |
| `ATLAS-A11` | 15c | `ATLAS-P0-07` | Isolated `zoomByView`, Blast Radius bound to `(entityId, zoomLevel)`, Inspector collapse triggers `cyInstance.resize()` + `fit()`, cross-tab selection preserved or contextual notice shown | `publishing` state coherence test |
| `ATLAS-A12` | 15a | Security / Config | Editor URI template allowlist/path/line validation (default `vscode://file/{path}:{line}`) and non-destructive Repertoire remove notice (`"Remove from Atlas list (repository files on disk are never deleted)"`) | `publishing` security/config test |
| `ATLAS-A13` | 15a (partial) | Decisions 3-6 / Cache | Cached snapshot age badge `"Cached <YYYY-MM-DD HH:MM> · <short_sha>"` on re-entry (15a); English UI, documented `projection`/`lens`/`scope`/`Z-level` terms, and target-repo rule config loading | `publishing` + `atlas_synthesis` |
| `ATLAS-A14` | 15c | `ATLAS-P1-02` | Active Blast Radius contrast `>= 4.5:1`, visible `:focus-visible` outlines, `>= 24x24px` targets, and JS IIFE unwrapping (`TypeScriptJsExtractor`) eliminating fake `CC 0` | `code_analysis` + `publishing` a11y |
| `ATLAS-A15` | 15c | `ATLAS-P0-08` | Three-scope symbol reconciliation (snapshot `<N> snapshot sym`, active branch lineage `<active> active · <removed> removed · <shown>/<total> shown` removing silent 500-row cap, all-branches lineage) AND asset/generated toggle disclosing hidden count/LOC (e.g. `"Exclude assets/generated (1 file · 3,121 LOC hidden)"`) | `publishing` metrics + toggle test |

### Detailed Core Scenarios (Given-When-Then)

#### `ATLAS-A01`: Root, Clean Merge, Conflict Merge, and Rename (`R100`)
- **Given**: A git DAG containing:
  - `(a)` root commit `C0` adding `a.py`,
  - `(b)` branch `feat` (`C1` editing `a.py`) and `main` (`C2` editing `b.py`) joined by clean `--no-ff` merge `M1`,
  - `(c)` conflict-resolution merge `M2` resolving conflict directly in `a.py`,
  - `(d)` rename commit `C3` renaming `a.py` -> `a_renamed.py` (`R100`).
- **When**: `SubprocessGitAdapter._list_commit_changed_files` and `CumulativeState.merge_from` process the DAG.
- **Then**:
  - `a.py` has churn `1` at `C0`.
  - At clean merge `M1`, `changed_files` is empty; `a.py` churn equals `2` (`C0`, `C1`) and `b.py` equals `1` (`C2`) with zero double counting.
  - At conflict merge `M2`, only `a.py` appears in `changed_files`; `a.py` churn increments by `+1` to `3` while untouched files stay unchanged.
  - At rename `C3`, `FileChange.previous_path == "a.py"`; `a_renamed.py` inherits `{C0, C1, M2}` plus `C3` for continuous churn `4`.

#### `ATLAS-A06` & `ATLAS-A07`: Sanitized Embedded ADR/SPEC Reader
- **Given**: `docs/adr/ADR-0011-example.md` containing markdown body with a `<script>alert(1)</script>` payload, a `[bad](javascript:alert(1))` link, and a `[good](https://example.com)` link.
- **When**: User opens `ADR-0011` in the Inspector reader and then clicks Back.
- **Then**: Raw HTML renders as literal escaped text via `createTextNode` (zero `innerHTML`), the `javascript:` link is neutralized, the `https:` link remains clickable, linked modules/contexts/commits appear, and Back restores prior projection, lens, and selection.

#### `ATLAS-A15`: Three-Scope Symbol Counts & Disclosed Asset Toggle
- **Given**: Audited ATL-shaped data with `370` snapshot callables/types, `606` active branch lineage entries (`602 active / 4 removed`, displayed without silent 500-row cap discrepancy), `628` all-branches lineage entries, and `atlas.js` (`3,121 LOC`, `is_generated=True`).
- **When**: Cockpit renders with default asset toggle off, then toggled on.
- **Then**: Header displays `370 snapshot sym`; Ledger displays `602 active · 4 removed` (with exact `<shown>/<total> shown` when paginated/capped); all-branches lineage reports `628`; toggle displays `"Exclude assets/generated (1 file · 3,121 LOC hidden)"` -> `"Include assets/generated"` and totals increase by exact `3,121 LOC` when toggled on.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant |
| :--- | :--- | :--- |
| `CumulativeState.merge_from(A, B)` | Any two parent states sharing ancestor SHAs | Commutative & idempotent union; `mod_churn[p] == len(mod_touch_shas[p])` |
| File rename (`previous_path`) | `R100` rename from `old` to `new` | `mod_touch_shas[old] ⊆ mod_touch_shas[new]` and `mod_refs[old] ⊆ mod_refs[new]` |
| Disclosed asset toggle | `is_generated=True` modules | `total_loc(include=True) == total_loc(include=False) + hidden_loc` |
| Module CC on zero callables | `len(methods) + len(functions) == 0` | `complexity_sum` / `complexity_max` reported as `None`/`N/A`, never fake `0` |
| ADR link sanitizer | `javascript:`, `data:`, `http:`, `https:`, relative | Only `http:`, `https:`, and relative links render active `href` |
| Editor URI validator | Scheme allowlist, path traversal `..`, `\x00`, `line < 1` | Rejects unsafe schemes, traversal, NUL/control chars, and non-positive lines |

## 6. Resilience & Failure Mode Scenarios

- **1-Commit Repo / Shallow Clone / GitHub API Fallback**: `max_churn == 0` triggers explicit unavailable state rather than misleading zero chart.
- **Missing or Unreadable ADR/SPEC File**: `source_lookup` returns `None`; synthesis skips without failing.
- **Malformed `.atl-rules.json` / `[tool.importlinter]`**: Emits diagnostic warning and degrades cleanly to empty rule list.
- **Entity Absent in Destination Tab**: Switching tabs preserves context without throwing null-reference errors and displays contextual absence notice.

## 7. Regression Anchors

- Linear Python repos retain identical `ModuleSnapshot` defaults (`is_generated=False`), `FileChange` defaults (`previous_path=None`), and backward-compatible `mod_churn` / `ctx_churn` / `cls_churn` integer dicts.
- Existing `LanguageExtractorPort` contract tests continue passing across Python, TypeScript/JS, Go, and Rust extractors.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry added.
- **Security**: Pure safe DOM ADR/SPEC rendering (zero `innerHTML`, strict link scheme allowlist), validated editor URI templates without shell execution, and explicit non-destructive Repertoire removal copy.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 15.
