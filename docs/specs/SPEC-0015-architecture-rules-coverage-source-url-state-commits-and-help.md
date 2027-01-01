# SPEC-0015: Intended vs Actual Architecture Rules, Coverage Artifacts & Quality States, Source Preview & Navigation History, URL Hash State & Saved Views, Commits List, and Help Dialog

**Linked ADR:** [ADR-0015](../adr/ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** atlas_synthesis (with rule/coverage/source-preview parsing in `code_analysis`, commit metadata in `git_history`, client UI/hash/history/help/tables in `publishing`, and Published Language in `contracts`)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 19** of ATL (Code Atlas), implementing [ADR-0015](../adr/ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md):

- **`A2` / `ATLAS-D01`**: Deterministic Intended vs Actual architecture rule parsing (`.atl-rules.json` and `pyproject.toml` `[[tool.importlinter.contracts]]` via stdlib `tomllib`) and 5-state edge classification (`allowed`, `forbidden`, `expected_present`, `expected_missing`, `undeclared`).
- **`P2-05` / `ATLAS-D05`**: Deterministic structured coverage artifact parsing (`coverage.xml`, `coverage.json`, `lcov.info`) with provenance (`source`, `measured_at`), honest unavailable state, and 5-state Quality classification (`complete`, `missing_tests`, `missing_docs`, `missing_both`, `not_applicable`).
- **`P2-02` / `ATLAS-D02`**: Bounded 80-line module header `source_preview`, configurable allowlisted Editor URI template (`localStorage`, zero shell execution), and Back/Forward navigation history (`Alt+Left` / `Alt+Right`).
- **`P2-03` / `ATLAS-D03`**: Shareable `#v=1&...` URL hash state encoding full Cockpit state, non-blocking disclosure banner on missing restore targets, and `localStorage` Saved Views menu with copyable link.
- **`P2-04` / `ATLAS-D04`**: Searchable, filterable Commits list showing date, author, message, wave/ADR tags, symbol delta stats, and expandable changed files.
- **`P2-06` / `ATLAS-D06`**: Native `<dialog>` Help overlay (`?` button or `?` key), keyboard shortcuts guide, Editor URI settings, and accessible `<details>` tabular summaries for charts and DSM.

### Exit Criteria
1. Per-requirement evidence table linking each completed ID to code diff and test output.
2. Passing unit, property, contract, security, and UI/DOM verification tests.
3. Real Chrome verification at `1280 x 800` covering Architecture Rules, Coverage & Quality, Source Preview / Editor URI / Nav History, URL Hash & Saved Views, Commits list, and Help `<dialog>` / `<details>` tables.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Intended vs Actual Architecture Rules (`A2` / `ATLAS-D01`)**:
  - `.atl-rules.json` supports versioned rule definitions with `allowed`, `forbidden`, `expected`, `layers`, and `independence`.
  - `pyproject.toml` `[[tool.importlinter.contracts]]` is parsed via stdlib `tomllib` and supports `forbidden`, `independence`, and `layers`.
  - Every evaluated edge resolves to exactly one of five states:
    - `allowed`
    - `forbidden` (MUST include rule name, rule source, and concrete `file:line` `ImportEvidence` records)
    - `expected_present`
    - `expected_missing`
    - `undeclared` (MUST render `"No rule declared"` and MUST NEVER be displayed as compliant or allowed)
  - When no rule file is present, rule evaluation exposes an honest unavailable state (zero guessed rules).
- **Test Coverage & 5-State Quality (`P2-05` / `ATLAS-D05`)**:
  - Structured coverage artifacts (`coverage.xml`, `coverage.json`, `lcov.info`) are parsed deterministically with `source` and `measured_at` provenance.
  - When no coverage artifact exists or parsing fails, UI renders an honest unavailable state rather than coercing absent coverage to `0%`.
  - Every module is classified into exactly one of five Quality states: `complete`, `missing_tests`, `missing_docs`, `missing_both`, `not_applicable`.
- **Source Preview, Editor URI & Navigation History (`P2-02` / `ATLAS-D02`)**:
  - Module header `source_preview` contains at most the first **80 lines** with exact line numbers and truncation flag when file length exceeds 80 lines.
  - Configurable Editor URI template persists in `localStorage`, strictly enforces the scheme allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`), rejects unallowlisted schemes (`javascript:`, `data:`, `file:`, etc.), and performs zero shell execution.
  - Back/Forward navigation history (`Alt+Left` / `Alt+Right` and toolbar controls) traverses prior Cockpit states deterministically without firing while focus is inside text inputs.
- **Full URL Hash State & Saved Views (`P2-03` / `ATLAS-D03`)**:
  - URL hash format starts with `#v=1&` and encodes `projection`, `lens`, `z`, `scope`, `branch`, `commit`, `selection`, `size`, `attention`, and `flags`.
  - If any referenced target item cannot be restored against the active snapshot, a **non-blocking disclosure banner** explicitly names the unrestorable item(s) and keeps the Cockpit interactive.
  - Saved Views persist in `localStorage` with save, load, delete, and copyable `#v=1&...` link actions.
- **Commits List, Diff Files & Authorship (`P2-04` / `ATLAS-D04`)**:
  - Commits view supports text search and filtering over date, author, message, wave/ADR tags, and changed files.
  - Each commit displays date, author, message, wave/ADR tags, symbol delta stats, and expandable changed files.
- **Help Dialog, Shortcuts & Accessible Tables (`P2-06` / `ATLAS-D06`)**:
  - Native `<dialog>` Help opens via `?` button or `?` key (suppressed when typing inside form controls) and closes via `Esc` or close button.
  - Help includes keyboard shortcuts guide and Editor URI settings.
  - Charts (Evolution, Hotspots) and DSM matrix include accessible `<details>` tabular summaries exposing exact underlying data rows.
- **Error Algebra**:
  - Malformed `.atl-rules.json` or invalid `pyproject.toml` Import Linter contract returns a typed parse-error status with diagnostic message instead of crashing synthesis.
  - Malformed `coverage.xml` / `coverage.json` / `lcov.info` returns a typed unavailable/parse-error status without crashing or fabricating `0%` coverage.
  - Unallowlisted Editor URI template returns explicit validation error and falls back to the safe default template.
  - Malformed or unknown `#v=1&...` hash keys are safely ignored or disclosed via non-blocking banner without throwing runtime errors.
- **Property Invariants**:
  - **Rule Determinism & Partitioning**: Evaluating identical edges and rule configs produces identical 5-state assignments; every actual edge belongs to `{allowed, forbidden, undeclared}` or `expected_present`, and every missing declared expected edge belongs to `expected_missing`.
  - **Undeclared Honesty**: An edge with `state == "undeclared"` NEVER carries compliant/allowed labels or styling.
  - **Preview Line Bound**: For every module, `len(source_preview.lines) <= 80`.
  - **Coverage Provenance**: Whenever coverage status is `available`, both `source` (non-empty path) and `measured_at` metadata are present (or explicit `null` when format carries no timestamp, never fabricated).
  - **URL Hash Round-Trip**: Encoding a valid Cockpit state into `#v=1&...` and decoding it against the same snapshot restores identical `projection`, `lens`, `z`, `scope`, `branch`, `commit`, `selection`, `size`, `attention`, and `flags`.
  - **URI Allowlist Soundness**: No generated Editor URI link ever begins with a scheme outside `{vscode:, vscode-insiders:, cursor:, zed:, idea:, pycharm:, subl:}`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable on repositories with `.atl-rules.json`, `pyproject.toml` Import Linter contracts, missing rule files, `coverage.xml`/`coverage.json`/`lcov.info`, missing coverage, long (>80-line) and short modules, stale URL hashes, multi-author commit histories, and keyboard-only interaction.
  - [x] Every postcondition fails on a defective implementation (`undeclared` shown as compliant, `forbidden` missing rule name/source/`file:line`, absent coverage coerced to `0%`, `source_preview` exceeding 80 lines, `javascript:` accepted as Editor URI, stale `#v=1&...` crashing or silently dropping targets, `?` opening Help while typing in search input, charts/DSM missing `<details>` tables).
  - [x] Zero dead or unreachable acceptance IDs across `A2`/`ATLAS-D01` and `P2-02`..`P2-06`/`ATLAS-D02`..`ATLAS-D06`.

## 3. Verification Strategy

- **Unit & Property Tests (`code_analysis`, `atlas_synthesis`)**:
  - `.atl-rules.json` parsing for `allowed`, `forbidden`, `expected`, `layers`, `independence`, and malformed JSON handling.
  - `pyproject.toml` `[[tool.importlinter.contracts]]` parsing via `tomllib` for `forbidden`, `independence`, `layers`, and missing section handling.
  - 5-state edge classification verifying `forbidden` carries rule name, source, and `file:line` evidences, `expected_missing` flags absent expected edges, and `undeclared` renders `"No rule declared"`.
  - `coverage.xml`, `coverage.json`, and `lcov.info` parsing with `source`/`measured_at` provenance, missing-file honest unavailable state, and corrupt-file degradation.
  - 5-state Quality classification covering `complete`, `missing_tests`, `missing_docs`, `missing_both`, and `not_applicable`.
  - `source_preview` truncation at exactly 80 lines and safe UTF-8 decoding.
- **UI / DOM & Security Tests (`publishing`)**:
  - Configurable Editor URI template validation (`localStorage`), allowlist enforcement, rejection of `javascript:`/`data:`/`file:`, and zero shell execution.
  - Back/Forward navigation history (`Alt+Left` / `Alt+Right`) and input-focus guard.
  - `#v=1&...` URL hash encode/decode round-trip, non-blocking disclosure banner on missing targets, and `localStorage` Saved Views save/load/delete/copy.
  - Commits list search/filter, date/author/message/wave-ADR tags/symbol delta stats, and expandable changed files.
  - Native `<dialog>` Help open/close via `?` button, `?` key (guarded inside inputs), shortcuts guide, Editor URI settings, and `<details>` accessible data tables on charts and DSM.
  - Zero `innerHTML` audit across all newly introduced Wave 19 render paths.
- **Real Chrome Verification**:
  - Verify rendered layouts and interactive flows at `1280 x 800` across Architecture Rules, Quality/Coverage, Source Preview & Editor URI settings, URL Hash restoration banner & Saved Views menu, Commits list with expanded files, Help `<dialog>`, and `<details>` data tables.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `A2` / `ATLAS-D01` | Parse `.atl-rules.json` (`allowed`, `forbidden`, `expected`, `layers`, `independence`) and `pyproject.toml` `[[tool.importlinter.contracts]]` (`forbidden`, `independence`, `layers`) via `tomllib`; 5-state classification (`allowed`, `forbidden` with rule name/source & `file:line`, `expected_present`, `expected_missing`, `undeclared` `"No rule declared"`) | `code_analysis` + `atlas_synthesis` + `publishing` |
| `P2-05` / `ATLAS-D05` | Parse `coverage.xml`, `coverage.json`, `lcov.info` with `source` and `measured_at`; honest unavailable state when absent; 5-state Quality (`complete`, `missing_tests`, `missing_docs`, `missing_both`, `not_applicable`) | `code_analysis` + `atlas_synthesis` + `publishing` |
| `P2-02` / `ATLAS-D02` | Module header `source_preview` (first 80 lines), allowlisted configurable Editor URI template (`localStorage`, zero shell), Back/Forward nav history (`Alt+Left`/`Alt+Right`) | `code_analysis` + `publishing` UI |
| `P2-03` / `ATLAS-D03` | Shareable `#v=1&...` URL hash encoding projection, lens, Z-level, scope, branch, commit SHA, selection, size metric, attention filter, flags; non-blocking disclosure banner on unrestorable targets; `localStorage` Saved Views menu with copyable link | `publishing` UI |
| `P2-04` / `ATLAS-D04` | Searchable/filterable Commits list showing date, author, message, wave/ADR tags, symbol delta stats, and expandable changed files | `git_history` + `publishing` UI |
| `P2-06` / `ATLAS-D06` | Native `<dialog>` Help via `?` button or `?` key, keyboard shortcuts guide, Editor URI settings, and accessible `<details>` tabular summaries for charts and DSM | `publishing` UI |

### Detailed Core Scenarios (Given-When-Then)

#### `A2` / `ATLAS-D01`: Undeclared Edge Never Shown as Compliant
- **Given**: `.atl-rules.json` declares `forbidden: [{"from": "api", "to": "infra"}]` and actual edge `api -> utils` matches no rule.
- **When**: Rule evaluation runs.
- **Then**: `api -> utils` receives state `undeclared` and renders `"No rule declared"`, never `allowed` or compliant.

#### `A2` / `ATLAS-D01`: Forbidden Edge Carries Concrete Evidence
- **Given**: `pyproject.toml` defines an Import Linter `forbidden` contract violated by `src/a.py:12`.
- **When**: Rule evaluation runs via `tomllib`.
- **Then**: Edge receives state `forbidden`, naming the contract, source `pyproject.toml`, and `file:line` evidence pointing to `src/a.py:12`.

#### `P2-05` / `ATLAS-D05`: Absent Coverage Renders Honestly
- **Given**: Repository has no `coverage.xml`, `coverage.json`, or `lcov.info`.
- **When**: Quality view renders.
- **Then**: Coverage card shows an explicit unavailable state instead of `0%`.

#### `P2-03` / `ATLAS-D03`: Stale URL Hash Triggers Non-Blocking Banner
- **Given**: User opens `#v=1&projection=blueprint&selection=mod.removed_file&lens=rules`.
- **When**: Cockpit restores state against a snapshot lacking `mod.removed_file`.
- **Then**: Cockpit remains interactive on Blueprint and shows a non-blocking disclosure banner naming `mod.removed_file`.

#### `P2-06` / `ATLAS-D06`: Help Shortcut Guarded Inside Inputs
- **Given**: Focus is inside the Search input field.
- **When**: User types `?`.
- **Then**: `?` is entered into the input and the Help `<dialog>` does not open.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `.atl-rules.json` / `pyproject.toml` absent | No rule file | Honest unavailable state; zero inferred rules |
| `undeclared` edge | Matches 0 rules | Rendered as `"No rule declared"`, never compliant |
| `coverage.xml`/`coverage.json`/`lcov.info` absent | No coverage artifact | Honest unavailable state; never coerced to `0%` |
| `source_preview` | Module with `> 80` lines | Truncated strictly at 80 lines with truncation flag |
| Editor URI template | `javascript:` / `data:` / `file:` / unknown scheme | Rejected with validation error; fallback to allowlisted default |
| `#v=1&...` URL hash | Missing branch/commit/selection | Non-blocking disclosure banner; valid fallback state |
| `?` keyboard shortcut | Focus in `input`/`textarea`/`select` | Ignored as Help trigger |

## 6. Resilience & Failure Mode Scenarios

- **Malformed Rule File**: Invalid JSON/TOML produces explicit parse-error diagnostic without blocking Atlas synthesis.
- **Corrupt Coverage Artifact**: Invalid XML/JSON/LCOV falls back cleanly to unavailable/error state without crashing Quality view.
- **Empty Commit History or Missing Wave/ADR Tags**: Commits list handles zero matches and tagless commits cleanly.
- **Unavailable `localStorage` (Private Browsing/Quota)**: Saved Views and Editor URI settings degrade gracefully without throwing uncaught exceptions.

## 7. Regression Anchors

- Wave 18 `B2` operational dormancy, `A5` dual-channel node sizing, `ATLAS-C07`..`ATLAS-C17` Forest/Analytics/Lineage/Search/Repertoire/Add Repo/Exports/Playback/Favicon remain intact.
- Wave 17 `B1` structured docstrings, `A4` `ImportEvidence`, `A3` Tarjan SCC cycles, `B5` Timeline, `B6` Scope Breadcrumb, `B7` Blast Radius, Treemap, and DSM remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry added; all parsing, state serialization, and UI rendering execute locally.
- **Security**: Zero `innerHTML` across all Wave 19 renderers; strict Editor URI scheme allowlist with zero shell execution; safe XML parsing for `coverage.xml`; strict validation of `#v=1&...` hash parameters and `localStorage` values.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 19.
