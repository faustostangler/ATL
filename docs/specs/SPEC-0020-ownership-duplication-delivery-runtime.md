# SPEC-0020: Declared Ownership & Authorship (N9), Structural Clones (N12), Delivery Pipeline Map (N14), and Runtime Artifact Overlay (A8)

**Linked ADR:** [ADR-0020](../adr/ADR-0020-ownership-duplication-delivery-runtime.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `git_history`, `code_analysis`, `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 24** of ATL (Code Atlas), implementing [ADR-0020](../adr/ADR-0020-ownership-duplication-delivery-runtime.md):

- **`N9` (`commit["ownership_map"]`, `module["ownership"]`, `context["ownership"]`)**: Versioned (`OWNERSHIP_RULES_VERSION = "1.0.0"`) separation of declared ownership (`CODEOWNERS` last-match-wins, module/context `__init__.py` docstring fields), separate `pyproject.toml` package metadata, bounded authorship windows (`authorship_all`, `authorship_recent_20`, `authorship_recent_90d` with explicit period label and denominator), `last_author`, and bot/squash factual caveats.
- **`N12` (`commit["duplication_map"]`, `module["clone_summary"]`)**: Versioned (`CLONE_RULES_VERSION = "1.0.0"`) deterministic AST clone detection (`min_lines = 6`, `min_ast_nodes = 18`, `approx_similarity_threshold = 0.85`) across three normalization rules (`ast_exact_no_docstring`, `ast_alpha_renamed_literals_typed`, `ast_node_3gram_jaccard>=0.85`), exclusion tags (`generated`, `test`, `adapter`) with visible excluded counts, and non-defect/non-semantic caveat.
- **`N14` (`commit["delivery_map"]`)**: Versioned (`DELIVERY_RULES_VERSION = "1.0.0"`) pure stdlib static parser (zero PyYAML, zero subprocess execution) over `.github/workflows/*.yml|*.yaml`, `pyproject.toml`, `package.json`, `Makefile`, and optional `ci_results.json`, producing ordered stages (`setup`, `install`, `verify`, `test`, `build`, `package`, `publish`), literal `run:` commands with 1-based `file:line`, `needs:`, producer-linked artifacts, logical-only `${{ secrets.NAME }}`, and explicit execution-absence notice.
- **`A8` (`commit["runtime_overlay"]`)**: Versioned (`RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"`) optional runtime artifact overlay loaded from repository `runtime_overlay.json` or client-side via pure `FileReader` + `JSON.parse`, reconciling static edges/modules into `static_and_observed`, `static_only_unobserved`, and `observed_only_unmatched` with `commit_match` (`exact`, `mismatch`, `undeclared`) and mandatory unobserved/no-estimation invariants.
- **UI Views**: Cockpit lenses `Ownership` and `Runtime Overlay`, plus `#tab-investigate` sub-panes `#inv-pane-ownership`, `#inv-pane-duplication`, `#inv-pane-delivery`, and `#inv-pane-runtime`.

### Exit Criteria
1. Per-requirement evidence table linking `N9`, `N12`, `N14`, and `A8` payload contracts, UI views, and honesty invariants to implementation diff and passing tests.
2. Passing unit, property, contract, and UI/DOM verification tests covering every schema field, constant, rollup, and caveat.
3. Real Chrome verification confirming `Ownership` lens, `Runtime Overlay` lens, and all four `#inv-pane-*` panes render cleanly with zero `innerHTML` and client-side `FileReader` overlay import works offline.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Exact JSON Payload Schemas

### 2.1 Ownership Map (`N9`: `commit["ownership_map"]`, `module["ownership"]`, `context["ownership"]`)

```json
{
  "rules_version": "1.0.0",
  "package_metadata": {
    "source": "pyproject.toml",
    "authors": [{"name": "<name>", "email": "<email_or_null>"}],
    "maintainers": [{"name": "<name>", "email": "<email_or_null>"}]
  },
  "codeowners_sources": [
    {"path": ".github/CODEOWNERS", "rule_count": 4}
  ],
  "by_module": {
    "<module_name>": {
      "declared_owners": [
        {
          "owner": "<@team_or_handle>",
          "source": "codeowners | docstring",
          "file": "<repo_rel_path>",
          "line": 12,
          "pattern": "<glob_pattern_or_null>"
        }
      ],
      "declaration_status": "declared | undeclared",
      "authorship_all": {
        "period_label": "all reachable commits",
        "denominator_commits": 25,
        "authors": [{"author": "<git_author_str>", "commits": 15, "share": 0.6, "is_bot": false}]
      },
      "authorship_recent_20": {
        "period_label": "last 20 commits",
        "denominator_commits": 20,
        "authors": [{"author": "<git_author_str>", "commits": 12, "share": 0.6, "is_bot": false}]
      },
      "authorship_recent_90d": {
        "period_label": "last 90 days",
        "denominator_commits": 10,
        "authors": [{"author": "<git_author_str>", "commits": 7, "share": 0.7, "is_bot": false}]
      },
      "last_author": {"author": "<git_author_str>", "commit_sha": "<sha>", "date": "<iso8601>"},
      "caveats": ["<bot_author_or_squash_import_factual_caveat>"]
    }
  },
  "by_context": {
    "<context_name>": {
      "declared_owners": [],
      "declaration_status": "declared | undeclared",
      "authorship_all": {"period_label": "all reachable commits", "denominator_commits": 0, "authors": []},
      "authorship_recent_20": {"period_label": "last 20 commits", "denominator_commits": 0, "authors": []},
      "authorship_recent_90d": {"period_label": "last 90 days", "denominator_commits": 0, "authors": []},
      "last_author": null,
      "caveats": []
    }
  },
  "caveats": [
    {"kind": "bot_author | squash_or_import", "subject_or_author": "<text>", "commit_sha": "<sha>", "note": "<factual_note>"}
  ],
  "summary": {
    "total_modules": 0,
    "declared_modules": 0,
    "undeclared_modules": 0,
    "total_contexts": 0,
    "declared_contexts": 0,
    "bot_commits_detected": 0,
    "squash_import_commits_detected": 0
  },
  "privacy_notice": "Uses only git author strings and repository declarations. Zero additional personal data is collected.",
  "caveat": "Ownership declarations, package metadata, historical authorship windows, and last author are distinct facts. Zero inference of competence, availability, or intent is made."
}
```

- `module["ownership"]` mirrors `commit["ownership_map"]["by_module"][module_name]`.
- `context["ownership"]` mirrors `commit["ownership_map"]["by_context"][context_name]`.

### 2.2 Duplication Map (`N12`: `commit["duplication_map"]`, `module["clone_summary"]`)

```json
{
  "rules_version": "1.0.0",
  "thresholds": {
    "min_lines": 6,
    "min_ast_nodes": 18,
    "approx_similarity_threshold": 0.85
  },
  "groups": [
    {
      "id": "<deterministic_clone_group_id>",
      "kind": "exact | renamed_identifiers | structural_approx",
      "rule": "ast_exact_no_docstring | ast_alpha_renamed_literals_typed | ast_node_3gram_jaccard>=0.85",
      "similarity": 1.0,
      "ast_nodes": 34,
      "line_count": 12,
      "instances": [
        {
          "module": "<module_name>",
          "symbol": "<qualname>",
          "file": "<repo_rel_path>",
          "start_line": 10,
          "end_line": 21
        }
      ]
    }
  ],
  "excluded_counts": {
    "generated": 0,
    "test": 0,
    "adapter": 0
  },
  "summary": {
    "group_count": 0,
    "exact_groups": 0,
    "renamed_groups": 0,
    "approx_groups": 0,
    "duplicated_instances": 0,
    "excluded_total": 0
  },
  "caveat": "Structural duplication is an AST fact, never an automatic defect label. Semantic similarity without structural AST similarity is out of scope."
}
```

- `module["clone_summary"]`:
```json
{
  "group_count": 0,
  "instance_count": 0,
  "cloned_lines": 0,
  "highest_kind": "none | exact | renamed_identifiers | structural_approx"
}
```

### 2.3 Delivery Map (`N14`: `commit["delivery_map"]`)

```json
{
  "rules_version": "1.0.0",
  "stages": ["setup", "install", "verify", "test", "build", "package", "publish"],
  "sources_parsed": [
    {"path": ".github/workflows/ci.yml", "kind": "github_workflow"}
  ],
  "workflows": [
    {"name": "<workflow_name>", "file": ".github/workflows/ci.yml", "triggers": ["push", "pull_request"]}
  ],
  "jobs": [
    {
      "id": "<workflow_file::job_id>",
      "workflow_file": ".github/workflows/ci.yml",
      "job_id": "test",
      "needs": ["lint"],
      "stages": ["setup", "install", "test"],
      "steps": [
        {
          "name": "Run pytest",
          "stage": "test",
          "run": "pytest -q",
          "uses": null,
          "file": ".github/workflows/ci.yml",
          "line": 28
        }
      ]
    }
  ],
  "artifacts": [
    {
      "name": "dist-bundle",
      "producer_job": "<workflow_file::job_id>",
      "producer_step": "Upload artifact",
      "file": ".github/workflows/ci.yml",
      "line": 42
    }
  ],
  "secret_references": [
    {
      "name": "PYPI_TOKEN",
      "file": ".github/workflows/release.yml",
      "line": 31,
      "job_id": "publish"
    }
  ],
  "results_present": false,
  "ci_results": null,
  "summary": {
    "source_count": 0,
    "workflow_count": 0,
    "job_count": 0,
    "step_count": 0,
    "artifact_count": 0,
    "secret_reference_count": 0
  },
  "execution_notice": "No ci_results.json artifact is present. Workflow presence does not prove execution passed."
}
```

### 2.4 Runtime Artifact Overlay (`A8`: `commit["runtime_overlay"]`)

```json
{
  "schema_version": "1.0",
  "loaded": true,
  "provenance": {
    "source": "runtime_overlay.json",
    "commit_sha": "<sha_or_null>",
    "collected_at": "<iso8601_or_null>",
    "command_or_env": "<command_or_env_description>"
  },
  "commit_match": "exact | mismatch | undeclared",
  "reconciliation": {
    "static_and_observed": [
      {"kind": "edge | module", "id": "<source->target_or_module>", "observed_count": 4}
    ],
    "static_only_unobserved": [
      {"kind": "edge | module", "id": "<source->target_or_module>"}
    ],
    "observed_only_unmatched": [
      {"kind": "edge | module", "id": "<source->target_or_module>", "observed_count": 1}
    ]
  },
  "summary": {
    "static_and_observed_count": 0,
    "static_only_unobserved_count": 0,
    "observed_only_unmatched_count": 0
  },
  "unobserved_caveat": "Unobserved in a runtime artifact never proves dead or unused code.",
  "availability_notice": "Runtime overlay loaded from runtime_overlay.json."
}
```

When no `runtime_overlay.json` is present: `loaded = false`, `provenance = null`, `commit_match = "undeclared"`, reconciliation arrays are `[]`, and `availability_notice` explicitly states no runtime artifact is loaded and execution is never estimated from static graphs.

## 3. UI Surfaces & Lenses

| Surface | Identifier / Lens | Purpose & Mandatory Controls |
| :--- | :--- | :--- |
| Blueprint Lens | `Ownership` | Colors modules by declaration status / concentration window selector (`all`, `recent_20`, `recent_90d`, `declared_only`); legend declares `OWNERSHIP_RULES_VERSION = "1.0.0"` and privacy/no-inference caveat. |
| Blueprint Lens | `Runtime Overlay` | Colors nodes/edges by `static_and_observed`, `static_only_unobserved`, `observed_only_unmatched`; shows `commit_match` badge (`exact` / `mismatch` / `undeclared`), provenance stamp, and client-side `FileReader` + `JSON.parse` upload button; displays unobserved != dead-code caveat. |
| Investigate Pane | `#inv-pane-ownership` | Displays separate `declared_owners`, `package_metadata`, windowed authorship tables with explicit period label & denominator, `last_author`, bot/squash caveats, and `privacy_notice`. |
| Investigate Pane | `#inv-pane-duplication` | Displays `CLONE_RULES_VERSION = "1.0.0"`, thresholds, clone groups filterable by `exact`, `renamed_identifiers`, `structural_approx`, visible `excluded_counts` (`generated`, `test`, `adapter`), and non-defect caveat. |
| Investigate Pane | `#inv-pane-delivery` | Displays ordered stage pipeline (`setup`..`publish`), job `needs:` edges, literal `run:` commands with clickable `file:line`, producer-linked artifacts, logical-only `${{ secrets.NAME }}` table, and `execution_notice` when `ci_results.json` is absent. |
| Investigate Pane | `#inv-pane-runtime` | Displays provenance metadata (`source`, `commit_sha`, `collected_at`, `command_or_env`), `commit_match`, client-side `runtime_overlay.json` file input (`FileReader` + `JSON.parse`), three reconciliation lists, and mandatory unobserved caveat. |

All rendering uses pure safe DOM construction (`createElement` / `createTextNode` / `textContent`) with zero `innerHTML`.

## 4. Domain Invariants, Error Algebra & Vacuity Check

- **`N9` Invariants**:
  - `ownership_map["rules_version"] == "1.0.0"`.
  - `CODEOWNERS` resolution strictly applies last-matching-pattern-wins with 1-based line numbers.
  - `pyproject.toml` `[project.authors]` / `[project.maintainers]` live strictly under `package_metadata`, never merged into `by_module[*].declared_owners`.
  - `authorship_all`, `authorship_recent_20`, `authorship_recent_90d` each expose non-empty `period_label` and numeric `denominator_commits`.
  - Zero personal data beyond git author strings and repository declarations; zero inference of competence, availability, or intent.
- **`N12` Invariants**:
  - `duplication_map["rules_version"] == "1.0.0"`.
  - Default thresholds match `min_lines = 6`, `min_ast_nodes = 18`, `approx_similarity_threshold = 0.85`.
  - `kind` and `rule` pairs map deterministically: `exact` <-> `ast_exact_no_docstring`, `renamed_identifiers` <-> `ast_alpha_renamed_literals_typed`, `structural_approx` <-> `ast_node_3gram_jaccard>=0.85`.
  - `excluded_counts` exposes `generated`, `test`, and `adapter` counts.
  - `caveat` explicitly states duplication is an AST fact, never an automatic defect label, and semantic similarity is out of scope.
- **`N14` Invariants**:
  - `delivery_map["rules_version"] == "1.0.0"`.
  - Zero PyYAML imports and zero subprocess calls during parsing.
  - `stages` strictly preserves order `["setup", "install", "verify", "test", "build", "package", "publish"]`.
  - `secret_references` stores only `name`, `file`, `line`, `job_id` (zero values, zero excerpts, zero hashes).
  - When `results_present == false`, `execution_notice` explicitly states workflow presence does not prove execution passed.
- **`A8` Invariants**:
  - `runtime_overlay["schema_version"] == "1.0"`.
  - `commit_match` belongs strictly to `{"exact", "mismatch", "undeclared"}`.
  - Disjoint reconciliation buckets: `static_and_observed`, `static_only_unobserved`, `observed_only_unmatched`.
  - Unobserved entries never claim dead/unused code; absent overlay never estimates execution from static graphs.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable with repos containing `CODEOWNERS`, docstrings, `pyproject.toml`, duplicate functions, `.github/workflows/*.yml`, `Makefile`, `package.json`, optional `ci_results.json`, and optional `runtime_overlay.json`.
  - [x] Every postcondition fails on a defective implementation (wrong `CODEOWNERS` precedence, merged package metadata, missing denominator, missing exclusion counts, PyYAML import, leaked secret value, missing `execution_notice`, wrong `commit_match`, or dead-code claim).
  - [x] Zero dead or unreachable acceptance IDs across `N9`, `N12`, `N14`, and `A8`.

## 5. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `N9` | `OWNERSHIP_RULES_VERSION = "1.0.0"`, `CODEOWNERS` last-match-wins (1-based lines), separate `package_metadata`, docstring owner fields, separated `declared_owners` / windowed authorship / `last_author`, bot/squash caveats, privacy/no-inference notice, `module["ownership"]`, `context["ownership"]`, `Ownership` lens, `#inv-pane-ownership` | `git_history` + `code_analysis` + `atlas_synthesis` + `publishing` |
| `N12` | `CLONE_RULES_VERSION = "1.0.0"`, defaults (`6`, `18`, `0.85`), three AST normalization rules, `generated`/`test`/`adapter` exclusions with visible counts, non-defect/non-semantic caveat, `module["clone_summary"]`, `#inv-pane-duplication` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N14` | `DELIVERY_RULES_VERSION = "1.0.0"`, pure stdlib parser (zero PyYAML, zero subprocess), ordered stages, literal `run:` with 1-based `file:line`, `needs:`, producer-linked artifacts, logical-only `${{ secrets.NAME }}`, absent `ci_results.json` notice, `#inv-pane-delivery` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `A8` | `RUNTIME_OVERLAY_SCHEMA_VERSION = "1.0"`, repo & client-side `FileReader` + `JSON.parse` import, provenance stamp, `static_and_observed` / `static_only_unobserved` / `observed_only_unmatched`, `commit_match`, unobserved != dead-code & no-estimation invariants, `Runtime Overlay` lens, `#inv-pane-runtime` | `code_analysis` + `atlas_synthesis` + `publishing` |

### Detailed Core Scenarios (Given-When-Then)

#### `N9`: `CODEOWNERS` Last-Match-Wins and Separate Package Metadata
- **Given**: `.github/CODEOWNERS` assigns `*.py @core` on line 2 and `src/billing/*.py @billing` on line 5; `pyproject.toml` lists `[project.authors] = [{name = "Org"}]`; git history includes a bot commit and a normal commit.
- **When**: `N9` synthesis runs.
- **Then**: `src/billing/invoice.py` receives `declared_owners = [{owner: "@billing", line: 5, ...}]`, `package_metadata.authors` stays separate from `by_module[*].declared_owners`, bot commit is recorded under `caveats`, and `authorship_all` / `authorship_recent_20` / `authorship_recent_90d` each carry explicit `period_label` and `denominator_commits`.

#### `N12`: Three-Tier Clone Classification With Excluded Counts
- **Given**: Two identical functions with different docstrings (`>= 6` lines, `>= 18` AST nodes), two functions differing only in variable names, and one duplicated function inside `tests/`.
- **When**: `N12` synthesis runs.
- **Then**: `duplication_map["groups"]` classifies the first pair as `exact` (`ast_exact_no_docstring`), the second pair as `renamed_identifiers` (`ast_alpha_renamed_literals_typed`), increments `excluded_counts["test"]`, and includes the non-defect caveat.

#### `N14`: Pure Stdlib Workflow Parsing Without `ci_results.json`
- **Given**: `.github/workflows/ci.yml` defines jobs `lint` and `test` (`needs: [lint]`), a `run: pytest -q` step, an artifact upload step, and `${{ secrets.PYPI_TOKEN }}`, with no `ci_results.json`.
- **When**: `N14` synthesis runs.
- **Then**: `delivery_map` parses purely with stdlib (zero PyYAML, zero subprocess), records ordered stages, job `needs`, exact 1-based `file:line` for `run:`, producer-linked artifact, logical secret name `PYPI_TOKEN` only, `results_present = false`, and the explicit execution notice.

#### `A8`: Runtime Overlay Commit Match & Unobserved Caveat
- **Given**: Static atlas snapshot `abc1234` and a `runtime_overlay.json` stamped with `commit_sha = "def5678"` observing one static edge and one unmatched edge.
- **When**: `A8` reconciliation runs (repo or browser `FileReader` + `JSON.parse`).
- **Then**: `commit_match` equals `"mismatch"`, edges are partitioned into `static_and_observed`, `static_only_unobserved`, and `observed_only_unmatched`, and `unobserved_caveat` states unobserved entries never prove dead/unused code.

## 6. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `ownership_map.rules_version` | Constant | `"1.0.0"` |
| `CODEOWNERS` precedence | Multiple matching patterns | Last matching pattern wins; 1-based line number |
| `duplication_map.thresholds` | Defaults | `min_lines = 6`, `min_ast_nodes = 18`, `approx_similarity_threshold = 0.85` |
| `duplication_map.excluded_counts` | Closed keys | `generated`, `test`, `adapter` |
| `delivery_map.stages` | Ordered sequence | `setup`, `install`, `verify`, `test`, `build`, `package`, `publish` |
| `delivery_map.secret_references` | Secret metadata | Logical name ONLY; never values/hashes |
| `runtime_overlay.schema_version` | Constant | `"1.0"` |
| `runtime_overlay.commit_match` | Closed set | `exact`, `mismatch`, `undeclared` |

## 7. Resilience & Failure Mode Scenarios

- **Missing `CODEOWNERS` / Docstrings**: Emits `declaration_status = "undeclared"` and empty `declared_owners` while still displaying authorship windows truthfully.
- **Malformed `runtime_overlay.json` (Repo or Browser)**: Rejects invalid schema with explicit typed error notice; never crashes Cockpit or falls back to estimated execution counts.
- **Missing `ci_results.json`**: Sets `results_present = false` with explicit `execution_notice`.
- **Legacy Snapshot Without Wave 24 Keys**: UI lenses and `#inv-pane-*` panes render honest unavailable notices.

## 8. Regression Anchors

- Wave 23 `N3` (`persistence_map`), `N4` (`events_map`), `N10` (`errors_map`), and `N11` (`concurrency_map`) remain intact.
- Wave 22 `N5` (`public_surface`) and `N6` (`external_deps`) remain intact.
- Wave 21 `N1` (`Effects & Purity`) and `N2` (`Configuration` & secret redaction) remain intact.

## 9. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; offline/loopback execution only.
- **Security (TMaC)**: Logical-only CI secret names, zero subprocess/PyYAML, zero personal data beyond git author strings, strict safe DOM rendering (zero `innerHTML`), and pure `FileReader` + `JSON.parse` browser overlay import.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 24.
