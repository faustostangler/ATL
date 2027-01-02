# SPEC-0035: Z4 Deterministic Python AST Data Flow, Argument Bindings, and Slice-on-Selection

**Linked ADR:** [ADR-0035](../adr/ADR-0035-z4-deterministic-python-data-flow.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Contexts:** `code_analysis`, `atlas_synthesis`, `publishing`

## 1. Overview & Objectives

This specification defines the executable contracts, static Python AST extraction rules, argument-binding semantics, explicit uncertainty states, slice-on-selection algorithm (`backward`, `forward`, `full`), `MAX_Z4_NODES = 60` display cap disclosure, ATL dogfood path validation, and all 8 acceptance criteria from Doc 05 (`AC-01` through `AC-08`) for **Wave 38 (P2: `B8` / `Z4` Deterministic Python AST Data Flow)** implementing [ADR-0035](../adr/ADR-0035-z4-deterministic-python-data-flow.md).

### Exit Criteria
1. Analyzed Python modules emit `module["data_flow"]` conforming verbatim to Section 2.
2. Every emitted commit payload carries `commit["data_flow_summary"]` conforming verbatim to Section 2.3 with `max_z4_nodes == 60`.
3. Every node, edge, and call site explicitly reports one state in `{"resolved", "ambiguous", "dynamic", "external", "unresolved"}`.
4. Z4 UI computes **Z4 Data Flow Slices** on selection (`backward`, `forward`, `full`), caps rendered nodes at `MAX_Z4_NODES = 60`, and discloses exact truncation counts (`shown / total`).
5. Zero runtime values are fabricated or displayed when no structured runtime artifact is provided.
6. The ATL dogfood path `RepoSnapshot.modules -> payload_builder -> atlas_data.json` is traceable deterministically across ATL's own Python modules.
7. All 8 acceptance criteria (`AC-01` through `AC-08`) pass automated verification with baseline non-vacuity verified against commit `7edcec4`.

## 2. Exact Shared JSON Contracts

All producers and consumers MUST conform verbatim to the schemas below:

### 2.1 Entry Record Schemas

- `ParameterInfo`:
  ```json
  {"name": "str", "kind": "pos_only|pos_or_kw|var_pos|kw_only|var_kw", "annotation": "str", "default": "str", "line": "int"}
  ```
- `ArgumentBinding`:
  ```json
  {"arg_expr": "str", "param_name": "str", "position": "int | None", "keyword": "str", "line": "int", "resolution": "bound|var_pos|var_kw|unresolved|ambiguous"}
  ```
- `CallSiteInfo`:
  ```json
  {"id": "str", "caller": "str", "callee_expr": "str", "resolved_target": "str", "resolution": "resolved|ambiguous|external|dynamic|unresolved", "candidates": "list[str]", "file": "str", "line": "int", "bindings": "list[ArgumentBinding]"}
  ```
- `AssignmentInfo`:
  ```json
  {"id": "str", "target": "str", "source_expr": "str", "transform": "str", "annotation": "str", "file": "str", "line": "int"}
  ```
- `FieldAccessInfo`:
  ```json
  {"id": "str", "object_expr": "str", "field_name": "str", "mode": "read|write|subscript_read|subscript_write", "file": "str", "line": "int"}
  ```
- `ReturnSiteInfo`:
  ```json
  {"id": "str", "expr": "str", "kind": "return|yield|await|raise", "transform": "str", "file": "str", "line": "int"}
  ```
- `DataNode`:
  ```json
  {"id": "str", "label": "str", "kind": "param|local|field|dto|call|return|dict_key|external|dynamic|unresolved|ambiguous", "symbol": "str", "module": "str", "file": "str", "line": "int", "declared_type": "str", "state": "resolved|ambiguous|dynamic|external|unresolved"}
  ```
- `DataEdge`:
  ```json
  {"id": "str", "source": "str", "target": "str", "transform": "str", "file": "str", "line": "int", "expr": "str", "state": "resolved|ambiguous|dynamic|external|unresolved"}
  ```

### 2.2 Module-Level `module["data_flow"]`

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

### 2.3 Commit-Level `commit["data_flow_summary"]`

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

## 3. Extraction Rules (Python AST, Offline, Pure Stdlib)

### 3.1 Parameters & Return Annotations
- Walk every `ast.FunctionDef` and `ast.AsyncFunctionDef` (including class methods keyed as `ClassName.method_name` so methods never collide with top-level functions).
- Map Python AST argument groups to exact `ParameterInfo.kind` values:
  - `args.posonlyargs` -> `"pos_only"`
  - `args.args` -> `"pos_or_kw"`
  - `args.vararg` -> `"var_pos"`
  - `args.kwonlyargs` -> `"kw_only"`
  - `args.kwarg` -> `"var_kw"`
- Unparse `annotation` and `default` expressions via `ast.unparse` (empty string `""` when absent) and record 1-based `line`.
- Unparse `node.returns` into `return_annotation` (`""` when absent).

### 3.2 Call Sites & Argument Bindings
- For every `ast.Call` inside a function body (excluding nested function/class definitions owned by their own entry):
  - Record `callee_expr = ast.unparse(call.func)`, `caller = fn_name`, POSIX repo-relative `file`, and 1-based `line`.
  - Resolve `callee_expr` against the repository symbol index (imports, local defs, `self.<method>`/`cls.<method>`, known module-qualified symbols):
    - Exact unique in-repo target -> `resolution = "resolved"`, `resolved_target = <qualified_name>`, `candidates = [<qualified_name>]`.
    - Multiple plausible in-repo targets -> `resolution = "ambiguous"`, `resolved_target = ""`, `candidates = sorted(<matches>)`.
    - Stdlib/third-party imported symbol -> `resolution = "external"`, `resolved_target = <external_name>`, `candidates = []`.
    - Dynamic dispatch (`getattr`, `eval`, `exec`, `globals()[...]`, subscript call, lambda/variable callable without static binding) -> `resolution = "dynamic"`, `resolved_target = ""`, `candidates = []`.
    - Unmatched symbol -> `resolution = "unresolved"`, `resolved_target = ""`, `candidates = []`.
- Bind each positional, starred (`*args`), keyword, and double-starred (`**kwargs`) argument into `ArgumentBinding`:
  - Unique resolved target with matching parameter slot -> `resolution = "bound"` with `param_name`, `position` (0-based int or `None` for keyword-only), and `keyword` (`""` for positional).
  - Starred positional expression -> `resolution = "var_pos"`.
  - Double-starred keyword expression -> `resolution = "var_kw"`.
  - Ambiguous target -> `resolution = "ambiguous"`.
  - Missing parameter match, extra argument, or unresolved/dynamic/external target -> `resolution = "unresolved"`.

### 3.3 Assignments, Field Accesses, and Return Sites
- **Assignments (`AssignmentInfo`)**: capture `ast.Assign`, `ast.AnnAssign`, `ast.AugAssign`, and `ast.NamedExpr` (`:=`). Record `target`, `source_expr`, `annotation`, deterministic `transform` label (e.g., `"assign"`, `"annotated_assign"`, `"aug_add"`, `"call_result"`, `"comprehension"`, `"dict_literal"`, `"list_literal"`, `"attribute_read"`, `"subscript_read"`), `file`, and `line`.
- **Field Access Sites (`FieldAccessInfo`)**: capture `ast.Attribute` and `ast.Subscript` nodes across loads and stores:
  - Attribute load -> `"read"`
  - Attribute store/delete -> `"write"`
  - Subscript load -> `"subscript_read"`
  - Subscript store/delete -> `"subscript_write"`
  Record `object_expr`, `field_name` (attribute name or unparsed subscript key expression), `mode`, `file`, and `line`.
- **Return Sites (`ReturnSiteInfo`)**: capture `ast.Return` (`"return"`), `ast.Yield` / `ast.YieldFrom` (`"yield"`), `ast.Await` (`"await"`), and `ast.Raise` (`"raise"`) with `expr`, `kind`, `transform`, `file`, and `line`.

### 3.4 Graph Projection (`nodes`, `edges`, `limits`) & Summary Roll-Up
- Emit typed `DataNode` entries (`param`, `local`, `field`, `dto`, `call`, `return`, `dict_key`, `external`, `dynamic`, `unresolved`, `ambiguous`) with deterministic IDs derived from `(module, fn_name, kind, symbol, line)`.
- Emit directed `DataEdge` (**Data Transformation Edge**) entries connecting:
  - `param` / `local` / `field` / `dict_key` -> `local` / `field` / `dict_key` via assignments and writes.
  - `local` / `param` / `field` -> `call` (argument bindings) and `call` -> `local` / `return` (call results).
  - `local` / `field` / `call` -> `return` (return, yield, await, raise sites).
  - When a target is `ambiguous`, `dynamic`, `external`, or `unresolved`, emit the matching node and edge state verbatim rather than dropping the edge.
- Populate `limits` with explicit strings disclosing static boundaries (for example: `"static_ast_only: runtime values not collected without structured artifact"`, `"syntax_error:<file>"`, `"dynamic_dispatch_present"`, or `"ambiguous_targets_present"`).
- Aggregate `commit["data_flow_summary"]` over all analyzed Python modules:
  - `modules_analyzed`: count of modules with `data_flow` emitted.
  - `functions_with_flow`: count of functions having at least one param, call site, assignment, field access, or return site.
  - `total_nodes`: sum of `len(module["data_flow"]["nodes"])`.
  - `total_edges`: sum of `len(module["data_flow"]["edges"])`.
  - `ambiguous_count`, `dynamic_count`, `external_count`, `unresolved_count`: exact counts of nodes/call sites in each uncertainty state (counted consistently per node state across `nodes[]`).
  - `max_z4_nodes`: constant `60`.

## 4. Slice-on-Selection & Display Cap (`MAX_Z4_NODES = 60`)

### 4.1 Slice Modes
Z4 renders strictly on entity selection (never dumping an entire module unprompted) with three user-selectable traversal directions:
- **`backward`**: BFS/DFS along incoming `DataEdge` links (`target -> source`) showing every upstream parameter, field, local, or call feeding the selected node.
- **`forward`**: BFS/DFS along outgoing `DataEdge` links (`source -> target`) showing every downstream assignment, field write, call binding, or return/yield/await/raise consuming the selected node.
- **`full`**: union of `backward` and `forward` reachable subgraphs anchored at the selected node.

### 4.2 Display Cap & Disclosure
- Constant `MAX_Z4_NODES = 60` is shared between backend summary metadata (`commit["data_flow_summary"]["max_z4_nodes"] == 60`) and UI slice rendering.
- When a computed slice contains `N <= 60` nodes, render all `N` nodes and disclose `"Showing N of N nodes (<mode> slice)"`.
- When a computed slice contains `N > 60` nodes:
  1. Prioritize the selected focus node first, then order remaining reachable nodes deterministically by `(hop_distance, state != "resolved", file, line, id)`.
  2. Render exactly the first `60` nodes and edges whose endpoints both belong to the visible set.
  3. Display an explicit non-dismissable cap banner: `"Showing 60 of N nodes (<mode> slice · capped at MAX_Z4_NODES = 60)"` along with a count of omitted nodes.

### 4.3 Explicit State Encoding & Zero Runtime Values
- Every state (`resolved`, `ambiguous`, `dynamic`, `external`, `unresolved`) uses both text badge and distinct non-color styling (border style/shape indicator) so colorblind analysts distinguish static certainty from static limits.
- Pure DOM construction (`el(...)`, `textContent`, zero `innerHTML`) renders labels, expressions, `file:line` references, and accessible twin table rows.
- Without a structured runtime artifact attached to the snapshot, Z4 MUST display a static-only notice (`"Static AST data flow only — no runtime values collected"`) and MUST NEVER render fabricated example values.

## 5. ATL Dogfood Traceability Path

When ATL analyzes itself (`Self-view`), Z4 MUST deterministically surface the real repository data-flow chain across ATL modules without hardcoding special cases:

```text
RepoSnapshot.modules  ->  payload_builder  ->  atlas_data.json
```

Specifically, selecting `build_atlas_payload` or its `RepoSnapshot` / `modules` parameter inside `src/atl/atlas_synthesis/domain/payload_builder.py` produces a navigable Z4 slice tracing:
1. Input parameter and field accesses on `RepoSnapshot` (`modules`, `commits`, `branches`).
2. Transformation assignments and helper calls inside `payload_builder.py` (including `_build_commit_entry` and `data_flow_analyzer`).
3. Output return/serialization path flowing toward `json_writer` / `atlas_data.json`.

## 6. Acceptance Criteria Matrix (Doc 05 — All 8 Criteria)

| ID | Acceptance Criterion (Doc 05) | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Python AST extraction emits `module["data_flow"]` verbatim per Section 2.2 with `ParameterInfo` (`pos_only`, `pos_or_kw`, `var_pos`, `kw_only`, `var_kw`), `CallSiteInfo`, `ArgumentBinding`, `AssignmentInfo`, `FieldAccessInfo`, `ReturnSiteInfo`, `DataNode`, `DataEdge`, and `limits`. | Unit + contract test |
| `AC-02` | Call-site argument binding maps positional, keyword, `*args` (`var_pos`), and `**kwargs` (`var_kw`) expressions deterministically to callee parameters, emitting `ambiguous` or `unresolved` when bindings cannot be uniquely established. | Unit + binding test |
| `AC-03` | Field and subscript accesses classify `read`, `write`, `subscript_read`, and `subscript_write` accurately, and return sites classify `return`, `yield`, `await`, and `raise` with exact 1-based `file:line` locations. | Unit + AST fixture test |
| `AC-04` | Every `CallSiteInfo`, `DataNode`, and `DataEdge` uses the closed five-state uncertainty model (`resolved`, `ambiguous`, `dynamic`, `external`, `unresolved`); `getattr`/dynamic calls, third-party imports, multiple candidates, and unknown targets are never silently dropped or guessed as `resolved`. | Unit + uncertainty state test |
| `AC-05` | Commit payload emits `commit["data_flow_summary"]` matching Section 2.3 verbatim with exact aggregated counts and `max_z4_nodes == 60`. | Integration + contract test |
| `AC-06` | Z4 UI performs slice-on-selection in all three modes (`backward`, `forward`, `full`), enforces `MAX_Z4_NODES = 60` deterministically by `(hop_distance, state, file, line, id)`, and discloses exact `shown / total` counts when capped. | Publishing DOM + slice logic test |
| `AC-07` | Zero runtime values are fabricated or displayed without a structured runtime artifact; UI displays an explicit static-only disclosure notice and renders all text safely via pure DOM (`textContent`, zero `innerHTML`). | Publishing DOM + XSS/truth test |
| `AC-08` | ATL dogfood synthesis on ATL's own repository traces `RepoSnapshot.modules -> payload_builder -> atlas_data.json` deterministically, and repeated runs produce byte-identical `module["data_flow"]` and `commit["data_flow_summary"]` payloads. | Dogfood + reproducibility test |

## 7. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] `AC-01` through `AC-08` fail against baseline commit `7edcec4`: `data_flow_analyzer.py`, `module["data_flow"]`, `commit["data_flow_summary"]`, `MAX_Z4_NODES = 60`, and Z4 slice-on-selection UI do not yet exist (only minified internal tokens in `vendor/elk.bundled.js` contain `Z4`).
- **Out of Scope**:
  - Executing target Python code or collecting runtime values via `sys.settrace` or profilers.
  - Full inter-procedural whole-program points-to or SMT/abstract-interpretation solving.
  - Non-Python Z4 data-flow extractors (TypeScript/Go/Rust Z4 extraction is deferred to a future wave; only `"language": "python"` is specified here).
