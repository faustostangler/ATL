# SPEC-0018: Public Surface Compatibility (N5) and External Dependencies, Lockfiles, Licenses & SBOM (N6)

**Linked ADR:** [ADR-0018](../adr/ADR-0018-public-surface-compatibility-and-external-dependencies-sbom.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `code_analysis`, `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 22** of ATL (Code Atlas), implementing [ADR-0018](../adr/ADR-0018-public-surface-compatibility-and-external-dependencies-sbom.md):

- **`N5` (Public Surface & Potentially Incompatible Changes)**: Deterministic extraction of `__all__`, package exports, signatures/params/defaults/types/returns, public DTO fields, enums, CLI commands (`@app.command`), and `[project.scripts]`; versioned compatibility rules (`COMPAT_RULES_VERSION = "1.0.0"`, `PS001`..`PS010`); breaking structural changes labeled `"potentially incompatible under rule <id>"` (or neutral structural change without contract-break verdict when versioning policy is undeclared); reconcilable before/after `file:line` diff across any two snapshots.
- **`N6` (External Dependencies, Lockfiles, Licenses & SBOM)**: Deterministic offline parsing of `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, optional CycloneDX/SPDX SBOM and vulnerability reports (zero installer execution, zero network fetches); direct vs transitive dependency paths; consumer module attribution via auditable `IMPORT_TO_PACKAGE_TABLE` with explicit unresolved imports; explicit `"License missing"` state; explicit `"No vulnerability assessment"` state (never `"safe"` by omission); snapshot version diffs; summarized external boundary option on Blueprint.

### Exit Criteria
1. Per-requirement evidence table linking `N5` and `N6` (including offline/no-installer/no-network and honesty-state checks) to implementation diff and passing test output.
2. Passing unit, property, contract, security/offline, and UI/DOM verification tests.
3. Real Chrome verification confirming Public Surface inventory/diff views, External Dependencies/SBOM/license/vulnerability views, and the Blueprint summarized external boundary toggle render cleanly with zero `innerHTML`.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Public Surface & Compatibility (`N5`)**:
  - Extracts `__all__`, package exports, callable signatures (params, kinds, defaults, type annotations, return types), public DTO fields (dataclass, `NamedTuple`, `TypedDict`, Pydantic `BaseModel`), enums (members and values), CLI commands (`@app.command`), and `[project.scripts]` entries deterministically with exact `file:line` provenance.
  - Uses a single versioned compatibility rule catalog `COMPAT_RULES_VERSION = "1.0.0"` containing rules `PS001`..`PS010`:
    - `PS001` (export/symbol removed)
    - `PS002` (required param added)
    - `PS003` (param removed or renamed)
    - `PS004` (positional param reordered or kind narrowed)
    - `PS005` (param default removed or changed)
    - `PS006` (param type narrowed/changed incompatibly)
    - `PS007` (return type changed incompatibly)
    - `PS008` (DTO field removed, renamed, made required, or type changed)
    - `PS009` (enum member removed or value changed)
    - `PS010` (CLI command or `[project.scripts]` entry removed or renamed)
  - When versioning policy is declared, breaking structural findings carry the exact label **`"potentially incompatible under rule <id>"`**.
  - When versioning policy is **undeclared**, structural changes render as **neutral structural changes** with rule reference `<id>` and **zero contract-break verdict**.
  - Every diff entry across any two snapshots pairs reconcilable `before` and `after` `file:line` locations.
  - Active `COMPAT_RULES_VERSION` (`v1.0.0`) is displayed visibly in UI headers, legends, tooltips, and exported diff payloads.
- **External Dependencies, Lockfiles, Licenses & SBOM (`N6`)**:
  - Parses tracked `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, optional CycloneDX/SPDX SBOM JSON, and optional vulnerability report JSON strictly as inert data.
  - **Hard Offline Invariant**: Zero installer execution (`pip`, `uv`, `npm`, `pnpm`, `yarn`, etc.) and zero outbound network fetches.
  - Distinguishes `direct` vs `transitive` dependencies and computes cycle-safe **Transitive Dependency Path** chains from direct roots.
  - Attributes consumer modules strictly via auditable `IMPORT_TO_PACKAGE_TABLE` (plus normalized exact name matching); unmatched non-stdlib, non-internal imports appear explicitly in `unresolved_imports` with `file:line`.
  - Any dependency lacking license metadata displays the exact state **`"License missing"`**.
  - Any snapshot without a supplied vulnerability report artifact displays the exact state **`"No vulnerability assessment"`** — **NEVER** `"safe"`, `"clean"`, or `0` vulnerabilities by omission.
  - Snapshot version diffs report `added`, `removed`, `upgraded`, `downgraded`, `version_changed`, `scope_changed`, and license/vulnerability changes deterministically.
  - Blueprint exposes an opt-in summarized external boundary option aggregating external dependencies without altering internal layout semantics when disabled.
- **Error Algebra**:
  - Unparseable Python files, malformed TOML/JSON lockfiles, or invalid CycloneDX/SPDX SBOM documents emit explicit typed parse diagnostics without crashing batch synthesis or fabricating empty-safe states.
  - Dynamic `__all__` expressions (e.g., list concatenation of variables) emit an explicit unresolved marker rather than guessing exports.
  - Missing snapshot fields in legacy payloads degrade gracefully in UI views with honest unavailable notices.
- **Property Invariants**:
  - **Surface Determinism**: Extracting and diffing two identical snapshot pairs under `COMPAT_RULES_VERSION = "1.0.0"` yields byte-identical `public_surface` and diff outputs.
  - **Policy Honesty**: Whenever `versioning_policy == "undeclared"`, zero diff entries contain `"potentially incompatible"` or `"breaking"` verdicts.
  - **Offline Execution Guarantee**: During `N6` parsing of adversarial manifests/lockfiles, zero subprocess calls to package installers and zero socket/HTTP connections occur.
  - **No Safe-by-Omission**: When `vulnerability_report` is absent (`None`), every dependency and summary renders `"No vulnerability assessment"` and zero occurrences of `"safe"` or `"clean"` appear as vulnerability status.
  - **License Honesty**: When a package lacks license metadata across manifest, lockfile, SBOM, and `THIRD_PARTY_NOTICES.md`, its `license_status` equals `"License missing"`.
  - **Transitive Path Soundness**: Every edge along a reported `Transitive Dependency Path` exists in the parsed lockfile or SBOM graph, starts at a `direct` dependency, ends at the target `transitive` dependency, and contains zero duplicate nodes (simple cycle-free path).
  - **Attribution Auditability**: Every internal-to-external consumer link originates from normalized exact name match or an explicit entry in `IMPORT_TO_PACKAGE_TABLE`; all remaining unmatched external imports appear in `unresolved_imports`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across repositories with `__all__`, re-exports, typed callables, dataclasses/DTOs, enums, `@app.command` CLIs, `[project.scripts]`, `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, CycloneDX/SPDX SBOMs, vulnerability reports, and cyclic transitive graphs.
  - [x] Every postcondition fails on a defective implementation (missing `PS001`..`PS010` rule, missing `v1.0.0`, verdict emitted when versioning policy is undeclared, missing `before`/`after` `file:line`, subprocess installer call or network fetch, `"safe"` emitted when vulnerability report is absent, blank license instead of `"License missing"`, silent drop of unresolved imports, cyclic infinite loop in transitive paths).
  - [x] Zero dead or unreachable acceptance IDs across `N5` and `N6`.

## 3. Verification Strategy

- **Unit & Contract Tests (`code_analysis`, `atlas_synthesis`)**:
  - Verify extraction of `__all__`, package exports, signatures/params/defaults/types/returns, public DTO fields, enums, `@app.command`, and `[project.scripts]`.
  - Verify `COMPAT_RULES_VERSION == "1.0.0"` and trigger tests covering every rule `PS001` through `PS010`.
  - Verify declared vs undeclared versioning policy labeling (`"potentially incompatible under rule <id>"` vs neutral structural change with zero contract-break verdict).
  - Verify reconcilable before/after `file:line` diff across two snapshots.
  - Verify parsing of `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, CycloneDX JSON, SPDX JSON, and optional vulnerability reports.
  - Verify direct vs transitive classification, cycle-safe shortest transitive dependency paths, `IMPORT_TO_PACKAGE_TABLE` consumer attribution, `unresolved_imports`, `"License missing"`, `"No vulnerability assessment"`, and snapshot version diffs.
- **Offline Supply-Chain Security Tests**:
  - Monkeypatch `subprocess.run`/`Popen` and `urllib`/`socket` to fail immediately on call during `N6` tests; assert zero invocations across all fixture formats.
- **UI / DOM Verification (`publishing`)**:
  - Verify Public Surface views show `v1.0.0`, rule IDs, policy-aware labels, and clickable before/after `file:line` links.
  - Verify External Dependencies views show direct/transitive badges, paths, consumers, unresolved imports, `"License missing"`, `"No vulnerability assessment"`, and snapshot version diffs.
  - Verify Blueprint summarized external boundary toggle works cleanly with zero `innerHTML`.
- **Real Chrome Verification**:
  - Confirm Public Surface, External Dependencies/SBOM, and Blueprint external boundary toggle render cleanly at `1280 x 800` with zero overflow.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `N5` | Deterministic extraction of `__all__`, package exports, signatures/params/defaults/types/returns, public DTO fields, enums, CLI commands (`@app.command`), `[project.scripts]`; versioned `COMPAT_RULES_VERSION = "1.0.0"` (`PS001`..`PS010`); breaking structural changes labeled `"potentially incompatible under rule <id>"` (or neutral structural change without contract-break verdict when versioning policy is undeclared); reconcilable before/after `file:line` diff across any two snapshots | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N6` | Offline parsing of `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, optional CycloneDX/SPDX SBOM & vulnerability reports (zero installer execution, zero network fetches); direct vs transitive dependency paths; consumer attribution via auditable `IMPORT_TO_PACKAGE_TABLE` with explicit unresolved imports; explicit `"License missing"` and `"No vulnerability assessment"` states (never `"safe"` by omission); snapshot version diffs; summarized external boundary option on Blueprint | `code_analysis` + `atlas_synthesis` + `publishing` + Security |

### Detailed Core Scenarios (Given-When-Then)

#### `N5`: Potentially Incompatible Rule Triggered (Declared Policy)
- **Given**: Snapshot A exports `fetch(url: str, timeout: int = 30) -> Response` at `src/pkg/client.py:12`; Snapshot B removes the default on `timeout` and adds required param `retries: int` at `src/pkg/client.py:14`, with versioning policy declared.
- **When**: `N5` diff runs under `COMPAT_RULES_VERSION = "1.0.0"`.
- **Then**: Output emits findings under `PS002` and `PS005` labeled `"potentially incompatible under rule PS002"` and `"potentially incompatible under rule PS005"` with `before_loc = "src/pkg/client.py:12"` and `after_loc = "src/pkg/client.py:14"`.

#### `N5`: Neutral Structural Change (Undeclared Policy)
- **Given**: The exact same structural change occurs in a repository with versioning policy `undeclared`.
- **When**: `N5` diff runs.
- **Then**: Findings reference `PS002` and `PS005` as neutral structural changes with zero `"potentially incompatible"` or contract-break verdict.

#### `N6`: No Vulnerability Assessment by Default
- **Given**: Repository contains `pyproject.toml` and `uv.lock` with resolved package `httpx 0.27.0`, no license field, and zero vulnerability report artifact.
- **When**: `N6` parsing and Cockpit rendering run.
- **Then**: `httpx` reports `license_status = "License missing"` and `vulnerability_status = "No vulnerability assessment"`; zero installer subprocesses and zero network requests execute.

#### `N6`: Consumer Attribution & Unresolved Imports
- **Given**: Module `src/app/parse.py:5` imports `yaml` (mapped in `IMPORT_TO_PACKAGE_TABLE` to `pyyaml`) and line 6 imports `mystery_ext` (not stdlib, internal, or mapped).
- **When**: `N6` consumer attribution runs.
- **Then**: `src/app/parse.py` is attributed as a consumer of `pyyaml` and `mystery_ext` appears in `unresolved_imports` with `src/app/parse.py:6`.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `COMPAT_RULES_VERSION` | `"1.0.0"` | Displayed verbatim as `v1.0.0` in UI and serialized in payload |
| Compatibility rules | `PS001`..`PS010` | Exact 10 deterministic structural rules |
| Undeclared versioning policy | `versioning_policy == "undeclared"` | Neutral structural change only; zero contract-break verdict |
| Snapshot diff locations | Every `N5` diff row | Reconcilable `before_loc` and `after_loc` (`file:line` when present) |
| Missing package license | Absent across manifest/lock/SBOM/notices | Exact sentinel `"License missing"` |
| Missing vulnerability artifact | Absent or `None` | Exact sentinel `"No vulnerability assessment"` (never `"safe"`) |
| Installer subprocesses | `pip`, `uv`, `npm`, `pnpm`, `yarn` | 0 invocations |
| Network fetches | HTTP/HTTPS/socket | 0 invocations |
| Transitive dependency path | Cyclic lockfile/SBOM graph | Terminates cleanly; simple path without repeated nodes |

## 6. Resilience & Failure Mode Scenarios

- **Malformed Lockfile or SBOM JSON**: Emits typed diagnostic error without crashing unrelated repository synthesis or fabricating `"safe"` / empty-clean claims.
- **Dynamic `__all__` Construction**: Flags symbol export list as unresolved/dynamic rather than guessing runtime exports.
- **Cyclic Transitive Dependency Graph**: Visited-set tracking guarantees termination and deterministic shortest-path output.
- **Legacy Snapshot Without Wave 22 Fields**: UI displays honest unavailable notices instead of uncaught errors or fabricated zeros.

## 7. Regression Anchors

- Wave 21 `N1` (`Effects & Purity` lens, `Effects` sub-mode, `v1.0.0`) and `N2` (`Configuration` lens, `Config` sub-mode, secret redaction invariants) remain intact.
- Wave 20 `#tab-investigate` sub-modes (`Query & Table`, `Compare`, `Path Finder`, `What-If Cut`, `Notebook`) remain intact.
- Wave 19 `A2`, `P2-05`, `P2-02`, `P2-03`, `P2-04`, and `P2-06` remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; all extraction, synthesis, and Cockpit rendering operate strictly offline over tracked snapshot artifacts.
- **Security (TMaC)**: Enforces zero installer execution, zero network fetches, fail-closed `"No vulnerability assessment"` and `"License missing"` honesty states, safe inert parsing of untrusted manifests/SBOMs, and zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 22.
