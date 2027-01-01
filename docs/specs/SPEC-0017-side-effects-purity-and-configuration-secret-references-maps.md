# SPEC-0017: Side Effects & Purity Map (N1) and Configuration & Secret References Map (N2)

**Linked ADR:** [ADR-0017](../adr/ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `code_analysis`, `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 21** of ATL (Code Atlas), implementing [ADR-0017](../adr/ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md):

- **`N1` (Side Effects & Purity Map)**: Versioned auditable API classification table (`EFFECTS_TABLE_VERSION = "1.0.0"`) across `read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, and `queue`; 5 explicit purity states (`declared_pure`, `no_known_effect_collected` — NEVER labeled simply `"Pure"`, `has_known_effects`, `unknown_dynamic_effect`, `declared_pure_conflict`); per-context category counts with explicit denominators (`analyzed_modules`, `analyzed_functions`); per-function evidences (`file:line`, `api`, `category`); boundary call paths; `Effects & Purity` lens (Z0..Z3 + Treemap) with non-color icon+label+pattern encoding; Investigate sub-mode `Effects`; visible table version `v1.0.0`.
- **`N2` (Configuration & Secret References Map)**: Settings classes/dataclasses (`env_prefix`, fields, types, defaults vs required, doc gaps), literal env reads, dynamic env lookups (`unresolved_dynamic` with AST expression and `file:line`), versioned config files (`pyproject.toml`), consumer attribution (`definition`, `reader`, `secret_reader`, `receiver`, `none`), Hard Security Invariant (TMaC) guaranteeing zero secret value collection/caching/export, `Configuration` lens, and Investigate sub-mode `Config`.

### Exit Criteria
1. Per-requirement evidence table linking `N1` and `N2` (including TMaC secret non-collection checks) to implementation diff and passing test output.
2. Passing unit, property, security/redaction, contract, and UI/DOM verification tests.
3. Real Chrome verification confirming `Effects & Purity` (Z0..Z3 + Treemap), `Configuration` lens, and Investigate sub-modes `Effects` and `Config` render cleanly with visible `v1.0.0`, non-color encodings, and zero `innerHTML`.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Side Effects & Purity Map (`N1`)**:
  - Uses a single versioned auditable table `EFFECTS_TABLE_VERSION = "1.0.0"` covering exactly the 10 categories: `read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`.
  - Every analyzed module and function resolves deterministically to one of 5 distinct states: `declared_pure`, `no_known_effect_collected`, `has_known_effects`, `unknown_dynamic_effect`, `declared_pure_conflict`.
  - UI labels, legends, tooltips, and exports **MUST NEVER** label `no_known_effect_collected` simply as `"Pure"`.
  - Per-context category counts always carry explicit denominators `analyzed_modules` and `analyzed_functions`.
  - Per-function evidences always include `file`, `line` (rendered `file:line`), `api`, and `category`.
  - Boundary call paths trace cross-boundary calls reaching classified effect evidence deterministically.
  - `Effects & Purity` lens operates across Z0..Z3 and Treemap with redundant non-color visual encoding (**icon + label + pattern**) and displays active table version `v1.0.0`.
  - `#panel-investigate` includes sub-mode `Effects` displaying table version `v1.0.0`, filters, per-function evidences, and boundary call paths.
- **Configuration & Secret References Map (`N2`)**:
  - Extracts Settings classes and dataclasses recording `env_prefix`, fields, type annotations, default vs required status, definition `file:line`, and explicit doc gaps.
  - Extracts literal env reads (`os.environ["KEY"]`, `os.getenv("KEY")`, `os.environ.get("KEY")`) with exact `file:line`.
  - Extracts dynamic env lookups as `unresolved_dynamic` preserving the raw AST expression and exact `file:line`.
  - Extracts versioned config files strictly from tracked repository content (e.g., `pyproject.toml`).
  - Attributes every participant with one canonical consumer role: `definition`, `reader`, `secret_reader`, `receiver`, or `none`.
  - **Hard Security Invariant (TMaC)**:
    - Secret references store **ONLY** logical name, definition `file:line`, and consumers.
    - **NEVER** read `.env` or any unversioned local file.
    - **NEVER** read host `os.environ`.
    - Literal defaults on secret-named fields are redacted unconditionally to `"[REDACTED_SECRET_DEFAULT]"`.
    - **Zero** secret values, partial excerpts, or reversible hashes are ever collected, cached, stored, or exported.
  - Cockpit surfaces `Configuration` lens and `#panel-investigate` sub-mode `Config`.
- **Error Algebra**:
  - Unparseable or missing source files emit explicit unavailable/error diagnostics without halting synthesis or emitting fabricated `"Pure"` or `"none"` records.
  - Invalid/missing `effects_table_version` or malformed config payloads degrade cleanly in UI lenses with explicit unavailable notices rather than throwing uncaught exceptions.
  - Attempting to inspect an untracked `.env` file or secret default is blocked structurally by the extraction boundary and redaction guard.
- **Property Invariants**:
  - **Classification Determinism**: Running `N1` extraction twice on identical snapshot sources yields identical states, category counts, denominators, evidences, and boundary call paths under `EFFECTS_TABLE_VERSION = "1.0.0"`.
  - **No False Purity Claim**: Zero occurrences of `no_known_effect_collected` render with bare label `"Pure"`.
  - **Conflict Completeness**: Any function marked `declared_pure` that also carries `>= 1` known effect evidence or `unknown_dynamic_effect` marker resolves strictly to `declared_pure_conflict`.
  - **Denominator Consistency**: For every context summary, `analyzed_modules >= 0`, `analyzed_functions >= 0`, and category counts reference only analyzed entities within that context.
  - **Secret Non-Collection Property**: For any synthetic repository containing a `.env` file with canary token `SECRET_CANARY_ENV`, a host `os.environ` canary `SECRET_CANARY_HOST`, and a secret-named Settings field with literal default `SECRET_CANARY_DEFAULT`, zero substrings matching any canary appear anywhere in extracted DTOs, cache files, serialized Atlas JSON, DOM text, or exports; the field default equals `"[REDACTED_SECRET_DEFAULT]"`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across repositories with pure-declared functions, effectful I/O functions, dynamic calls, conflicting pure declarations, Settings dataclasses, literal/dynamic env lookups, `pyproject.toml`, `.env` files, and secret-named default values.
  - [x] Every postcondition fails on a defective implementation (bare `"Pure"` label, missing `v1.0.0`, missing `analyzed_modules`/`analyzed_functions` denominators, missing non-color icon+label+pattern channel, reading `.env` or host `os.environ`, leaking canary secret default or reversible hash, omitting `unresolved_dynamic` AST expression).
  - [x] Zero dead or unreachable acceptance IDs across `N1` and `N2`.

## 3. Verification Strategy

- **Unit & Contract Tests (`code_analysis`, `atlas_synthesis`)**:
  - Verify `EFFECTS_TABLE_VERSION == "1.0.0"` and all 10 categories (`read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`).
  - Verify all 5 purity states including `declared_pure_conflict` and `unknown_dynamic_effect`.
  - Verify per-context category counts paired with `analyzed_modules` and `analyzed_functions`, per-function `file:line`/`api`/`category` evidences, and boundary call paths.
  - Verify Settings class/dataclass extraction (`env_prefix`, fields, types, defaults vs required, doc gaps), literal env reads, `unresolved_dynamic` AST expressions with `file:line`, tracked `pyproject.toml` references, and all 5 consumer roles (`definition`, `reader`, `secret_reader`, `receiver`, `none`).
- **TMaC Secret Non-Collection Security Tests**:
  - Inject distinct canary secrets into (a) untracked `.env`, (b) host `os.environ`, and (c) literal default on a secret-named Settings field.
  - Assert zero canary substrings and zero reversible hashes exist anywhere in extracted records, synthesized Atlas JSON, cache files, or exported artifacts.
  - Assert secret-named literal default equals `"[REDACTED_SECRET_DEFAULT]"`.
- **UI / DOM & Accessibility Tests (`publishing`)**:
  - Verify `Effects & Purity` lens (Z0..Z3 + Treemap) encodes states with icon + label + pattern (non-color), displays `v1.0.0`, and never renders bare `"Pure"` for `no_known_effect_collected`.
  - Verify `Configuration` lens and `#panel-investigate` sub-modes `Effects` and `Config` render with zero `innerHTML`.
- **Real Chrome Verification**:
  - Confirm `Effects & Purity`, `Configuration`, and Investigate `Effects`/`Config` sub-modes render cleanly at `1280 x 800` with zero overflow.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `N1` | `EFFECTS_TABLE_VERSION = "1.0.0"` across 10 categories (`read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`); 5 distinct states (`declared_pure`, `no_known_effect_collected` — NEVER `"Pure"`, `has_known_effects`, `unknown_dynamic_effect`, `declared_pure_conflict`); per-context counts + denominators (`analyzed_modules`, `analyzed_functions`); per-function evidences (`file:line`, `api`, `category`); boundary call paths; `Effects & Purity` lens (Z0..Z3 + Treemap) with icon+label+pattern; Investigate sub-mode `Effects`; visible `v1.0.0` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N2` | Settings classes/dataclasses (`env_prefix`, fields, types, defaults vs required, doc gaps); literal env reads; `unresolved_dynamic` env lookups (AST expr + `file:line`); versioned config files (`pyproject.toml`); consumer roles (`definition`, `reader`, `secret_reader`, `receiver`, `none`); **TMaC secret non-collection invariant** (never read `.env`/unversioned local files or host `os.environ`, redact secret defaults to `"[REDACTED_SECRET_DEFAULT]"`, zero values/excerpts/reversible hashes collected/cached/exported); `Configuration` lens + Investigate sub-mode `Config` | `code_analysis` + `atlas_synthesis` + `publishing` + Security |

### Detailed Core Scenarios (Given-When-Then)

#### `N1`: Honest Purity Label & Visible Version
- **Given**: A function performs only pure arithmetic with no decorator declaration and zero dynamic calls.
- **When**: `N1` analysis and Cockpit rendering run.
- **Then**: The function state is `no_known_effect_collected`, UI never labels it simply `"Pure"`, non-color icon+label+pattern encoding renders on Z0..Z3/Treemap, and table version `v1.0.0` is visible.

#### `N1`: Declared Pure Conflict Detection
- **Given**: A function is explicitly declared pure and invokes `requests.get(...)` (`network`) on line 42.
- **When**: `N1` analysis runs.
- **Then**: The function resolves to `declared_pure_conflict` with evidence `{file, line: 42, api: "requests.get", category: "network"}` and contributes to its context's `network` count alongside explicit `analyzed_modules` and `analyzed_functions`.

#### `N2`: Secret Non-Collection & Redaction Canary
- **Given**: Repository has an untracked `.env` containing `API_KEY=CANARY_ENV`, process runs with host `os.environ["API_KEY"] = "CANARY_HOST"`, and `Settings` dataclass defines `api_key: str = "CANARY_DEFAULT"`.
- **When**: `N2` extraction, synthesis, caching, and UI export run.
- **Then**: `api_key` records logical name, definition `file:line`, consumer role, and default `"[REDACTED_SECRET_DEFAULT]"`; zero occurrences of `CANARY_ENV`, `CANARY_HOST`, `CANARY_DEFAULT`, excerpts, or reversible hashes exist anywhere in outputs or cache.

#### `N2`: Dynamic Environment Lookup Preserved Honestly
- **Given**: Module calls `os.getenv(build_key(name))` on line 18.
- **When**: `N2` extraction runs.
- **Then**: Lookup is emitted with kind `unresolved_dynamic`, raw AST expression `build_key(name)`, and exact `file:line` (`:18`), without guessing a key name or reading host `os.environ`.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `EFFECTS_TABLE_VERSION` | `"1.0.0"` | Displayed verbatim as `v1.0.0` in UI and serialized in payload |
| Effect categories | Exactly 10 canonical names | `read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue` |
| `no_known_effect_collected` label | UI / legend / export | Never rendered as bare `"Pure"` |
| Per-context effect counts | Every context summary | Always paired with `analyzed_modules` and `analyzed_functions` |
| Secret-named field default | Any literal default | Always replaced by `"[REDACTED_SECRET_DEFAULT]"` |
| `.env` / unversioned local file | Present on disk | Never opened or read |
| Host `os.environ` | Any env var set | Never inspected |
| Consumer role | Any config reference | Strictly one of `definition`, `reader`, `secret_reader`, `receiver`, `none` |

## 6. Resilience & Failure Mode Scenarios

- **Unlisted Third-Party Effectful Library**: Classified as `no_known_effect_collected` (never `"Pure"`), making static table limits transparent and auditable under `v1.0.0`.
- **Legacy Snapshot Without Wave 21 Fields**: `Effects & Purity` and `Configuration` lenses display an explicit unavailable notice rather than throwing errors or rendering zeros.
- **Syntax Error in Single Source File**: Emits explicit diagnostic without crashing batch analysis or fabricating purity/config rows.
- **Hostile Secret Value Format**: Even multiline, quoted, or encoded defaults on secret-named fields redact unconditionally to `"[REDACTED_SECRET_DEFAULT]"`.

## 7. Regression Anchors

- Wave 20 `#tab-investigate` sub-modes (`Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook`) remain intact alongside new `Effects` and `Config` sub-modes.
- Wave 19 `A2` architecture rules, `P2-05` coverage & Quality, `P2-02` source preview & navigation history, `P2-03` URL hash & Saved Views, `P2-04` Commits list, and `P2-06` Help dialog remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; all extraction, synthesis, and Cockpit rendering run locally over tracked snapshot data.
- **Security (TMaC)**: Enforces zero `.env`/unversioned file reads, zero host `os.environ` reads, unconditional `"[REDACTED_SECRET_DEFAULT]"` literal default redaction, zero secret values/excerpts/reversible hashes collected/cached/exported, and zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 21.
