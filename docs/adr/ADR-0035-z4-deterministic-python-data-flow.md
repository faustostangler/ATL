---
id: ADR-0035
title: "Z4 Deterministic Python AST Data Flow, Argument Bindings, and Slice-on-Selection"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # deterministic single-snapshot AST extraction and graph slicing; no distributed state
  cross_context: true  # touches code_analysis extraction, atlas_synthesis domain/payload_builder, and publishing UI
  sre: false           # bounded static AST traversal and capped Z4 slice rendering; zero network calls or runtime execution
  tmac: true           # pure offline ast.parse with zero exec/eval/import of target code; safe pure-DOM rendering (zero innerHTML)
  formal: false        # pure deterministic AST graph construction, closed resolution state enums, and fixed sort orders
  llm: false           # strictly deterministic AST data-flow facts with zero inference or speculative runtime values
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0011
  - ADR-0013
  - ADR-0023
  - ADR-0031
  - ADR-0032
  - ADR-0034
pre_yadr_minutes: []
---

# ADR-0035: Z4 Deterministic Python AST Data Flow, Argument Bindings, and Slice-on-Selection

## Context

ATL already extracts structural hierarchy from `Z0` (Bounded Contexts) down to `Z3` (functions and methods) along with import evidence (`ADR-0013`), call edges, complexity/cohesion (`ADR-0032`), and execution artifacts (`ADR-0034`). Direct inspection of commit `7edcec4` exposes four architectural gaps addressed by Wave 38 (P2: `B8` / `Z4` Deterministic Python AST Data Flow, Doc 05):

1. **No Intra-Procedural or Inter-Procedural Data Flow Level (`Z4`)**:
   - `PythonAstExtractor` (`src/atl/code_analysis/infrastructure/python_ast_extractor.py`) records imports, signatures, cyclomatic complexity, nesting depth, `self.<attr>` accesses, calls, and raises. It does not capture structured parameter kinds, **Argument Bindings**, assignments with transformation labels, **Field Access Sites**, or return/yield/await/raise flow sites.
   - Analysts inspecting a function or DTO cannot trace where a value enters, which transformation modifies it, which attribute or subscript reads or writes it, or which call parameter receives it.
2. **No Explicit Static Uncertainty States for Call Targets and Values**:
   - Static Python analysis encounters dynamic dispatch (`getattr`, `eval`, callable variables), external stdlib or third-party targets, ambiguous same-name candidates, and unresolved references. Collapsing those cases into silence or guessed edges violates the Data Truth invariant in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md).
3. **No Bounded Slice-on-Selection Projection**:
   - Rendering every data node across a whole module or repository produces an unreadable hairball violating cognitive density and graph performance budgets. A **Z4 Data Flow Slice** must activate strictly on selection (`backward`, `forward`, or `full` path) and disclose an explicit node display cap (`MAX_Z4_NODES = 60`).
4. **No Dogfood Traceability Over ATL Itself**:
   - Self-view (`atl`) should prove Z4 end to end on ATL's own pipeline (`RepoSnapshot.modules -> payload_builder -> atlas_data.json`) using pure static AST extraction with zero runtime execution and zero fabricated runtime values when no structured runtime artifact is provided.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will introduce deterministic Python AST data-flow analysis (`Z4`) in `atl.atlas_synthesis` (and supporting extraction hooks where needed), emit verbatim module-level `module["data_flow"]` and commit-level `commit["data_flow_summary"]` contracts, enforce explicit static uncertainty states (`ambiguous`, `dynamic`, `external`, `unresolved`), forbid runtime values without a structured artifact, and render bounded slice-on-selection graphs (`backward`, `forward`, `full`) capped at `MAX_Z4_NODES = 60` in `atl.publishing`."

### 1. Exact Shared JSON Contracts (Published Language)

All producers (`atl.atlas_synthesis` / `atl.code_analysis`) and consumers (`atl.publishing`) MUST conform verbatim to the following contracts:

#### 1.1 Entry Record Schemas
- `ParameterInfo`:
  `{"name": str, "kind": "pos_only|pos_or_kw|var_pos|kw_only|var_kw", "annotation": str, "default": str, "line": int}`
- `ArgumentBinding`:
  `{"arg_expr": str, "param_name": str, "position": int | None, "keyword": str, "line": int, "resolution": "bound|var_pos|var_kw|unresolved|ambiguous"}`
- `CallSiteInfo`:
  `{"id": str, "caller": str, "callee_expr": str, "resolved_target": str, "resolution": "resolved|ambiguous|external|dynamic|unresolved", "candidates": list[str], "file": str, "line": int, "bindings": list[ArgumentBinding]}`
- `AssignmentInfo`:
  `{"id": str, "target": str, "source_expr": str, "transform": str, "annotation": str, "file": str, "line": int}`
- `FieldAccessInfo`:
  `{"id": str, "object_expr": str, "field_name": str, "mode": "read|write|subscript_read|subscript_write", "file": str, "line": int}`
- `ReturnSiteInfo`:
  `{"id": str, "expr": str, "kind": "return|yield|await|raise", "transform": str, "file": str, "line": int}`
- `DataNode`:
  `{"id": str, "label": str, "kind": "param|local|field|dto|call|return|dict_key|external|dynamic|unresolved|ambiguous", "symbol": str, "module": str, "file": str, "line": int, "declared_type": str, "state": "resolved|ambiguous|dynamic|external|unresolved"}`
- `DataEdge`:
  `{"id": str, "source": str, "target": str, "transform": str, "file": str, "line": int, "expr": str, "state": "resolved|ambiguous|dynamic|external|unresolved"}`

#### 1.2 Module-Level `module["data_flow"]`
```json
{
  "language": "python",
  "functions": {
    "fn_name": {
      "params": "list[ParameterInfo]",
      "return_annotation": "str",
      "call_sites": "list[CallSiteInfo]",
      "assignments": "list[AssignmentInfo]",
      "field_accesses": "list[FieldAccessInfo]",
      "returns": "list[ReturnSiteInfo]"
    }
  },
  "nodes": "list[DataNode]",
  "edges": "list[DataEdge]",
  "limits": "list[str]"
}
```

#### 1.3 Commit-Level `commit["data_flow_summary"]`
```json
{
  "modules_analyzed": "int",
  "functions_with_flow": "int",
  "total_nodes": "int",
  "total_edges": "int",
  "ambiguous_count": "int",
  "dynamic_count": "int",
  "external_count": "int",
  "unresolved_count": "int",
  "max_z4_nodes": 60
}
```

### 2. Bounded Context Ownership & Data Flow

1. **`atl.atlas_synthesis` (`src/atl/atlas_synthesis/domain/data_flow_analyzer.py`, `payload_builder.py`)**:
   - **`data_flow_analyzer.py`**: Pure, offline Python `ast` analyzer operating over repository source text supplied via `source_lookup` (zero imports of target modules, zero `eval`/`exec`, zero subprocesses). Extracts `ParameterInfo`, `CallSiteInfo` with `ArgumentBinding` resolution against known repository signatures, `AssignmentInfo`, `FieldAccessInfo`, `ReturnSiteInfo`, `DataNode`, **Data Transformation Edges** (`DataEdge`), and explicit `limits` disclosures per Python module.
   - Builds a deterministic repository-wide symbol signature index so intra-module and cross-module calls resolve positional, keyword, default, `*args` (`var_pos`), and `**kwargs` (`var_kw`) bindings accurately. When multiple targets share a candidate name, records `resolution = "ambiguous"` with sorted `candidates`. When a target belongs outside the repository, records `external`. When invoked via dynamic mechanisms (`getattr`, subscripted callable, bare variable call with unknown origin), records `dynamic`. When unresolvable within static scope, records `unresolved`.
   - Emits module-level `module["data_flow"]` for analyzed Python modules and aggregates commit-level `commit["data_flow_summary"]` with `max_z4_nodes = 60` (`MAX_Z4_NODES`). Non-Python modules omit Python-specific extraction or declare explicit language scope limits without inventing fake nodes.
   - **`payload_builder.py`**: Invokes `data_flow_analyzer` during commit payload synthesis, attaches `module["data_flow"]` onto emitted Python module entries, and attaches `commit["data_flow_summary"]` onto every commit payload.
2. **`atl.publishing` (`src/atl/publishing/infrastructure/web_assets/atlas.js`, `atlas.css`, `atlas_template.html`)**:
   - Adds the **Z4 Data Flow Slice** view/projection integrated with selection state (OOUX: object before verb; hover reads, click selects).
   - Computes slices strictly on selection in three modes: `backward` (upstream provenance feeding the selected node), `forward` (downstream sinks consuming the selected node), and `full` (union of backward provenance and forward sinks along connected paths).
   - Enforces the display cap `MAX_Z4_NODES = 60` in the rendered Z4 canvas/panel, always disclosing exact counts (`shown / total`) and truncation limits when the slice exceeds 60 nodes.
   - Distinguishes `resolved`, `ambiguous`, `dynamic`, `external`, and `unresolved` states via redundant non-color visual channels (shape/border/badge/text label) and safe pure DOM rendering (`textContent`, zero `innerHTML`).
   - Displays **zero runtime values** unless a structured runtime artifact is explicitly supplied; static nodes show declared types, symbols, expressions, and `file:line` locations only.

### 3. Architectural Invariants

1. **Pure Offline Static Analysis**: Extraction uses stdlib `ast.parse` only on snapshot source strings. Target code is never imported, executed, or evaluated.
2. **Closed State Algebra for Uncertainty**: Every `DataNode`, `DataEdge`, and `CallSiteInfo` carries a closed state value in `{"resolved", "ambiguous", "dynamic", "external", "unresolved"}`. Silent omission or guessed target resolution is forbidden.
3. **Zero Fabricated Runtime Values**: Without a structured runtime artifact (`runtime_overlay.json` or future structured trace), Z4 displays static syntax, declared types, and `file:line` evidence only. Runtime sample values are never guessed or synthesized.
4. **Slice-on-Selection & `MAX_Z4_NODES = 60` Disclosure**: Z4 never dumps the entire module data-flow graph indiscriminately on load. It slices from the selected entity (`backward`, `forward`, `full`) and caps displayed nodes at `60` with an explicit disclosed banner showing visible count, total slice count, and reason.
5. **Reproducible Determinism**: All node IDs, edge IDs, `candidates`, `nodes`, `edges`, `functions` keys, and summary counters follow canonical stable sorting so repeated runs on the same commit emit byte-identical JSON.
6. **Natural Level Discipline & OOUX Coherence**: `Z4` extends the structural zoom hierarchy (`Z0 > Z1 > Z2 > Z3 > Z4`) as the intra- and inter-procedural value-flow level while preserving the Inspector, URL state, Escape/dismiss semantics, and accessible table fallback conventions defined in `ADR-0028` through `ADR-0031`.

## Alternatives Considered

### Alternative A: Runtime Tracing via `sys.settrace` or Subprocess Execution
Rejected. Executing target repositories violates ATL's offline read-only security boundary, fails on missing environment dependencies, and introduces nondeterministic side effects.

### Alternative B: Third-Party Type Inference Engines (e.g., Pyright / Mypy Server)
Rejected. Requiring external language servers breaks zero-dependency offline synthesis and complicates reproducible multi-commit backfill across historical Git snapshots. Stdlib `ast` provides fast, deterministic, self-contained extraction with honest uncertainty states.

### Alternative C: Full-Module Unbounded Data Flow Rendering
Rejected. Modules with dozens of functions generate hundreds of data nodes and edges. Rendering everything by default creates an unreadable hairball violating Tufte data-ink guidelines and `ADR-0031` density budgets. Slice-on-selection with `MAX_Z4_NODES = 60` keeps exploration focused.

### Alternative D: Hide `ambiguous`, `dynamic`, `external`, and `unresolved` Nodes
Rejected. Hiding unresolvable paths misleads analysts into assuming complete coverage. Explicit state badges disclose exact static analysis boundaries honestly.

## Consequences

- **Positive**: Analysts can trace values across parameters, argument bindings, assignments, attribute/subscript accesses, transformations, and return/yield/await/raise sites directly from `file:line` AST evidence, including ATL's own dogfood flow `RepoSnapshot.modules -> payload_builder -> atlas_data.json`.
- **Negative**: Additional payload size per analyzed Python commit for `module["data_flow"]` nodes and edges.
- **Risk & Mitigation**: Large repositories can generate large data-flow payloads. Mitigate by extracting deterministically inside `data_flow_analyzer.py`, deduplicating stable node IDs, capping UI rendering at `MAX_Z4_NODES = 60`, and recording explicit `limits` entries per module.

## Related Documents

- [SPEC-0035: Z4 Deterministic Python AST Data Flow, Argument Bindings, and Slice-on-Selection](../specs/SPEC-0035-z4-deterministic-python-data-flow.md)
- [ADR-0004: Language Extractor Port and Python AST Engine](ADR-0004-language-extractor-port-and-python-ast-engine.md)
- [ADR-0013: Deterministic Context Docs, Vertical Traceability, and Deep Views](ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)
- [ADR-0031: Semantic Zoom, DOI Neighborhood, and WCAG Contrast Audit](ADR-0031-semantic-zoom-doi-and-wcag-contrast-audit.md)
- [ADR-0034: Mutation Adequacy Artifacts, Suite Execution Artifacts, and Source Preview Line Markers](ADR-0034-mutation-and-suite-execution-artifacts.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
