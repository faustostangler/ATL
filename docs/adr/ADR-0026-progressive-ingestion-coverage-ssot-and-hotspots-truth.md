---
id: ADR-0026
title: "Real Progressive Ingestion, Coverage & Complete SSOT, and Hotspots Recent Churn with True Context Max CC"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis, publishing, presentation"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # separates foreground skeleton/HEAD/parent[0] persistence from background monotonic backfill and locks canonical coverage/max_cc schemas
  cross_context: true  # presentation coordinates _priority_shas and previous_project; atlas_synthesis owns quality_rules, coverage_pct, complexity_max, and max_cc_owner; publishing renders them truthfully
  sre: true            # foreground Phase 1 latency and background Phase 2 monotonic progress/ETA with cooperative cancellation
  tmac: true           # pure-DOM rendering with zero innerHTML for loading overlay, Complete badges, and max_cc_owner attribution
  formal: false        # deterministic monotonic queue ordering, threshold predicates, and max aggregation
  llm: false           # zero LLM inference; strictly deterministic AST extraction, git history, and UI rendering
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0016
  - ADR-0023
  - ADR-0024
  - ADR-0025
pre_yadr_minutes: []
---

# ADR-0026: Real Progressive Ingestion, Coverage & Complete SSOT, and Hotspots Recent Churn with True Context Max CC

## Context

Following Wave 29 ([ADR-0025](./ADR-0025-selection-direction-denominators-and-store-audit.md)), selection clearing, direction terminology, denominator honesty, and persistence store evidence are ratified. Three P0 defects remain that block trustworthy daily repository inspection on medium and large repositories:

1. **Simulated or Blocking Progressive Ingestion**: Although [ADR-0024](./ADR-0024-project-modal-and-progressive-ingestion.md) defined the four ingestion phases (`skeleton`, `head_ast`, `parent_diff`, `backfill`), synthesis must strictly separate a fast foreground Phase 1 from an asynchronous background Phase 2. Users switching projects also lack explicit `previous_project` context on the loading overlay, and background progress counters risk regressing or omitting updated ETA estimates before finalizing `provisional_metrics`.
2. **Coverage & `Complete` Threshold Drift**: Docstring coverage and test coverage thresholds for the `Complete` quality status can drift between `src/atl/atlas_synthesis/domain/coverage.py` and Cockpit UI code. Modules need one canonical `coverage_pct` field, one emitted `commit["quality_rules"]` contract, and a `Complete` badge that always discloses numerator, denominator, threshold, and source.
3. **Hotspots All-Time Churn and Inflated Context `complexity_max`**: Using `complexity_sum` as `context["complexity_max"]` severely inflates context risk and hides which callable actually drives complexity. Hotspots need explicit `recent_churn_20 * complexity_max` scoring over a declared 20-commit window (with fallback disclosure when absent), visible numeric range, zero hidden normalization, and explicit `max_cc_owner` attribution on both `module` and `context`.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will enforce **Real Progressive Ingestion** by decoupling fast foreground Phase 1 (`skeleton` + `head_ast` + `parent[0]` AST, returning a usable payload with older commits marked `ingestion_state: 'queued'` and `payload['provisional_metrics'] = True`) from background Phase 2 (`backfill` draining `_priority_shas` first, then remaining queued commits in monotonic order without stepping counters backward, updating ETA, and persisting final `provisional_metrics: False`) with `previous_project` declared on project switches; establish a **Coverage & `Complete` SSOT** via `QUALITY_DOCSTRING_THRESHOLD = 0.80` (`80%`) and `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0` in `coverage.py` emitted in `commit['quality_rules']` alongside canonical `module['coverage_pct']`, a shared backend/UI contract test, and mandatory numerator/denominator/threshold/source disclosure on every `Complete` badge; and enforce **Hotspots Recent Churn & True Context Max CC** where `context['complexity_max']` is the true maximum single-callable cyclomatic complexity (never `complexity_sum`), both `module` and `context` emit `max_cc_owner`, and the Hotspots lens computes `recent_churn_20 * complexity_max` with explicit 20-commit window disclosure, fallback notice when absent, visible numeric range, and zero hidden normalization."

### 1. Real Progressive Ingestion (`presentation`, `atlas_synthesis`, `publishing`)

- **Foreground Phase 1 (Fast Usable Payload)**:
  - Runs synchronously for the requested project load:
    1. **Git skeleton**: extracts Commit DAG, branch tips, and metadata.
    2. **HEAD AST**: parses the current HEAD snapshot so Blueprint Graph, Inspector, and Project Home are immediately navigable.
    3. **`parent[0]` AST**: parses HEAD's first parent so immediate Diff A/B against `parent[0]` works right away.
  - All older unparsed commits MUST carry `ingestion_state: "queued"`.
  - The persisted and returned initial payload MUST set `payload["provisional_metrics"] = True`.
- **Background Phase 2 (`Progressive Backfill Queue`)**:
  - Drains `_priority_shas` first (requested commit SHA followed by its immediate DAG neighbors), then processes remaining queued commits in monotonic order.
  - Progress counters (`current`, `total`, percentage) MUST be strictly monotonic and MUST never step backward across status polls or phase transitions.
  - Updates remaining ETA continuously as commits transition from `"queued"` to `"ready"` (or `"partial"` / `"failed"` on deterministic error).
  - Persists the final snapshot with `payload["provisional_metrics"] = False` once backfill completes with all target commits processed.
- **Project-Switch Loading Overlay**:
  - `GET /api/projects/<slug>/status` MUST include `previous_project` (slug/metadata or `None`) when switching from an active project so the Cockpit loading overlay explicitly declares which project the user is leaving.

### 2. Coverage & `Complete` SSOT (`atlas_synthesis`, `publishing`)

- Define canonical thresholds in `src/atl/atlas_synthesis/domain/coverage.py`:
  - `QUALITY_DOCSTRING_THRESHOLD = 0.80` (`80%`)
  - `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0`
- Emit these exact thresholds on every commit inside `commit["quality_rules"]` so the UI never hardcodes or guesses threshold constants.
- Standardize module test coverage under the canonical field `module["coverage_pct"]` (`float | None`, range `0.0` to `100.0`, `None` when no Coverage Artifact is present).
- Enforce a shared contract test verifying parity between `coverage.py` constants, `commit["quality_rules"]`, `module["coverage_pct"]`, `module["quality_status"]`, and the UI's `Complete` rendering logic.
- Every `Complete` badge rendered in the Cockpit MUST always display four pieces of evidence:
  1. **Numerator**
  2. **Denominator**
  3. **Threshold** (sourced from `commit["quality_rules"]`)
  4. **Source** (coverage artifact provenance or AST docstring scan)

### 3. Hotspots Recent Churn & Real Context Max CC (`atlas_synthesis`, `publishing`)

- **True Context Max CC**:
  - `context["complexity_max"]` MUST equal the true maximum single-callable cyclomatic complexity across all modules inside the context.
  - `context["complexity_max"]` MUST **never** equal `complexity_sum` or any summed aggregate.
- **Max CC Owner Attribution**:
  - Both `module` and `context` payloads MUST emit `max_cc_owner`:
    - `{module, symbol, file, line, cc}` when at least one callable with measured complexity exists, or
    - `None` when no callable complexity exists.
  - When `context["complexity_max"]` is nonzero, it MUST strictly equal `context["max_cc_owner"]["cc"]`.
- **Hotspots Formula & Disclosure**:
  - The Hotspots lens MUST score candidates using `recent_churn_20 * complexity_max` over an explicit **20-commit window**.
  - When `recent_churn_20` is absent or unavailable, the lens MUST emit an explicit fallback disclosure naming the fallback metric or unavailable state instead of silently substituting all-time churn.
  - Display the visible numeric range (min and max score with units) in the Universal Legend and scale strip.
  - Apply **zero hidden normalization**: raw product values govern color and ranking without silent clamping, log transforms, or undisclosed rescaling.

## Alternatives Considered

### Alternative A: Block Project Load Until Full History Backfill Completes
- **Pros:** First rendered payload has `provisional_metrics: False` immediately.
- **Cons:** Large repositories freeze the UI during initial inspection and waste compute on commits the user never clicks.
- **Why rejected:** Phase 1 delivers immediate DAG navigation, HEAD structure, and `parent[0]` Diff while Phase 2 backfills monotonically in the background with priority boosting.

### Alternative B: Keep Duplicate Threshold Constants in Python and JavaScript
- **Pros:** Avoids emitting `commit["quality_rules"]` in every commit record.
- **Cons:** Inevitable drift between backend `quality_status` classification and frontend `Complete` badge explanations.
- **Why rejected:** `coverage.py` is the single source of truth; emitting `commit["quality_rules"]` and enforcing a shared contract test prevents silent divergence.

### Alternative C: Continue Using `complexity_sum` or Normalized Scores in Hotspots
- **Pros:** Large contexts naturally float to the top of rankings.
- **Cons:** Conflates module count with single-callable risk, obscures which function owns the peak complexity, and makes score values opaque across commits.
- **Why rejected:** True `complexity_max` paired with `max_cc_owner` and unnormalized `recent_churn_20 * complexity_max` exposes exact, actionable complexity peaks.

## Consequences

### Positive
- Users land on a navigable repository graph and immediate `parent[0]` Diff after fast Phase 1 without waiting for full history backfill.
- Priority clicks jump directly to the head of `_priority_shas`, and progress counters stay strictly monotonic with visible ETA and `previous_project` context.
- Backend and UI share one audited threshold contract for `Complete`, eliminating conflicting percentages and opaque badges.
- Hotspots highlight genuinely complex, recently modified callables with exact `file:line` ownership and honest 20-commit window disclosure.

### Negative
- Existing cached Atlas payloads lacking `provisional_metrics`, `quality_rules`, `coverage_pct`, or `max_cc_owner` require re-synthesis to expose the new fields.
- Tests previously asserting `complexity_max == complexity_sum` or hardcoded UI thresholds must update to the canonical contracts.

### Neutral
- All calculations remain deterministic and offline with zero external runtime dependencies.

---

## Domain Model & Data Classification

- **Progressive Backfill Queue**: Priority-ordered background ingestion queue (`_priority_shas` first, then monotonic remaining queued commits) transitioning `ingestion_state` from `"queued"` to `"ready"` and flipping `provisional_metrics` from `True` to `False`.
- **Quality Complete Rule**: Canonical threshold pair (`QUALITY_DOCSTRING_THRESHOLD = 0.80`, `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0`) owned by `coverage.py` and emitted in `commit["quality_rules"]`.
- **Max CC Owner**: Structured attribution `{module, symbol, file, line, cc} | None` identifying the exact single callable holding peak cyclomatic complexity for a `module` or `context`.

## Resilience, SRE & Capacity

- **Cooperative Cancellation**: Background Phase 2 respects cancellation flags cleanly without corrupting persisted Phase 1 payloads.
- **Monotonic Progress Guarantee**: Status reporting enforces `new_current >= prev_current` within a backfill run and guards against backward counter regressions.
- **SLO Bucket**: `NO_SLO` (local developer tooling and loopback Workspace Server / Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via `previous_project`, coverage `source`, or `max_cc_owner` symbol/file names | Render all dynamic strings via safe DOM APIs (`textContent`, `setAttribute`); zero `innerHTML`. |
| Unbounded priority queue spam via `/prioritize` | Deduplicate SHAs against known queued commits in the repository DAG; reject unknown SHAs. |
| Misleading provisional totals presented as complete | Persist explicit `provisional_metrics: True` until background backfill completes and surface status visibly in Cockpit. |

## Compliance Gate

- [x] Phase 1 produces fast usable payload (`skeleton` + `head_ast` + `parent[0]` AST) with older commits `ingestion_state: "queued"` and `payload["provisional_metrics"] = True`
- [x] Phase 2 drains `_priority_shas` first (requested commit + immediate neighbors), then remaining queued commits in monotonic order with non-regressing counters, updated ETA, and final `provisional_metrics: False`
- [x] `GET /api/projects/<slug>/status` declares `previous_project` when switching projects
- [x] `QUALITY_DOCSTRING_THRESHOLD = 0.80` and `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0` defined in `src/atl/atlas_synthesis/domain/coverage.py` and emitted in `commit["quality_rules"]`
- [x] Canonical `module["coverage_pct"]` field, shared backend/UI contract test, and `Complete` badge showing numerator, denominator, threshold, and source
- [x] `context["complexity_max"]` equals true max single-callable CC (never `complexity_sum`), and both `module` and `context` emit `max_cc_owner`
- [x] Hotspots lens uses `recent_churn_20 * complexity_max` with explicit 20-commit window, fallback disclosure when absent, visible numeric range, and zero hidden normalization
- [x] Aligned with [SPEC-0026](../specs/SPEC-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0016](./ADR-0016-test-coverage-artifact-ingestion-and-saved-views.md), [ADR-0023](./ADR-0023-lens-truth-and-natural-levels.md), [ADR-0024](./ADR-0024-project-modal-and-progressive-ingestion.md), [ADR-0025](./ADR-0025-selection-direction-denominators-and-store-audit.md)
- Related Specs: [SPEC-0026](../specs/SPEC-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
