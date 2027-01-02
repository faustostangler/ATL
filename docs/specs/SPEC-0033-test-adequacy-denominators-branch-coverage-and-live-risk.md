# SPEC-0033: Test Adequacy by Denominators, Branch Coverage Freshness, Controlled Effect Doubles, and Live Risk Axes

**Linked ADR:** [ADR-0033](../adr/ADR-0033-test-adequacy-denominators-branch-coverage-and-live-risk.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Contexts:** `contracts`, `code_analysis`, `atlas_synthesis`, `publishing`

## 1. Overview & Objectives

This specification defines the executable contracts, denominator formulas, `static-v2` test-to-source mapping rules, git-ancestry branch coverage freshness checks, seven-state deterministic status semantics, composite-free `live_risk_rows` schema, and acceptance criteria (`AC-01` through `AC-12`, covering Doc 04 §§1–6) for **Wave 36 (P1: Test Adequacy by Denominators, Branch Coverage Freshness & Live Risk)** implementing [ADR-0033](../adr/ADR-0033-test-adequacy-denominators-branch-coverage-and-live-risk.md).

### Exit Criteria
1. Every module and context emits `test_adequacy` conforming verbatim to Section 2 (`mapping_rule_version: "static-v2"`).
2. Every sub-metric resolves cleanly into the closed seven-state taxonomy in Section 3 (`measured`, `statically_mapped`, `not_measured`, `partial`, `not_applicable`, `ambiguous_or_dynamic`, `stale`).
3. `coverage.py` parses branch totals, line totals, artifact provenance, and uncovered branch locations while verifying `freshness` strictly against git ancestry relative to the snapshot commit SHA.
4. Declared errors (`declared_errors_proven / declared_errors_total`) and side effects (`effects_proven / effects_total`, `effects_with_doubles`) reconcile deterministically against static-v2 test assertions and controlled effect doubles.
5. Top-level `commit["live_risk_rows"]` emits a deterministically sorted list of raw orthogonal risk axes with `missing_proof_reasons` and zero hidden composite score.
6. All acceptance criteria (`AC-01` through `AC-12`) pass automated verification with non-vacuous baseline failures verified against commit `ecd38bc`.

## 2. Exact Shared JSON Contracts

### 2.1 Per-Module & Per-Context `test_adequacy`
Record verbatim on every `module` and `context` payload entry:

```json
{
  "mapping_rule_version": "static-v2",
  "cc_sum": "int",
  "callable_count": "int",
  "mapped_test_cases": "int",
  "cases_per_path": "float | None",
  "high_cc_untested": [{"module": "str", "symbol": "str", "file": "str", "line": "int", "cc": "int"}],
  "public_functions_tested": "int",
  "public_functions_total": "int",
  "public_functions_missing": [{"module": "str", "symbol": "str", "file": "str", "line": "int", "cc": "int", "recent_churn_20": "int", "fan_in": "int"}],
  "public_entrypoints_tested": "int",
  "public_entrypoints_total": "int",
  "declared_errors_proven": "int",
  "declared_errors_total": "int",
  "declared_errors_missing": [{"module": "str", "symbol": "str", "error_type": "str", "file": "str", "line": "int"}],
  "effects_proven": "int",
  "effects_total": "int",
  "effects_with_doubles": "int",
  "effects_missing": [{"module": "str", "symbol": "str", "category": "str", "file": "str", "line": "int"}],
  "branch_coverage": {
    "status": "measured | not_measured | stale | partial",
    "covered": "int | None",
    "total": "int | None",
    "line_covered": "int | None",
    "line_total": "int | None",
    "freshness": "same_commit | ancestor | divergent | unknown | none",
    "artifact_commit": "str",
    "artifact_date": "str",
    "artifact_tool": "str",
    "uncovered_branches": [{"file": "str", "line": "int", "symbol": "str", "condition": "str", "cc": "int"}]
  }
}
```

### 2.2 Top-Level `commit["live_risk_rows"]`
Deterministic sorted list of `{id, kind, module, symbol, file, line, cc, max_nesting_depth, recent_churn_20, last_touch_days, fan_in_direct, fan_out_direct, errors_missing_count, effects_missing_count, branch_status, uncovered_branch_count, missing_proof_reasons: list[str]}` (NO hidden composite score!).

## 3. Seven-State Deterministic Status Taxonomy

Every adequacy check and visual badge maps strictly to one closed state:

| State | Trigger Condition | Numeric / Absence Contract |
| :--- | :--- | :--- |
| `measured` | Execution artifact parsed cleanly with branch data and `freshness == "same_commit"`. | Exact `covered`, `total`, `line_covered`, `line_total` integers. |
| `statically_mapped` | Evidence derived purely from `static-v2` AST analysis (test calls, `pytest.raises`/`assertRaises`, or controlled effect doubles). | Exact numerator and denominator counts; never labeled runtime covered. |
| `not_measured` | Denominator is positive (`> 0`), yet no coverage artifact exists (`freshness == "none"`). | `covered = None`, `total = None`, `line_covered = None`, `line_total = None`. |
| `partial` | Coverage artifact provides line metrics without branch metrics, or covers only a subset of files inside the scope, or dynamic calls prevent exhaustive static mapping. | Reports known integers where measured; missing branch totals stay `None`. |
| `not_applicable` | Denominator is `0`, or owning module is `is_stub` or `is_generated`. | Ratio is `None`; excluded from failure badges. |
| `ambiguous_or_dynamic` | Test-to-source linkage, error type, or mock/double target relies on wildcard imports, dynamic `getattr`, computed patch strings, or unresolvable runtime indirection. | Counted transparently as unverified without claiming false proof. |
| `stale` | Coverage artifact exists, yet `freshness` is `"ancestor"`, `"divergent"`, or `"unknown"` relative to the active snapshot commit SHA. | Artifact counts preserved for inspection alongside `artifact_commit` and `artifact_date`, marked visibly as stale. |

## 4. Doc 04 §§1–4: Denominators & `static-v2` Mapping Rules

### 4.1 Execution Path Denominator (Doc 04 §1)
- `cc_sum`: sum of McCabe cyclomatic complexity across all callables (functions and methods) belonging to the module or context.
- `callable_count`: total count of functions and methods belonging to the module or context.
- `mapped_test_cases`: count of distinct test cases (`test_*` functions or methods) mapped statically to this module or context under `mapping_rule_version = "static-v2"`.
- `cases_per_path`:
  $$\text{cases\_per\_path} = \frac{\text{mapped\_test\_cases}}{\text{cc\_sum}}$$
  In plain language, cases per path equals the number of statically mapped test cases divided by the sum of cyclomatic complexity across all callables in the module or context. Rounded to 4 decimal places (`round(mapped_test_cases / cc_sum, 4)`) when `cc_sum > 0`; `None` when `cc_sum == 0`.
- `high_cc_untested`: callables with cyclomatic complexity `cc >= 10` (`HIGH_CC_THRESHOLD = 10`) that have zero statically mapped test cases targeting their symbol. Sorted ascending by `(-cc, module, symbol, line)`.

### 4.2 Public Surface & Entrypoints Denominator (Doc 04 §2)
- `public_functions_total`: non-private module-level functions and public class methods (name does not start with `_`, excluding stub/generated modules). When `__all__` is explicitly declared on a module, exported public names govern eligibility.
- `public_functions_tested`: subset of `public_functions_total` matched by at least one `static-v2` test case via direct imported call or qualified symbol reference.
- `public_functions_missing`: unmatched public functions carrying `{"module", "symbol", "file", "line", "cc", "recent_churn_20", "fan_in"}`, sorted ascending by `(-recent_churn_20, -cc, -fan_in, module, symbol, line)`.
- `public_entrypoints_total`: subset of public functions, CLI commands (`@app.command`, `@click.command`), or `[project.scripts]` targets registered as externally exposed entrypoints.
- `public_entrypoints_tested`: subset of `public_entrypoints_total` matched by at least one `static-v2` test case.

### 4.3 Declared Errors Proof Denominator (Doc 04 §3)
- `declared_errors_total`: distinct `(module, symbol, error_type)` declarations extracted from explicit `raise <ErrorType>` statements or structured docstring `Raises:` entries (reusing `errors_analyzer.py` rules).
- `declared_errors_proven`: subset where a statically mapped test case covering that symbol asserts the matching `<error_type>` via `pytest.raises(<error_type>)`, `unittest.TestCase.assertRaises(<error_type>)`, or `except <error_type>:` assertion pattern.
- Wildcard or bare exception captures (`except Exception`, `pytest.raises(Exception)` when a specific subclass is declared) classify as `ambiguous_or_dynamic` and do NOT count as proven for a specific declared error type.
- `declared_errors_missing`: unverified declarations `{"module", "symbol", "error_type", "file", "line"}`, sorted ascending by `(module, symbol, error_type, line)`.

### 4.4 Side Effects & Controlled Effect Doubles Denominator (Doc 04 §4)
- `effects_total`: distinct `(module, symbol, category)` side-effect occurrences classified under `EFFECTS_TABLE_VERSION = "1.0.0"` (`read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`).
- `effects_with_doubles`: subset of `effects_total` whose mapped test case supplies a **Controlled Effect Double** targeting the effectful call or dependency (`unittest.mock.patch`, `patch.object`, `monkeypatch.setattr`, `monkeypatch.setenv`, `MagicMock`, `AsyncMock`, or explicit `Fake*`/`Stub*` argument substitution).
- `effects_proven`: subset of `effects_total` exercised by at least one mapped test case either with a controlled effect double or through an explicit isolated boundary fixture (e.g., `tmp_path` for `read`/`write`). Always invariant: `0 <= effects_with_doubles <= effects_proven <= effects_total`.
- `effects_missing`: unverified effects `{"module", "symbol", "category", "file", "line"}`, sorted ascending by `(module, symbol, category, line)`.

### 4.5 Context Roll-Up Rules
For each Bounded Context (`Z0`), aggregate deterministically across its non-stub, non-generated member modules:
- Sum `cc_sum`, `callable_count`, `public_functions_tested`, `public_functions_total`, `public_entrypoints_tested`, `public_entrypoints_total`, `declared_errors_proven`, `declared_errors_total`, `effects_proven`, `effects_total`, `effects_with_doubles`.
- `mapped_test_cases`: distinct union count of mapped test cases across member modules (avoiding double-counting a single test case that exercises two modules in the same context).
- Recompute `cases_per_path = round(mapped_test_cases / cc_sum, 4)` when `cc_sum > 0`, else `None`.
- Concatenate and re-sort `high_cc_untested`, `public_functions_missing`, `declared_errors_missing`, `effects_missing`, and `uncovered_branches` using the exact module-level sort keys.
- Aggregate `branch_coverage`: sum `covered`, `total`, `line_covered`, `line_total` when present across member modules; resolve worst-case freshness precedence: `none` < `unknown` < `divergent` < `ancestor` < `same_commit` (any `divergent` or `ancestor` member marks context `stale`).

## 5. Doc 04 §5: Branch Coverage & Commit Freshness Rules

### 5.1 Supported Artifact Formats
Extend `src/atl/atlas_synthesis/domain/coverage.py` (keeping DTD/ENTITY rejection mandatory for XML):
- **`coverage.xml` (Cobertura)**: extract `branches-covered`, `branches-valid`, `lines-covered`, `lines-valid`, per-line `branch="true"` `condition-coverage` entries (`uncovered_branches`), `timestamp` (`artifact_date`), and `version`/source (`artifact_tool`).
- **`coverage.json` (coverage.py)**: extract `summary.covered_branches`, `summary.num_branches`, `summary.covered_lines`, `summary.num_statements`, `missing_branches` pairs mapped to source lines, `meta.timestamp` (`artifact_date`), `meta.version` (`artifact_tool`), and optional `meta.commit` / `meta.git_sha` (`artifact_commit`).
- **`lcov.info`**: extract `BRF:` (branches total), `BRH:` (branches covered), `LF:` (lines total), `LH:` (lines covered), and `BRDA:` records with hit count `0` or `-` as `uncovered_branches`.

### 5.2 Git-Ancestry Freshness State Machine
Compare `artifact_commit` against active snapshot `commit.sha`:
1. No coverage artifact available: `freshness = "none"`, `status = "not_measured"`, `covered = None`, `total = None`, `line_covered = None`, `line_total = None`.
2. Artifact present, `artifact_commit == ""` (missing from metadata): `freshness = "unknown"`, `status = "stale"`.
3. `artifact_commit` matches `commit.sha` (full SHA or unambiguous prefix match): `freshness = "same_commit"`.
   - If branch total `total is not None` and all eligible scope files appear in artifact: `status = "measured"`.
   - Else (line-only artifact or partial file subset): `status = "partial"`.
4. `artifact_commit` is a strict ancestor of `commit.sha` in the Commit DAG: `freshness = "ancestor"`, `status = "stale"`.
5. `artifact_commit` is neither equal to nor an ancestor of `commit.sha`: `freshness = "divergent"`, `status = "stale"`.

### 5.3 Uncovered Branches Sorting
Each item in `uncovered_branches` contains `{"file": str, "line": int, "symbol": str, "condition": str, "cc": int}`, sorted ascending by `(-cc, file, line, symbol, condition)`.

## 6. Doc 04 §6: Live Risk Axes (`commit["live_risk_rows"]`)

Top-level `commit["live_risk_rows"]` lists eligible repository callables (`kind`: `"function"` or `"method"`) and modules (`kind`: `"module"`) with exact orthogonal axes:

- `id`: collision-free scoped identifier (`fn:<module>::<symbol>` or `mod:<module>`).
- `kind`: `"function" | "method" | "module"`.
- `module`: dotted module name.
- `symbol`: qualified symbol name (empty string for module rows).
- `file`: POSIX repository-relative path.
- `line`: 1-based starting line (`1` for module rows).
- `cc`: callable cyclomatic complexity (or module `complexity_max`).
- `max_nesting_depth`: deepest control-flow nesting depth (`ADR-0032`).
- `recent_churn_20`: distinct commits touching the entity within the last 20 commits.
- `last_touch_days`: `last_touch_days_at_snapshot` anchored to `commit.file_ts` (`None` when unavailable).
- `fan_in_direct`: direct incoming dependents count (`ADR-0032`).
- `fan_out_direct`: direct outgoing dependencies count (`ADR-0032`).
- `errors_missing_count`: count of unverified declared errors on this row.
- `effects_missing_count`: count of unverified side effects on this row.
- `branch_status`: `"measured" | "not_measured" | "stale" | "partial"`.
- `uncovered_branch_count`: count of uncovered branches on this row (`0` only when `branch_status == "measured"` and zero uncovered branches exist; `None` or `0` paired with non-measured `branch_status`).
- `missing_proof_reasons`: sorted list of explicit reason codes drawn from closed set:
  - `"high_cc_untested"`
  - `"public_function_missing"`
  - `"declared_errors_missing"`
  - `"effects_missing"`
  - `"branch_not_measured"`
  - `"branch_stale"`
  - `"branch_uncovered"`

### 6.1 Deterministic Default Sort Key (Zero Composite Score)
Sort `commit["live_risk_rows"]` strictly lexicographically by raw axes without combining or weighting them into any hidden score:
`(-len(missing_proof_reasons), -cc, -recent_churn_20, -fan_in_direct, module, symbol, line)`.

## 7. Acceptance Criteria Matrix (Doc 04 §§1–6)

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Every module and context emits `test_adequacy` matching Section 2.1 verbatim with `mapping_rule_version == "static-v2"`. | Unit + contract test |
| `AC-02` | `cases_per_path` equals `round(mapped_test_cases / cc_sum, 4)` when `cc_sum > 0` and `None` when `cc_sum == 0`; `high_cc_untested` reports callables with `cc >= 10` and zero mapped test cases sorted by `(-cc, module, symbol, line)`. | Unit test in `atlas_synthesis` |
| `AC-03` | `public_functions_tested <= public_functions_total` and `public_entrypoints_tested <= public_entrypoints_total` hold; `public_functions_missing` carries `module`, `symbol`, `file`, `line`, `cc`, `recent_churn_20`, `fan_in` in deterministic order. | Unit + contract test |
| `AC-04` | `declared_errors_proven` increments only when a mapped test asserts the specific declared error type (`pytest.raises` / `assertRaises`); broad `Exception` captures flag `ambiguous_or_dynamic` and do not prove specific subclasses. | Unit + AST fixture test |
| `AC-05` | `effects_with_doubles <= effects_proven <= effects_total` holds; controlled doubles (`patch`, `monkeypatch.setattr`, `MagicMock`, `AsyncMock`, `Fake*`/`Stub*`) increment `effects_with_doubles`; unverified effects appear in `effects_missing` sorted deterministically. | Unit + AST fixture test |
| `AC-06` | `coverage.py` parses branch coverage from Cobertura `coverage.xml`, coverage.py `coverage.json`, and `lcov.info` (`BRF`/`BRH`/`BRDA`) with DTD/ENTITY rejection preserved and deterministic `uncovered_branches` sorting. | Unit + parser test |
| `AC-07` | Branch coverage `freshness` resolves strictly via git ancestry (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`); any non-`same_commit` artifact emits `status = "stale"` and missing artifacts emit `status = "not_measured"` with `None` counts. | Unit + DAG ancestry test |
| `AC-08` | Context `test_adequacy` unions `mapped_test_cases` without double-counting shared tests across member modules and propagates worst-case `branch_coverage` freshness (`stale` if any member is `stale`). | Unit + roll-up test |
| `AC-09` | All seven epistemic states (`measured`, `statically_mapped`, `not_measured`, `partial`, `not_applicable`, `ambiguous_or_dynamic`, `stale`) are reachable and handled without zero-coercing missing measurements. | State-matrix unit test |
| `AC-10` | Top-level `commit["live_risk_rows"]` matches Section 2.2 verbatim, contains zero composite/weighted risk score field, emits explicit `missing_proof_reasons`, and follows the exact lexicographic default sort key. | Contract + determinism test |
| `AC-11` | Cockpit UI renders `test_adequacy` denominators, `static-v2` label, branch freshness badges, uncovered branch `file:line` links, and multi-axis sortable `live_risk_rows` via safe pure DOM (`textContent`, zero `innerHTML`). | Publishing DOM test |
| `AC-12` | `BlobAstCache` invalidates older `static-v1` test extractions automatically when `extractor_version` bumps, and re-running synthesis on the same commit produces byte-identical `test_adequacy` and `live_risk_rows`. | Cache + reproducibility test |

## 8. Vacuity Check & Out of Scope

- **Vacuity Check (Mandatory)**:
  - [x] `AC-01` through `AC-12` fail against baseline commit `ecd38bc`: `test_adequacy`, `mapping_rule_version: "static-v2"`, branch coverage freshness checks, controlled effect double tracking, and `commit["live_risk_rows"]` are not yet implemented.
- **Out of Scope**:
  - Executing repository test suites (`pytest`, `npm test`, `go test`) during Atlas synthesis; ATL reads static ASTs and pre-generated coverage artifacts strictly offline.
  - Mutation testing score ingestion (reserved for separate future wave).
  - Weighted or opaque composite risk scores.
