# SPEC-0013: Deterministic Context Documentation, Vertical Import Traceability, Cycle Detection, and Deep Interactive Views

**Linked ADR:** [ADR-0013](../adr/ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** atlas_synthesis (with Published Language in `contracts`, extraction in `code_analysis`, rendering in `publishing`)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 17** of ATL (Code Atlas), implementing [ADR-0013](../adr/ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md) across three sequential checkpoints:

- **Checkpoint 17a (Deterministic Context Docs, Import Evidences & Cycle Detection)**: `B1`, `A4`, `A3`, plus ATL Self-View package docstrings.
- **Checkpoint 17b (Always-Visible Timeline, Scope Breadcrumb, Widescreen Blueprint, Z1 by Context & Click-to-Blast-Radius)**: `B5`, `B6`, `B3`, `B7`, `A1`, `A4`, `B4`, `ATLAS-C01`, `ATLAS-C02`, `ATLAS-C03`.
- **Checkpoint 17c (Nested Dual-Encoded Treemap & Inspectable Cycle-Aware Grouped DSM)**: `ATLAS-C04`, `ATLAS-C05`, `ATLAS-C06`, `A3`.

### Per-Checkpoint Exit Criteria (Mandatory for 17a, 17b, and 17c)
1. Per-requirement evidence table linking each completed ID to code diff and test output.
2. Passing automated unit, property, contract, security, and UI/DOM verification tests.
3. Real Chrome verification with screenshots at `1280 x 800` (and widescreen viewport for Blueprint layout check) covering affected surfaces.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Deterministic Collection Principle**:
  - Every displayed description, entry point, import evidence, cycle, metric, and absence indicator derives strictly from AST, structured docstrings, Git history, or explicit config. Zero LLM inference or folder-name guessing is permitted.
- **Structured Context Docstrings (`B1`)**:
  - `DocInfo` (`src/atl/contracts/ast_types.py`) adds backward-compatible optional fields: `responsibility: str = ""`, `start_here_if: tuple[str, ...] = ()`, `entry_points: tuple[str, ...] = ()`, `inputs: tuple[str, ...] = ()`, `outputs: tuple[str, ...] = ()`, `non_responsibilities: tuple[str, ...] = ()`, `see_also: tuple[str, ...] = ()`.
  - `parse_docstring(...)` (`src/atl/code_analysis/domain/docstring_parser.py`) parses `Responsibility:`, `Start here if:`, `Entry points:`, `Inputs:`, `Outputs:`, `Non-responsibilities:`, and `See also:` deterministically without raising on `None` or arbitrary Unicode.
  - Declared `entry_points` are checked against snapshot modules/symbols during synthesis; missing targets receive explicit status `"broken"`.
  - Every context payload entry records `source_path` and `source_line: 1`; contexts lacking a structured docstring emit `doc_status: "undeclared"` and render `"No description declared"` with expected file path.
  - All ATL bounded context `__init__.py` packages (`presentation`, `publishing`, `atlas_synthesis`, `code_analysis`, `git_history`, `contracts`, `shared_kernel`) and `src/atl/config.py` carry structured docstrings.
- **Import Evidence & Weighted Edges (`A1`, `A4`, `B4`)**:
  - Frozen `ImportEvidence(target_module: str, symbols: tuple[str, ...] = (), lineno: int = 1, kind: str = "import", resolution: str = "resolved")` lives in `src/atl/contracts/ast_types.py`.
  - `ModuleSnapshot` adds `import_evidences: tuple[ImportEvidence, ...] = ()`.
  - `PythonAstExtractor`, `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` emit exact 1-based line numbers and imported symbol names.
  - `build_edges(snapshot)` enriches `context_deps` and `module_deps` with `weight` (count of underlying concrete imports/module edges) and sorted `evidences` (`[{source_module, source_path, target_module, symbols, lineno, kind, resolution}]`).
- **Cycle Detection (`A3`, `ATLAS-C05`, `ATLAS-C06`)**:
  - Pure Tarjan SCC detector in `src/atl/atlas_synthesis/domain/graph_builder.py` emits `edges["cycles"] = {"contexts": [...], "modules": [...]}` with deterministic sorted cycles and participant edge keys.
  - Blueprint and DSM highlight cycle edges/cells using redundant non-color visual channels and provide a `"Cycles only"` filter.
- **Always-Visible Timeline, Commit Labels & Functional Scope Breadcrumb (`B5`, `B6`)**:
  - `#btn-toggle-timeline` and hidden-timeline persisted state are removed; Timeline stays visible across reloads and project switches.
  - Commit labels appear inline: `Commit 79 of 79 · Symbols vs parent[0]: +N added · ~M modified · -K removed · Snapshot: X symbols · Y tests`.
  - Functional Scope Breadcrumb (`All contexts › context › module › class`) supports direct switching in `<= 2` clicks without double-clicking and visually separates **Graph Scope**, **Active Selection**, and **Z-Level**.
- **Blueprint Widescreen, Z1 by Context, Click-to-Blast-Radius & Multi-Select (`B3`, `B4`, `B7`, `ATLAS-C01`..`ATLAS-C03`)**:
  - Widescreen layered layout spans horizontal viewport cleanly (never cramped into a `25%` central column).
  - Interactive Minimap renders when graph bounds exceed viewport; `+N` semantic grouping collapses dense `Z2`/`Z3` scopes.
  - Z1 defaults to modules grouped by context with collapsible groups, visible context selector (`All contexts grouped`, single context focus, `Collapse All`, `Expand All`), homonym disambiguation (`context · layer · module`), and internal vs cross-context dependency filter.
  - Single click locks Blast Radius; clicking another node transfers it; clicking the sole active node clears it; `Ctrl+click` / `Cmd+click` toggles multi-select with exact set-union semantics (unique dependents, unique dependencies, shared count, bidirectional `"both"` marking, cycles between selected reported separately). Double-click drill-down remains intact.
  - Redundant visuals distinguish selected (strong border), upstream (thick amber border + `↑` + hop distance), downstream (thick blue border + `↓` + hop distance), direct stronger than transitive, thickened incident edges, and context reached counts (`ctx · k of n modules`).
  - Inspector Relational Summary separates **direct** vs **additional transitive** dependents with shortest path and grouped clickable lists; Edge Inspector shows weight, cycle status, and concrete `file:line` import evidences.
- **Nested Dual-Encoded Treemap & Inspectable Grouped DSM (`ATLAS-C04`, `ATLAS-C05`, `ATLAS-C06`)**:
  - Treemap nests `Context → Module → Symbol`, encodes Area = size metric and Color = active Lens (with Universal Legend), shows `% of parent` and `% of total`, routes tiny tiles to external/list fallback, and matches Blueprint click/double-click gestures.
  - DSM sizes to viewport, shows integer cell counts, heatmap scale, row/column totals, explained diagonal, clickable cells opening Edge/Dependency Inspector, `"Cycles only"` filter, Module DSM grouped into context bands with context filter, search highlight, crosshair, and ordering toggle (`By Context & Layer` vs `Alphabetical`).
- **Error Algebra**:
  - Invalid/missing declared entry points are represented as explicit data status (`"broken"`), never unhandled exceptions.
  - Undeclared context docstrings are represented as explicit data status (`"undeclared"`).
  - Existing `PublishingError` and editor URI validation rules govern unsafe paths/schemes.
- **Property Invariants**:
  - **Idempotence & Determinism**: Calling `build_edges(snapshot)` twice on the same `RepoSnapshot` produces byte-identical `context_deps`, `module_deps`, `evidences`, and `cycles`.
  - **Weight Consistency**: For every `module_deps` edge with resolved evidence records, `edge["weight"] >= 1` and equals the underlying concrete evidence count (or unique supporting module-edge count for `context_deps`).
  - **SCC Completeness**: Every cycle reported in `edges["cycles"]` has length `>= 2` (or explicit self-loop when permitted), and every participant edge exists in the corresponding `context_deps` or `module_deps` list.
  - **Union Blast Radius Set Algebra**: For any selected node set `S`, `union_up(S)` equals the set union of individual upstream reachable sets, `union_down(S)` equals the set union of individual downstream reachable sets, and `both(S) = union_up(S) ∩ union_down(S)` excluding `S` itself.
  - **Treemap Percentage Conservation**: For any parent container with non-zero size, child `% of parent` values sum to `100%` within rounding tolerance.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across ATL Self-View, undocumented repos, polyglot repos (Python/TS/JS/Go/Rust), cyclic graphs, DAGs, dense `Z2`/`Z3` scopes, and widescreen viewports.
  - [x] Every postcondition fails on a defective implementation (inferred context description, silently dropped broken entry point, missing `lineno`/`symbols` in `ImportEvidence`, unweighted edge without `evidences`, missed Tarjan cycle, hidden `#btn-toggle-timeline`, tooltip-only commit count, cramped `25%` Blueprint column, flattened Z1 without context groups, color-only Blast Radius, broken multi-select union count, non-clickable DSM cell, missing `"Cycles only"` filter, or `innerHTML` usage).
  - [x] Zero dead or unreachable acceptance IDs across Checkpoints `17a`, `17b`, and `17c`.

## 3. Classical TDD & Verification Strategy Classification

- **Unit & Property Tests (`contracts`, `code_analysis`, `atlas_synthesis`)**:
  - `DocInfo` backward compatibility and `parse_docstring(...)` parsing of all 7 new labeled sections (`Responsibility:`, `Start here if:`, `Entry points:`, `Inputs:`, `Outputs:`, `Non-responsibilities:`, `See also:`) plus Unicode/empty safety.
  - Entry-point validation marking existing targets `"ok"` and missing targets `"broken"`; undeclared context docstrings emitting `doc_status: "undeclared"`, `source_path`, `source_line: 1`.
  - `ImportEvidence` extraction tests for `PythonAstExtractor`, `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` verifying exact 1-based `lineno` and imported `symbols`.
  - `build_edges(...)` weighting, sorted `evidences`, and determinism checks.
  - Tarjan SCC cycle tests covering DAGs (zero cycles), 2-node cycles, 3-node cycles, disjoint SCCs, and nested context + module cycles.
  - ATL Self-View test verifying all 7 bounded context `__init__.py` files and `src/atl/config.py` parse as `doc_status: "declared"` with zero broken entry points.
- **UI / DOM, State & Security Tests (`publishing`)**:
  - Absence of `#btn-toggle-timeline` and persistence of visible Timeline across reloads and project switches.
  - Inline commit label format and functional Scope Breadcrumb (`<= 2` clicks) separating Graph Scope, Active Selection, and Z-Level.
  - Blueprint widescreen horizontal distribution, Minimap trigger, `+N` semantic grouping, Z1 collapsible context groups, homonym disambiguation, and internal vs cross-context filter.
  - Click-to-Blast-Radius state machine (lock, transfer, clear), `Ctrl+click`/`Cmd+click` exact set-union math (`both`, shared count, cycles between selected), redundant badges (`↑`/`↓`, hop distance, context reached counts), direct vs transitive Relational Summary, and Edge Inspector rendering `file:line` evidences.
  - Treemap nesting, dual encoding, `% of parent`/`% of total`, tiny-tile fallback, and click/double-click gestures.
  - DSM viewport sizing, counts, heatmap, totals, diagonal explanation, clickable cell inspector, `"Cycles only"` filter, context bands, search highlight, crosshair, and ordering toggle.
  - Zero `innerHTML` static check across all new DOM builders and validated editor URI checks on `file:line` evidence links.
- **Real Chrome Verification**:
  - Capture `1280 x 800` (and wide `1600 x 900`) screenshots for: ATL Self-View structured context docs (declared + broken/undeclared fixture), always-visible Timeline + Scope Breadcrumb, Blueprint Z1 grouped by context with active Blast Radius + Edge Inspector, multi-select union Blast Radius, nested dual-encoded Treemap, and cycle-highlighted grouped DSM with open cell inspector.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then) & Checkpoint Matrix

| ID | Checkpoint | Requirement Summary | Verification Target |
| :--- | :--- | :--- | :--- |
| `B1` | 17a | Structured `DocInfo` fields parsed by `parse_docstring(...)`, entry points validated (`"ok"`/`"broken"`), provenance (`source_path`, `source_line: 1`), `doc_status: "undeclared"` rendered as `"No description declared"`, dogfooded on all ATL context `__init__.py` + `config.py` | `contracts` + `code_analysis` + `atlas_synthesis` + `publishing` |
| `A4` | 17a / 17b | Frozen `ImportEvidence` emitted by Python, TS/JS, Go, and Rust extractors with 1-based `lineno` and `symbols`; `build_edges` attaches `weight` and sorted `evidences` to `context_deps` and `module_deps`; Edge Inspector decomposes edges to `file:line` | `contracts` + `code_analysis` + `atlas_synthesis` + `publishing` |
| `A3` | 17a / 17c | Pure Tarjan SCC detector emits `edges["cycles"] = {"contexts": [...], "modules": [...]}`; Blueprint and DSM highlight cycles via redundant non-color channels and expose `"Cycles only"` filter | `atlas_synthesis` + `publishing` |
| `B5` | 17b | `#btn-toggle-timeline` removed; Timeline always visible across reloads and project switches; explicit inline commit label (`Commit X of Y · Symbols vs parent[0]: +N added · ~M modified · -K removed · Snapshot: X symbols · Y tests`) | `publishing` UI |
| `B6` | 17b | Functional Scope Breadcrumb (`All contexts › context › module › class`) switches context/module in `<= 2` clicks without double-click; explicitly separates Graph Scope, Active Selection, and Z-Level | `publishing` UI |
| `B3` / `ATLAS-C01` | 17b | Blueprint widescreen layered layout spans horizontal viewport evenly (no cramped `25%` column); interactive Minimap when graph exceeds viewport; `+N` semantic grouping for dense `Z2`/`Z3` | `publishing` UI |
| `ATLAS-C02` | 17b | Z1 grouped by Context by default with collapsible context groups, context selector (`All contexts grouped`, single focus, `Collapse All`, `Expand All`), homonym disambiguation (`context · layer · module`), and internal vs cross-context filter | `publishing` UI |
| `B7` / `B4` / `A1` / `ATLAS-C03` | 17b | Click-to-Blast-Radius (select/transfer/clear) + `Ctrl/Cmd+click` exact set-union multi-select (`both`, shared count, selected cycles); redundant visuals (`↑`/`↓`, hop distance, thick borders, context `k of n modules`); direct vs additional transitive Relational Summary + Edge Inspector; coexists with double-click drill-down | `publishing` UI |
| `ATLAS-C04` | 17c | Nested `Context → Module → Symbol` Treemap with dual encoding (Area = size metric, Color = active Lens + legend), `% of parent` & `% of total`, external/list fallback for tiny tiles, single-click inspect / double-click drill-down | `publishing` UI |
| `ATLAS-C05` / `ATLAS-C06` | 17c | Viewport-sized DSM with cell counts, heatmap scale, row/column totals, explained diagonal, clickable cell opening Edge/Dependency Inspector (`file:line`, symbols, weight, cycle status), `"Cycles only"` filter, context-band grouping + context filter, search highlight, crosshair, ordering toggle (`By Context & Layer` vs `Alphabetical`) | `publishing` UI |

### Detailed Core Scenarios (Given-When-Then)

#### `B1`: Structured Context Docstring & Honest Absence
- **Given**: Context `alpha` has a structured `__init__.py` docstring declaring `Responsibility:` and `Entry points: [alpha.valid, alpha.missing]`, while context `beta` has no structured package docstring.
- **When**: Synthesis runs and the Inspector opens each context.
- **Then**: `alpha` emits `doc_status: "declared"`, `source_line: 1`, `alpha.valid` as `"ok"`, and `alpha.missing` as `"broken"`; `beta` emits `doc_status: "undeclared"` and renders `"No description declared"` with its expected `__init__.py` path.

#### `A4` & `A3`: Vertical Traceability & Cycle Detection
- **Given**: Module `a.py` imports `foo` from `b.py` on line 7, and `b.py` imports `bar` from `a.py` on line 3.
- **When**: `PythonAstExtractor` and `build_edges(snapshot)` run.
- **Then**: `module_deps` contains `mod:a -> mod:b` with `weight: 1` and evidence `{source_module: "a", source_path: "a.py", target_module: "b", symbols: ["foo"], lineno: 7, kind: "import", resolution: "resolved"}`; `edges["cycles"]["modules"]` contains the cycle connecting `mod:a` and `mod:b`; both Blueprint and DSM highlight the cycle and retain it under `"Cycles only"`.

#### `B7`: Click-to-Blast-Radius & Exact Set-Union Multi-Select
- **Given**: Node `N1` has upstream `{U1, U_shared}` and downstream `{D1, N2}`, and node `N2` has upstream `{U2, U_shared, N1}` and downstream `{D2}`.
- **When**: User clicks `N1`, then `Ctrl+click`s `N2`.
- **Then**: Blast Radius locks on `{N1, N2}` displaying unique dependents union, unique dependencies union, exact shared count (`U_shared`), bidirectional `"both"` marking where applicable, and cycles involving selected nodes reported separately; Inspector separates direct from additional transitive dependents.

#### `ATLAS-C05` & `ATLAS-C06`: Inspectable Grouped DSM Cell
- **Given**: Module DSM renders grouped by context bands with a weighted cross-context cell `(a, b)`.
- **When**: User clicks cell `(a, b)`.
- **Then**: Edge/Dependency Inspector opens showing exact `ImportEvidence` entries (`file:line`, symbols, weight, cycle status) rendered via safe DOM APIs with validated editor links.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `ImportEvidence.lineno` | Missing or zero AST line | Clamped to `>= 1` (1-based line number) |
| `edges["cycles"]` | Acyclic graph (DAG) | Returns `{"contexts": [], "modules": []}` cleanly |
| Scope Breadcrumb switch | Deepest `Z3` class selected | Switching to any ancestor context/module completes in `<= 2` clicks |
| Multi-select union | Sole active node clicked again without `Ctrl/Cmd` | Clears active selection and Blast Radius |
| Treemap tiny tile | Pixel area below legible label threshold | Label suppressed on canvas and routed to external/list fallback |
| Editor URI on evidence | Non-allowlisted scheme, `..`, `\x00`, `lineno < 1` | Link omitted or neutralized; zero shell execution |

## 6. Resilience & Failure Mode Scenarios

- **Malformed or Non-UTF8/Unicode Docstring**: `parse_docstring(...)` never raises; returns `EMPTY_DOC` or partial parsed fields safely.
- **Unresolved External or Dynamic Import**: Marked explicitly with `resolution: "unresolved"` or omitted from internal `module_deps` without guessing targets.
- **Dense Z2/Z3 Graph Exceeding Viewport**: Activates Minimap overlay and `+N` semantic grouping without freezing canvas layout.
- **Empty Context Under `"Cycles only"` Filter**: Displays explicit zero-cycle state rather than a blank screen.

## 7. Regression Anchors

- Existing `DocInfo` callers omitting the 7 new optional fields remain 100% compatible.
- Existing `ModuleSnapshot` callers omitting `import_evidences` default cleanly to `()`.
- Wave 16 identity strip, two-row chrome, Universal Legends, resizable Inspector, Glossary `<dialog>`, and staged progress banner remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry added; all synthesis and cycle detection runs locally in-process.
- **Security**: Zero `innerHTML` across structured docstrings, import evidences, Edge/Cell Inspectors, Scope Breadcrumb, and Minimap; strict editor URI scheme/path/line validation on every `file:line` link.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 17.
