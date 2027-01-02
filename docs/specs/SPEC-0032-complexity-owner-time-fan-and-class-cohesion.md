# SPEC-0032: Complexity Owner Enrichment, Max Nesting Depth, Temporal Intervals, Collision-Free Fan, and Z2 Class Cohesion

**Linked ADR:** [ADR-0032](../adr/ADR-0032-complexity-owner-time-fan-and-class-cohesion.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Contexts:** `contracts`, `code_analysis`, `atlas_synthesis`, `publishing`

## 1. Overview & Objectives

This specification defines the executable contracts, mathematical definitions, edge-case guards, deterministic tie-breakers, and acceptance criteria (`AC-01` through `AC-10`, covering Doc 03 §7) for **Wave 35 (P1: Complexity Owner, Max Nesting, Temporal Intervals, Collision-Free Fan & Z2 Class Cohesion)** implementing [ADR-0032](../adr/ADR-0032-complexity-owner-time-fan-and-class-cohesion.md).

### Exit Criteria
1. Every function/method emits `max_nesting_depth`, physical `loc`, `churn`, `last_touch_sha`, `last_touch_date`, `calls_resolved`, `call_occurrences`, `distinct_call_targets`, and `fan_in_callers` matching Section 2 verbatim.
2. Every module and context emits `cc_mean`, `cc_buckets`, `callable_count`, `top_cc_functions` (deterministic top 5), enriched `max_cc_owner`, and `max_nesting_owner` matching Section 3 verbatim.
3. Every `Context`, `Module`, `Class`, and `Function`/`Method` emits snapshot-anchored temporal interval fields using `commit.file_ts` (never wall-clock `now`) and explicit `history_completeness` matching Section 4 verbatim.
4. Every `Context`, `Module`, `Class`, and `Function`/`Method` emits collision-free `fan_in_direct`, `fan_in_transitive`, `fan_out_direct`, `fan_out_transitive`, and neutral `instability` matching Section 5 verbatim.
5. Every Z2 class emits `class["cohesion"]` with connected-component attribution and explicit `na_*` / `partial_dynamic` status codes matching Section 6 verbatim.
6. All 10 acceptance criteria (`AC-01` through `AC-10`) pass automated verification with non-vacuous baseline failures verified against commit `59ba653`.

## 2. Function / Method Shared JSON Contract

Record verbatim on every function and method payload entry:

- `max_nesting_depth: int` (counts nested `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `AsyncWith`, `Match`)
- `loc: int` (physical lines `end_lineno - lineno + 1`)
- `churn: int`
- `last_touch_sha: str`, `last_touch_date: str`
- `calls_resolved: {"project": list[str], "external": list[str], "builtin": list[str], "dynamic": list[str]}`
- `call_occurrences: int`, `distinct_call_targets: int`, `fan_in_callers: int`

### 2.1 `max_nesting_depth` Rules
- Counted AST node types (exact closed set): `ast.If`, `ast.For`, `ast.AsyncFor`, `ast.While`, `ast.Try`, `ast.With`, `ast.AsyncWith`, `ast.Match`.
- A flat function body with zero counted control-flow nodes yields `max_nesting_depth == 0`.
- A single top-level `if` yields `1`; an `if` containing a `for` yields `2`. In Python's `ast` module, `elif` sits inside `parent.orelse` as a single `ast.If`; traverse `orelse` at the same nesting depth when `len(orelse) == 1 and isinstance(orelse[0], ast.If)` so `if / elif / elif / else` has depth `1` rather than inflating linearly per branch.
- Do NOT descend into nested `ast.FunctionDef`, `ast.AsyncFunctionDef`, or `ast.ClassDef` bodies when computing the enclosing callable's `max_nesting_depth`; each nested callable is measured independently.

### 2.2 Physical `loc` Rules
- `loc = max(1, int(end_lineno) - int(lineno) + 1)`.

### 2.3 Call Resolution Rules
- `calls_resolved` partitions every static call site in the function body into four sorted, deduplicated lists:
  - `"project"`: resolves to an internal symbol/module under `root_pkg`.
  - `"external"`: resolves to a non-builtin third-party or stdlib module import.
  - `"builtin"`: resolves to an unqualified Python builtin identifier (`builtins` module names such as `len`, `sum`, `max`, `dict`, `list`, `isinstance`).
  - `"dynamic"`: unresolvable dynamic call target (e.g., subscript call `handlers[k]()`, returned callable `factory()()`, `getattr(...)()`).
- `call_occurrences: int`: total count of static `ast.Call` occurrences observed inside the function body (including repeated calls to the same target).
- `distinct_call_targets: int`: total count of unique resolved targets across `project + external + builtin + dynamic`.
- `fan_in_callers: int`: count of distinct project callables whose resolved `project` calls target this callable's canonical scoped ID.

## 3. Module & Context Shared JSON Contract

Record verbatim on every `module` and `context` payload entry:

- `cc_mean: float | None` (`None` when `callable_count == 0`)
- `cc_buckets: {"1_5": int, "6_10": int, "11_20": int, "21_30": int, "gt_30": int}`
- `callable_count: int`
- `top_cc_functions: list[{"module": str, "symbol": str, "file": str, "line": int, "end_line": int, "cc": int, "max_nesting_depth": int, "loc": int, "churn": int, "last_touch_date": str}]` (top 5 deterministic: `-cc`, `-max_nesting_depth`, `module`, `symbol`, `line`)
- `max_cc_owner` enriched with `end_line`, `max_nesting_depth`, `loc`, `churn`, `last_touch_date`
- `max_nesting_owner: dict | None`

### 3.1 Aggregation & Bucket Rules
- `callable_count`: count of all functions and class methods belonging to the module (or summed across all modules belonging to the context).
- `cc_mean`: `round(sum(cc) / callable_count, 2)` when `callable_count > 0`, else `None`.
- `cc_buckets`:
  - `"1_5"`: `1 <= cc <= 5`
  - `"6_10"`: `6 <= cc <= 10`
  - `"11_20"`: `11 <= cc <= 20`
  - `"21_30"`: `21 <= cc <= 30`
  - `"gt_30"`: `cc > 30`
  - Conservation invariant: `sum(cc_buckets.values()) == callable_count`.
- `top_cc_functions`: sorted ascending by tuple `(-cc, -max_nesting_depth, module, symbol, line)`, sliced to `[:5]`.
- `max_cc_owner`: equals `top_cc_functions[0]` when `callable_count > 0`, else `None`. For contexts, `complexity_max == max_cc_owner["cc"]` always holds.
- `max_nesting_owner`: dict matching the `top_cc_functions` item shape selected by minimum sort key `(-max_nesting_depth, -cc, module, symbol, line)` when `callable_count > 0`, else `None`.

## 4. Temporal Intervals Shared JSON Contract (Module / Context / Class / Function)

Record verbatim on every `Context`, `Module`, `Class`, and `Function`/`Method` payload entry:

- `birth_sha: str`, `birth_date: str`
- `age_days_at_snapshot: int | None` (computed against snapshot `commit.file_ts`, NEVER wall-clock `now`)
- `last_touch_days_at_snapshot: int | None`
- `median_days_between_changes: float | None` (`None` when `< 2` touches)
- `mean_days_between_changes: float | None` (`None` when `< 2` touches)
- `change_interval_count: int`
- `max_silence_days: int | None`
- `history_completeness: "complete" | "partial" | "unavailable"`

### 4.1 Mathematical Formulas & Determinism
Let $T = [t_0, t_1, \dots, t_{n-1}]$ be the sorted ascending Unix timestamps (in seconds) of all distinct ancestor commits touching the entity up to and including the snapshot commit timestamp $t_{\text{snap}} = \text{commit.file\_ts}$.
- `birth_sha` and `birth_date`: SHA and ISO-8601 UTC date (`YYYY-MM-DD`) of the earliest touch commit $t_0$ (tie-break by ascending `commit_index`, then `short_sha`). Empty string `""` when $n = 0$.
- `age_days_at_snapshot`: `max(0, (t_snap - t_0) // 86400)` when $n \ge 1$ and $t_{\text{snap}}$ is valid, else `None`.
- `last_touch_days_at_snapshot`: `max(0, (t_snap - t_{n-1}) // 86400)` when $n \ge 1$ and $t_{\text{snap}}$ is valid, else `None`.
- Consecutive inter-change intervals in days (for $n \ge 2$):
  $$d_i = \max(0.0, (t_i - t_{i-1}) / 86400.0) \quad \text{for } i = 1, \dots, n-1$$
  In plain language: each interval measures the elapsed days between two consecutive commits that modified the entity.
- `change_interval_count`: `max(0, n - 1)`.
- `median_days_between_changes`: `round(statistics.median(d), 2)` when $n \ge 2$, else `None`.
- `mean_days_between_changes`: `round(sum(d) / len(d), 2)` when $n \ge 2$, else `None`.
- `max_silence_days`: `int(max(d))` (or floor/max integer gap between consecutive touches) when $n \ge 2$, else `None`.
- `history_completeness`:
  - `"complete"`: full DAG backfill finished for the active branch (`provisional_metrics == False` and touch metadata available).
  - `"partial"`: snapshot computed while progressive ingestion/backfill is incomplete (`provisional_metrics == True`) or shallow history is detected.
  - `"unavailable"`: no touch history metadata is available (`n == 0` with no history graph).

## 5. Collision-Free Fan & Declared Instability Shared JSON Contract (Context / Module / Class / Function)

Record verbatim on every `Context`, `Module`, `Class`, and `Function`/`Method` payload entry:

- `fan_in_direct: int`, `fan_in_transitive: int`, `fan_out_direct: int`, `fan_out_transitive: int`
- `instability: float | None` (`fan_out_direct / (fan_in_direct + fan_out_direct)` or `None` when denominator is 0; NEVER labeled quality)

### 5.1 Scoping & Graph Rules
- Edge direction convention (`ADR-0025`): `A -> B` means "`A` depends on `B`".
  - `fan_out_direct(v)`: count of distinct nodes `u != v` with direct edge `v -> u` (`Dependencies (↓)`).
  - `fan_in_direct(v)`: count of distinct nodes `u != v` with direct edge `u -> v` (`Dependents (↑)`).
  - `fan_out_transitive(v)`: count of distinct nodes `u != v` reachable from `v` following forward edges `->` (`fan_out_transitive >= fan_out_direct`).
  - `fan_in_transitive(v)`: count of distinct nodes `u != v` reachable from `v` following reverse edges `<-` (`fan_in_transitive >= fan_in_direct`).
- Canonical collision-free node keys:
  - `Context`: `ctx:<context_name>`
  - `Module`: `mod:<module_name>`
  - `Class`: `cls:<module_name>::<class_name>`
  - `Function`/`Method`: `fn:<module_name>::<qualified_name>`
- Cycles MUST terminate cleanly via BFS/DFS visited sets; a node never counts itself in its own direct or transitive fan.
- `instability`: `round(fan_out_direct / (fan_in_direct + fan_out_direct), 4)` when `fan_in_direct + fan_out_direct > 0`, else `None`.
- Terminology rule: `instability` is a neutral structural ratio describing change-propagation direction; UI labels, tooltips, and docs MUST NEVER characterize it as quality, health, or correctness.

## 6. Z2 Class Cohesion Shared JSON Contract (`class["cohesion"]`)

Record verbatim on every class payload entry at Z2:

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

### 6.1 Non-Applicable Guard Precedence (Deterministic Order)
Evaluate guards in strict order; first matching guard wins and sets `component_count = None`, `largest_component_size = None`, `components = []`:
1. `na_stub_or_generated`: owning module is `is_stub` or `is_generated`.
2. `na_dataclass`: `cls.is_dataclass` is `True`.
3. `na_protocol_or_abc`: `cls.is_protocol` is `True` or class inherits from `ABC` / `ABCMeta`.
4. `na_enum`: `cls.is_enum` is `True`.
5. `na_insufficient_methods`: fewer than 2 eligible instance methods remain after excluding `@staticmethod`, `@classmethod`, `@property`, and dunder methods other than `__init__`.

### 6.2 Connected Component Algorithm
- For each eligible instance method $m$, collect the set $A(m)$ of instance attributes accessed via `self.<attr>` (reads, writes, or deletes) excluding calls to other `self.<method>(...)`.
- Track `methods_counted = len(eligible_methods)`, `attributes_counted = len(union of all A(m))`, and `methods_without_attributes = count of m where A(m) is empty`.
- Build an undirected graph over eligible methods where edge $(m_1, m_2)$ exists if and only if $A(m_1) \cap A(m_2) \neq \emptyset$.
- Extract connected components deterministically:
  - Sort method names ascending within each component.
  - Sort `shared_attributes` ascending (union of attributes accessed by methods in that component).
  - Sort `components` ascending by `(-len(methods), methods[0])`.
- Set `component_count = len(components)` and `largest_component_size = max(len(c["methods"]) for c in components)`.
- If any eligible method accesses `self` dynamically via `getattr(self, ...)`, `setattr(self, ...)`, or `delattr(self, ...)` with a non-constant attribute name, set `status = "partial_dynamic"` while still reporting observed static components. Otherwise set `status = "measured"`.

## 7. Acceptance Criteria Matrix (Doc 03 §7)

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | `max_nesting_depth` accurately counts nested `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `AsyncWith`, `Match`, treats `elif` chains at sibling depth, and excludes nested `def`/`class` bodies. | Unit test in `code_analysis` |
| `AC-02` | Function/method payload emits `max_nesting_depth`, physical `loc` (`end_lineno - lineno + 1`), `churn`, `last_touch_sha`, `last_touch_date`, `calls_resolved` (`project`, `external`, `builtin`, `dynamic`), `call_occurrences`, `distinct_call_targets`, and `fan_in_callers`. | Unit + contract test |
| `AC-03` | Module and context payloads emit `cc_mean` (`None` when `callable_count == 0`), `cc_buckets` summing to `callable_count`, `callable_count`, deterministic top-5 `top_cc_functions` sorted by `(-cc, -max_nesting_depth, module, symbol, line)`, enriched `max_cc_owner`, and `max_nesting_owner`. | Unit + contract test |
| `AC-04` | Context `complexity_max == max_cc_owner["cc"]` holds whenever `callable_count > 0`, and both `max_cc_owner` and `max_nesting_owner` include `end_line`, `max_nesting_depth`, `loc`, `churn`, `last_touch_date`. | Unit + synthesis test |
| `AC-05` | Temporal metrics (`birth_sha`, `birth_date`, `age_days_at_snapshot`, `last_touch_days_at_snapshot`, `median_days_between_changes`, `mean_days_between_changes`, `change_interval_count`, `max_silence_days`, `history_completeness`) are anchored strictly to snapshot `commit.file_ts` (never wall-clock `now`) and deterministic across re-runs. | Unit + time-invariance test |
| `AC-06` | Entities with `< 2` touches emit `median_days_between_changes = None`, `mean_days_between_changes = None`, `max_silence_days = None`, and `change_interval_count = 0`; merge-aware cumulative state unions parent touch metadata without double counting and preserves `previous_path` renames. | Unit + merge-graph test |
| `AC-07` | Collision-free fan metrics (`fan_in_direct`, `fan_in_transitive`, `fan_out_direct`, `fan_out_transitive`) scope entities uniquely across `Context`, `Module`, `Class`, and `Function` so homonymous symbols never collide, terminate safely on cycles, and exclude self from counts. | Unit + collision/cycle test |
| `AC-08` | `instability` equals `fan_out_direct / (fan_in_direct + fan_out_direct)` when denominator `> 0`, equals `None` when denominator `== 0`, and is never labeled as quality in backend metadata or UI copy. | Unit + UI contract test |
| `AC-09` | Z2 `class["cohesion"]` returns exact connected components and attribute sets for eligible classes (`status: "measured"`), flags dynamic `self` reflection as `"partial_dynamic"`, and enforces deterministic `na_*` precedence (`na_stub_or_generated`, `na_dataclass`, `na_protocol_or_abc`, `na_enum`, `na_insufficient_methods`) with `component_count = None`. | Unit + fixture test |
| `AC-10` | Cockpit Inspector and tables render enriched complexity owner, `cc_buckets`, temporal intervals, fan/instability, and Z2 cohesion via safe pure DOM (`textContent`, zero `innerHTML`) with explicit absence labels (`N/A` / `Unavailable`) distinct from `0`. | Publishing DOM test |

## 8. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] `AC-01` through `AC-10` fail against baseline commit `59ba653`: `max_nesting_depth`, `calls_resolved`, `cc_mean`, `cc_buckets`, `top_cc_functions`, `max_nesting_owner`, temporal interval fields, transitive fan, `instability`, and `class["cohesion"]` are not yet implemented.
- **Out of Scope**:
  - Tree-sitter parity for Z2 Python `self.<attr>` cohesion (non-Python classes emit `na_insufficient_methods` or remain unmeasured unless extracted cleanly in a future wave).
  - Historical wall-clock SLA dashboards, developer rankings, or quality grading derived from `instability`.
