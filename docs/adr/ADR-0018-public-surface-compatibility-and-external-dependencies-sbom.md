---
id: ADR-0018
title: "Public Surface Compatibility (N5) and External Dependencies, Lockfiles, Licenses & SBOM (N6)"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "code_analysis, atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language snapshot payloads with deterministic, versioned public_surface and external_deps structures preserving backward compatibility
  cross_context: true  # code_analysis extracts public symbols, CLI entries, and manifest/lockfile/SBOM facts via atl.contracts; atlas_synthesis computes PS001..PS010 diffs, transitive paths, and consumer attributions; publishing renders lenses, Investigate sub-modes, and Blueprint external boundary summary
  sre: true            # deterministic single-pass offline parsing bounded strictly to git-tracked repository manifests, lockfiles, notices, and optional SBOM/vulnerability artifacts; zero installer execution and zero network fetches
  tmac: true           # supply-chain safety invariant: zero subprocess installer execution (pip/uv/npm), zero network fetches, fail-closed "No vulnerability assessment" state (never "safe" by omission), explicit "License missing" state, untrusted manifest/SBOM JSON parsed strictly as data, zero innerHTML
  formal: false        # deterministic static AST extraction, lockfile parsing, and rule-based snapshot diffing over single-process snapshots without distributed consensus or concurrent state protocols
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle using auditable versioned rules (COMPAT_RULES_VERSION = "1.0.0") and IMPORT_TO_PACKAGE_TABLE
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0013
  - ADR-0016
  - ADR-0017
pre_yadr_minutes: []
---

# ADR-0018: Public Surface Compatibility (N5) and External Dependencies, Lockfiles, Licenses & SBOM (N6)

## Context

After Wave 21 ([ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md)) delivered Side Effects & Purity (`N1`) and Configuration & Secret References (`N2`), two critical architectural boundary surfaces remained invisible inside ATL:

1. **No Public Surface & Compatibility Analysis (`N5`)**: Maintainers could inspect module internals and symbol deltas, yet lacked a unified deterministic inventory of a repository's externally exposed contract (`__all__`, package exports, callable signatures, public DTO fields, enums, CLI commands via `@app.command`, and `[project.scripts]`). Comparing two snapshots could not systematically surface breaking structural changes under auditable rules, nor distinguish repositories with a declared versioning policy from those without one (where declaring a "breaking change" verdict overclaims intent).
2. **No External Dependencies, Lockfiles, Licenses & SBOM Map (`N6`)**: Architects could trace internal module imports, yet external package boundaries remained unparsed. Repositories carrying `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, or optional CycloneDX/SPDX SBOM and vulnerability reports had no offline way to distinguish direct vs transitive dependency paths, map internal imports to external packages, expose missing licenses, track version drift across snapshots, or surface summarized external boundaries on the Blueprint. Treating an absent vulnerability report as "safe" would also violate ATL's honesty invariant.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add deterministic **Public Surface & Potentially Incompatible Changes (`N5`)** governed by versioned rules `COMPAT_RULES_VERSION = "1.0.0"` (`PS001`..`PS010`) and **External Dependencies, Lockfiles, Licenses & SBOM (`N6`)** parsed strictly offline with zero installer execution and zero network fetches, surfacing explicit honesty states (`"License missing"`, `"No vulnerability assessment"`), reconcilable snapshot diffs, consumer attribution via auditable `IMPORT_TO_PACKAGE_TABLE`, and a summarized external boundary option on the Blueprint."

### 1. Public Surface & Potentially Incompatible Changes (`N5`)

- **Deterministic Surface Extraction**:
  - Extract strictly from tracked snapshot ASTs and manifests (`pyproject.toml`):
    - `__all__` declarations (explicit string literal lists/tuples/sets; dynamic `__all__` mutations flagged honestly without guessing).
    - Package exports (symbols re-exported from `__init__.py` or package entry modules).
    - Public callable signatures: positional-only, positional-or-keyword, `*args`, keyword-only, and `**kwargs` parameters, default presence/value representation, parameter type annotations, and return type annotations.
    - Public DTO fields: field name, type annotation, required vs defaulted status for dataclasses, `NamedTuple`, `TypedDict`, and Pydantic `BaseModel` subclasses.
    - Enums: enum class name, member names, and member values (`Enum`, `IntEnum`, `StrEnum`, `Flag`).
    - CLI commands: `@app.command` (and Typer/Click-style registered command functions) capturing command name, callback symbol, parameters, defaults, and `file:line`.
    - Console scripts: `[project.scripts]` entries from `pyproject.toml` capturing script name, target module/callable reference, and `file:line`.
- **Versioned Compatibility Rules (`COMPAT_RULES_VERSION = "1.0.0"`)**:
  - Every structural comparison between two snapshots evaluates deterministically against the versioned rule catalog `PS001`..`PS010`:
    - `PS001`: Public symbol or package export removed
    - `PS002`: Required parameter added (without default value)
    - `PS003`: Parameter removed or renamed
    - `PS004`: Positional parameter reordered or parameter kind narrowed (e.g., positional-or-keyword to keyword-only)
    - `PS005`: Parameter default removed or changed
    - `PS006`: Parameter type annotation narrowed or incompatibly changed
    - `PS007`: Return type annotation incompatibly changed
    - `PS008`: Public DTO field removed, renamed, made required, or type changed
    - `PS009`: Enum member removed or member value changed
    - `PS010`: CLI command (`@app.command`) or `[project.scripts]` entry point removed or renamed
  - Surface `COMPAT_RULES_VERSION` visibly (`v1.0.0`) wherever compatibility findings appear (lenses, sub-modes, tooltips, and exported diffs).
- **Honest Versioning Policy Verdict Semantics**:
  - When the repository declares a versioning policy (e.g., explicit SemVer/API contract marker in metadata or rules), breaking structural changes carry the label **`"potentially incompatible under rule <id>"`** (never asserting runtime breakage beyond static structural evidence).
  - When versioning policy is **undeclared**, the exact same structural changes are surfaced as **neutral structural changes** with rule reference `<id>` and **zero contract-break verdict** (`"Structural change (versioning policy undeclared)"`).
- **Reconcilable Before/After Diff**:
  - Across any two snapshots (`base` vs `head`), emit deterministic change entries (`added`, `removed`, `modified`) pairing exact before/after `file:line` locations, rule ID (`PS001`..`PS010` when applicable), symbol kind, and structured signature/field/value deltas so every row is auditable directly against source lines.
- **Cockpit Presentation**:
  - Surface Public Surface inventory, CLI/script entry points, compatibility rules version (`v1.0.0`), and before/after `file:line` snapshot diff in the Cockpit (`Public Surface` / Investigate `Surface` sub-mode and Diff integration).

### 2. External Dependencies, Lockfiles, Licenses & SBOM (`N6`)

- **Deterministic Offline Artifact Parsing (Zero Execution, Zero Network)**:
  - Parse strictly from git-tracked repository content (and explicitly supplied local report files if present):
    - `pyproject.toml` (direct dependencies, optional dependency groups, dev/dependency-groups, `[project.scripts]`).
    - `uv.lock` (resolved versions, package names, transitive dependency edges, license metadata when present).
    - `package.json` and `package-lock.json` (direct vs dev dependencies, resolved versions, lockfile dependency tree, license metadata when present).
    - `THIRD_PARTY_NOTICES.md` (declared third-party licenses/notices extracted as structured metadata).
    - Optional **CycloneDX** (JSON) and **SPDX** (JSON) SBOM artifacts.
    - Optional vulnerability report artifacts (e.g., OSV/Trivy/CycloneDX VEX-style JSON arrays attached to snapshot inputs).
  - **Hard Offline Invariant**: Zero installer execution (`pip`, `uv`, `npm`, `pnpm`, `yarn`, `cargo`), zero subprocess resolution, and zero outbound network fetches.
- **Direct vs Transitive Dependency Paths**:
  - Distinguish `direct` dependencies (declared in `pyproject.toml` or `package.json`) from `transitive` dependencies (reachable only via lockfile or SBOM edges).
  - Compute deterministic shortest **Transitive Dependency Path** chains from direct root packages to each transitive package (e.g., `app → httpx → httpcore → h11`) with cycle-safe traversal.
- **Consumer Module Attribution via Auditable `IMPORT_TO_PACKAGE_TABLE`**:
  - Attribute internal modules importing external packages via a single auditable, deterministic `IMPORT_TO_PACKAGE_TABLE` (mapping import top-level names whose distribution name differs, such as `PIL → pillow`, `yaml → pyyaml`, `cv2 → opencv-python`, `bs4 → beautifulsoup4`, `sklearn → scikit-learn`, plus normalized lowercase/hyphen-underscore matching).
  - Imports that match neither stdlib, nor internal repository packages, nor declared dependencies/table entries are emitted explicitly in **`unresolved_imports`** with exact `file:line` references (never silently dropped or guessed).
- **Explicit Honesty States**:
  - **`"License missing"`**: Any resolved package with no declared license across manifest, lockfile, SBOM, and `THIRD_PARTY_NOTICES.md` displays the exact state `"License missing"` (never blank, never assumed permissive).
  - **`"No vulnerability assessment"`**: When no vulnerability report artifact is supplied for a snapshot, the vulnerability status **MUST** render strictly as **`"No vulnerability assessment"`** — **NEVER** `"safe"`, `"clean"`, `"no vulnerabilities"`, or `0` by omission.
- **Snapshot Version Diffs**:
  - Comparing any two snapshots emits deterministic dependency deltas: `added`, `removed`, `upgraded`, `downgraded`, `version_changed` (non-monotonic/unparseable version strings), `scope_changed` (`direct` ↔ `transitive`), and license/vulnerability-state changes.
- **Summarized External Boundary on Blueprint**:
  - Provide an opt-in toggle on the Blueprint Graph to display external dependencies as summarized boundary nodes (grouped by ecosystem or direct package summary with edge counts and consumer attribution) so architects can inspect internal-to-external coupling without cluttering the internal context layout.

### 3. Cross-Context Contract Flow

- `code_analysis` extracts public surface records (`__all__`, package exports, signatures, DTO fields, enums, `@app.command`, `[project.scripts]`) and external dependency artifacts (`pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, optional CycloneDX/SPDX SBOM and vulnerability reports) strictly from snapshot content via `atl.contracts`.
- `atlas_synthesis` computes `PS001`..`PS010` snapshot compatibility diffs under `COMPAT_RULES_VERSION = "1.0.0"`, resolves direct vs transitive dependency paths, attributes consumer modules via `IMPORT_TO_PACKAGE_TABLE`, tracks `unresolved_imports`, applies explicit `"License missing"` and `"No vulnerability assessment"` states, and computes snapshot version diffs.
- `publishing` renders Public Surface inventory/diffs, External Dependencies/SBOM/license/vulnerability views, and the Blueprint summarized external boundary toggle using pure safe DOM construction (zero `innerHTML`).

## Alternatives Considered

### Alternative A: Run `uv pip freeze`, `pip list`, or `npm ls` to Resolve Dependencies
- **Pros:** Leverages native ecosystem resolvers for complex markers.
- **Cons:** Executes untrusted install/resolver subprocesses, depends on host environment state rather than the target snapshot, breaks offline reproducibility, and creates supply-chain execution risk.
- **Why rejected:** Violates the Hard Offline Invariant and Deterministic Collection Principle. Static lockfile and SBOM parsing is reproducible and safe.

### Alternative B: Emit `"Safe"` or `"0 Vulnerabilities"` When No Vulnerability Report Exists
- **Pros:** Simpler UI badge without conditional phrasing.
- **Cons:** Actively misleads reviewers into believing a security scan ran and passed when zero vulnerability data was supplied.
- **Why rejected:** Violates ATL's honesty invariant. Absence of a vulnerability artifact must always state `"No vulnerability assessment"`.

### Alternative C: Emit Unconditional `"Breaking Change"` Verdicts Without Checking Versioning Policy
- **Pros:** Shorter diff labels.
- **Cons:** Overclaims API contract violations in private apps, internal prototypes, or repositories without a declared SemVer/public-API policy.
- **Why rejected:** When versioning policy is declared, label findings `"potentially incompatible under rule <id>"`; when undeclared, emit neutral structural changes without a contract-break verdict.

### Alternative D: Unlisted Heuristic Import-to-Package Guessing
- **Pros:** Fewer entries in `unresolved_imports`.
- **Cons:** Silent misattribution when distribution names diverge from import names (e.g., `yaml` vs `pyyaml`, `PIL` vs `pillow`).
- **Why rejected:** An explicit, auditable `IMPORT_TO_PACKAGE_TABLE` paired with visible `unresolved_imports` keeps attribution reproducible and verifiable.

## Consequences

### Positive
- Maintainers gain an auditable inventory of public exports, signatures, DTOs, enums, CLI commands, and `[project.scripts]` with reconcilable before/after `file:line` diffs under `COMPAT_RULES_VERSION = "1.0.0"`.
- Security and architecture reviewers inspect direct vs transitive dependencies, license gaps (`"License missing"`), consumer modules, and SBOM/vulnerability artifacts completely offline with zero installer execution or network fetches.
- Explicit `"No vulnerability assessment"` prevents false safety assurances.
- Blueprint summarized external boundary option exposes internal-to-external coupling cleanly on demand.

### Negative
- Dynamic `__all__` construction, runtime monkey-patching, or non-standard installer lockfiles remain outside static extraction scope and surface explicit unresolved/unavailable markers.
- Repositories with custom import-to-distribution mappings outside `IMPORT_TO_PACKAGE_TABLE` show those imports in `unresolved_imports` until explicitly added to the table.

### Neutral
- Repositories lacking lockfiles, notices, SBOMs, or vulnerability reports still render honest empty/missing states rather than failing synthesis.

---

## Domain Model & Data Classification

- **`N5` Public Surface Structures**:
  - `COMPAT_RULES_VERSION = "1.0.0"`
  - Rule IDs: `PS001`..`PS010`.
  - Surface entry kinds: `export`, `callable`, `dto`, `enum`, `cli_command`, `project_script`.
  - Versioning policy state: `"declared"` (emits `"potentially incompatible under rule <id>"`) | `"undeclared"` (emits neutral structural change without contract-break verdict).
  - Diff record: `{rule_id, kind, symbol, change_type, classification, before_loc, after_loc, before_detail, after_detail}`.
- **`N6` External Dependencies & SBOM Structures**:
  - Dependency record: `{name, version, ecosystem, scope: "direct" | "transitive", license_status, license_value, vulnerability_status, vulnerabilities, transitive_paths, consumers}`.
  - Explicit sentinels: `"License missing"`, `"No vulnerability assessment"`.
  - Attribution table: `IMPORT_TO_PACKAGE_TABLE` + `unresolved_imports: [{module, file, line, import_name}]`.
  - Version diff record: `{name, ecosystem, change_type, before_version, after_version, scope_before, scope_after, license_before, license_after}`.
  - Blueprint summary: `{ecosystem, direct_count, transitive_count, license_missing_count, vuln_status, consumer_contexts}`.
- **Derived Data Classification**: Pure static derived metadata over git-tracked manifests, lockfiles, notices, and explicitly supplied SBOM/vulnerability artifacts; zero network data or executed subprocess output.

## Resilience, SRE & Capacity

- **Deterministic Offline Parsing**: `O(manifest + lockfile + AST nodes)` single-pass processing; zero installer subprocesses and zero network fetches.
- **Cycle-Safe Transitive Paths**: BFS/DFS shortest-path computation tracks visited sets to terminate cleanly on cyclic dependency graphs in lockfiles/SBOMs.
- **Backward Compatibility**: Legacy snapshots without Wave 22 `public_surface` or `external_deps` payloads degrade gracefully in UI views with explicit unavailable notices.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit synthesis).

## Threat Modeling & Security (TMaC — Offline Supply-Chain Safety)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| Arbitrary code execution via installer/resolver hooks (`setup.py`, `npm postinstall`) | Zero installer execution; manifests and lockfiles parsed strictly as inert text/TOML/JSON data. |
| SSRF / outbound data leakage during dependency resolution | Zero network fetches; strictly offline over tracked snapshot blobs and explicitly supplied local artifacts. |
| False security assurance when vulnerability scan is absent | Mandatory `"No vulnerability assessment"` state when no vulnerability artifact is supplied; never `"safe"` or `0` by omission. |
| Malformed/hostile SBOM or lockfile JSON crashing parser | Bounded error handling emitting explicit parse error diagnostics without halting unrelated synthesis. |
| XSS in Cockpit rendering of untrusted package names, notices, or signatures | Zero `innerHTML`; all tables, diffs, paths, and badges render strictly via `createElement` / `createTextNode` / `textContent`. |

## Compliance Gate

- [x] `N5` extracts `__all__`, package exports, signatures/params/defaults/types/returns, public DTO fields, enums, CLI commands (`@app.command`), and `[project.scripts]`
- [x] `N5` versioned compatibility rules `COMPAT_RULES_VERSION = "1.0.0"` (`PS001`..`PS010`)
- [x] `N5` breaking structural changes labeled `"potentially incompatible under rule <id>"` (or neutral structural change without contract-break verdict when versioning policy is undeclared)
- [x] `N5` reconcilable before/after `file:line` diff across any two snapshots
- [x] `N6` parses `pyproject.toml`, `uv.lock`, `package.json`/`package-lock.json`, `THIRD_PARTY_NOTICES.md`, optional CycloneDX/SPDX SBOM & vulnerability reports
- [x] `N6` zero installer execution and zero network fetches
- [x] `N6` direct vs transitive dependency paths
- [x] `N6` consumer module attribution via auditable `IMPORT_TO_PACKAGE_TABLE` with explicit unresolved imports
- [x] `N6` explicit `"License missing"` state and explicit `"No vulnerability assessment"` state (never `"safe"` by omission)
- [x] `N6` snapshot version diffs and summarized external boundary option on Blueprint
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0018](../specs/SPEC-0018-public-surface-compatibility-and-external-dependencies-sbom.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0016](./ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md), [ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md)
- Related Specs: [SPEC-0018](../specs/SPEC-0018-public-surface-compatibility-and-external-dependencies-sbom.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
