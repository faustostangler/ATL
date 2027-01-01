---
id: ADR-0020
title: "Declared Ownership & Authorship (N9), Structural Clones (N12), Delivery Pipeline Map (N14), and Runtime Artifact Overlay (A8)"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "git_history, code_analysis, atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language commit snapshots with versioned ownership_map, duplication_map, delivery_map, and runtime_overlay payloads preserving backward compatibility
  cross_context: true  # git_history supplies windowed author stats; code_analysis parses CODEOWNERS, docstrings, AST clones, delivery files, and runtime_overlay.json via atl.contracts; atlas_synthesis reconciles and aggregates; publishing renders lenses and inspector panes
  sre: true            # pure stdlib static parsers with zero PyYAML, zero subprocess execution, bounded AST clone bucketing, and client-side FileReader + JSON.parse overlay import
  tmac: true           # hard privacy/security/honesty invariants: zero personal data beyond git author strings, zero competence/availability inference, secrets logical names ONLY (never values), workflow presence != passing execution, unobserved != dead code, zero innerHTML
  formal: false        # deterministic static parsing, AST normalization, and set reconciliation without distributed consensus or runtime protocol verification
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle from repository files, ASTs, git history, and explicit optional artifacts
supersedes: []
related:
  - ADR-0002
  - ADR-0003
  - ADR-0004
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0013
  - ADR-0014
  - ADR-0017
  - ADR-0018
  - ADR-0019
pre_yadr_minutes: []
---

# ADR-0020: Declared Ownership & Authorship (N9), Structural Clones (N12), Delivery Pipeline Map (N14), and Runtime Artifact Overlay (A8)

## Context

After Wave 23 ([ADR-0019](./ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md)) delivered Persistence (`N3`), Event Flows (`N4`), Error Propagation (`N10`), and Concurrency (`N11`) maps, four critical engineering governance and operational correlation surfaces remained absent from ATL:

1. **No Declared Ownership vs Authorship Separation (`N9`)**: Maintainers needed to see who is explicitly declared responsible (`CODEOWNERS`, `pyproject.toml`, module/context docstrings) separately from who actually touched code across bounded git windows (`all`, `recent_20`, `recent_90d`) and the single `last_author`. Conflating historical commit counts with formal responsibility or inferring competence, availability, or intent violates ATL honesty invariants.
2. **No Deterministic Structural Clone Detection (`N12`)**: Architects lacked an auditable AST-level duplication map separating exact clones, identifier-renamed clones, and structural approximate clones while respecting exclusion tags (`generated`, `test`, `adapter`). Labeling structural duplication automatically as a defect overreaches AST facts.
3. **No Static Delivery Pipeline Map (`N14`)**: Reviewers had no offline, zero-execution view uniting CI workflows (`.github/workflows/*.yml|*.yaml`), `pyproject.toml`, `package.json`, `Makefile`, ordered stages, literal `run:` commands with `file:line`, job `needs:`, declared artifacts, CI `${{ secrets.NAME }}` logical references, and optional `ci_results.json` execution results. Adding PyYAML or running commands would violate ATL's stdlib-only and offline safety boundaries.
4. **No Optional Runtime Artifact Overlay (`A8`)**: Static dependency graphs cannot prove which edges executed at runtime. Teams possessing an optional `runtime_overlay.json` needed deterministic reconciliation against static edges and modules stamped with `commit_sha` provenance, strictly forbidding any dead-code claim for unobserved items or execution estimation when no artifact is supplied.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add four versioned, deterministic snapshot payloads: **`commit["ownership_map"]` (`N9`, `OWNERSHIP_RULES_VERSION = "1.0.0"`)**, **`commit["duplication_map"]` (`N12`, `CLONE_RULES_VERSION = "1.0.0"`)**, **`commit["delivery_map"]` (`N14`, `DELIVERY_RULES_VERSION = "1.0.0"`)**, and **`commit["runtime_overlay"]` (`A8`, `RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"`)**, plus per-module/per-context rollups (`module["ownership"]`, `context["ownership"]`, `module["clone_summary"]`), Cockpit lenses (`Ownership`, `Runtime Overlay`), and `#tab-investigate` panes (`#inv-pane-ownership`, `#inv-pane-duplication`, `#inv-pane-delivery`, `#inv-pane-runtime`). All parsers use pure Python stdlib with zero external YAML dependencies, zero subprocess/command execution, and zero `innerHTML` rendering."

### 1. Declared Ownership & Authorship (`N9`: `commit["ownership_map"]`)

- **Version Constant**: `OWNERSHIP_RULES_VERSION = "1.0.0"`.
- **Declaration Sources (Strictly Separated from Package Metadata)**:
  - `CODEOWNERS`, `.github/CODEOWNERS`, or `docs/CODEOWNERS` parsed top to bottom where the **last matching pattern wins**, recording exact 1-based `line` numbers and matched `pattern`.
  - `pyproject.toml` `[project.authors]` and `[project.maintainers]` parsed strictly as **package-level metadata** (`package_metadata`), never conflated with module-specific ownership.
  - Module files and context `__init__.py` docstrings parsed for structured `Owner:`, `Owners:`, `Maintainer:`, and `Maintainers:` fields with exact 1-based `line` numbers.
- **Strict Separation of Declared Ownership, Windowed Authorship, and Last Author**:
  - `declared_owners`: explicit entries from `CODEOWNERS` and docstrings only (empty list when undeclared).
  - `authorship_all`: full reachable commit authorship distribution up to the snapshot.
  - `authorship_recent_20`: bounded window over the last 20 commits touching the entity.
  - `authorship_recent_90d`: bounded window over commits within the 90 days ending at the snapshot commit date.
  - Every authorship window carries an explicit `period_label` and `denominator_commits` so concentration ratios are always auditable.
  - `last_author`: single most recent commit author string and commit SHA touching the entity.
- **Factual Caveats**:
  - Detect bot authors (such as `[bot]`, `dependabot`, `renovate`, `github-actions`) and squash/import commit subjects (such as `squash`, `initial import`, `vendor import`) and record them strictly as factual `caveats`.
- **Hard Privacy & Honesty Invariant**:
  - Store zero personal data beyond git author strings present in repository history and explicit owner handles declared in repository files.
  - Never infer author competence, availability, seniority, burnout, or intent. Always attach `privacy_notice` and `caveat`.

### 2. Structural Clones & Duplication (`N12`: `commit["duplication_map"]`)

- **Version Constant**: `CLONE_RULES_VERSION = "1.0.0"`.
- **Default Thresholds**:
  - `min_lines = 6`
  - `min_ast_nodes = 18`
  - `approx_similarity_threshold = 0.85`
- **Three Deterministic Normalization Rules**:
  1. `ast_exact_no_docstring` (emits `kind = "exact"`): AST dump stripped of docstrings and line/column metadata.
  2. `ast_alpha_renamed_literals_typed` (emits `kind = "renamed_identifiers"`): AST normalized with deterministic alpha-renaming of local identifiers and typed literal placeholders (preserving operator and control-flow structure).
  3. `ast_node_3gram_jaccard>=0.85` (emits `kind = "structural_approx"`): Jaccard similarity over sets of 3-grams of AST node type names reaching or exceeding `approx_similarity_threshold`.
- **Exclusion Tags & Disclosed Counts**:
  - Functions/blocks inside paths tagged `generated`, `test`, or `adapter` are excluded by default from clone group reporting while emitting exact visible counts under `excluded_counts` (`{"generated": N, "test": N, "adapter": N}`).
- **Per-Module Rollup**:
  - Attach `module["clone_summary"]` with clone group count, cloned lines, and highest clone kind present.
- **Hard Honesty Invariant**:
  - Structural duplication is an AST fact, **never** an automatic defect or refactoring verdict.
  - Semantic similarity without structural AST similarity is explicitly out of scope and disclosed in `caveat`.

### 3. CI, Build, Tests & Artifacts Map (`N14`: `commit["delivery_map"]`)

- **Version Constant**: `DELIVERY_RULES_VERSION = "1.0.0"`.
- **Pure Stdlib Static Parser Constraints**:
  - **Zero PyYAML** external dependency: parse `.github/workflows/*.yml` and `*.yaml` using a deterministic indentation-based stdlib parser.
  - **Zero subprocess/command execution**: read `pyproject.toml` (via stdlib `tomllib`), `package.json` (via stdlib `json`), `Makefile`, and optional `ci_results.json` strictly as inert text data.
- **Ordered Canonical Stages**:
  - Every discovered job, step, script, or Make target maps into one ordered stage sequence: `setup`, `install`, `verify`, `test`, `build`, `package`, `publish`.
- **Extracted Evidence**:
  - Literal `run:` commands with exact 1-based `file:line`.
  - Job dependency DAG via `needs:`.
  - Declared build/test artifacts linked to their producer job and step.
  - CI secret references matching `${{ secrets.NAME }}` recording **logical names ONLY, never values or hashes**.
- **Optional Execution Results & Honesty Notice**:
  - When `ci_results.json` is present in the repository, merge pass/fail/skipped statuses stamped with provenance.
  - When `ci_results.json` is absent, set `results_present = false` and emit an explicit `execution_notice`: workflow presence does not prove execution passed.

### 4. Optional Structured Runtime Artifact Overlay (`A8`: `commit["runtime_overlay"]`)

- **Version Constant**: `RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"`.
- **Dual Ingestion Path**:
  - Repository-side: read optional `runtime_overlay.json` tracked at the repository root (or configured path) during synthesis.
  - Client-side: allow loading a local `runtime_overlay.json` in the browser via pure `FileReader` + `JSON.parse` (zero server upload, zero `eval`, zero `innerHTML`).
- **Required Provenance Stamp**:
  - Every loaded overlay records `source`, `commit_sha`, `collected_at`, and `command_or_env`.
- **Static vs Observed Reconciliation**:
  - Reconcile static edges and modules against observed runtime calls into three explicit disjoint buckets:
    - `static_and_observed`
    - `static_only_unobserved`
    - `observed_only_unmatched`
  - Compute `commit_match`: `"exact"` when artifact `commit_sha` matches snapshot SHA (full or unambiguous prefix), `"mismatch"` when both exist and differ, or `"undeclared"` when artifact omits `commit_sha`.
- **Hard Honesty Invariant**:
  - Being unobserved in a runtime artifact **never** proves code is dead or unused.
  - Without a loaded runtime artifact, execution counts and runtime coverage are **never** estimated from static graphs. Always render explicit `availability_notice` / `unobserved_caveat`.

### 5. Cross-Context Contract Flow

- `git_history` provides commit author metadata, commit dates, and bot/squash subject signals needed for windowed authorship (`authorship_all`, `authorship_recent_20`, `authorship_recent_90d`, `last_author`).
- `code_analysis` executes pure stdlib static extraction for `CODEOWNERS`/docstrings/`pyproject.toml` (`N9`), normalized AST clone groups (`N12`), workflows/manifests/Makefiles/`ci_results.json` (`N14`), and optional `runtime_overlay.json` (`A8`) via `atl.contracts`.
- `atlas_synthesis` synthesizes `commit["ownership_map"]`, `commit["duplication_map"]`, `commit["delivery_map"]`, `commit["runtime_overlay"]`, and rollups `module["ownership"]`, `context["ownership"]`, and `module["clone_summary"]`.
- `publishing` adds the `Ownership` lens, `Runtime Overlay` lens, and `#inv-pane-ownership`, `#inv-pane-duplication`, `#inv-pane-delivery`, and `#inv-pane-runtime` panes using pure safe DOM construction (zero `innerHTML`).

## Alternatives Considered

### Alternative A: Add PyYAML to Parse GitHub Actions Workflows
- **Pros:** Handles full YAML 1.2 anchors and flow syntax out of the box.
- **Cons:** Introduces a new external runtime dependency and expands supply-chain surface for a narrow workflow subset.
- **Why rejected:** Use a deterministic pure stdlib indentation-aware parser scoped to workflow jobs, steps, `needs:`, `run:`, `uses:`, `with:`, artifacts, and `${{ secrets.NAME }}`.

### Alternative B: Infer Module Ownership from Highest Commit Count
- **Pros:** Populates an owner label for every file even when `CODEOWNERS` is absent.
- **Cons:** Conflates historical editing activity with organizational responsibility and risks inaccurate attribution after imports, reformats, or bot bumps.
- **Why rejected:** Strictly separate `declared_owners`, windowed authorship (`authorship_all`, `authorship_recent_20`, `authorship_recent_90d`), and `last_author`.

### Alternative C: Flag Structural Clones as Confirmed Bugs or Mark Unobserved Code as Dead
- **Pros:** Produces dramatic warning counters.
- **Cons:** False positives on intentional adapters, parallel domain validators, or unexercised runtime paths.
- **Why rejected:** Structural duplication is an AST fact, never an automatic defect label; unobserved runtime status never proves dead code.

## Consequences

### Positive
- Transparent separation of declared ownership, package metadata, bounded authorship windows, and bot/squash caveats with zero personal data beyond git author strings.
- Auditable, reproducible AST clone detection across three versioned normalization tiers with explicit exclusion counts.
- Offline, zero-execution CI/build/test/artifact mapping with logical-only secret references and explicit execution-absence honesty.
- Safe, provenance-stamped reconciliation of optional runtime traces against static graphs in both repository and browser-local workflows.

### Negative
- Complex YAML constructs (multi-document anchors, complex expressions) outside the stdlib parser subset are recorded as parse caveats rather than interpreted dynamically.
- Semantic clones that share zero structural AST similarity remain out of scope by design.

### Neutral
- Legacy cached Atlas payloads lacking Wave 24 keys degrade gracefully in lenses and `#tab-investigate` panes with explicit unavailable notices.

---

## Domain Model & Data Classification

- **`N9` (`commit["ownership_map"]`)**: `rules_version = "1.0.0"`, `package_metadata`, `by_module`, `by_context`, `caveats`, `summary`, `privacy_notice`, `caveat`; rollups `module["ownership"]` and `context["ownership"]`.
- **`N12` (`commit["duplication_map"]`)**: `rules_version = "1.0.0"`, `thresholds`, `groups`, `excluded_counts`, `summary`, `caveat`; rollup `module["clone_summary"]`.
- **`N14` (`commit["delivery_map"]`)**: `rules_version = "1.0.0"`, `stages`, `workflows`, `jobs`, `steps`, `artifacts`, `secret_references`, `sources_parsed`, `results_present`, `ci_results`, `summary`, `execution_notice`.
- **`A8` (`commit["runtime_overlay"]`)**: `schema_version = "1.0"`, `loaded`, `provenance`, `commit_match`, `reconciliation`, `summary`, `unobserved_caveat`, `availability_notice`.
- **Derived Data Classification**: Pure static derived metadata plus optional user-supplied `runtime_overlay.json` / `ci_results.json` artifacts; zero secret values, zero external network calls, zero live command execution.

## Resilience, SRE & Capacity

- **Zero External Dependencies**: Pure Python stdlib (`ast`, `hashlib`, `json`, `re`, `tomllib`) on the backend and pure `FileReader` + `JSON.parse` in the browser.
- **Bounded Clone Comparison**: Pairwise `ast_node_3gram_jaccard` runs strictly on eligible non-excluded blocks passing `min_lines` and `min_ast_nodes`, keeping synthesis fast and deterministic.
- **Backward Compatibility**: Snapshots without Wave 24 keys render honest unavailable states without errors.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit synthesis).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| Exposing CI secret values or tokens | Extract `${{ secrets.NAME }}` logical names ONLY; never read env values, files, or store hashes. |
| Arbitrary code/command execution from Makefiles, `package.json`, or workflows | Pure static text parsing; zero `subprocess`, `os.system`, or shell invocation. |
| Personal data leakage or speculative HR inference in ownership maps | Git author strings and explicit repo declarations only; zero inference of competence, availability, or intent. |
| Malicious client-side `runtime_overlay.json` injection / XSS | Browser import uses `FileReader` + `JSON.parse` with strict schema validation and zero `innerHTML`. |
| False defect/dead-code claims from clones or unobserved runtime traces | Mandatory caveats stating duplication != defect, workflow presence != passing run, and unobserved != dead code. |

## Compliance Gate

- [x] `N9` (`OWNERSHIP_RULES_VERSION = "1.0.0"`) specifies `CODEOWNERS` last-match-wins with 1-based line numbers, separate `pyproject.toml` package metadata, docstring owner fields, strict separation of `declared_owners` / windowed authorship (`authorship_all`, `authorship_recent_20`, `authorship_recent_90d`) / `last_author`, bot/squash caveats, and privacy/no-inference invariant
- [x] `N12` (`CLONE_RULES_VERSION = "1.0.0"`) specifies `min_lines = 6`, `min_ast_nodes = 18`, `approx_similarity_threshold = 0.85`, three normalization rules (`ast_exact_no_docstring`, `ast_alpha_renamed_literals_typed`, `ast_node_3gram_jaccard>=0.85`), exclusion tags (`generated`, `test`, `adapter`) with visible counts, and non-defect/non-semantic caveat
- [x] `N14` (`DELIVERY_RULES_VERSION = "1.0.0"`) specifies pure stdlib parsing (zero PyYAML, zero subprocess), ordered stages (`setup`, `install`, `verify`, `test`, `build`, `package`, `publish`), literal `run:` with 1-based `file:line`, `needs:`, producer-linked artifacts, logical-only `${{ secrets.NAME }}`, and explicit absent `ci_results.json` notice
- [x] `A8` (`RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"`) specifies repo or client-side `FileReader` + `JSON.parse` ingestion, provenance (`source`, `commit_sha`, `collected_at`, `command_or_env`), reconciliation buckets (`static_and_observed`, `static_only_unobserved`, `observed_only_unmatched`), `commit_match` (`exact` / `mismatch` / `undeclared`), and unobserved != dead-code / no-estimation invariants
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0020](../specs/SPEC-0020-ownership-duplication-delivery-runtime.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md), [ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md), [ADR-0018](./ADR-0018-public-surface-compatibility-and-external-dependencies-sbom.md), [ADR-0019](./ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md)
- Related Specs: [SPEC-0020](../specs/SPEC-0020-ownership-duplication-delivery-runtime.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
