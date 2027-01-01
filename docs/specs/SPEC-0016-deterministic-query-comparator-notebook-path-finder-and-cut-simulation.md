# SPEC-0016: Investigate Workbench: Deterministic Query Builder & Table, Side-by-Side Entity Comparator, Path Finder, What-If Cut Simulation, and Investigation Notebook

**Linked ADR:** [ADR-0016](../adr/ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** publishing (client-side Investigate Workbench consuming synthesized Published Language snapshots from `atlas_synthesis`, `code_analysis`, and `git_history`)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 20** of ATL (Code Atlas), implementing [ADR-0016](../adr/ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md) via the 6th Cockpit projection tab (`#tab-investigate` / `#panel-investigate`) with five sub-modes (`Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook`):

- **`N7`**: Deterministic Query Builder (`AND`/`OR`/`NOT`) & Synchronized Table with explicit missing-field handling, two-way table↔graph sync, `localStorage` saved named queries, auditable CSV export with formula injection neutralization, and zero arbitrary code eval.
- **`N8`**: Side-by-Side Entity Comparator with aligned units, absence distinct from zero, cross-kind `N/A` safety, zero winner verdict, lossless open-in-view actions, and Markdown/JSON export.
- **`A6`**: Deterministic Path Finder (BFS shortest path and bounded DFS all-simple paths) across `contexts`, `modules`, or `calls` with explicit `forward`/`reverse` direction, clickable hops opening `file:line` Edge Inspector, and explicit no-path statement citing scope/direction/maxDepth.
- **`A7`**: Deterministic What-If Removal / Cut Simulation (`remove_node`, `cut_edge`, `replace_edge`) recomputing direct/transitive affected dependents, newly orphaned nodes, Tarjan cycles resolved/created, and architecture rule violations resolved/created side-by-side before vs after, with explicit static disclaimer and lossless discard.
- **`N13`**: Investigation Notebook & Evidence Pack (`Save investigation`, separated author notes vs collected facts, pinned nodes/edges/metrics/refs/queries/comparisons, Markdown/JSON export with repo/branch/commit/hash, and `checkInvestigationDrift`).

### Exit Criteria
1. Per-requirement evidence table linking each completed ID (`N7`, `N8`, `A6`, `A7`, `N13`) to implementation diff and test output.
2. Passing unit, property, security, and UI/DOM verification tests.
3. Real Chrome verification at `1280 x 800` confirming `#tab-investigate` and `.axis-bar` render cleanly without horizontal overflow and all five sub-modes operate interactively.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Investigate Workbench Shell (`#tab-investigate`)**:
  - `.axis-bar` contains the 6th projection tab `#tab-investigate` pointing to `#panel-investigate` without overflow at `1280 x 800`.
  - `#panel-investigate` exposes five sub-modes: `Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook`.
- **Deterministic Query Builder & Synchronized Table (`N7`)**:
  - Evaluates boolean algebra (`AND`, `OR`, `NOT`) exclusively via declarative AST evaluation; zero `eval`, `new Function`, or arbitrary script execution.
  - Missing or `unavailable` fields trigger an explicit warning/failure indicator and MUST NEVER coerce absence to `0`.
  - Table row selection and Blueprint Graph selection stay synchronized bidirectionally.
  - Named queries persist in `localStorage` with save, load, and delete operations.
  - CSV export includes a provenance header block (query conditions, commit SHA, export date) and neutralizes formula injection prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`).
- **Side-by-Side Entity Comparator (`N8`)**:
  - Displays aligned rows with explicit units for both sides.
  - Strictly distinguishes absence (`Unavailable` / `Missing`) from numeric `0`.
  - Handles cross-kind pairs safely by rendering `N/A` for incomparable rows.
  - Emits zero winner verdict (no "better", "worse", or "winner" badge).
  - Opening either entity in Blueprint Graph, Inspector, or Source Preview preserves active comparison state.
  - Exports comparison as Markdown or JSON with repository/branch/commit provenance.
- **Deterministic Path Finder (`A6`)**:
  - Computes shortest path (BFS) and bounded all-simple paths (DFS) between two nodes across `contexts`, `modules`, or `calls`.
  - Respects explicit `forward` or `reverse` traversal direction.
  - Each path hop is clickable and opens the Edge Inspector with `file:line` evidence when available.
  - When no path exists, displays an explicit no-path statement naming `scope`, `direction`, and `maxDepth`.
- **Deterministic What-If Removal / Cut Simulation (`A7`)**:
  - Runs purely in memory over a cloned graph for `remove_node`, `cut_edge`, and `replace_edge`.
  - Recomputes before vs after side-by-side: direct/transitive affected dependents, newly orphaned nodes, Tarjan cycles resolved/created, and architecture rule violations resolved/created.
  - Displays the exact disclaimer: `"Structural impact calculated strictly over collected static relations. Does not prove runtime correctness."`
  - Discard restores baseline graph view losslessly with zero side effects on canonical snapshot data.
- **Investigation Notebook & Evidence Pack (`N13`)**:
  - `Save investigation` captures `title`, `question`, `authorNotes` (strictly separated visually and structurally from collected `facts`), pinned `nodes`/`edges`/`metrics`/`refs`/`queries`/`comparisons`, and provenance (`repo`, `branch`, `commit`, `hash`).
  - Exports portable Markdown and JSON Evidence Packs preserving repo/branch/commit/hash metadata.
  - `checkInvestigationDrift` compares saved investigation items against the active snapshot and reports `missingEntities`, `removedEdges`, `metricChanges`, and `unavailableFields`.
- **Error Algebra**:
  - Unknown field or invalid operator in a query predicate returns a structured validation error and explicit warning instead of silently returning all rows or coercing values.
  - Missing source/target node in Path Finder returns an explicit validation error before traversal.
  - Invalid cut operation (non-existent node/edge) returns a structured no-op/error diagnostic without corrupting baseline state.
  - Corrupt or schema-invalid `localStorage` saved queries or imported notebook JSON return a typed validation error without throwing uncaught exceptions.
- **Property Invariants**:
  - **Query Safety & Absence Honesty**: Evaluating identical predicate ASTs yields identical ordered matches; absent numeric fields never satisfy numeric range predicates via coercion to `0`.
  - **CSV Neutralization**: Every exported CSV data cell starting with `=`, `+`, `-`, `@`, `\t`, or `\r` is safely prefixed prior to quoting.
  - **Comparator Symmetry & Neutrality**: Swapping left and right entities transposes values identically with zero winner verdict and identical `N/A` markings on cross-kind rows.
  - **BFS Optimality & DFS Boundedness**: Whenever a path exists within `maxDepth`, `shortestPath.length - 1` equals the minimum hop distance; every returned DFS simple path contains zero repeated nodes and length `<= maxDepth + 1`.
  - **Cut Simulation Purity**: Running any sequence of `remove_node`/`cut_edge`/`replace_edge` followed by discard leaves canonical snapshot edges, nodes, SCC cycles, and rule evaluations bit-identical to pre-simulation state.
  - **Fact vs Note Separation**: In every saved and exported Evidence Pack, `authorNotes` resides in a dedicated field distinct from `facts`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across repositories with missing metrics, numeric zero metrics, cross-kind entities, connected and disconnected graphs, cyclic graphs, rule violations, and multi-commit histories.
  - [x] Every postcondition fails on a defective implementation (missing field coerced to `0`, CSV cell `=CMD(...)` unneutralized, comparator declaring a winner, cross-kind comparator throwing or coercing `N/A` to `0`, no-path omitting scope/direction/maxDepth, cut simulation mutating canonical state or omitting disclaimer, `checkInvestigationDrift` missing removed edges or metric changes).
  - [x] Zero dead or unreachable acceptance IDs across `N7`, `N8`, `A6`, `A7`, and `N13`.

## 3. Verification Strategy

- **Unit & Logic Tests (`publishing` JS/Node or Python harness)**:
  - Query AST evaluator covering `AND`/`OR`/`NOT`, nested groups, missing-field warning (never coerced to `0`), zero code eval, and CSV formula injection neutralization + provenance header.
  - Comparator alignment logic covering explicit units, `0` vs `Unavailable`, cross-kind `N/A`, zero winner verdict, and Markdown/JSON export.
  - Path Finder BFS/DFS covering `contexts`/`modules`/`calls`, `forward`/`reverse`, cycle avoidance, `maxDepth`/`maxPaths` truncation, and explicit no-path reason citing scope/direction/maxDepth.
  - What-If Cut Simulation covering `remove_node`, `cut_edge`, `replace_edge`, direct/transitive dependents, newly orphaned nodes, Tarjan SCC cycles resolved/created, rule violations resolved/created, disclaimer text, and lossless discard.
  - Investigation Notebook save/load/export (Markdown/JSON with repo/branch/commit/hash), fact vs author-note structural separation, and `checkInvestigationDrift` across mutated commits.
- **UI / DOM & Security Tests**:
  - Verify `#tab-investigate` / `#panel-investigate` and all 5 sub-modes render with zero `innerHTML`.
  - Verify two-way table↔graph selection sync in `Query & Table`.
  - Verify open-in-Blueprint/Inspector/Source preserves comparison in `Compare`.
  - Verify clickable path hops invoke Edge Inspector with `file:line`.
- **Real Chrome Verification**:
  - Verify `1280 x 800` layout has zero `.axis-bar` horizontal overflow with 6 tabs and interactive rendering across all 5 Investigate sub-modes.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `N7` | Deterministic `AND`/`OR`/`NOT` query builder, missing-field warning (never coerce to `0`), two-way table↔graph sync, `localStorage` named queries, auditable CSV export with query/commit/date header + formula injection neutralization, zero eval | `publishing` JS + UI + Security |
| `N8` | Side-by-side comparator with aligned units, absence distinct from zero, cross-kind `N/A`, zero winner verdict, open either side in Blueprint/Inspector/Source without losing comparison, Markdown/JSON export | `publishing` JS + UI |
| `A6` | BFS shortest path + bounded DFS all-simple paths across `contexts`/`modules`/`calls`, explicit `forward`/`reverse`, clickable hops opening `file:line` Edge Inspector, explicit no-path statement citing scope/direction/maxDepth | `publishing` JS + UI |
| `A7` | Pure in-memory `remove_node`/`cut_edge`/`replace_edge` simulation recomputing direct/transitive dependents, newly orphaned nodes, Tarjan cycles resolved/created, rule violations resolved/created before vs after, explicit static disclaimer, lossless discard | `publishing` JS + UI |
| `N13` | `Save investigation` with title/question/separate author notes, pinned nodes/edges/metrics/refs/queries/comparisons, Markdown/JSON Evidence Pack export with repo/branch/commit/hash, `checkInvestigationDrift` on reopen | `publishing` JS + UI |

### Detailed Core Scenarios (Given-When-Then)

#### `N7`: Missing Field Never Coerced to Zero
- **Given**: Entity `mod.stub` has `coverage_pct: null` (unavailable) and query checks `coverage_pct < 50`.
- **When**: Query executes.
- **Then**: `mod.stub` is excluded from numeric match, an explicit missing-field warning is recorded, and `null` is never coerced to `0`.

#### `N7`: CSV Formula Injection Neutralized
- **Given**: A matching row contains a note or name starting with `=HYPERLINK("http://evil")`.
- **When**: User exports query results to CSV.
- **Then**: Header block records query conditions, commit SHA, and export date, and the cell value is neutralized so spreadsheet engines treat it as plain text.

#### `N8`: Cross-Kind Comparator Safe & Neutral
- **Given**: User compares a `context` entity on the left with a `module` entity on the right.
- **When**: Comparator renders.
- **Then**: Shared metrics align with explicit units, incomparable rows display `N/A`, absent values differ from `0`, and zero winner verdict is displayed.

#### `A6`: Explicit No-Path Statement
- **Given**: No path exists from `ui` to `domain` in `contexts` scope with `reverse` direction and `maxDepth: 3`.
- **When**: Path Finder executes.
- **Then**: UI displays an explicit no-path statement citing `scope: contexts`, `direction: reverse`, and `maxDepth: 3`.

#### `A7`: Lossless Cut Simulation with Static Disclaimer
- **Given**: User runs `cut_edge` on a cycle-forming dependency between `a` and `b`.
- **When**: Simulation completes.
- **Then**: UI shows before vs after counts for affected dependents, newly orphaned nodes, resolved/created cycles, and rule violations alongside `"Structural impact calculated strictly over collected static relations. Does not prove runtime correctness."`; clicking Discard leaves canonical snapshot unchanged.

#### `N13`: Cross-Commit Drift Detection
- **Given**: A saved investigation pins entity `mod.old`, edge `a -> b`, and metric `loc: 120`.
- **When**: User reopens the investigation on a later commit where `mod.old` was deleted, `a -> b` removed, and another metric changed or became unavailable.
- **Then**: `checkInvestigationDrift` explicitly declares `missingEntities: ["mod.old"]`, `removedEdges: ["a -> b"]`, the exact `metricChanges`, and any `unavailableFields`.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `.axis-bar` with 6 tabs | `1280 x 800` viewport | Zero horizontal overflow; tab focus/arrow navigation intact |
| Query missing field | `null` / `undefined` / `unavailable` | Explicit warning; never coerced to `0` |
| CSV export cell | Starts with `=`, `+`, `-`, `@`, `\t`, `\r` | Prefixed/neutralized before RFC-4180 quoting |
| Comparator cross-kind row | Differing entity kinds | Rendered as `N/A`, zero crash, zero winner verdict |
| Path Finder `maxDepth` | Exceeded or disconnected | Stops deterministically; no-path message cites scope/direction/maxDepth |
| Cut Simulation state | After Discard | Canonical snapshot graph untouched |
| Notebook `authorNotes` vs `facts` | Saved JSON / exported MD | Structurally and visually separated |

## 6. Resilience & Failure Mode Scenarios

- **Dense or Cyclic Graph in DFS Path Search**: `maxDepth` and `maxPaths` caps terminate search deterministically and display a truncation notice without hanging the UI thread.
- **Unavailable `localStorage`**: Saved queries and notebooks degrade gracefully with non-blocking notices rather than throwing uncaught exceptions.
- **Malformed Imported Evidence Pack JSON**: Strict schema validation rejects invalid payloads with a clear error banner and leaves existing saved notebooks untouched.
- **Empty Selection or Deleted Target on Open**: Comparator open-in-view and notebook drift checks report missing targets honestly without blanking the workbench.

## 7. Regression Anchors

- Wave 19 `A2` architecture rules, `P2-05` coverage & 5-state Quality, `P2-02` source preview / Editor URI / Back-Forward history, `P2-03` `#v=1&...` URL hash & Saved Views, `P2-04` Commits list, and `P2-06` Help `<dialog>` & `<details>` tables remain intact.
- Wave 18 `B2` dormancy, `A5` dual-channel sizing, and `ATLAS-C07`..`ATLAS-C17` remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; all workbench computation, persistence, and exports run locally.
- **Security**: Zero `innerHTML` across all Wave 20 render paths; zero arbitrary code evaluation (`eval`/`new Function`); CSV formula injection neutralization; strict validation of `localStorage` and imported JSON Evidence Packs; strict provenance separation between `facts` and `authorNotes`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 20.
