# SPEC-0005: Temporal Atlas Schema v1.1 and Branch Isolation

**Linked ADR:** [ADR-0005](../adr/ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** atlas_synthesis

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 4 of ATL (Code Atlas), implementing the `atlas_synthesis` bounded context decided in [ADR-0005](../adr/ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md):

1. Domain errors in `src/atl/atlas_synthesis/domain/errors.py`.
2. Branch-isolated cumulative metrics, docstring coverage, commit categorization, and brand mark derivation in `src/atl/atlas_synthesis/domain/metrics.py`.
3. Architectural edge graph builder and bounded source snippet slicer in `src/atl/atlas_synthesis/domain/graph_builder.py`.
4. Pure `schema_version: "1.1"` payload builder in `src/atl/atlas_synthesis/domain/payload_builder.py`.
5. `SourceReaderPort` and `AtlasPayloadStorePort` protocols in `src/atl/atlas_synthesis/application/ports.py`.
6. Memoized `SynthesizeAtlasUseCase` in `src/atl/atlas_synthesis/application/use_cases.py`.
7. Deterministic UTF-8 `JsonAtlasWriter` in `src/atl/atlas_synthesis/infrastructure/json_writer.py`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Error Algebra (`src/atl/atlas_synthesis/domain/errors.py`)**:
  - `AtlasSynthesisError(Exception)`: base exception for `atlas_synthesis`.
  - `EmptyHistoryError(AtlasSynthesisError)`: raised if callers explicitly require non-empty history and supply none.
  - `SnapshotMismatchError(AtlasSynthesisError)`: raised when `len(commits)`, `len(snapshots)`, and `len(deltas_list)` are not equal.
- **Metrics (`src/atl/atlas_synthesis/domain/metrics.py`)**:
  - `CumulativeState`: clonable accumulator tracking `path_to_context`, `mod_churn`, `ctx_churn`, `cls_churn`, `mod_refs`, and `ctx_refs` with `.empty()` and `.copy()` producing independent deep copies of internal dicts/sets.
  - `update_cumulative_metrics(state, commit, snapshot, deltas) -> CumulativeState`: applies commit file changes, refs, and symbol deltas into `state` and returns it.
  - `compute_docstring_coverage(module: ModuleSnapshot) -> float`: fraction of documented classes, methods, and functions rounded to 3 decimals; returns `1.0` for empty modules with a module docstring summary and `0.0` for undocumented empty stubs.
  - `classify_commit_category(sha: str, subject: str) -> str`: returns `"worktree"` for `WORKTREE_REV`, else Conventional Commit prefix (`"feat"`, `"docs"`, `"test"`, `"chore"`, `"refactor"`, `"fix"`), else `"other"`.
  - `derive_brand_mark(repo_name: str) -> str`: derives a clean 2–4 character uppercase mark (for example `"ATL"` for `"atl"`, `"CA"` for `"code-atlas"`).
- **Graph Builder (`src/atl/atlas_synthesis/domain/graph_builder.py`)**:
  - `build_edges(snapshot: RepoSnapshot) -> dict[str, list[dict[str, str]]]`: produces sorted, deduplicated lists under exact keys `context_deps`, `module_deps`, `class_relations`, `call_edges`, and `raise_edges` using `ctx:`, `mod:`, `cls:`, `fn:`, and `exc:` prefixes.
  - `slice_snippet(source: str | None, lineno: int, end_lineno: int, decorator_count: int, max_lines: int = 45) -> str`: slices inclusive decorator-to-end lines; returns `""` when `source is None`; truncates beyond `max_lines` with trailing `# ... (truncated)`.
- **Payload Builder (`src/atl/atlas_synthesis/domain/payload_builder.py`)**:
  - `build_atlas_payload(commits, snapshots, deltas_list, external_lineage=None, *, branches=None, default_branch=None, repo_name="ATL", brand_mark=None, repo_root="", root_pkg="atl", zone_policy=None, source_lookup=None, generated_at=None) -> dict[str, Any]`.
  - Uses exact enriched Wave 1/3 contract fields: `ModuleSnapshot.module`, `.path`, `.re_exports`, `.context`, `.layer`, `.loc`, `.internal_imports`, `.external_imports`; converts `DocInfo` tuple pairs via `dict(...)` when serializing JSON; reads `FieldInfo.type_annotation`, `.description`, `.lineno`; reads `RepoSnapshot.modules`, `.test_modules`; reads `CommitRecord.changed_files` and `.parents`.
  - Top-level keys: `schema_version` (`"1.1"`), `repo_name`, `brand_mark`, `root_pkg`, `repo_root`, `generated_at`, `head_sha`, `default_branch`, `branches`, `commits`, `lineage`.
  - Each commit entry includes `parent`, `parents` (list of strings), `branches`, `category`, `edges`, modules/classes/callables with snippets, metrics, and deltas.
  - Raises `SnapshotMismatchError` if `commits`, `snapshots`, and `deltas_list` lengths differ.
  - Attaches synthetic `WORKTREE` entry strictly to the active (`is_current`) branch tip (or default branch when branch metadata is absent).
- **Application Ports (`src/atl/atlas_synthesis/application/ports.py`)**:
  - `SourceReaderPort(Protocol)`: `read_file_at_rev(self, rev: str, repo_path: str) -> str | None`.
  - `AtlasPayloadStorePort(Protocol)`: `write_payload(self, payload: dict[str, Any], out_path: Path) -> Path`.
- **Application Use Case (`src/atl/atlas_synthesis/application/use_cases.py`)**:
  - `SynthesizeAtlasUseCase(source_reader: SourceReaderPort, store: AtlasPayloadStorePort | None = None)`.
  - Memoizes `(rev, repo_path)` reads so every pair is fetched from `source_reader` at most once per `execute(...)` call.
  - Optionally persists the payload through `store.write_payload(payload, out_path)` when both `store` and `out_path` are provided.
- **Infrastructure Adapter (`src/atl/atlas_synthesis/infrastructure/json_writer.py`)**:
  - `JsonAtlasWriter` implements `AtlasPayloadStorePort`, creates parent directories, and writes deterministic UTF-8 JSON with `indent=2`, `ensure_ascii=False`, and trailing newline.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+ contracts, aligned lists, optional `ZonePolicy`).
  - [x] Every postcondition can fail on a buggy implementation (shared mutable state leaks across branches; missing memoization re-reads files; wrong edge key/prefix breaks Cockpit; missing `SnapshotMismatchError` allows misaligned zip; `brand_mark` outside 2–4 uppercase chars).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/atlas_synthesis/` tests `metrics`, `graph_builder`, and `payload_builder` with zero mocks.
- **State-Based Unit**: Tests `CumulativeState` sibling-branch isolation, `WORKTREE` active-branch attachment, and `SynthesizeAtlasUseCase` memoized single-read guarantee.
- **Property-Based (`Hypothesis`)**: Tests `compute_docstring_coverage` bounds `[0.0, 1.0]`, `slice_snippet` line cap, and `derive_brand_mark` uppercase bounds across generated inputs.
- **Mutation Testing (`mutmut`)**: Zero real surviving mutants across `src/atl/atlas_synthesis/domain` and `src/atl/atlas_synthesis/application`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: Sibling branches stay strictly isolated in cumulative metrics
- **Given**: A root commit `R` with two diverging sibling commits `A` (branch `feat-a`, modifying `a.py` with `ADR-0001`) and `B` (branch `feat-b`, modifying `b.py` with `ADR-0002`).
- **When**: `build_atlas_payload` walks `[R, A, B]`.
- **Then**: Commit `B`'s cumulative churn and ADR refs include `R` and `B` only, with zero leakage from `A`.

### Scenario 2: `SynthesizeAtlasUseCase` reads each `(rev, repo_path)` pair at most once
- **Given**: A module with multiple functions and methods at revision `rev` backed by a counting `SourceReaderPort`.
- **When**: `SynthesizeAtlasUseCase.execute(...)` synthesizes the payload.
- **Then**: `source_reader.read_file_at_rev` is invoked exactly once for `(rev, repo_path)`.

### Scenario 3: `build_atlas_payload` emits `schema_version: "1.1"` with additive metadata
- **Given**: Aligned `commits`, `snapshots`, `deltas_list`, and optional `branches`.
- **When**: `build_atlas_payload(...)` runs.
- **Then**: Returned dict includes `schema_version == "1.1"`, `repo_name`, `brand_mark`, `root_pkg`, `repo_root`, `generated_at`, `head_sha`, `default_branch`, `branches`, `commits` (each with `parents` list), and `lineage`.

### Scenario 4: `WORKTREE` attaches strictly to the active branch
- **Given**: Branches `main` (`is_default=True, is_current=False`) and `feat` (`is_default=False, is_current=True`) plus a `WORKTREE` commit/snapshot.
- **When**: `build_atlas_payload(...)` builds `branches`.
- **Then**: The `WORKTREE` commit index appears in `feat.commit_indices` and does NOT appear in `main.commit_indices`.

### Scenario 5: `build_edges` produces all five sorted Cockpit edge groups
- **Given**: A `RepoSnapshot` with cross-context imports, inheritance, composition, function calls, and raised exceptions.
- **When**: `build_edges(snapshot)` runs.
- **Then**: Returns sorted deduplicated `context_deps`, `module_deps`, `class_relations`, `call_edges`, and `raise_edges` using `ctx:`, `mod:`, `cls:`, `fn:`, and `exc:` prefixes.

### Scenario 6: Misaligned inputs raise `SnapshotMismatchError`
- **Given**: `len(commits) != len(snapshots)` or `len(commits) != len(deltas_list)`.
- **When**: `build_atlas_payload(...)` is called.
- **Then**: Raises `SnapshotMismatchError`.

### Scenario 7: `JsonAtlasWriter` persists deterministic UTF-8 JSON
- **Given**: A payload dict and a nested output path whose parent directories do not exist.
- **When**: `JsonAtlasWriter().write_payload(payload, out_path)` runs.
- **Then**: Parent directories are created and `out_path` contains valid UTF-8 JSON ending with `\n` matching `payload`.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `compute_docstring_coverage(m)` | Any `ModuleSnapshot` | Value in `[0.0, 1.0]` rounded to 3 decimals |
| `slice_snippet(src, lineno, end, dec, max_lines)` | Arbitrary multiline text | Returned snippet has `<= max_lines` code lines (+ optional truncation comment) |
| `derive_brand_mark(name)` | Any non-empty repo name | Uppercase string of length `2..4` |
| `classify_commit_category(WORKTREE_REV, any)` | `sha == "WORKTREE"` | Always returns `"worktree"` |
| `build_atlas_payload` | Misaligned sequence lengths | Raises `SnapshotMismatchError` |

## 6. Resilience & Failure Mode Scenarios

- **Missing source text**: `SourceReaderPort.read_file_at_rev` returning `None` yields `""` snippet cleanly.
- **Empty repository snapshot**: Empty `modules` produces empty edge lists and valid `schema_version: "1.1"` structure.

## 7. Regression Anchors

Not applicable. Wave 4 introduces the `atlas_synthesis` bounded context for the first time.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero runtime telemetry emitted inside `atlas_synthesis` in Wave 4.
- **Security**: `JsonAtlasWriter` writes JSON only to caller-supplied `out_path` with zero `eval`/template execution.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 4. All domain and application logic is verified via static typing, `Hypothesis` properties, and `mutmut` with zero real surviving mutants.
