---
id: ADR-0032
title: "Complexity Owner Enrichment, Max Nesting Depth, Temporal Intervals, Collision-Free Fan, and Z2 Class Cohesion"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # deterministic single-snapshot and DAG-cumulative metrics; no distributed state or external broker
  cross_context: true  # touches contracts, code_analysis, atlas_synthesis, and publishing UI contracts
  sre: false           # bounded O(V + E) graph traversals and pure AST extraction; zero network calls
  tmac: true           # pure DOM rendering in publishing; zero eval, dynamic execution, or unsafe HTML injection
  formal: false        # deterministic pure math for nesting, intervals, transitive fan, instability, and connected components
  llm: false           # strictly deterministic AST and Git history facts with explicit absence states
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0011
  - ADR-0014
  - ADR-0023
  - ADR-0025
  - ADR-0026
  - ADR-0030
  - ADR-0031
pre_yadr_minutes: []
---

# ADR-0032: Complexity Owner Enrichment, Max Nesting Depth, Temporal Intervals, Collision-Free Fan, and Z2 Class Cohesion

## Context

Previous waves established merge-aware cumulative churn (`ADR-0011`, `ADR-0014`), explicit `max_cc_owner` attribution (`ADR-0025`), natural lens levels (`ADR-0023`), and OOUX consistency across Cockpit surfaces (`docs/design/design-and-ooux-reference-guide.md`). Direct inspection of the live codebase at commit `59ba653` identifies five structural gaps targeted by Wave 35 (Doc 03):

1. **Incomplete Complexity Attribution**:
   - `src/atl/atlas_synthesis/domain/payload_builder.py` emits `complexity_max` and a minimal `max_cc_owner` containing `{module, symbol, file, line, cc}`.
   - Modules and contexts lack `cc_mean`, `cc_buckets`, `callable_count`, `top_cc_functions` (top 5 deterministic ranking), and `max_nesting_owner`.
   - Callables lack physical `loc`, `max_nesting_depth`, per-function `churn`, `last_touch_sha`, and `last_touch_date`.
2. **Missing Structural Nesting Depth**:
   - `src/atl/code_analysis/infrastructure/python_ast_extractor.py` computes McCabe-style cyclomatic `complexity` inside `FunctionAnalysis`, yet does not measure nested control-flow depth across `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `AsyncWith`, and `Match` statements.
3. **Unresolved Call Categorization and Fan Collisions**:
   - `FunctionInfo.calls` in `src/atl/contracts/ast_types.py` stores a flat tuple of descriptors without separating `project`, `external`, `builtin`, and `dynamic` targets or distinguishing `call_occurrences` from `distinct_call_targets` and `fan_in_callers`.
   - Graph fan metrics across contexts, modules, classes, and functions require collision-free scoped identifiers so identical symbol names in different modules or classes never merge, alongside explicit `fan_in_direct`, `fan_in_transitive`, `fan_out_direct`, `fan_out_transitive`, and `instability` (`fan_out_direct / (fan_in_direct + fan_out_direct)` or `None` when denominator is zero).
4. **Incomplete Temporal Intervals and Snapshot-Anchored Ages**:
   - `CumulativeState` in `src/atl/atlas_synthesis/domain/metrics.py` tracks `mod_touch_meta` and `ctx_touch_meta` as `(commit_index, short_sha, unix_ts)`, yet lacks `cls_touch_meta` and function-level touch tracking (`fn_touch_shas`, `fn_touch_meta`).
   - Entities lack `birth_sha`, `birth_date`, snapshot-anchored `age_days_at_snapshot`, `last_touch_days_at_snapshot`, `median_days_between_changes`, `mean_days_between_changes`, `change_interval_count`, `max_silence_days`, and `history_completeness`.
   - Using wall-clock `now` to compute age violates reproducibility across commits; all age and recency values MUST be anchored strictly to the snapshot `commit.file_ts`.
5. **Missing Z2 Class Structural Cohesion Components**:
   - `ClassInfo` in `src/atl/contracts/ast_types.py` records fields and methods, yet exposes no graph-based structural cohesion analysis showing connected components of instance methods linked through shared `self.<attr>` accesses.
   - Structural classes where attribute-sharing cohesion does not apply (`dataclass`, `Protocol`/`ABC`, `Enum`, insufficient methods, stub/generated code) must emit explicit non-applicable status markers rather than fabricated scores or zeroes.

In accordance with the **Law of Attributes** in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md), every structural entity (`Context`, `Module`, `Class`, `Function`/`Method`) exposes consistent units, explicit absence semantics (`None` when undefined), deterministic tie-breaks, and neutral non-judgmental naming (`instability` is never labeled quality).

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will execute Wave 35 across `atl.contracts`, `atl.code_analysis`, `atl.atlas_synthesis`, and `atl.publishing` to emit deterministic complexity ownership with `max_nesting_depth`, snapshot-anchored temporal interval metrics, collision-free direct and transitive fan plus declared instability, categorized call resolution, and Z2 class structural cohesion connected components with explicit non-applicable states."

### 1. Exact Shared JSON Contracts (Published Language)

All producers (`atl.contracts`, `atl.code_analysis`, `atl.atlas_synthesis`) and consumers (`atl.publishing`) MUST conform verbatim to the following contracts:

#### 1.1 Function / Method
- `max_nesting_depth: int` (counts nested `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `AsyncWith`, `Match`)
- `loc: int` (physical lines `end_lineno - lineno + 1`)
- `churn: int`
- `last_touch_sha: str`, `last_touch_date: str`
- `calls_resolved: {"project": list[str], "external": list[str], "builtin": list[str], "dynamic": list[str]}`
- `call_occurrences: int`, `distinct_call_targets: int`, `fan_in_callers: int`

#### 1.2 Module & Context
- `cc_mean: float | None` (`None` when `callable_count == 0`)
- `cc_buckets: {"1_5": int, "6_10": int, "11_20": int, "21_30": int, "gt_30": int}`
- `callable_count: int`
- `top_cc_functions: list[{"module": str, "symbol": str, "file": str, "line": int, "end_line": int, "cc": int, "max_nesting_depth": int, "loc": int, "churn": int, "last_touch_date": str}]` (top 5 deterministic: `-cc`, `-max_nesting_depth`, `module`, `symbol`, `line`)
- `max_cc_owner` enriched with `end_line`, `max_nesting_depth`, `loc`, `churn`, `last_touch_date`
- `max_nesting_owner: dict | None`

#### 1.3 Temporal (Module / Context / Class / Function)
- `birth_sha: str`, `birth_date: str`
- `age_days_at_snapshot: int | None` (computed against snapshot `commit.file_ts`, NEVER wall-clock `now`)
- `last_touch_days_at_snapshot: int | None`
- `median_days_between_changes: float | None` (`None` when `< 2` touches)
- `mean_days_between_changes: float | None` (`None` when `< 2` touches)
- `change_interval_count: int`
- `max_silence_days: int | None`
- `history_completeness: "complete" | "partial" | "unavailable"`

#### 1.4 Fan & Instability (Context / Module / Class / Function)
- `fan_in_direct: int`, `fan_in_transitive: int`, `fan_out_direct: int`, `fan_out_transitive: int`
- `instability: float | None` (`fan_out_direct / (fan_in_direct + fan_out_direct)` or `None` when denominator is 0; NEVER labeled quality)

#### 1.5 Z2 Class Cohesion (`class["cohesion"]`)
```json
{
  "status": "measured | na_dataclass | na_protocol_or_abc | na_enum | na_insufficient_methods | na_stub_or_generated | partial_dynamic",
  "component_count": "int | None",
  "methods_counted": "int",
  "attributes_counted": "int",
  "methods_without_attributes": "int",
  "largest_component_size": "int | None",
  "components": [{"methods": ["..."], "shared_attributes": ["..."]}]
}
```

### 2. Bounded Context Ownership & Data Flow

1. **`atl.contracts` (`src/atl/contracts/ast_types.py`)**:
   - Extend immutable slotted `FunctionInfo` with default-valued fields: `max_nesting_depth: int = 0`, `calls_resolved: tuple[tuple[str, tuple[str, ...]], ...] = ()` (or dedicated immutable dataclass), `call_occurrences: int = 0`, and `distinct_call_targets: int = 0`.
   - Extend `ClassInfo` with optional immutable cohesion summary or attribute-access mapping so `code_analysis` remains purely structural and `atlas_synthesis` formats Published Language dicts deterministically.
2. **`atl.code_analysis` (`src/atl/code_analysis/infrastructure/python_ast_extractor.py`)**:
   - Compute `max_nesting_depth` via recursive AST traversal that increments depth only when entering `ast.If`, `ast.For`, `ast.AsyncFor`, `ast.While`, `ast.Try`, `ast.With`, `ast.AsyncWith`, or `ast.Match`. Nested `ast.FunctionDef`, `ast.AsyncFunctionDef`, and `ast.ClassDef` bodies do NOT inflate the enclosing function's nesting depth because they are analyzed as separate callables.
   - Classify each call expression statically into exactly one bucket of `calls_resolved`: `project`, `external`, `builtin`, or `dynamic`, preserving `call_occurrences` (total static call sites) and `distinct_call_targets` (cardinality of unique resolved targets).
   - Extract per-method accessed instance attributes (`self.<attr>`) for Z2 class cohesion, detecting `getattr`/`setattr`/`delattr` dynamic attribute access on `self` to flag `partial_dynamic`.
3. **`atl.atlas_synthesis` (`src/atl/atlas_synthesis/domain/metrics.py`, `graph_builder.py`, `payload_builder.py`)**:
   - Extend `CumulativeState` with `cls_touch_meta`, `fn_touch_shas`, and `fn_touch_meta` with full `copy()` and `merge_from()` set-union semantics and rename carry-forward via `previous_path`.
   - Compute temporal intervals purely from sorted distinct touch timestamps anchored to `commit.file_ts`. Derive `history_completeness` strictly from ingestion/backfill state (`"complete"` when full ancestor chain is finalized, `"partial"` when `provisional_metrics` is true or backfill is incomplete, `"unavailable"` when touch metadata is absent).
   - Compute collision-free fan metrics (`fan_in_direct`, `fan_in_transitive`, `fan_out_direct`, `fan_out_transitive`) over canonically scoped graph node IDs at each level (`Context`, `Module`, `Class`, `Function`) using deterministic cycle-safe BFS reachability (excluding self from transitive counts).
   - Compute `instability` strictly from direct fan counts (`fan_out_direct / (fan_in_direct + fan_out_direct)`), returning `None` when denominator is zero, and never mapping it to a quality score.
   - Compute Z2 `class["cohesion"]` connected components purely via union-find or BFS over eligible instance methods connected by shared accessed attributes.
   - Enrich `module` and `context` payloads with `cc_mean`, `cc_buckets`, `callable_count`, `top_cc_functions` (deterministic top 5), enriched `max_cc_owner`, and `max_nesting_owner`.
4. **`atl.publishing` (`src/atl/publishing/infrastructure/web_assets/`)**:
   - Render enriched complexity owner, `cc_buckets`, temporal interval rows, collision-free fan, declared instability (neutral label with formula disclosure), and Z2 class cohesion components via safe pure-DOM construction (`textContent`, zero `innerHTML`).

### 3. Architectural Invariants

1. **Snapshot Determinism**: Re-analyzing the same commit SHA on any future wall-clock date produces byte-identical values for `age_days_at_snapshot`, `last_touch_days_at_snapshot`, `median_days_between_changes`, `mean_days_between_changes`, `max_silence_days`, `top_cc_functions`, `max_cc_owner`, `max_nesting_owner`, and `class["cohesion"]`.
2. **Absence Distinct from Zero**: `cc_mean` is `None` when `callable_count == 0`; temporal interval metrics are `None` when `< 2` touches exist; `instability` is `None` when `fan_in_direct + fan_out_direct == 0`; `component_count` and `largest_component_size` are `None` when cohesion status is an `na_*` guard.
3. **Neutral Non-Judgmental Semantics**: `instability` expresses structural dependency balance only (Robert C. Martin's `I = Ce / (Ca + Ce)`). No UI surface, legend, or tooltip may label high or low instability as `"good"`, `"bad"`, or `"quality"`.
4. **Collision-Free Entity Scoping**: Fan-in/fan-out graphs and temporal touch maps key entities by canonical scoped identifiers (`module`, `module::Class`, `module::qualified_name`) so homonymous classes or functions never collide.

## Alternatives Considered

### Alternative A: Compute `age_days` Against Wall-Clock `datetime.now()`
Rejected. Wall-clock ages drift daily, break snapshot reproducibility across CI runs and diff comparisons, and misrepresent historical commits inspected after months of inactivity.

### Alternative B: Compute Single Scalar LCOM4 Integer Without Component Lists
Rejected. A bare integer obscures which methods share which attributes and prevents analysts from inspecting refactorable sub-responsibilities. Returning `components` alongside `component_count`, `largest_component_size`, and `methods_without_attributes` preserves full auditability.

### Alternative C: Emit `0.0` for `cc_mean`, `instability`, or `median_days_between_changes` When Undefined
Rejected. Zero-filling undefined metrics violates the ATL data-truth invariant (`ADR-0011`, `ADR-0023`, `ADR-0025`). Zero is a valid measured value (for example, `fan_out_direct == 0` with `fan_in_direct > 0` yields `instability = 0.0`), whereas an empty denominator is structurally undefined (`None`).

### Alternative D: Include Nested `def` / `class` Bodies in Enclosing `max_nesting_depth`
Rejected. Counting control-flow inside a nested helper function or local class double-counts nesting depth across separate callables and penalizes clean closures. Each callable owns its own control-flow nesting depth.

## Consequences

- **Positive**: Complete callable-level complexity attribution, structural nesting visibility, reproducible temporal cadence analytics, collision-free direct and transitive fan with declared instability, categorized call resolution, and auditable Z2 class cohesion components with honest `na_*` guards.
- **Negative**: Larger AST cache and snapshot payload size due to per-function temporal metadata, resolved call buckets, and class cohesion component lists.
- **Risk & Mitigation**: Transitive fan traversal on large dense graphs could degrade synthesis time if implemented naively; mitigate with memoized/bitset or bounded BFS per strongly connected component (`O(V * (V + E))` worst case, fast in practice for typical repository module/class graphs) and enforce cycle termination via visited sets. Bump `extractor_version` inside `BlobAstCache` so stale cached AST entries invalidate automatically.

## Related Documents

- [SPEC-0032: Complexity Owner Enrichment, Max Nesting Depth, Temporal Intervals, Collision-Free Fan, and Z2 Class Cohesion](../specs/SPEC-0032-complexity-owner-time-fan-and-class-cohesion.md)
- [ADR-0002: Shared Kernel and Published Language Contracts](ADR-0002-shared-kernel-and-published-language-contracts.md)
- [ADR-0004: Language Extractor Port and Python AST Engine](ADR-0004-language-extractor-port-and-python-ast-engine.md)
- [ADR-0011: Data Truth, Metrics Semantics, and UI State Coherence](ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)
- [ADR-0023: Lens Truth and Natural Levels](ADR-0023-lens-truth-and-natural-levels.md)
- [ADR-0025: Selection Direction, Denominators, and Store Audit](ADR-0025-selection-direction-denominators-and-store-audit.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
