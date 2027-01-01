---
id: ADR-0016
title: "Investigate Workbench: Deterministic Query Builder & Table, Side-by-Side Entity Comparator, Path Finder, What-If Cut Simulation, and Investigation Notebook"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # pure client-side projection workbench over synthesized snapshot payloads plus versioned localStorage schemas for saved queries and investigation notebooks
  cross_context: false # existing bounded context boundaries hold; consumes synthesized Published Language snapshots without altering backend extraction boundaries
  sre: true            # deterministic bounded BFS/DFS path search (maxDepth and path count caps), pure in-memory cut simulation, and O(N*P) query evaluation without blocking main thread
  tmac: true           # pure safe DOM rendering (zero innerHTML), zero arbitrary code eval/Function in query builder, CSV formula injection neutralization, strict schema validation for localStorage imports/exports
  formal: false        # deterministic single-process client-side boolean evaluation, graph traversal, Tarjan SCC diffing, and structural comparison without distributed consensus
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle across queries, comparisons, path discovery, static cut simulations, and evidence packs
supersedes: []
related:
  - ADR-0006
  - ADR-0011
  - ADR-0012
  - ADR-0013
  - ADR-0014
  - ADR-0015
pre_yadr_minutes: []
---

# ADR-0016: Investigate Workbench: Deterministic Query Builder & Table, Side-by-Side Entity Comparator, Path Finder, What-If Cut Simulation, and Investigation Notebook

## Context

After Wave 19 ([ADR-0015](./ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)) delivered Intended vs Actual architecture rule evaluation (`A2`), structured coverage artifacts and 5-state Quality classification (`P2-05`), 80-line module source previews with allowlisted Editor URI templates and Back/Forward navigation history (`P2-02`), shareable `#v=1&...` URL hash state with Saved Views (`P2-03`), a searchable Commits list (`P2-04`), and the native `<dialog>` Help overlay with accessible `<details>` tables (`P2-06`), five analytical investigation workflows remained absent from the Cockpit:

1. **No Deterministic Boolean Query Engine & Synchronized Table (`N7`)**: Engineers could filter single views visually, but lacked a declarative boolean query builder (`AND`/`OR`/`NOT`) over collected entity fields with explicit missing-field handling, two-way table↔graph selection sync, saved queries, and auditable CSV export.
2. **No Side-by-Side Entity Comparator (`N8`)**: Inspecting trade-offs between two contexts, modules, or symbols required switching tabs repeatedly without aligned units, explicit absence semantics, or cross-kind safety.
3. **No Deterministic Path Finder (`A6`)**: Tracing why entity A reaches entity B across `contexts`, `modules`, or `calls` required manual hop-by-hop expansion instead of deterministic BFS shortest-path and bounded DFS all-simple-paths search with explicit `forward`/`reverse` direction.
4. **No What-If Removal / Cut Simulation (`A7`)**: Architects could not test hypothetical refactors (`remove_node`, `cut_edge`, `replace_edge`) in memory to compare affected dependents, newly orphaned nodes, Tarjan cycles, and rule violations before editing source code.
5. **No Investigation Notebook & Evidence Pack (`N13`)**: Analytical sessions could not save structured questions, pinned evidence, author-declared notes kept strictly separate from collected facts, portable Markdown/JSON exports with commit provenance, or cross-commit drift detection.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add the **Investigate Workbench** as the 6th Cockpit projection tab (`#tab-investigate` / `#panel-investigate`) with five focused sub-modes (`Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook`), preserving a clean `.axis-bar` layout without overflow across Wave 20."

### 1. Investigate Workbench Shell (`#tab-investigate`)

- Register `#tab-investigate` (`role="tab"`, `data-panel="panel-investigate"`) as the 6th projection tab inside `.axis-bar`, paired with `<section id="panel-investigate" role="tabpanel" hidden>`.
- Render five internal sub-mode buttons inside `#panel-investigate` so `.axis-bar` stays compact and avoids horizontal overflow at `1280 x 800`:
  1. `Query & Table` (`N7`)
  2. `Compare` (`N8`)
  3. `Path Finder` (`A6`)
  4. `What-If Cut` (`A7`)
  5. `Notebook` (`N13`)
- Preserve active selection coherence, Back/Forward navigation history, and `#v=1&...` URL hash serialization across Investigate sub-modes.

### 2. Deterministic Query Builder & Synchronized Table (`N7`)

- Evaluate structured boolean predicate trees (`AND`, `OR`, `NOT`) over explicitly collected entity fields (contexts, modules, symbols, metrics, rule/quality/dormancy states) using pure deterministic AST evaluation with **zero arbitrary code evaluation** (no `eval`, no `new Function`, no dynamic script injection).
- Enforce explicit missing-field semantics: when a referenced field is absent or `unavailable` on an entity, emit an explicit warning/failure indicator and **never coerce absence to `0`**, `false`, or empty string for numeric/boolean comparisons.
- Synchronize table rows and Blueprint Graph selection bidirectionally: selecting a table row selects/highlights the entity in the graph, and graph selection updates the highlighted table row.
- Persist saved named queries in `localStorage` with save, load, and delete actions.
- Export query results as **auditable CSV** carrying a provenance comment/header block (query conditions, repository, branch, commit SHA, export date) and strict **formula injection neutralization** (prefixing cells starting with `=`, `+`, `-`, `@`, tab, or carriage return safely).

### 3. Side-by-Side Entity Comparator (`N8`)

- Compare any two selected entities side by side in aligned rows with explicit units (`LOC`, `commits`, `lines`, `%`, `edges`, `count`).
- Keep absence strictly distinct from zero (`Unavailable` / `Missing` vs `0`).
- Support **cross-kind comparisons** safely by rendering `N/A` for rows incomparable between differing entity kinds (e.g., `context` vs `module` vs `symbol`).
- Enforce **zero winner verdict**: present factual deltas and values neutrally without declaring either entity better or worse.
- Provide direct actions to open either side in **Blueprint Graph**, **Inspector**, or **Source Preview** without discarding the active comparison state.
- Export the active comparison as **Markdown** or **JSON** carrying repository, branch, commit SHA, and timestamp provenance.

### 4. Deterministic Path Finder (`A6`)

- Compute deterministic **shortest path (BFS)** and **bounded all-simple paths (DFS)** between a source node and target node across selectable scopes: `contexts`, `modules`, or `calls`.
- Support explicit traversal direction: `forward` (outgoing dependencies/calls) or `reverse` (incoming dependents/callers).
- Render each path hop as a clickable link that opens the **Edge Inspector** displaying concrete `file:line` `ImportEvidence` (when available).
- Enforce explicit `maxDepth` and path-count bounds; when no path exists, render an explicit **no-path statement** citing the exact `scope`, `direction`, and `maxDepth` searched.

### 5. Deterministic What-If Removal / Cut Simulation (`A7`)

- Execute pure in-memory graph mutations over a cloned snapshot graph without mutating canonical Cockpit data:
  - `remove_node`
  - `cut_edge`
  - `replace_edge`
- Recompute and display side-by-side **Before vs After** structural deltas:
  - direct and transitive affected dependents
  - newly orphaned nodes (zero remaining internal fan-in)
  - Tarjan strongly connected component (SCC) cycles resolved vs created
  - architecture rule violations resolved vs created
- Always display the explicit static-analysis disclaimer:
  `"Structural impact calculated strictly over collected static relations. Does not prove runtime correctness."`
- Provide **lossless discard** (reset) restoring the untouched baseline graph view immediately.

### 6. Investigation Notebook & Evidence Pack (`N13`)

- Provide a **`Save investigation`** workflow capturing:
  - title and research question
  - **author-declared user notes**, structurally and visually separated from collected facts (`facts` vs `author_notes`)
  - pinned references: nodes, edges, metrics, refs (`ADR`/`SPEC`), saved queries, and comparisons
  - snapshot provenance: repository, branch, commit SHA, and URL hash (`#v=1&...`)
- Persist notebooks in `localStorage` and export portable **Markdown** and **JSON** Evidence Packs carrying full repo/branch/commit/hash metadata.
- Run deterministic cross-commit drift detection (**`checkInvestigationDrift`**) when reopening an investigation against a different commit or snapshot, explicitly declaring:
  - missing entities
  - removed edges
  - metric changes (with before/after values and units)
  - unavailable fields

## Alternatives Considered

### Alternative A: Free-Text JavaScript Filter Expressions in Query Builder
- **Pros:** Expressive for power users.
- **Cons:** Introduces code execution vulnerabilities (`eval`/`Function`) and unpredictable type coercion (`null` coerced to `0`).
- **Why rejected:** Violates TMaC security posture and Deterministic Collection semantics. Structured `AND`/`OR`/`NOT` AST evaluation is safe and auditable.

### Alternative B: Score-Based "Winner" Verdict in Entity Comparator
- **Pros:** Single glance summary.
- **Cons:** Embeds subjective value judgments that vary by architectural role (e.g., high fan-in is desirable for shared kernel and risky for a leaf service).
- **Why rejected:** Neutral aligned rows with explicit units and zero winner verdict respect analytical precision.

### Alternative C: Unbounded DFS All-Paths Search
- **Pros:** Finds every possible path in small acyclic graphs.
- **Cons:** Exponential blow-up on dense or cyclic call/module graphs freezes the browser tab.
- **Why rejected:** Bounded `maxDepth` and result-count limits guarantee predictable responsiveness while citing exact search bounds on no-path outcomes.

### Alternative D: Mix User Notes Inline With Collected Fact Fields
- **Pros:** Simpler flat JSON schema.
- **Cons:** Blurs provenance between deterministic repository measurements and human hypotheses.
- **Why rejected:** Structural and visual separation between collected facts and author-declared notes prevents misattribution in exported Evidence Packs.

## Consequences

### Positive
- Engineers gain a unified Investigate Workbench covering querying, comparison, path tracing, static refactor simulation, and reproducible evidence capture without leaving the Cockpit.
- Zero backend schema breakage: Wave 20 operates purely over synthesized snapshot payloads and validated `localStorage` stores.
- Auditable exports (CSV with formula neutralization, Markdown/JSON comparisons, Markdown/JSON Evidence Packs) support design reviews and post-mortems.
- `checkInvestigationDrift` keeps saved investigations trustworthy as repositories evolve across commits.

### Negative
- Adding a 6th tab requires disciplined `.axis-bar` spacing and CSS wrapping safeguards to keep `1280 x 800` viewports overflow-free.
- Large dense graphs require visible `maxDepth` and result caps on DFS path enumeration and simulation rendering.

### Neutral
- All existing 5 projection tabs (`#tab-graph`, `#tab-treemap`, `#tab-dsm`, `#tab-tree`, `#tab-analytics`) retain identical IDs, semantics, and keyboard navigation order with `#tab-investigate` appended as tab 6.

---

## Domain Model & Data Classification

- **Deterministic Query (`N7`)**:
  - Predicate AST (`group`: `AND`/`OR`/`NOT`, `condition`: `{field, op, value}`) evaluated purely over collected entity records.
  - Missing-field policy: explicit warning/non-match, never coerced to `0`.
  - `localStorage` key storing named query definitions.
  - CSV export with provenance header block and formula-injection-neutralized cells.
- **Entity Comparator (`N8`)**:
  - Pair `(leftEntityRef, rightEntityRef)` mapped to aligned metric rows `{label, unit, leftValue, rightValue, status}` where `status` distinguishes `comparable`, `unavailable`, and `incomparable` (`N/A`).
- **Path Finder (`A6`)**:
  - Request `{source, target, scope: "contexts"|"modules"|"calls", direction: "forward"|"reverse", maxDepth, maxPaths}`.
  - Output `{shortestPath, simplePaths, truncated, noPathReason}`.
- **What-If Cut Simulation (`A7`)**:
  - Operation list over `{type: "remove_node"|"cut_edge"|"replace_edge", ...}` evaluated on a cloned adjacency model.
  - Output `{before, after, affectedDirect, affectedTransitive, newlyOrphaned, cyclesResolved, cyclesCreated, ruleViolationsResolved, ruleViolationsCreated, disclaimer}`.
- **Investigation Notebook & Evidence Pack (`N13`)**:
  - Record `{id, title, question, authorNotes, facts: {nodes, edges, metrics, refs, queries, comparisons}, provenance: {repo, branch, commit, hash, savedAt}}`.
  - Drift report from `checkInvestigationDrift`: `{missingEntities, removedEdges, metricChanges, unavailableFields}`.
- **Derived Data Classification**: Pure client-side derived projections and user-authored local workspace records persisted in `localStorage`.

## Resilience, SRE & Capacity

- **Query Evaluation**: Deterministic `O(N * P)` over `N` entities and `P` predicates.
- **Path Finder Bounds**: BFS runs in `O(V + E)`. DFS all-simple-paths enforces explicit `maxDepth` (clamped to safe domain) and `maxPaths` caps to prevent exponential hangs.
- **Cut Simulation Isolation**: Operates strictly on cloned in-memory structures with lossless discard; zero mutation of canonical snapshot state.
- **`localStorage` Resilience**: Unavailable storage or quota errors degrade cleanly with non-blocking notices rather than uncaught exceptions.
- **SLO Bucket**: `NO_SLO` (local client-side developer tooling).

## Threat Modeling & Security

- **Zero `innerHTML`**: All Investigate Workbench views, tables, comparisons, path hops, simulation diffs, and notebook renders strictly use `document.createElement`, `document.createTextNode`, and `textContent`.
- **Zero Arbitrary Code Eval**: Query builder uses a declarative boolean AST evaluator; `eval`, `new Function`, and dynamic code execution are prohibited.
- **CSV Formula Injection Neutralization**: Any CSV cell whose trimmed or raw value starts with `=`, `+`, `-`, `@`, `\t`, or `\r` is neutralized prior to RFC-4180 quoting.
- **Untrusted Import / `localStorage` Validation**: Saved queries, notebooks, and imported JSON Evidence Packs are strictly validated for schema, types, and lengths before rendering or evaluation.
- **Provenance Integrity**: Author-declared notes are structurally segregated from collected facts in both UI rendering and exported Markdown/JSON Evidence Packs.

## Compliance Gate

- [x] 6th projection tab `#tab-investigate` / `#panel-investigate` with sub-modes `Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook` preserving `.axis-bar` without overflow
- [x] `N7` boolean `AND`/`OR`/`NOT` query builder, missing-field warning (never coerced to `0`), two-way table↔graph sync, `localStorage` named queries, auditable CSV export with formula injection neutralization, zero code eval
- [x] `N8` side-by-side comparator with aligned units, absence distinct from zero, cross-kind `N/A`, zero winner verdict, open either side without losing comparison, Markdown/JSON export
- [x] `A6` BFS shortest path + bounded DFS all-simple paths across `contexts`/`modules`/`calls`, explicit `forward`/`reverse`, clickable hops opening `file:line` Edge Inspector, explicit no-path statement citing scope/direction/maxDepth
- [x] `A7` pure in-memory `remove_node`/`cut_edge`/`replace_edge` simulation recomputing direct/transitive dependents, newly orphaned nodes, Tarjan cycles resolved/created, rule violations resolved/created before vs after, explicit static disclaimer, lossless discard
- [x] `N13` `Save investigation` with title/question/separate author notes, pinned nodes/edges/metrics/refs/queries/comparisons, Markdown/JSON Evidence Pack export with repo/branch/commit/hash, `checkInvestigationDrift` reporting missing entities/removed edges/metric changes/unavailable fields
- [x] All `gates.*` booleans declared; `ddia`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0016](../specs/SPEC-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md), [ADR-0015](./ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)
- Related Specs: [SPEC-0016](../specs/SPEC-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
