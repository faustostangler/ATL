---
id: ADR-0034
title: "Mutation Adequacy Artifacts, Suite Execution Artifacts, and Source Preview Line Markers"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # deterministic single-snapshot artifact parsing and git-ancestry checks; no distributed state or broker
  cross_context: true  # touches atlas_synthesis domain/synthesis and publishing UI contracts
  sre: false           # bounded offline artifact parsing and pure DOM rendering; zero network calls or subprocess test execution
  tmac: true           # strict XML DTD/ENTITY rejection (defused-style guard), bounded JSON sizes, zero innerHTML/eval in UI
  formal: false        # pure deterministic status state machines, commit-ancestry comparisons, and fixed sort orders
  llm: false           # strictly deterministic mutation/suite artifact facts with explicit absence states
supersedes: []
related:
  - ADR-0002
  - ADR-0005
  - ADR-0011
  - ADR-0015
  - ADR-0025
  - ADR-0026
  - ADR-0032
  - ADR-0033
pre_yadr_minutes: []
---

# ADR-0034: Mutation Adequacy Artifacts, Suite Execution Artifacts, and Source Preview Line Markers

## Context

Wave 36 (`ADR-0033`, `SPEC-0033`) introduced denominator-based `test_adequacy` (`mapping_rule_version: "static-v2"`), git-ancestry-verified `branch_coverage`, controlled effect double tracking, and composite-free `commit["live_risk_rows"]` across `src/atl/atlas_synthesis/domain/coverage.py`, `src/atl/atlas_synthesis/domain/test_adequacy.py`, and `src/atl/atlas_synthesis/domain/payload_builder.py`. Direct inspection of the codebase at commit `a2de559` highlights three remaining gaps targeted by Wave 37 (Doc 04 §§7–9):

1. **No Mutation Adequacy Ingestion or Absence Truth**:
   - Line and branch coverage establish execution reachability only; neither proves whether assertions actually detect injected faults.
   - Without a structured mutation artifact (e.g., `mutmut`, `stryker`, `go-mutesting`, or `cargo-mutants` output), ATL currently exposes no mutation adequacy state on modules or contexts. Reporting `0%` killed or hiding the slot violates the Data Truth invariant in [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md).
2. **No Suite Execution Artifact Telemetry or Flakiness Window**:
   - Static test mapping counts `test_*` functions inside ASTs without capturing real execution outcomes (`total`, `passed`, `failed`, `skipped`, `collection_errors`, `duration_seconds`), `slowest_tests`, `skipped_with_reason`, or multi-run `flaky_tests` across a bounded **Suite Flakiness Window**.
   - Pre-generated JUnit XML and pytest JSON execution reports often live alongside CI artifacts or local repo caches and must be parsed offline with DTD/ENTITY rejection and commit-ancestry freshness checks matching `resolve_branch_freshness` in `src/atl/atlas_synthesis/domain/test_adequacy.py`.
3. **Unannotated Source Preview Lines and Non-Navigable Surviving Mutants**:
   - `renderSourcePreview` in `src/atl/publishing/infrastructure/web_assets/atlas.js` renders plain line numbers and code text (`.source-preview-line`, `.source-preview-lineno`, `.source-preview-code`) with zero visual or semantic markers for **Surviving Mutant Evidence** or uncovered branches (`test_adequacy.branch_coverage.uncovered_branches`).
   - Analysts cannot click a surviving mutant row in the Inspector to jump directly to the mutated `file:line` inside the Source Preview and inspect the exact `operator` and `diff_hint`.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will execute Wave 37 across `atl.atlas_synthesis` and `atl.publishing` to ingest pre-generated mutation adequacy and suite execution artifacts offline with commit-ancestry freshness verification, enforce strict `not_measured` absence when no artifact exists, and annotate Source Preview lines with interactive surviving-mutant and uncovered-branch markers."

### 1. Exact Shared JSON Contracts (Published Language)

All producers (`atl.atlas_synthesis`) and consumers (`atl.publishing`) MUST conform verbatim to the following contracts:

#### 1.1 Per-Module & Per-Context `mutation_adequacy`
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

#### 1.2 Top-Level `commit["suite_execution"]`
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

### 2. Bounded Context Ownership & Data Flow

1. **`atl.atlas_synthesis` (`src/atl/atlas_synthesis/domain/mutation_artifacts.py`, `suite_execution.py`, `payload_builder.py`)**:
   - **`mutation_artifacts.py`**: Pure, offline parser and aggregator for **Mutation Adequacy Artifacts** (normalized ATL mutation JSON, `mutmut` JSON export, Stryker JSON report, and `cargo-mutants` `outcomes.json`). Never spawns subprocesses or executes tests. Normalizes paths via POSIX repo-relative conversion, classifies each mutant into `killed`, `survived`, `equivalent_or_ignored`, `timeout_or_error`, or `uncovered_mutants`, computes `scope_files_included / scope_files_total`, resolves commit-ancestry `freshness` reusing `resolve_branch_freshness` semantics, and emits per-module and per-context `mutation_adequacy` dicts.
   - **`suite_execution.py`**: Pure, offline parser for **Suite Execution Artifacts** (JUnit XML with strict DTD/ENTITY rejection, `pytest-json-report` JSON, and normalized ATL suite JSON). Extracts exact counts (`total`, `passed`, `failed`, `skipped`, `collection_errors`, `duration_seconds`), provenance (`artifact_commit`, `artifact_branch`, `artifact_date`, `artifact_origin`, `command`), bounded deterministically sorted `slowest_tests`, `skipped_with_reason`, and optional `flaky_tests` derived strictly from multi-run history inside a declared **Suite Flakiness Window**.
   - **`payload_builder.py`**: Attaches `mutation_adequacy` to every emitted module and context payload and attaches `suite_execution` to the top-level commit payload. When no matching artifact is supplied, emits strict `not_measured` with `None` core totals and `freshness: "none"`.
2. **`atl.publishing` (`src/atl/publishing/infrastructure/web_assets/atlas.js`, `atlas.css`)**:
   - Renders `mutation_adequacy` inside the Inspector Test Adequacy section with explicit status badge (`measured`, `not_measured`, `stale`, `partial`), scope fraction (`scope_files_included / scope_files_total`), freshness provenance, and clickable **Surviving Mutant Evidence** rows.
   - Renders top-level `suite_execution` summary (counts, duration, origin, commit/branch freshness, slowest tests, flaky tests with window label, skipped tests with reasons).
   - Enhances `renderSourcePreview` to annotate `.source-preview-line` rows matching surviving mutants (`data-mutant-count`, marker badge showing operator/diff hint) and uncovered branches (`data-uncovered-branch="true"`), supporting deterministic jump-to-line navigation (`scrollIntoView` + focus/highlight) when clicking a survivor row. All DOM nodes are constructed via safe pure DOM helpers (`textContent`, zero `innerHTML`).

### 3. Architectural Invariants

1. **Strict `not_measured` Without Artifact**: Missing mutation or suite execution artifacts MUST emit `status: "not_measured"`, `freshness: "none"`, and `None` for core counts (`killed`, `generated`, `survived`, `total`, `passed`, `failed`, `skipped`, `collection_errors`, `duration_seconds`). Zero-coercion (`0` or `0%`) is forbidden.
2. **Commit-Anchored Freshness**: Reuse the exact closed five-state ancestry model (`same_commit`, `ancestor`, `divergent`, `unknown`, `none`) from `ADR-0033`. Never use file `mtime` to override commit mismatch. Any artifact whose `freshness` is `ancestor`, `divergent`, or `unknown` emits `status: "stale"`.
3. **Offline Read-Only Synthesis**: ATL MUST NOT execute `mutmut`, `pytest`, or any repository test runner during synthesis. Only pre-generated artifact files supplied to synthesis are parsed.
4. **Safe Parsing & Zero XSS**: XML artifact parsing rejects `<!DOCTYPE` and `<!ENTITY` declarations (preserving `ADR-0015` / `ADR-0033` security posture). UI rendering escapes everything through `textContent` and safe attribute assignment with zero `innerHTML`.
5. **Reproducible Determinism**: `survivors`, `slowest_tests`, `flaky_tests`, and `skipped_with_reason` obey fixed total-order sort keys. Context `mutation_adequacy` aggregates deterministically across member modules with worst-case freshness propagation (`none` < `unknown` < `divergent` < `ancestor` < `same_commit`).
6. **Law of Attributes**: Module-level and context-level `mutation_adequacy` share the exact same schema, status badges, and absence conventions across Inspector, Live Risk, and Source Preview surfaces.

## Alternatives Considered

### Alternative A: Run `mutmut` or `pytest` Automatically During `atl rebuild`
Rejected. Executing arbitrary repository code inside synthesis violates ATL's offline read-only security boundary, introduces nondeterministic runtimes, and breaks fast local/CI builds.

### Alternative B: Infer Flaky Tests from Single-Run Execution Retries Alone Without Window Metadata
Rejected. Without explicit `divergent_runs`, `window_runs`, and `window_label`, flakiness claims lack denominator context. A single run produces an empty `flaky_tests` list rather than speculative flags.

### Alternative C: Hide Mutation or Suite Sections Completely When Artifacts Are Missing
Rejected. Silently hiding missing measurements prevents analysts from distinguishing "not run" from "feature unsupported". Explicit `not_measured` disclosure communicates absence honestly.

### Alternative D: Highlight Source Lines Using Regex `innerHTML` Replacement
Rejected. Injecting markup strings risks XSS from repository source code or mutant `diff_hint` text. Annotating structured `.source-preview-line` DOM nodes with `el(...)`, `textContent`, and `data-*` attributes stays safe and accessible.

## Consequences

- **Positive**: Analysts inspect real mutation survival evidence and suite execution health side-by-side with `ADR-0033` static denominators and branch coverage, verify artifact commit freshness immediately, and jump straight from clickable survivors to annotated Source Preview lines.
- **Negative**: Slightly larger snapshot payload when repositories supply extensive survivor lists or large JUnit reports.
- **Risk & Mitigation**: Large artifacts can bloat payloads. Mitigate with deterministic capped display lists (`slowest_tests`, `skipped_with_reason`) documented in `SPEC-0034`, bounded XML/JSON parsing guards, and strict POSIX path normalization.

## Related Documents

- [SPEC-0034: Mutation Adequacy Artifacts, Suite Execution Artifacts, and Source Preview Line Markers](../specs/SPEC-0034-mutation-and-suite-execution-artifacts.md)
- [ADR-0015: Architecture Rules, Coverage, Source, URL State, Commits, and Help](ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)
- [ADR-0033: Test Adequacy by Denominators, Branch Coverage Freshness, Controlled Effect Doubles, and Live Risk Axes](ADR-0033-test-adequacy-denominators-branch-coverage-and-live-risk.md)
- [design-and-ooux-reference-guide.md](../design/design-and-ooux-reference-guide.md)
- [GLOSSARY.md](../GLOSSARY.md)
