# SPEC-0023: Lens Truthfulness, Zero-CC Hotspot Guard, Evidence Provenance, and Natural Lens Levels

**Linked ADR:** [ADR-0023](../adr/ADR-0023-lens-truth-and-natural-levels.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 27** of ATL (Code Atlas), implementing [ADR-0023](../adr/ADR-0023-lens-truth-and-natural-levels.md):

- **Architecture Base Lens**: Structural base lens defining territories, declared layers, and dependencies; other lenses recolor the same entities. Zones derive strictly from declared `ZonePolicy`, `.atl-rules.json`, or `[tool.importlinter]`, defaulting to `"Undeclared"` with zero name/import layer inference claims.
- **Diff Lens (Snapshot Mode)**: Explicitly declares `parent[0] <short_sha>` or `"No comparison base (root commit)"` without coloring unbased nodes.
- **Hotspots Lens**: `score = churn * max_cc`. Zero-CC, low-LOC (`loc < 10`), or stub entities classify as `"zero_cc_or_low_mass"` (never `"Critical"`). Numeric `score`, `churn`, `max_cc`, and min-mass guard appear in Inspector and Legend. Lens label is `"Hotspots"` (dormancy stays in Analytics).
- **Quality Lens**: Explicit rule (`mapped tests > 0 AND docstring coverage >= 80%` or coverage artifact with date), exact denominators, stubs/generated labeled `"N/A (Stub / Generated)"`, refusing `"Cohesion 100%"` / `"Stable Healthy"` when populated modules `< 2`.
- **ADR / SPEC Lens & Inspector Provenance**: Deterministic `ref_evidences[]` displayed directly in Inspector (`REF` selector becomes secondary filter); explicit rebuild notice when document body is unavailable.
- **Effects & Purity Lens**: Visible `EFFECTS_TABLE_VERSION`, five honest purity states (`Declared Pure`, `No Known Effect Collected`, `Has Known Effects`, `Unknown Dynamic`, `Conflict`), analyzed denominators, and per-entity evidence in Inspector.
- **Configuration Lens & Analyzer**: Additive `config_map` fields (`analyzed_modules`, `analyzed_classes`, `markers_searched[]`, `settings_classes[]` including zero-field stubs marked `is_stub: true`, `config_role: "definition_stub"`).
- **Persistence, Errors, Concurrency Natural Levels**: Uniform `analysis_scope` emitted on `persistence_map`, `errors_map`, and `concurrency_map`; Z0 displays aggregated count + analyzed denominator + natural level instead of painting whole contexts solid.

### Exit Criteria
1. Backend synthesis tests verify `config_map` additions (including zero-field Settings stubs), `analysis_scope` on `persistence_map`, `errors_map`, and `concurrency_map`, and deterministic `ref_evidences[]` extraction.
2. Frontend/DOM verification tests verify Architecture declared-only wording, Diff root-commit neutrality, Hotspots `"zero_cc_or_low_mass"` guard & `"Hotspots"` label, Quality rule/denominators/insufficient-mass refusal, `ref_evidences` rendering in Inspector, Effects 5 states + `EFFECTS_TABLE_VERSION`, and Z0 natural-level aggregation.
3. Zero `innerHTML` usage when rendering `ref_evidences` excerpts or Inspector provenance rows.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Exact JSON Payload Contracts

### 2.1 `config_map` Additions (`commit["config_map"]`)

Existing keys (`entries`, `secret_references`, `unresolved_dynamic`, `versioned_config_files`, `summary`, `security_notice`) remain unchanged. Wave 27 adds:

```json
{
  "config_map": {
    "entries": [],
    "secret_references": [],
    "unresolved_dynamic": [],
    "versioned_config_files": [],
    "analyzed_modules": 42,
    "analyzed_classes": 18,
    "markers_searched": [
      "BaseSettings",
      "pydantic_settings.BaseSettings",
      "dataclass",
      "os.environ",
      "os.getenv",
      "settings"
    ],
    "settings_classes": [
      {
        "name": "AppSettings",
        "module": "atl.shared_kernel.config",
        "path": "src/atl/shared_kernel/config.py",
        "lineno": 14,
        "field_count": 0,
        "is_stub": true,
        "config_role": "definition_stub"
      },
      {
        "name": "ServerConfig",
        "module": "atl.publishing.config",
        "path": "src/atl/publishing/config.py",
        "lineno": 22,
        "field_count": 3,
        "is_stub": false,
        "config_role": "definition"
      }
    ],
    "summary": {
      "total_entries": 3,
      "required_count": 1,
      "doc_gap_count": 0,
      "secret_ref_count": 0,
      "unresolved_dynamic_count": 0
    },
    "security_notice": "..."
  }
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `analyzed_modules` | `int` | Count of modules inspected by `config_analyzer` (`>= 0`). |
| `analyzed_classes` | `int` | Count of classes inspected by `config_analyzer` (`>= 0`). |
| `markers_searched` | `list[str]` | Sorted deterministic list of configuration markers searched during extraction. |
| `settings_classes` | `list[dict]` | Deterministically sorted list of discovered Settings/config classes, including zero-field stubs. |
| `settings_classes[].name` | `str` | Class identifier as declared in AST. |
| `settings_classes[].module` | `str` | Dotted module identifier owning the class. |
| `settings_classes[].path` | `str` | Repository-relative POSIX file path. |
| `settings_classes[].lineno` | `int` | 1-based declaration line number. |
| `settings_classes[].field_count` | `int` | Number of extracted configuration fields (`>= 0`). |
| `settings_classes[].is_stub` | `bool` | `true` iff `field_count == 0`. |
| `settings_classes[].config_role` | `str` | `"definition_stub"` when `is_stub == true`, otherwise `"definition"`. |

### 2.2 `analysis_scope` Contract (`persistence_map`, `errors_map`, `concurrency_map`)

Each of `commit["persistence_map"]`, `commit["errors_map"]`, and `commit["concurrency_map"]` adds an `analysis_scope` object:

```json
{
  "analysis_scope": {
    "natural_level": "Z1",
    "analyzed_modules": 42,
    "total_modules": 50,
    "analyzed_classes": 18,
    "analyzed_functions": 215,
    "markers_searched": [
      "sqlite3",
      "sqlalchemy",
      "open",
      "json.load"
    ]
  }
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `natural_level` | `str` | Closed enum: `"Z1"`, `"Z2"`, or `"Z3"`. Represents the finest honest structural granularity for the analyzer. |
| `analyzed_modules` | `int` | Count of non-excluded modules actually analyzed (`0 <= analyzed_modules <= total_modules`). |
| `total_modules` | `int` | Total modules present in the commit snapshot (`>= 0`). |
| `analyzed_classes` | `int` | Count of classes inspected by the analyzer (`>= 0`). |
| `analyzed_functions` | `int` | Count of functions/methods inspected by the analyzer (`>= 0`). |
| `markers_searched` | `list[str]` | Sorted deterministic list of AST/API markers searched by the analyzer. |

### 2.3 `ref_evidences` Contract (`commit["ref_evidences"]`)

Each commit object in `payload.commits[]` adds an additive `ref_evidences` list capturing deterministic provenance links between architectural refs (`ADR-NNNN`, `SPEC-NNNN`) and repository entities:

```json
{
  "ref_evidences": [
    {
      "ref_id": "ADR-0023",
      "entity_kind": "module",
      "entity_id": "atl.atlas_synthesis.domain.config_analyzer",
      "source_kind": "docstring",
      "commit_sha": "abc1234",
      "file": "src/atl/atlas_synthesis/domain/config_analyzer.py",
      "line": 1,
      "excerpt": "Implements ADR-0023 settings_classes stub extraction."
    }
  ]
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `ref_id` | `str` | Validated reference tag matching `^(?:ADR|SPEC)-\d{3,4}$`. |
| `entity_kind` | `str` | Closed domain describing target entity (e.g., `"context"`, `"module"`, `"class"`, `"function"`, `"commit"`, `"document"`). |
| `entity_id` | `str` | Canonical identifier of the linked entity. |
| `source_kind` | `str` | Closed enum: `"commit_message"`, `"docstring"`, or `"document_index"`. |
| `commit_sha` | `str` | Commit SHA where this evidence was collected. |
| `file` | `str \| null` | Repository-relative POSIX path for `"docstring"` / `"document_index"`, or `null` for `"commit_message"`. |
| `line` | `int \| null` | 1-based line number when file-backed, or `null` when unavailable. |
| `excerpt` | `str` | Bounded plain-text excerpt from the source line or commit subject; rendered via `textContent` only. |

## 3. Lens Truthfulness UI & Classification Contracts

### 3.1 Architecture Base Lens
- Structural base lens defining territories, declared layers, and dependencies.
- Other lenses recolor the same entities.
- Zero UI claims of name-based or import-based layer inference.
- Unmatched paths/modules display `"Undeclared"`.

### 3.2 Diff Lens (Snapshot Mode)
- Default comparison base with parent: display `parent[0] <short_sha>`.
- Root commit (no parent): display `"No comparison base (root commit)"` and apply zero diff colors to nodes.

### 3.3 Hotspots Lens
- Lens display label: `"Hotspots"` (dormancy remains in Analytics with age, last-touch, threshold, and category).
- Formula: `score = churn * max_cc`.
- Guard rule: if `max_cc == 0` OR `loc < 10` OR `is_stub == true`, classification is strictly `"zero_cc_or_low_mass"` (never `"Critical"`).
- Legend and Inspector display numeric `score`, `churn`, `max_cc`, and minimum-mass guard criteria.

### 3.4 Quality Lens
- Declared rule displayed visibly: `mapped tests > 0 AND docstring coverage >= 80%` (or Coverage Artifact rule with `source` and `measured_at`).
- Exact denominators displayed alongside percentages/statuses.
- Stubs and generated modules display `"N/A (Stub / Generated)"`.
- Contexts with `< 2 populated modules` (including `0`) never display `"Cohesion 100%"` or `"Stable Healthy"`.

### 3.5 ADR / SPEC Lens & Inspector Provenance
- Selected entity or ref displays matching `ref_evidences[]` directly in Inspector (`source_kind`, `commit_sha`, `file:line`, `excerpt` via `textContent`).
- `REF` selector acts as secondary filter.
- Unavailable document body renders an explicit rebuild notice.

### 3.6 Effects & Purity Lens
- Displays `EFFECTS_TABLE_VERSION` visibly.
- Closed set of 5 honest purity states:
  1. `Declared Pure`
  2. `No Known Effect Collected`
  3. `Has Known Effects`
  4. `Unknown Dynamic`
  5. `Conflict`
- Displays analyzed denominators and per-entity evidence in Inspector.

### 3.7 Configuration Lens
- Surfaces `analyzed_modules`, `analyzed_classes`, `markers_searched[]`, and `settings_classes[]`.
- Zero-field Settings classes appear with `is_stub: true` and `config_role: "definition_stub"`.

### 3.8 Persistence, Errors, Concurrency at Z0
- Each map includes `analysis_scope` (`natural_level`, `analyzed_modules`, `total_modules`, `analyzed_classes`, `analyzed_functions`, `markers_searched[]`).
- At Z0, nodes render aggregated count + analyzed denominator + natural level instead of solid full-context paint.

## 4. Domain Invariants & Vacuity Check

- **Zero-CC Hotspot Invariant**: For every entity where `max_cc == 0` or `loc < 10` or `is_stub == true`, `classification == "zero_cc_or_low_mass"` and `classification != "Critical"`.
- **Quality Insufficient Mass Invariant**: For every context with `populated_modules < 2`, rendered status excludes `"Cohesion 100%"` and `"Stable Healthy"`.
- **Settings Stub Invariant**: Every entry in `settings_classes[]` satisfies `is_stub == (field_count == 0)` and `config_role == ("definition_stub" if is_stub else "definition")`.
- **Analysis Scope Denominator Invariant**: Every `analysis_scope` satisfies `0 <= analyzed_modules <= total_modules` and `natural_level in {"Z1", "Z2", "Z3"}`.
- **Ref Evidence Source Invariant**: Every `ref_evidences[]` record satisfies `source_kind in {"commit_message", "docstring", "document_index"}` and renders without `innerHTML`.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover root commits, zero-CC high-churn files, `< 2` populated module contexts, zero-field Settings classes, legacy caches missing document bodies, and multi-module repos.
  - [x] Every postcondition fails on a defective implementation (name-inferred layers, colored root diff, `"Critical"` on `max_cc == 0`, `"Cohesion 100%"` on empty context, hidden Settings stub, missing `analysis_scope`, or `innerHTML` excerpt rendering).
  - [x] Zero dead or unreachable acceptance IDs across backend and frontend contracts.

## 5. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T27-1` | Architecture lens identifies itself as structural base lens with declared-only zones (`"Undeclared"` fallback) and zero name/import inference claims | `publishing` DOM/copy tests |
| `T27-2` | Diff lens in Snapshot mode displays `parent[0] <short_sha>` when parent exists, or `"No comparison base (root commit)"` with zero diff-colored nodes on root commits | `publishing` Diff lens tests |
| `T27-3` | Hotspots uses `score = churn * max_cc`, classifies `max_cc == 0`, `loc < 10`, or `is_stub` as `"zero_cc_or_low_mass"` (never `"Critical"`), shows numeric disclosures & min-mass guard, and uses label `"Hotspots"` | `publishing` & `atlas_synthesis` tests |
| `T27-4` | Quality declares exact rule (`mapped tests > 0 AND docstring coverage >= 80%` or coverage artifact with date), denominators, `"N/A (Stub / Generated)"`, and refuses `"Cohesion 100%"` / `"Stable Healthy"` for `< 2 populated modules` | `publishing` Quality lens tests |
| `T27-5` | `ref_evidences[]` emits valid records (`source_kind` in closed enum), renders directly inside Inspector via pure DOM (`textContent`), keeps `REF` as secondary filter, and shows rebuild notice when document body unavailable | `atlas_synthesis` & `publishing` tests |
| `T27-6` | Effects & Purity displays `EFFECTS_TABLE_VERSION`, 5 honest states, analyzed denominators, and per-entity evidence inside Inspector | `publishing` Effects lens tests |
| `T27-7` | `config_map` emits `analyzed_modules`, `analyzed_classes`, `markers_searched[]`, and `settings_classes[]` including zero-field stubs (`is_stub: true`, `config_role: "definition_stub"`) | `atlas_synthesis` config analyzer tests |
| `T27-8` | `persistence_map`, `errors_map`, and `concurrency_map` each emit `analysis_scope`; Z0 displays aggregated count + analyzed denominator + natural level without solid full-context paint | `atlas_synthesis` & `publishing` tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T27-3`: Zero-CC High-Churn File Never Critical
- **Given**: A module has `churn = 25`, `max_cc = 0`, `loc = 40`, and `is_stub = false`.
- **When**: Hotspots computes score and classification.
- **Then**: `score == 0`, classification is `"zero_cc_or_low_mass"`, and classification is NOT `"Critical"`.

#### `T27-4`: Single-Module Context Quality Refusal
- **Given**: A context has `populated_modules = 1` (below threshold `2`).
- **When**: Quality renders context status.
- **Then**: Output shows insufficient mass wording and contains neither `"Cohesion 100%"` nor `"Stable Healthy"`.

#### `T27-7`: Zero-Field Settings Stub Visibility
- **Given**: A Python module declares `class AppSettings(BaseSettings): pass` with zero fields.
- **When**: `config_analyzer` builds `commit["config_map"]`.
- **Then**: `settings_classes` contains `{name: "AppSettings", field_count: 0, is_stub: true, config_role: "definition_stub", ...}`.

## 6. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| Hotspots min-mass guard | `max_cc == 0 \|\| loc < 10 \|\| is_stub` | Strictly `"zero_cc_or_low_mass"` |
| Quality context mass threshold | `populated_modules < 2` | Refuse `"Cohesion 100%"` / `"Stable Healthy"` |
| `ref_evidences[].source_kind` | Closed set | `"commit_message"`, `"docstring"`, `"document_index"` |
| `settings_classes[].config_role` | Closed set | `"definition_stub"` (0 fields) or `"definition"` (`> 0` fields) |
| `analysis_scope.natural_level` | Closed set | `"Z1"`, `"Z2"`, `"Z3"` |
| `analysis_scope.analyzed_modules` | `0 .. total_modules` | Never exceeds `total_modules` |

## 7. Resilience & Failure Mode Scenarios

- **Root Commit in Diff Lens**: Displays `"No comparison base (root commit)"`; leaves all nodes uncolored by diff styling.
- **Legacy Cache Missing `analysis_scope` / `ref_evidences` / `settings_classes`**: UI degrades gracefully with explicit unavailable or rebuild-suggested notices; zero uncaught errors.
- **Unavailable ADR/SPEC Body**: Inspector renders an explicit rebuild notice instead of blank content.

## 8. Regression Anchors

- Wave 25 Git-graph timeline (`#timeline-graph-svg`) and Wave 26 chrome separation (`#config-strip`, `#content-stage`, `#content-view-header`, Permanent Project Home Inspector) remain intact.
- Secret redaction invariants inside `config_map` remain strictly enforced across `settings_classes[]`.

## 9. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; offline/loopback execution only.
- **Security (TMaC)**: All `ref_evidences` excerpts and provenance metadata render via pure DOM (`createElement` / `textContent`, zero `innerHTML`). No secret values collected.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 27.
