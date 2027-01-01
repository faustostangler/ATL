---
id: ADR-0013
title: "Deterministic Context Documentation, Vertical Import Traceability, Cycle Detection, and Deep Interactive Views"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends DocInfo, ModuleSnapshot, and synthesized edge payloads with backward-compatible optional fields and evidence arrays
  cross_context: false # existing bounded context boundaries hold; contracts carries Published Language DTO extensions consumed by analysis, synthesis, and publishing
  sre: true            # guarantees widescreen layout efficiency, minimap/semantic-grouping bounds on dense graphs, and deterministic O(V+E) cycle detection
  tmac: true           # pure safe DOM rendering (zero innerHTML) for structured docstrings, import evidences, edge/cell inspectors, and minimap; validated editor URI links
  formal: false        # deterministic single-process static AST parsing, Tarjan SCC, and client-side set algebra without distributed consensus
  llm: false           # zero LLM inference; strictly enforces the Deterministic Collection Principle across AST, docstrings, Git, and config
supersedes: []
related:
  - ADR-0006
  - ADR-0008
  - ADR-0009
  - ADR-0010
  - ADR-0011
  - ADR-0012
pre_yadr_minutes: []
---

# ADR-0013: Deterministic Context Documentation, Vertical Import Traceability, Cycle Detection, and Deep Interactive Views

## Context

After Wave 16 ([ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md)) established a readable two-row frame, explicit tool/target/language identity, dense resizable Inspector, Universal Legends, and staged synthesis progress with cancellation, live structural evaluation of ATL and external repositories revealed six remaining gaps preventing high-confidence architectural navigation:

1. **Unstructured Context Purpose and Undeclared Absences**: Bounded context packages lacked a deterministic, validated contract for declaring responsibility, entry points, inputs, outputs, and non-responsibilities. Views either showed blank context descriptions or risked tempting heuristics based on folder names.
2. **Opaque Aggregate Edges**: `context_deps` and `module_deps` emitted unweighted `(source, target)` pairs without concrete import records, line numbers, or imported symbol names. Users could not decompose a high-level dependency arrow down to the exact `file:line` statement responsible for coupling.
3. **Invisible Dependency Cycles**: Neither `build_edges(...)` nor the Blueprint Graph / DSM Matrix detected strongly connected components (SCCs) or elementary dependency cycles across contexts and modules, leaving circular coupling visually indistinguishable from healthy DAG edges.
4. **Hidden Timeline State and Weak Scope Navigation**: A collapsible `#btn-toggle-timeline` toggle allowed users to lose sight of the temporal axis across reloads and project switches. Commit deltas relied on hover tooltips rather than inline labeled counts, and scope navigation lacked a functional breadcrumb separating Graph Scope, Active Selection, and Z-level.
5. **Underutilized Blueprint Stage, Context-Less Z1, and Hover-Only Blast Radius**: Layered graphs collapsed into a narrow central column on widescreen viewports without a minimap or dense-node grouping; Z1 flattened modules across contexts instead of grouping them by bounded context; and Blast Radius lacked click-to-lock selection, `Ctrl+click` / `Cmd+click` multi-select set union, redundant non-color visual channels, and relational explanations distinguishing direct from transitive dependents.
6. **Shallow Treemap and Non-Inspectable DSM**: Treemap needed clean Context → Module → Symbol nesting with dual encoding (area + lens color), parent/total percentages, and tiny-tile fallback; DSM Matrix needed viewport sizing, heatmap scale, row/column totals, explained diagonals, clickable cells opening concrete import evidences, `"Cycles only"` filtering, context-band grouping, crosshair highlighting, and selectable ordering.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will enforce the Deterministic Collection Principle across every Atlas surface, extend the Published Language with structured context docstrings and line-exact `ImportEvidence` records, add pure Tarjan SCC cycle detection, make the Timeline and labeled commit deltas always visible, upgrade Blueprint Graph to widescreen context-grouped layouts with click-to-lock and union Blast Radius, and deliver nested dual-encoded Treemap and inspectable cycle-aware grouped DSM across Wave 17 (Checkpoints 17a, 17b, and 17c)."

### 0. Deterministic Collection Principle

Atlas displays **strictly** what the inspected repository declares inside source ASTs, structured docstrings, Git history, and explicit configuration files. It performs **zero free inference** (no guessing architectural roles from folder names, no LLM-synthesized summaries, no fabricated entry points). Whenever an expected artifact or declaration is absent or broken, Atlas emits and displays an explicit absence or invalidity marker (such as `doc_status: "undeclared"` rendered as `"No description declared"` with the expected file path, or `"broken"` for an unresolved declared entry point).

### 1. Structured Context Docstrings (`B1`)

- Extend frozen `DocInfo` in `src/atl/contracts/ast_types.py` with backward-compatible optional fields defaulting to empty tuples:
  - `responsibility: str = ""`
  - `start_here_if: tuple[str, ...] = ()`
  - `entry_points: tuple[str, ...] = ()`
  - `inputs: tuple[str, ...] = ()`
  - `outputs: tuple[str, ...] = ()`
  - `non_responsibilities: tuple[str, ...] = ()`
  - `see_also: tuple[str, ...] = ()`
- Extend `parse_docstring(...)` in `src/atl/code_analysis/domain/docstring_parser.py` to parse labeled sections deterministically (`Responsibility:`, `Start here if:`, `Entry points:`, `Inputs:`, `Outputs:`, `Non-responsibilities:`, `See also:`) while preserving full compatibility with existing Google-style sections (`Args:`, `Attributes:`, `Returns:`, `Raises:`, `Notes:`).
- During synthesis, validate every declared entry point against actual snapshot modules and symbols. Missing targets are marked explicitly as `"broken"` (never silently omitted or fuzzy-matched).
- Attach exact provenance (`source_path`, `source_line: 1`) on every context payload entry. Contexts without a structured package docstring emit explicit `doc_status: "undeclared"` (displayed in UI as `"No description declared"` alongside the expected package file path, never inferred from the context name).
- Dogfood structured docstrings on all ATL bounded context packages (`presentation`, `publishing`, `atlas_synthesis`, `code_analysis`, `git_history`, `contracts`, `shared_kernel`) and module-level docstring on `src/atl/config.py` so ATL Self-View demonstrates `B1` end-to-end.

### 2. Import Evidence with Exact File, Line & Symbols (`A1`, `A4`, `B4`)

- Add frozen dataclass `ImportEvidence` in `src/atl/contracts/ast_types.py`:
  ```python
  @dataclass(frozen=True, slots=True)
  class ImportEvidence:
      target_module: str
      symbols: tuple[str, ...] = ()
      lineno: int = 1
      kind: str = "import"
      resolution: str = "resolved"
  ```
- Extend `ModuleSnapshot` with backward-compatible `import_evidences: tuple[ImportEvidence, ...] = ()`.
- Update `PythonAstExtractor` (`src/atl/code_analysis/infrastructure/python_ast_extractor.py`) and `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` (`src/atl/code_analysis/infrastructure/tree_sitter_extractor.py`) to emit exact `ImportEvidence` records carrying 1-based line numbers, imported symbol names, import kind, and resolution state.
- Update `build_edges(snapshot)` in `src/atl/atlas_synthesis/domain/graph_builder.py` to enrich `context_deps` and `module_deps` entries with:
  - `weight`: integer count of underlying concrete import records or module edges supporting the aggregate edge.
  - `evidences`: sorted list of `{source_module, source_path, target_module, symbols, lineno, kind, resolution}` objects.
- This guarantees **Vertical Traceability**: every Z0 context arrow and Z1 module arrow decomposes recursively down to exact source files, line numbers, and imported symbols.

### 3. Cycle Detection Across Levels (`A3`, `ATLAS-C05`, `ATLAS-C06`)

- Add a pure Tarjan strongly connected components (SCC) and cycle detector in `src/atl/atlas_synthesis/domain/graph_builder.py`.
- Emit `edges["cycles"] = {"contexts": [...], "modules": [...]}` containing deterministic sorted SCC/elementary cycles and participant edge keys (`source->target`).
- Both Blueprint Graph and DSM Matrix consume `edges["cycles"]` to highlight circular dependencies using **redundant visual channels** (not color alone: dashed/double stroke, cycle badge/icon, and tooltip) and expose a `"Cycles only"` filter.

### 4. Always-Visible Timeline, Explicit Commit Labels & Functional Scope Breadcrumb (`B5`, `B6`)

- Remove `#btn-toggle-timeline` and any persisted hidden-timeline state. The Timeline strip is a primary navigation axis that remains visible across reloads and project switches.
- Render explicit inline commit labels without requiring hover tooltips:
  `Commit 79 of 79 · Symbols vs parent[0]: +N added · ~M modified · -K removed · Snapshot: X symbols · Y tests`
  (with dynamic index/total and exact counts from the active snapshot delta).
- Add a functional **Scope Breadcrumb** (`All contexts › context › module › class`) where clicking any segment switches contexts or modules directly in `<= 2` clicks without requiring double-click.
- Visually and structurally separate three navigation dimensions: **Graph Scope** (what slice is rendered), **Active Selection** (what entity is inspected/locked), and **Z-Level** (`Z0`..`Z3`).

### 5. Blueprint Widescreen Layout, Z1 Grouped by Context, Click-to-Blast-Radius & Multi-Select (`B3`, `B4`, `B7`, `ATLAS-C01`, `ATLAS-C02`, `ATLAS-C03`)

- Upgrade Blueprint Graph layout to use horizontal widescreen viewport width evenly rather than collapsing into a narrow central column.
- Add an interactive **Minimap** overlay whenever the rendered graph exceeds the viewport bounds, and apply `+N` semantic grouping for dense `Z2`/`Z3` scopes so labels stay legible.
- Organize **Z1** by bounded context by default with collapsible context groups, a visible context selector (`All contexts grouped`, single-context focus, `Collapse All`, `Expand All`), homonym disambiguation (`context · layer · module`), and an **Internal vs Cross-Context** dependency filter.
- Implement **Click-to-Blast-Radius (`B7`)**:
  - Single click selects a node and activates (locks) its Blast Radius.
  - Clicking another node transfers Blast Radius cleanly to the new node.
  - Clicking the sole active node clears Blast Radius.
  - `Ctrl+click` / `Cmd+click` toggles multi-select with **exact set-union** semantics: unique dependents union, unique dependencies union, shared nodes count, bidirectional `"both"` marking when a node sits both upstream and downstream of the selection set, and cycles involving selected nodes reported separately.
  - Coexists cleanly with double-click drill-down (single click never cancels zoom-in drill-down).
- Enforce **redundant Blast Radius visuals (`B4`)**:
  - Selected node: strong primary border.
  - Upstream dependents: thick amber border + `↑` badge + hop distance.
  - Downstream dependencies: thick blue border + `↓` badge + hop distance.
  - Direct (hop 1) visually stronger than transitive (hop >= 2).
  - Incident edges thickened; context group containers annotated with reached counts (`ctx · k of n modules`).
- Add **Inspector Relational Summary** distinguishing **direct** dependents from **additional transitive** dependents, displaying shortest path and grouped clickable node lists.
- Add **Edge Inspector**: clicking any Blueprint edge displays its weight, cycle status, and concrete `file:line` `ImportEvidence` entries with imported symbols and validated editor links.

### 6. Nested Dual-Encoded Treemap & Inspectable Grouped DSM (`ATLAS-C04`, `ATLAS-C05`, `ATLAS-C06`)

- **Treemap (`ATLAS-C04`)**:
  - Nest `Context → Module → Symbol` cleanly inside bounded frames.
  - Apply dual encoding: **Area** encodes the active size metric and **Color** encodes the active Lens (backed by the Universal Legend).
  - Display `% of parent` and `% of total` in labels/tooltips.
  - Provide an accessible external/list fallback for tiny tiles below legible threshold.
  - Reuse Blueprint gesture semantics: single click inspects, double click drills down.
- **DSM Matrix (`ATLAS-C05`, `ATLAS-C06`)**:
  - Size matrix cleanly to the viewport with readable headers.
  - Show integer cell counts, heatmap intensity scale, row/column totals, and an explicitly explained diagonal.
  - Clicking a cell opens the **Edge/Dependency Inspector** displaying exact imports, imported symbols, `file:line`, weight, and cycle status.
  - Provide `"Cycles only"` filter, Module DSM grouped into context bands with context filter, search highlight, row/column crosshair on hover/focus, and selectable ordering (`By Context & Layer` vs `Alphabetical`).

### 7. Downstream Roadmap Alignment (Waves 18–20)

- **Wave 18**: `P1` Detail, Forest, Analytics, Search, Repertoire, Exports, Play + `A5` Node Size Metric + `B2` Hotspots & Dormancy Map (recency, last-touch, operational categories).
- **Wave 19**: `P2` Intended vs Actual Architecture Rules (`A2`, including missing expected dependencies and undeclared rules), `P2-05` Quality coverage, `P2-02` Source/Editor integration + navigation history, `P2-03` URL hash state & `localStorage` saved views, `P2-04` Commits/author breakdown, `P2-06` Help (`?`) overlay.
- **Wave 20**: Advanced Deterministic Investigation: `A6` Path Finder between two nodes, `A7` Deterministic What-If Removal/Cut Simulation, and `A8` Optional Runtime Artifact Overlay.

### Wave Scope and Checkpoints

This ADR governs **Wave 17** across three checkpoints:
- **Checkpoint 17a**: Deterministic Context Docstrings (`B1`) + Exact Import Evidences (`A4`) + Cycle Detection (`A3`) + ATL Self-View Package Docstrings.
- **Checkpoint 17b**: Always-Visible Timeline & Labeled Commit Numbers (`B5`) + Functional Scope Breadcrumb (`B6`) + Blueprint Widescreen + Z1 by Context (`B3`) + Click-to-Blast-Radius & Multi-Select Union (`B7`) + Relational Explanation & Edge Inspector (`A1`, `A4`, `B4`, `ATLAS-C01`..`ATLAS-C03`).
- **Checkpoint 17c**: Nested Dual-Encoded Treemap (`ATLAS-C04`) + Inspectable Cycle-Aware Grouped DSM (`A3`, `ATLAS-C05`, `ATLAS-C06`).

## Alternatives Considered

### Alternative A: Infer Missing Context Descriptions from Directory Names or LLM Summaries
- **Pros:** Populates empty cards immediately even on undocumented repositories.
- **Cons:** Violates the Deterministic Collection Principle, introduces unverified speculation, and hides real documentation debt.
- **Why rejected:** Atlas must reflect repository truth verbatim. Emitting `doc_status: "undeclared"` with `"No description declared"` and the expected file path is honest, actionable, and deterministic.

### Alternative B: Compute Import Line Numbers Lazily in the Frontend
- **Pros:** Keeps `ModuleSnapshot` smaller during initial AST extraction.
- **Cons:** Requires shipping raw source text or re-parsing polyglot files in browser JavaScript, breaking offline portability and multi-language parity.
- **Why rejected:** Static extractors already hold exact AST line numbers and symbol lists; emitting `ImportEvidence` once in `code_analysis` gives uniform Vertical Traceability across Python, TypeScript/JS, Go, and Rust.

### Alternative C: Keep Timeline Collapsible Behind `#btn-toggle-timeline`
- **Pros:** Saves one horizontal strip of height when toggled off.
- **Cons:** Users lose temporal orientation across reloads and project switches, and commit comparisons become invisible.
- **Why rejected:** Time is a primary architectural axis of Code Atlas; making the compact single-line Timeline always visible preserves orientation without sacrificing the main stage.

### Alternative D: Highlight Blast Radius and Cycles Using Color Alone
- **Pros:** Fewer CSS classes and badges.
- **Cons:** Fails accessibility for color-vision deficiency and blurs direct versus transitive coupling.
- **Why rejected:** Redundant visual channels (border weight, directional `↑`/`↓` badges, hop distance numbers, dashed/double cycle strokes, and context reached counts) make dependency structure legible regardless of color perception.

## Consequences

### Positive
- Every bounded context exposes verified, provenance-backed purpose documentation or explicit `"undeclared"` status; broken entry points surface immediately.
- Every aggregate Z0/Z1 edge in Blueprint and every cell in DSM decomposes cleanly to concrete `file:line` import statements and imported symbol names.
- Circular dependencies at context and module levels are computed deterministically via Tarjan SCC and surfaced consistently across Blueprint and DSM.
- Click-to-lock Blast Radius with `Ctrl+click`/`Cmd+click` exact set-union semantics enables multi-node impact investigation without losing zoom drill-down.
- Nested dual-encoded Treemap and inspectable grouped DSM elevate secondary projections to the same analytical depth as Blueprint Graph.

### Negative
- Emitting `import_evidences` increases serialized edge payload size on import-heavy repositories, mitigated by deterministic deduplication and compact keys.
- Dogfooding structured docstrings requires updating all ATL bounded context `__init__.py` files and `src/atl/config.py`.

### Neutral
- All new `DocInfo` and `ModuleSnapshot` fields carry backward-compatible defaults (`""` or `()`), preserving existing callers and snapshots.

---

## Domain Model & Data Classification

- **`DocInfo` Extension (`atl.contracts.ast_types`)**: Optional immutable fields `responsibility: str = ""`, `start_here_if: tuple[str, ...] = ()`, `entry_points: tuple[str, ...] = ()`, `inputs: tuple[str, ...] = ()`, `outputs: tuple[str, ...] = ()`, `non_responsibilities: tuple[str, ...] = ()`, `see_also: tuple[str, ...] = ()`.
- **`ImportEvidence` (`atl.contracts.ast_types`)**: Frozen slotted DTO `(target_module: str, symbols: tuple[str, ...] = (), lineno: int = 1, kind: str = "import", resolution: str = "resolved")`.
- **`ModuleSnapshot` Extension (`atl.contracts.ast_types`)**: Optional immutable field `import_evidences: tuple[ImportEvidence, ...] = ()`.
- **Synthesized Edge Payload (`atl.atlas_synthesis.domain.graph_builder`)**:
  - `context_deps` / `module_deps`: `{source, target, weight, evidences: [{source_module, source_path, target_module, symbols, lineno, kind, resolution}]}`.
  - `cycles`: `{"contexts": [...], "modules": [...]}` with sorted SCC/elementary cycles and participant edge keys.
- **Context Documentation Provenance**: `{doc_status: "declared" | "undeclared", source_path: str, source_line: int, entry_points: [{target, status: "ok" | "broken"}], ...}`.
- **Derived Data Classification**: All structured docstrings, `ImportEvidence` records, SCC cycles, and edge weights are deterministically derived read-only snapshot data rebuildable from source and Git history. No new persistent System of Record is introduced.

## Resilience, SRE & Capacity

- **Algorithmic Bounds**: Tarjan SCC executes in `O(V + E)` deterministic time and space; edge evidence lists are sorted and deduplicated per `(source, target)` edge.
- **Dense Graph Legibility**: Interactive Minimap triggers automatically when graph bounds exceed the viewport, and `+N` semantic grouping bounds rendered leaf clutter inside dense `Z2`/`Z3` scopes.
- **Tiny Tile Fallback**: Treemap tiles below legible pixel dimensions route to an external/list fallback rather than producing overlapping text.
- **Always-Visible Timeline Footprint**: Removing `#btn-toggle-timeline` keeps the single-line Timeline compact so Blueprint, Treemap, and DSM remain usable at `1280 x 800`.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and offline HTML synthesis).

## Threat Modeling & Security

- **Zero `innerHTML`**: Structured docstrings, `"No description declared"` markers, `ImportEvidence` lists, Edge/Cell Inspectors, Scope Breadcrumb, and Minimap overlays are built exclusively via safe DOM APIs (`document.createElement`, `document.createTextNode`, `textContent`).
- **Validated Editor URI Links**: Every `file:line` evidence entry reuses the Wave 15/16 scheme allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) and strict repo-relative POSIX path/line validation (rejecting `..`, `\x00`, control characters, and `lineno < 1`). Zero shell execution.
- **Untrusted Docstring & Symbol Text**: Repository docstrings and imported symbol names are treated as untrusted text and rendered strictly as text nodes, preventing XSS via crafted source files.

## Compliance Gate

- [x] Deterministic Collection Principle recorded with zero free inference and explicit absence markers
- [x] `DocInfo` structured context docstrings, entry-point validation (`"broken"`), provenance (`source_path`, `source_line: 1`), `doc_status: "undeclared"`, and ATL package dogfooding specified
- [x] `ImportEvidence`, `ModuleSnapshot.import_evidences`, polyglot extractor parity, and weighted `build_edges(...)` evidences specified
- [x] Pure Tarjan SCC cycle detection (`edges["cycles"]`) and redundant cycle highlighting specified
- [x] Always-visible Timeline (`#btn-toggle-timeline` removed), explicit inline commit labels, and functional Scope Breadcrumb separating Graph Scope, Active Selection, and Z-Level specified
- [x] Widescreen Blueprint, Minimap, `+N` grouping, Z1 by Context, Click-to-Blast-Radius, `Ctrl/Cmd+click` exact set-union multi-select, redundant visuals, Relational Summary, and Edge Inspector specified
- [x] Nested dual-encoded Treemap and inspectable cycle-aware grouped DSM specified
- [x] Downstream roadmap alignment for Waves 18–20 documented
- [x] All `gates.*` booleans declared; `ddia`, `sre`, and `tmac` Annex sections completed with zero `N/A` boilerplate
- [x] Checkpoints 17a, 17b, and 17c aligned with [SPEC-0013](../specs/SPEC-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)

## References

- Related ADRs: [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md), [ADR-0009](./ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md), [ADR-0010](./ADR-0010-multilanguage-tree-sitter-extractors.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md)
- Related Specs: [SPEC-0013](../specs/SPEC-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
