# SPEC-0026: Real Progressive Ingestion, Coverage & Complete SSOT, and Hotspots Recent Churn with True Context Max CC

**Linked ADR:** [ADR-0026](../adr/ADR-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `atlas_synthesis`, `publishing`, `presentation` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract and JSON schemas for **Wave 30** of ATL (Code Atlas), implementing [ADR-0026](../adr/ADR-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md):

- **P0 #1 Real Progressive Ingestion**: Separates fast foreground Phase 1 (Git skeleton + HEAD AST + `parent[0]` AST for immediate Diff, returning usable payload with older commits `ingestion_state: "queued"` and `payload["provisional_metrics"] = True`) from background Phase 2 (`backfill` consuming `_priority_shas` first, then remaining queued commits in monotonic order without stepping counters backward, updating ETA, and persisting final `provisional_metrics: False`). Loading overlay declares `previous_project` when switching projects.
- **P0 #2 Coverage & `Complete` SSOT**: Canonical `QUALITY_DOCSTRING_THRESHOLD = 0.80` (`80%`) and `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0` in `src/atl/atlas_synthesis/domain/coverage.py` emitted in `commit["quality_rules"]`, canonical module field `coverage_pct`, shared backend/UI contract test, and `Complete` badge ALWAYS showing numerator, denominator, threshold, and source.
- **P0 #3 Hotspots Recent Churn & Real Context Max CC**: `context["complexity_max"]` is the true maximum single-callable CC (NEVER `complexity_sum`); both `module` and `context` emit `max_cc_owner` (`{module, symbol, file, line, cc} | None`). Hotspots lens uses `recent_churn_20 * complexity_max` with explicit 20-commit window (fallback disclosure if absent), visible numeric range, and zero hidden normalization.

### Exit Criteria
1. Backend tests verify Phase 1 returns a usable payload with HEAD and `parent[0]` ready, older commits `"queued"`, and `payload["provisional_metrics"] is True`.
2. Backend tests verify Phase 2 drains `_priority_shas` (requested commit + immediate neighbors) before remaining queued commits, keeps progress counters strictly monotonic, updates ETA, and persists `payload["provisional_metrics"] is False` upon completion.
3. Workspace Server status endpoint `GET /api/projects/<slug>/status` includes `previous_project` on project switches and loading overlay renders it via safe DOM APIs.
4. Shared contract test verifies parity between `coverage.py` constants, `commit["quality_rules"]`, `module["coverage_pct"]`, `module["quality_status"]`, and UI `Complete` badge rendering showing numerator, denominator, threshold, and source.
5. Synthesis and UI tests verify `context["complexity_max"]` equals the true max single-callable CC (never `complexity_sum`), both `module` and `context` emit valid `max_cc_owner`, and Hotspots uses unnormalized `recent_churn_20 * complexity_max` with explicit 20-commit window, fallback disclosure, and visible numeric range.

## 2. Behavioral & Exact JSON Contracts

### 2.1 `payload["provisional_metrics"]` (`atlas_synthesis`, `presentation`)

```json
{
  "provisional_metrics": true,
  "commits": [
    { "sha": "<head_sha>", "ingestion_state": "ready" },
    { "sha": "<parent_0_sha>", "ingestion_state": "ready" },
    { "sha": "<older_sha>", "ingestion_state": "queued" }
  ]
}
```

- Phase 1 MUST emit `"provisional_metrics": true` while any queued commits remain unparsed.
- Phase 2 MUST persist `"provisional_metrics": false` only after all queued commits reach terminal states (`"ready"`, `"partial"`, or `"failed"`).
- During Phase 2, `_priority_shas` MUST contain the requested commit SHA plus its immediate DAG neighbors (`parents` and direct children present in the queue) and MUST be popped strictly before non-priority queued commits.
- Reported `(current, total)` progress counters MUST satisfy `current_t2 >= current_t1` for all `t2 > t1` within the same ingestion run.

### 2.2 `GET /api/projects/<slug>/status` (`presentation`, `publishing`)

```json
{
  "slug": "target-project",
  "state": "running",
  "phase": "backfill",
  "current": 12,
  "total": 48,
  "eta_seconds": 18.4,
  "provisional_metrics": true,
  "previous_project": "previous-project-slug"
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `previous_project` | `str \| None` | Slug of the previously active project when switching projects; `None` on initial load with no prior project. |
| `provisional_metrics` | `bool` | Mirrors current persisted payload readiness (`true` until Phase 2 completes). |
| `current` / `total` | `int` | Strictly monotonic progress counts (`0 <= current <= total`). |
| `eta_seconds` | `float \| None` | Estimated remaining seconds during active backfill; `None` when not computable or complete. |

The Cockpit loading overlay MUST display `previous_project` whenever non-null using `textContent` (zero `innerHTML`).

### 2.3 `commit["quality_rules"]` (`atlas_synthesis`, `publishing`)

Canonical constants in `src/atl/atlas_synthesis/domain/coverage.py`:

```python
QUALITY_DOCSTRING_THRESHOLD: float = 0.80
QUALITY_COVERAGE_THRESHOLD_PCT: float = 80.0
```

Exact JSON shape emitted on every commit record:

```json
{
  "quality_rules": {
    "docstring_threshold": 0.8,
    "docstring_threshold_pct": 80.0,
    "coverage_threshold_pct": 80.0
  }
}
```

### 2.4 `module["coverage_pct"]` & `module["quality_status"]` (`atlas_synthesis`, `publishing`)

```json
{
  "coverage_pct": 84.5,
  "quality_status": "Complete"
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `coverage_pct` | `float \| None` | Canonical module line/statement coverage percentage in `[0.0, 100.0]`, or `None` when no Coverage Artifact covers the module. |
| `quality_status` | `str` | Deterministic status derived solely from `coverage.py` rules (`QUALITY_DOCSTRING_THRESHOLD`, `QUALITY_COVERAGE_THRESHOLD_PCT`). |

Whenever the Cockpit renders a **`Complete`** badge, it MUST always display:
1. Numerator (covered items)
2. Denominator (total applicable items)
3. Threshold (from `commit["quality_rules"]`, never hardcoded)
4. Source (e.g., coverage artifact filename or AST docstring scan)

### 2.5 `module["max_cc_owner"]`, `context["complexity_max"]`, `context["max_cc_owner"]` (`atlas_synthesis`, `publishing`)

Exact JSON shape for `max_cc_owner`:

```json
{
  "module": "atl.atlas_synthesis.domain.graph_builder",
  "symbol": "compute_strongly_connected_components",
  "file": "src/atl/atlas_synthesis/domain/graph_builder.py",
  "line": 142,
  "cc": 14
}
```

Module and context fields:

```json
{
  "complexity_max": 14,
  "max_cc_owner": {
    "module": "atl.atlas_synthesis.domain.graph_builder",
    "symbol": "compute_strongly_connected_components",
    "file": "src/atl/atlas_synthesis/domain/graph_builder.py",
    "line": 142,
    "cc": 14
  }
}
```

When zero callable complexity exists:

```json
{
  "complexity_max": 0,
  "max_cc_owner": null
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `context["complexity_max"]` | `int` | True maximum single-callable cyclomatic complexity inside the context. NEVER `complexity_sum`. |
| `module["max_cc_owner"]` | `dict \| None` | `{module, symbol, file, line, cc}` for the peak-CC callable in the module, or `None` when absent. |
| `context["max_cc_owner"]` | `dict \| None` | `{module, symbol, file, line, cc}` for the peak-CC callable in the context, or `None` when absent. |

### 2.6 Hotspots Lens Scoring (`publishing`)

- **Formula**: `hotspot_score = recent_churn_20 * complexity_max`
- **Window**: Explicitly labeled **20-commit window** (`recent_churn_20`).
- **Fallback Disclosure**: If `recent_churn_20` is absent or unavailable, surface an explicit fallback disclosure rather than silently substituting all-time churn or zero.
- **Range & Normalization**: Display visible numeric range (`min` to `max` with unit) in the legend/scale indicator with **zero hidden normalization**.

## 3. Domain Invariants & Vacuity Check

- **Phase 1 Usability Invariant**: HEAD and `parent[0]` have `ingestion_state == "ready"` while older unparsed commits have `ingestion_state == "queued"` and `payload["provisional_metrics"] is True`.
- **Backfill Priority & Monotonicity Invariant**: Priority commits in `_priority_shas` are processed before remaining queued commits; progress counters never decrease; final persisted payload has `provisional_metrics is False`.
- **SSOT Threshold Invariant**: `commit["quality_rules"]["docstring_threshold"] == QUALITY_DOCSTRING_THRESHOLD == 0.80` and `commit["quality_rules"]["coverage_threshold_pct"] == QUALITY_COVERAGE_THRESHOLD_PCT == 80.0`.
- **True Max CC Invariant**: `context["complexity_max"] == max(m.complexity_max for m in context_modules, default=0)` and, when `> 0`, `context["complexity_max"] == context["max_cc_owner"]["cc"]`.
- **Unnormalized Hotspot Invariant**: `hotspot_score == recent_churn_20 * complexity_max` with zero undisclosed rescaling.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover Phase 1 initial load, project switch with `previous_project`, priority commit request with neighbors, backfill completion, missing coverage artifact, Complete badge rendering, multi-callable context where `complexity_sum > complexity_max`, empty context with `max_cc_owner: None`, and missing `recent_churn_20` fallback.
  - [x] Every postcondition fails on defective implementations (blocking Phase 1, backward progress counters, missing `previous_project`, drifted UI thresholds, missing Complete badge metadata, `complexity_max == complexity_sum`, or hidden Hotspot normalization).
  - [x] Zero unreachable acceptance IDs.

## 4. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T30-1` | Phase 1 completes Git skeleton + HEAD AST + `parent[0]` AST, returns usable payload with older commits `ingestion_state: "queued"` and `payload["provisional_metrics"] is True` | `atlas_synthesis` / `presentation` tests |
| `T30-2` | Phase 2 `backfill` consumes `_priority_shas` (requested commit + immediate neighbors) before remaining queued commits in monotonic order without stepping counters backward, updates ETA, and persists final `provisional_metrics: False` | `presentation` backfill tests |
| `T30-3` | `GET /api/projects/<slug>/status` emits `previous_project` when switching projects and loading overlay renders it via safe DOM APIs | `presentation` / `publishing` tests |
| `T30-4` | `coverage.py` exports `QUALITY_DOCSTRING_THRESHOLD = 0.80` and `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0`, emitted identically in `commit["quality_rules"]` | `atlas_synthesis` unit tests |
| `T30-5` | Shared contract test verifies backend and UI agree on `commit["quality_rules"]`, `module["coverage_pct"]`, and `module["quality_status"]`, and `Complete` badge always displays numerator, denominator, threshold, and source | Shared contract & `publishing` DOM tests |
| `T30-6` | `context["complexity_max"]` equals true max single-callable CC (never `complexity_sum`), and both `module` and `context` emit `max_cc_owner` (`{module, symbol, file, line, cc} | None`) | `atlas_synthesis` unit tests |
| `T30-7` | Hotspots lens uses `recent_churn_20 * complexity_max` with explicit 20-commit window, fallback disclosure when absent, visible numeric range, and zero hidden normalization | `publishing` DOM tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T30-1`: Fast Phase 1 With Immediate `parent[0]` Diff
- **Given**: A repository with 25 commits is opened for the first time.
- **When**: Phase 1 finishes.
- **Then**: `HEAD` and `parent[0]` have `ingestion_state == "ready"`, the remaining 23 commits have `ingestion_state == "queued"`, and `payload["provisional_metrics"] is True`.

#### `T30-2`: Priority Backfill & Monotonic Finalization
- **Given**: Phase 2 is backfilling queued commits and the user prioritizes commit `C10`.
- **When**: Backfill executes its next iterations until queue drain.
- **Then**: `C10` and its immediate DAG neighbors are processed ahead of lower-priority queued commits, reported `current` never decreases, ETA updates dynamically, and final persisted payload has `provisional_metrics is False`.

#### `T30-5`: `Complete` Badge Evidence Disclosure
- **Given**: A module has docstring coverage `9/10` (`90%`) and line coverage `84.5%` (`169/200`) from `coverage.xml`.
- **When**: Cockpit renders its `Complete` badge using `commit["quality_rules"]`.
- **Then**: The rendered badge explicitly displays numerator, denominator, threshold (`80%`), and source (`coverage.xml` / AST docstrings).

#### `T30-6`: Context Max CC Is Peak Callable, Never Sum
- **Given**: A context contains Module A (callables with CC `2` and `3`, sum `5`, max `3`) and Module B (callable with CC `9`, sum `9`, max `9`).
- **When**: Context metrics are synthesized.
- **Then**: `context["complexity_max"] == 9` (not `14`), and `context["max_cc_owner"]` points to Module B's CC `9` callable with `{module, symbol, file, line, cc}`.

## 5. Boundary & Clamp Table

| Field / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `provisional_metrics` | Boolean | `true` in Phase 1 / active backfill; `false` after complete backfill. |
| `coverage_pct` | `[0.0, 100.0] \| None` | `None` when no Coverage Artifact covers module; never coerced to `0.0`. |
| `QUALITY_DOCSTRING_THRESHOLD` | `0.80` | Exact float constant in `coverage.py`. |
| `QUALITY_COVERAGE_THRESHOLD_PCT` | `80.0` | Exact float constant in `coverage.py`. |
| `context["complexity_max"]` | `>= 0` | Equals true peak single-callable CC; `0` when `max_cc_owner` is `None`. |
| `current` (backfill) | `0 <= current <= total` | Strictly non-decreasing across status polls within a run. |

## 6. Resilience & Failure Mode Scenarios

- **Priority Request for Already-Ready or Unknown SHA**: No-op or explicit rejection without corrupting queue order or progress counters.
- **Missing `recent_churn_20`**: Hotspots lens displays explicit fallback disclosure instead of silently substituting all-time churn.
- **Zero-Callable Module or Context**: `complexity_max` is `0` and `max_cc_owner` is `None`.

## 7. Regression Anchors

- Wave 28 Project Modal and Progressive Ingestion ([ADR-0024](../adr/ADR-0024-project-modal-and-progressive-ingestion.md)) phases remain intact.
- Wave 29 Selection Clear Gestures, Unified Direction Terminology, Denominator Honesty, Accessible Truncation Expansion, and Persistence Store Audit ([ADR-0025](../adr/ADR-0025-selection-direction-denominators-and-store-audit.md)) remain enforced.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Status polling emits `phase`, monotonic `current`/`total`, `eta_seconds`, `provisional_metrics`, and `previous_project` over loopback HTTP only.
- **Security (TMaC)**: Safe DOM APIs (`textContent`, `setAttribute`) for loading overlay, `Complete` badge metadata, and `max_cc_owner` fields; zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 30.
