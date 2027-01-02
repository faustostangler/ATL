---
id: ADR-0033
title: "Test Adequacy by Denominators, Branch Coverage Freshness, Controlled Effect Doubles, and Live Risk Axes"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # deterministic single-snapshot and git-ancestry checks; no distributed state or external broker
  cross_context: true  # touches contracts, code_analysis, atlas_synthesis, and publishing UI contracts
  sre: false           # bounded static AST extraction, artifact parsing, and deterministic sorting; zero network calls
  tmac: true           # safe XML/JSON parsing rejecting DTD/ENTITY; pure DOM rendering with zero innerHTML or eval
  formal: false        # deterministic pure ratios, explicit denominators, and git commit-ancestry comparisons
  llm: false           # strictly deterministic AST, coverage artifact, and git history facts with explicit absence states
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0011
  - ADR-0015
  - ADR-0017
  - ADR-0019
  - ADR-0023
  - ADR-0025
  - ADR-0026
  - ADR-0032
pre_yadr_minutes: []
---

# ADR-0033: Test Adequacy by Denominators, Branch Coverage Freshness, Controlled Effect Doubles, and Live Risk Axes

## Context

Previous waves established structured line coverage artifact parsing (`ADR-0015`, `src/atl/atlas_synthesis/domain/coverage.py`), the `EFFECTS_TABLE_VERSION = "1.0.0"` side-effect classifier (`ADR-0017`, `src/atl/atlas_synthesis/domain/effects_analyzer.py`), declared error extraction (`ADR-0019`, `src/atl/atlas_synthesis/domain/errors_analyzer.py`), explicit denominators (`ADR-0025`, `ADR-0026`), and callable-level complexity, nesting depth, temporal cadence, and collision-free fan metrics (`ADR-0032`). Direct inspection of the live codebase at commit `ecd38bc` identifies five structural gaps targeted by Wave 36 (Doc 04 §§1–6):

1. **Flat Test Counts Without Meaningful Denominators**:
   - `src/atl/atlas_synthesis/domain/payload_builder.py` emits module-level `mapped_tests` and snapshot-level `total_tests`, which disclose test presence as a binary check (`mapped_tests > 0`) rather than measuring adequacy relative to execution paths (`cc_sum`, `callable_count`), public surface (`public_functions_total`, `public_entrypoints_total`), declared error branches (`declared_errors_total`), or side effects (`effects_total`).
   - A single smoke test importing a 200-line module with cyclomatic complexity 45 currently appears indistinguishable from thorough branch verification.
2. **Coarse Static Test-to-Source Mapping (`static-v1`)**:
   - `TestModuleInfo` in `src/atl/contracts/ast_types.py` records only `test_names` and `imported_modules` at module granularity. It does not capture individual test cases, imported target symbols, `pytest.raises(...)` assertions, or test doubles (mocks, fakes, stubs, `monkeypatch`, `patch`) exercised against side-effecting calls.
3. **Missing Declared Error Proof and Controlled Effect Double Tracking**:
   - `errors_analyzer.py` identifies declared exceptions (`raise ...` and docstring `Raises:` sections) and `effects_analyzer.py` classifies calls across `EFFECTS_TABLE_VERSION = "1.0.0"`, yet nothing joins those denominators against static test assertions (`pytest.raises`, `assertRaises`) or controlled doubles (`unittest.mock.patch`, `monkeypatch.setattr`, `MagicMock`, `AsyncMock`, `Fake*`/`Stub*` injection).
4. **Line-Only Coverage Without Branch Coverage or Artifact Commit Freshness**:
   - `src/atl/atlas_synthesis/domain/coverage.py` parses `coverage.xml`, `coverage.json`, and `lcov.info` for line coverage only, without extracting branch totals, uncovered branch conditions (`file:line`, `symbol`, `condition`, `cc`), or comparing `artifact_commit` against the active snapshot commit via git ancestry (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`).
   - Stale coverage reports produced on an older or divergent commit can silently masquerade as current snapshot truth.
5. **Unstructured Risk Views and Hidden Composite Scores**:
   - Risk analysis risks drifting into opaque weighted formulas that hide which underlying dimension drove a ranking. In alignment with the **Law of Attributes** and **Data Truth** invariants in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md), live risk MUST be exposed as flat, auditable **Live Risk Axes** (`cc`, `max_nesting_depth`, `recent_churn_20`, `last_touch_days`, `fan_in_direct`, `fan_out_direct`, `errors_missing_count`, `effects_missing_count`, `branch_status`, `uncovered_branch_count`, `missing_proof_reasons`) with zero hidden composite score.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will execute Wave 36 across `atl.contracts`, `atl.code_analysis`, `atl.atlas_synthesis`, and `atl.publishing` to emit denominator-based `test_adequacy` metrics using `mapping_rule_version: "static-v2"`, commit-freshness-verified `branch_coverage`, explicit seven-state deterministic status reporting, and composite-free `commit[\"live_risk_rows\"]`."

### 1. Exact Shared JSON Contracts (Published Language)

All producers (`atl.contracts`, `atl.code_analysis`, `atl.atlas_synthesis`) and consumers (`atl.publishing`) MUST conform verbatim to the following contracts:

#### 1.1 Per-Module & Per-Context `test_adequacy`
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

#### 1.2 Top-Level `commit["live_risk_rows"]`
Deterministic sorted list of `{id, kind, module, symbol, file, line, cc, max_nesting_depth, recent_churn_20, last_touch_days, fan_in_direct, fan_out_direct, errors_missing_count, effects_missing_count, branch_status, uncovered_branch_count, missing_proof_reasons: list[str]}` (NO hidden composite score!).

### 2. Seven-State Deterministic Epistemic Taxonomy

Every test adequacy sub-metric and branch coverage indicator resolves deterministically into one of seven closed states:

1. `measured`: Backed directly by an execution artifact (such as `coverage.xml`, `coverage.json`, or `lcov.info`) matching the active snapshot commit (`freshness == "same_commit"`).
2. `statically_mapped`: Derived purely from static AST test-to-source mapping (`mapping_rule_version: "static-v2"`), explicit exception assertions, or detected controlled effect doubles without runtime execution proof.
3. `not_measured`: Applicable denominator exists, yet no structured execution artifact is present (`freshness == "none"`). Never coerced to `0%`.
4. `partial`: Artifact or static mapping covers only a subset of files, branches, or targets (for example, line coverage present without branch records, or dynamic reflection limiting static resolution).
5. `not_applicable`: Denominator is zero or entity is stub, generated, data-only, or otherwise ineligible for the check.
6. `ambiguous_or_dynamic`: Target symbol resolution, error assertion matching, or effect-double binding depends on dynamic dispatch, wildcard imports, computed strings, or runtime patching that cannot be bounded statically.
7. `stale`: Execution artifact exists, yet its recorded `artifact_commit` is an `ancestor` or `divergent` relative to the active snapshot commit, or `freshness` cannot match the snapshot commit.

### 3. Bounded Context Ownership & Data Flow

1. **`atl.contracts` (`src/atl/contracts/ast_types.py`)**:
   - Extend immutable slotted `TestModuleInfo` with optional default-valued static-v2 evidence tuples (imported symbols, mapped call names, raised-exception assertion targets, and controlled effect-double targets) preserving full backward compatibility with `static-v1` callers.
2. **`atl.code_analysis` (`src/atl/code_analysis/infrastructure/python_ast_extractor.py`)**:
   - Extract per-test-case static evidence from test ASTs: imported symbols, direct calls inside `test_*` functions and methods, `pytest.raises(...)` / `unittest` `assertRaises(...)` exception types, and `Controlled Effect Double` markers (`monkeypatch.setattr`, `unittest.mock.patch`, `patch.object`, `MagicMock`, `AsyncMock`, `Stub`/`Fake` fixtures or arguments).
   - Flag dynamic or unresolvable bindings (such as `getattr`, computed patch strings, or wildcard `from x import *`) for explicit `ambiguous_or_dynamic` attribution.
3. **`atl.atlas_synthesis` (`src/atl/atlas_synthesis/domain/coverage.py`, `test_adequacy.py`, `payload_builder.py`)**:
   - Extend `coverage.py` to parse branch counts (`covered`, `total`), `line_covered`, `line_total`, `artifact_commit`, `artifact_date`, `artifact_tool`, and `uncovered_branches` (`file`, `line`, `symbol`, `condition`, `cc`) from `coverage.xml` (Cobertura), `coverage.json` (coverage.py with branch data), and `lcov.info` (`BRF`/`BRH`/`BRDA` records) while preserving DTD/ENTITY rejection.
   - Resolve `freshness` purely via deterministic git ancestry between `artifact_commit` and the snapshot commit SHA (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`). Never use wall-clock timestamps to override commit ancestry mismatch.
   - Implement a pure domain module `src/atl/atlas_synthesis/domain/test_adequacy.py` computing per-module and per-context `test_adequacy` dictionaries, reconciling `cc_sum`, `callable_count`, `mapped_test_cases`, `cases_per_path`, `high_cc_untested`, `public_functions_*`, `public_entrypoints_*`, `declared_errors_*`, `effects_*`, and `branch_coverage`.
   - Build top-level `commit["live_risk_rows"]` deterministically sorted across raw risk axes with explicit `missing_proof_reasons` and zero hidden composite score.
4. **`atl.publishing` (`src/atl/publishing/infrastructure/web_assets/`)**:
   - Render `test_adequacy` denominators, seven-state badges with visible `static-v2` and freshness provenance, `branch_coverage` uncovered branch links (`file:line`), and multi-axis sortable `live_risk_rows` table via pure DOM construction (`textContent`, zero `innerHTML`).

### 4. Architectural Invariants

1. **Zero Hidden Composite Score**: `commit["live_risk_rows"]` exposes raw orthogonal axes only. UI sorting operates strictly on user-selected column axes and deterministic tie-breakers.
2. **Explicit Denominators Always Present**: Every count paired with a ratio (`public_functions_tested / public_functions_total`, `public_entrypoints_tested / public_entrypoints_total`, `declared_errors_proven / declared_errors_total`, `effects_proven / effects_total`, `covered / total`) discloses both numerator and denominator; zero-denominator ratios return `None` rather than `0.0` or `100.0`.
3. **Commit-Anchored Freshness**: A coverage artifact whose `artifact_commit` differs from the active snapshot commit MUST emit `branch_coverage.status = "stale"` (with exact `freshness` relation `ancestor` or `divergent`) and MUST NOT be rendered as fresh `measured` truth for that snapshot.
4. **Static Mapping Honesty**: Static test mapping (`static-v2`) never claims runtime line or branch execution. All static proof ratios disclose `statically_mapped` provenance and separate `effects_with_doubles` from direct unmocked calls.
5. **Reproducible Determinism**: Every list inside `test_adequacy` (`high_cc_untested`, `public_functions_missing`, `declared_errors_missing`, `effects_missing`, `uncovered_branches`) and `commit["live_risk_rows"]` obeys a fixed total-order sort key.

## Alternatives Considered

### Alternative A: Single Composite Risk Score (0 to 100)
Rejected. Composite scores obscure whether a row is prioritized due to high cyclomatic complexity, recent churn, missing error proofs, or stale branch coverage. Hidden weights invite silent gaming and violate the ATL neutral evidence principle (`ADR-0011`, `ADR-0032`).

### Alternative B: Treat Missing Coverage Artifacts as `0%` Branch Coverage
Rejected. Zero percent is a measured failure state; absence of an artifact is `not_measured` with `covered: None`, `total: None`, and `freshness: "none"`.

### Alternative C: Trust File Modification Timestamp (`mtime`) for Coverage Freshness
Rejected. File timestamps shift across git checkouts, CI artifact restores, and clones. Only git commit ancestry comparing `artifact_commit` to the snapshot SHA deterministically establishes `same_commit`, `ancestor`, `divergent`, or `unknown`.

### Alternative D: Count Any Test Import of a Module as Proof for Every Declared Error and Side Effect
Rejected. Module-level import proves importability only. Proving a declared error requires an explicit exception assertion targeting that error type within a mapped test case, and proving an effect with doubles requires explicit controlled-double evidence targeting the effectful boundary.

## Consequences

- **Positive**: Analysts immediately see exact adequacy ratios across complexity paths, public functions, public entrypoints, declared errors, and side effects; branch coverage discloses exact commit freshness and uncovered lines; live risk exposes orthogonal auditable axes without magic weights.
- **Negative**: Larger test AST extraction records and snapshot payload size due to per-item missing lists, uncovered branch entries, and `live_risk_rows`.
- **Risk & Mitigation**: Large repositories can generate thousands of `uncovered_branches` or `live_risk_rows`. Mitigate with deterministic sorting, bounded optional payload pagination or filterable UI rendering, and bumping `extractor_version` inside `BlobAstCache` so older `static-v1` cached test extractions invalidate cleanly.

## Related Documents

- [SPEC-0033: Test Adequacy by Denominators, Branch Coverage Freshness, Controlled Effect Doubles, and Live Risk Axes](../specs/SPEC-0033-test-adequacy-denominators-branch-coverage-and-live-risk.md)
- [ADR-0015: Architecture Rules, Coverage, Source, URL State, Commits, and Help](ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)
- [ADR-0017: Side Effects, Purity, and Configuration / Secret References Maps](ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md)
- [ADR-0019: Persistence, Events, Error Propagation, and Concurrency Maps](ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md)
- [ADR-0025: Selection Direction, Denominators, and Store Audit](ADR-0025-selection-direction-denominators-and-store-audit.md)
- [ADR-0032: Complexity Owner Enrichment, Max Nesting Depth, Temporal Intervals, Collision-Free Fan, and Z2 Class Cohesion](ADR-0032-complexity-owner-time-fan-and-class-cohesion.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
