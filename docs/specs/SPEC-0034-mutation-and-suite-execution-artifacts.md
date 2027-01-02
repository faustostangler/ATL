# SPEC-0034: Mutation Adequacy Artifacts, Suite Execution Artifacts, and Source Preview Line Markers

**Linked ADR:** [ADR-0034](../adr/ADR-0034-mutation-and-suite-execution-artifacts.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Contexts:** `atlas_synthesis`, `publishing`

## 1. Overview & Objectives

This specification defines the executable contracts, artifact parsing rules, strict `not_measured` absence semantics, commit-ancestry freshness state machine, Source Preview line marker contract, clickable survivor navigation behavior, and acceptance criteria (`AC-01` through `AC-12`, covering Doc 04 §§7–9) for **Wave 37 (P1: Mutation & Suite Execution Artifacts + Source Preview Markers)** implementing [ADR-0034](../adr/ADR-0034-mutation-and-suite-execution-artifacts.md).

### Exit Criteria
1. Every module and context payload emits `mutation_adequacy` conforming verbatim to Section 2.1.
2. Every top-level commit payload emits `commit["suite_execution"]` conforming verbatim to Section 2.2.
3. Missing artifacts emit strict `status = "not_measured"`, `freshness = "none"`, and `None` for core counts without zero-coercion.
4. Commit freshness resolves strictly via git ancestry (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`) reusing `resolve_branch_freshness` semantics.
5. Source Preview (`renderSourcePreview`) annotates lines matching surviving mutants and uncovered branches using safe pure-DOM construction (`textContent`, zero `innerHTML`).
6. Clicking a surviving mutant row jumps directly to its `file:line` inside Source Preview, highlights the target line, and exposes safe `Copy path` / `Open in Editor` actions.
7. All acceptance criteria (`AC-01` through `AC-12`) pass automated verification with baseline non-vacuity verified against commit `a2de559`.

## 2. Exact Shared JSON Contracts

### 2.1 Per-Module & Per-Context `mutation_adequacy`
Record verbatim on every `module` and `context` payload entry:

```json
{
  "status": "measured | not_measured | stale | partial",
  "killed": "int | None",
  "generated": "int | None",
  "survived": "int | None",
  "equivalent_or_ignored": "int",
  "timeout_or_error": "int",
  "uncovered_mutants": "int",
  "freshness": "same_commit | ancestor | divergent | unknown | none",
  "artifact_tool": "str",
  "artifact_version": "str",
  "artifact_commit": "str",
  "artifact_date": "str",
  "scope_files_included": "int",
  "scope_files_total": "int",
  "survivors": [{"id": "str", "file": "str", "line": "int", "operator": "str", "symbol": "str", "module": "str", "diff_hint": "str"}]
}
```

### 2.2 Top-Level `commit["suite_execution"]`
Record verbatim on every emitted `commit` payload:

```json
{
  "status": "measured | not_measured | stale | partial",
  "total": "int | None",
  "passed": "int | None",
  "failed": "int | None",
  "skipped": "int | None",
  "collection_errors": "int | None",
  "duration_seconds": "float | None",
  "freshness": "same_commit | ancestor | divergent | unknown | none",
  "artifact_commit": "str",
  "artifact_branch": "str",
  "artifact_date": "str",
  "artifact_origin": "str",
  "command": "str",
  "slowest_tests": [{"name": "str", "file": "str", "duration_seconds": "float", "outcome": "str"}],
  "flaky_tests": [{"name": "str", "divergent_runs": "int", "window_runs": "int", "window_label": "str"}],
  "skipped_with_reason": [{"name": "str", "reason": "str"}]
}
```

## 3. Shared Commit Freshness State Machine

Both `mutation_adequacy.freshness` and `commit["suite_execution"].freshness` obey the exact closed five-state git-ancestry state machine established in `ADR-0033`:

| `freshness` | Condition | Resulting `status` |
| :--- | :--- | :--- |
| `none` | No artifact file supplied or artifact failed to parse cleanly. | `not_measured` (core numeric totals MUST be `None`) |
| `unknown` | Artifact parsed, but `artifact_commit` is empty (`""`) or absent from commit metadata. | `stale` (artifact counts preserved alongside provenance) |
| `same_commit` | `artifact_commit` matches active snapshot `commit.sha` (full SHA or unambiguous prefix). | `measured` when complete; `partial` when scope/fields incomplete (see §§4–5) |
| `ancestor` | `artifact_commit` is a strict ancestor of active snapshot `commit.sha` in the Commit DAG. | `stale` |
| `divergent` | `artifact_commit` is neither equal to nor an ancestor of active snapshot `commit.sha`. | `stale` |

Wall-clock file timestamps (`mtime`) MUST NOT override commit-ancestry mismatches.

## 4. Doc 04 §7: Mutation Adequacy Artifacts (`mutation_adequacy`)

### 4.1 Supported Artifact Formats
`src/atl/atlas_synthesis/domain/mutation_artifacts.py` parses pre-generated artifacts offline (zero subprocess execution):
- **Normalized ATL mutation JSON**: schema carrying optional `tool`, `version`, `commit`, `date`, `scope_files`, and `mutants[]` entries (`id`, `file`, `line`, `operator`, `symbol`, `module`, `status`, `diff_hint`).
- **`mutmut` JSON export**: maps `killed`, `survived`, `suspicious`/`timeout`, `skipped`/`equivalent`, and `not_checked`/`uncovered` entries to canonical counters and `survivors`.
- **Stryker JSON report**: maps `Killed`, `Survived`, `Timeout`/`RuntimeError`, `Ignored`, and `NoCoverage` statuses per file and location.
- **`cargo-mutants` `outcomes.json`**: maps `Caught`, `Missed`, `Timeout`, and `Unviable` outcomes into canonical counters and `survivors`.

### 4.2 Status & Absence Rules (Strict `not_measured`)
- **No artifact supplied**: emit `status = "not_measured"`, `freshness = "none"`, `killed = None`, `generated = None`, `survived = None`, `equivalent_or_ignored = 0`, `timeout_or_error = 0`, `uncovered_mutants = 0`, `artifact_tool = ""`, `artifact_version = ""`, `artifact_commit = ""`, `artifact_date = ""`, `scope_files_included = 0`, `scope_files_total = len(scope_files)`, `survivors = []`.
- **Artifact supplied, `freshness in ("ancestor", "divergent", "unknown")`**: emit `status = "stale"` while preserving parsed counts and provenance fields.
- **Artifact supplied, `freshness == "same_commit"`**:
  - Emit `status = "measured"` when `scope_files_total > 0` and `scope_files_included >= scope_files_total` (or module file is included in artifact scope).
  - Emit `status = "partial"` when `0 < scope_files_included < scope_files_total` (only a subset of eligible files was mutated).
  - Emit `status = "not_measured"` for an individual module whose file was absent from the artifact while other modules were mutated.

### 4.3 Counter Consistency Invariant
Whenever `status != "not_measured"` and `generated is not None`:
- `killed >= 0`, `survived >= 0`, `equivalent_or_ignored >= 0`, `timeout_or_error >= 0`, `uncovered_mutants >= 0`.
- `killed + survived <= generated` (equality holds when ignored, timeout, and uncovered mutants are excluded from the denominator; otherwise `killed + survived + equivalent_or_ignored + timeout_or_error + uncovered_mutants == generated`).
- `len(survivors) == survived` (unless explicitly capped for oversized artifacts, never silently diverging without matching `survived`).

### 4.4 Survivors Sort Order & Context Roll-Up
- Each entry in `survivors` conforms to `{"id": str, "file": str, "line": int, "operator": str, "symbol": str, "module": str, "diff_hint": str}` with POSIX repo-relative `file`.
- Sort `survivors` deterministically by `(file, line, symbol, operator, id)`.
- **Context roll-up (`Z0`)**: aggregate across member modules:
  - Sum `scope_files_included` and `scope_files_total`.
  - Sum `killed`, `generated`, `survived` only across measured/stale/partial members (if zero members carry an artifact, keep `None` and emit `status = "not_measured"`, `freshness = "none"`).
  - Sum `equivalent_or_ignored`, `timeout_or_error`, `uncovered_mutants`.
  - Concatenate and re-sort `survivors` by `(file, line, symbol, operator, id)`.
  - Worst-case freshness precedence: `none` < `unknown` < `divergent` < `ancestor` < `same_commit`. If any member with an artifact is `stale`, context `status` becomes `"stale"`; else if `0 < scope_files_included < scope_files_total`, context `status` becomes `"partial"`; else `"measured"`.

## 5. Doc 04 §8: Suite Execution Artifacts (`commit["suite_execution"]`)

### 5.1 Supported Artifact Formats
`src/atl/atlas_synthesis/domain/suite_execution.py` parses pre-generated artifacts offline:
- **JUnit XML** (rejecting `<!DOCTYPE` and `<!ENTITY` declarations to block XXE): extracts `<testsuite>`/`<testcase>` counts (`tests`, `failures`, `errors`, `skipped`, `time`), `<skipped message="...">` reasons, per-test durations, and optional `<properties>` metadata (`git_commit`, `git_branch`, `origin`, `command`, `timestamp`).
- **`pytest-json-report` / normalized suite JSON**: extracts `summary` (`total`, `passed`, `failed`, `skipped`, `error`/`collected`), `duration`, `tests[]` (`nodeid`, `lineno`, `call.duration`, `outcome`, `call.longrepr` or skip reason), and optional metadata (`commit`, `branch`, `date`, `origin`, `command`, `flaky_tests`).

### 5.2 Status & Absence Rules (Strict `not_measured`)
- **No artifact supplied**: emit `status = "not_measured"`, `freshness = "none"`, `total = None`, `passed = None`, `failed = None`, `skipped = None`, `collection_errors = None`, `duration_seconds = None`, empty strings for `artifact_commit`, `artifact_branch`, `artifact_date`, `artifact_origin`, `command`, and empty lists for `slowest_tests`, `flaky_tests`, `skipped_with_reason`.
- **Artifact supplied, `freshness in ("ancestor", "divergent", "unknown")`**: emit `status = "stale"` preserving parsed counts and provenance.
- **Artifact supplied, `freshness == "same_commit"`**:
  - Emit `status = "measured"` when `total`, `passed`, `failed`, `skipped`, and `collection_errors` are all parsed cleanly.
  - Emit `status = "partial"` when only a subset of required outcome fields is present in the artifact (missing fields remain `None`).

### 5.3 Derived Lists & Suite Flakiness Window
- **`slowest_tests`**: sorted deterministically by `(-duration_seconds, name, file)`, capped at top 25 entries (`MAX_SLOWEST_TESTS = 25`), each carrying `{"name": str, "file": str, "duration_seconds": float, "outcome": str}`.
- **`flaky_tests`**: populated strictly from multi-run execution data or explicit artifact flakiness records inside a bounded **Suite Flakiness Window**, each carrying `{"name": str, "divergent_runs": int, "window_runs": int, "window_label": str}`. Sorted deterministically by `(-divergent_runs, name)`. Always invariant: `1 <= divergent_runs <= window_runs` and `window_runs >= 2`. Single-run artifacts emit `flaky_tests = []`.
- **`skipped_with_reason`**: sorted deterministically by `(name, reason)`, capped at 50 entries (`MAX_SKIPPED_REASONS = 50`), each carrying `{"name": str, "reason": str}`. Missing skip reason normalizes to `""`.

## 6. Doc 04 §9: Source Preview Line Markers & Clickable Survivors

### 6.1 Line Marker Contract (`renderSourcePreview`)
Extend `renderSourcePreview(parent, modObj, repoPath)` in `src/atl/publishing/infrastructure/web_assets/atlas.js` and styles in `src/atl/publishing/infrastructure/web_assets/atlas.css` using pure DOM creation (`el(...)`, `textContent`, zero `innerHTML`):
- Build line-indexed lookup maps from:
  1. `modObj.mutation_adequacy.survivors` (matching `file === repoPath` or module-local survivor line numbers).
  2. `modObj.test_adequacy.branch_coverage.uncovered_branches` (matching `file === repoPath`).
- On each rendered `.source-preview-line` element for 1-based line `L`:
  - Assign `data-line="<L>"` so jump-to-line selectors can target `[data-line="<L>"]`.
  - If one or more surviving mutants map to line `L`: add CSS class `is-surviving-mutant`, set `data-mutant-count="<count>"`, and append an accessible inline marker badge (`<span class="source-preview-marker source-preview-marker-mutant">`) displaying count/operator tooltip via `title` and `aria-label` (e.g., `"Surviving mutant: <operator> (<diff_hint>)"`).
  - If one or more uncovered branches map to line `L`: add CSS class `is-uncovered-branch`, set `data-uncovered-branch="true"`, and append an accessible inline marker badge (`<span class="source-preview-marker source-preview-marker-branch">`) summarizing condition coverage.
  - Lines with both markers display both badges simultaneously without suppressing either.

### 6.2 Clickable Survivors & Jump-to-Line Navigation
- Render each survivor in `modObj.mutation_adequacy.survivors` (Inspector Test Adequacy / Mutation section) as an interactive `<button type="button" class="survivor-row-btn">` carrying `data-survivor-file`, `data-survivor-line`, `data-survivor-id`, operator badge, symbol, `file:line`, and `diff_hint` text (`textContent` only).
- Clicking a survivor button:
  1. Selects/navigates to the owning module if not already focused in the Inspector.
  2. Locates `.source-preview-line[data-line="<L>"]` inside the Source Preview container.
  3. Applies transient focus/highlight class `.is-marker-focused`, scrolls the line into view (`scrollIntoView({ block: "center" })`), and sets focus/accessibility announcement via `#live-status`.
  4. When line `L` exceeds the truncated preview length, shows an explicit notice (`"Line L is outside the preview window"`) paired with safe `Copy path` (`<file>:<line>`) and `Open in Editor` link if configured.

### 6.3 Suite Execution UI Surface
- Display a dedicated Suite Execution summary card/section disclosing `status` badge, `freshness` badge, `total / passed / failed / skipped / collection_errors`, `duration_seconds`, `artifact_commit`, `artifact_branch`, `artifact_origin`, and `command`.
- When `status === "not_measured"`, render an explicit absence notice (`"Suite execution not measured (no artifact supplied)"`) rather than zeroes.
- Render compact tables/lists for `slowest_tests`, `flaky_tests` (showing `<divergent_runs>/<window_runs> (<window_label>)`), and `skipped_with_reason`.

## 7. Acceptance Criteria Matrix (Doc 04 §§7–9)

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Every module and context emits `mutation_adequacy` matching Section 2.1 verbatim; absent artifacts emit `status = "not_measured"`, `freshness = "none"`, and `killed = generated = survived = None`. | Unit + contract test |
| `AC-02` | `mutation_artifacts.py` parses normalized mutation JSON, `mutmut`, Stryker, and `cargo-mutants` reports offline with zero subprocess execution and maintains counter consistency (`killed + survived <= generated`). | Unit + parser test |
| `AC-03` | Mutation `freshness` resolves strictly via git ancestry (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`); `ancestor`, `divergent`, or `unknown` sets `status = "stale"`; partial file scope sets `status = "partial"`. | Unit + DAG ancestry test |
| `AC-04` | Context `mutation_adequacy` aggregates counts, `scope_files_included/total`, and sorted `survivors` deterministically with worst-case freshness propagation and stays `not_measured` when zero members carry artifacts. | Unit + roll-up test |
| `AC-05` | Top-level `commit["suite_execution"]` matches Section 2.2 verbatim; absent artifacts emit `status = "not_measured"`, `freshness = "none"`, and `None` for `total`, `passed`, `failed`, `skipped`, `collection_errors`, `duration_seconds`. | Unit + contract test |
| `AC-06` | `suite_execution.py` parses JUnit XML (rejecting `<!DOCTYPE` and `<!ENTITY` payloads) and pytest/normalized JSON reports offline with commit-ancestry freshness checks. | Unit + XXE security test |
| `AC-07` | `slowest_tests` sorts by `(-duration_seconds, name, file)` (max 25) and `skipped_with_reason` sorts by `(name, reason)` (max 50) deterministically. | Unit + determinism test |
| `AC-08` | `flaky_tests` enforces `1 <= divergent_runs <= window_runs` with `window_runs >= 2` and non-empty `window_label`, sorted by `(-divergent_runs, name)`; single-run artifacts yield `flaky_tests == []`. | Unit + invariant test |
| `AC-09` | `renderSourcePreview` marks `.source-preview-line` rows with `data-line`, `.is-surviving-mutant` / `data-mutant-count`, and `.is-uncovered-branch` / `data-uncovered-branch="true"` without suppressing co-occurring markers. | Publishing DOM test |
| `AC-10` | Survivor rows render as clickable `<button>` elements displaying `id`, `operator`, `symbol`, `file:line`, and `diff_hint`; clicking scrolls and highlights matching `.source-preview-line[data-line]` or announces out-of-window line with `Copy path` / `Open in Editor`. | Publishing DOM interaction test |
| `AC-11` | Suite Execution UI renders status/freshness badges, explicit `not_measured` notice when absent, counts/duration/provenance, `slowest_tests`, `flaky_tests` with window label, and `skipped_with_reason` using pure DOM (`textContent`, zero `innerHTML`). | Publishing DOM + XSS test |
| `AC-12` | Repeated synthesis on the same commit and artifacts produces byte-identical `mutation_adequacy` and `commit["suite_execution"]` payloads. | Reproducibility test |

## 8. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] `AC-01` through `AC-12` fail against baseline commit `a2de559`: `mutation_artifacts.py`, `suite_execution.py`, `mutation_adequacy`, `commit["suite_execution"]`, and Source Preview surviving-mutant/uncovered-branch line markers do not yet exist.
- **Out of Scope**:
  - Executing mutation runners or test suites (`mutmut`, `pytest`, `stryker`, `cargo-mutants`) during ATL synthesis.
  - Generating synthetic or estimated mutation scores when no artifact exists.
  - Composite quality grades combining coverage, mutation, and suite execution into a single opaque score.
