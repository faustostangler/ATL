# SPEC-0027: Real HEAD-First Progressive Ingestion and Live Priority Backfill

**Linked ADR:** [ADR-0027](../adr/ADR-0027-head-first-progressive-ingestion-and-live-backfill.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `presentation`, `code_analysis`, `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract, exact JSON schemas, concurrency invariants, and UI contract for **Wave 30b (P0: Real HEAD-First Progressive Ingestion & Live Priority Backfill)** implementing [ADR-0027](../adr/ADR-0027-head-first-progressive-ingestion-and-live-backfill.md).

Core objective: cold import of a repository with long history (such as `PES` with 456 commits) delivers a navigable **Partial Atlas Payload** for the target commit (`HEAD` or selected SHA) before parsing historical AST snapshots, while a single-writer **Live Priority Backfill Worker** consumes `consume_priority_backfill` in production to backfill parents, neighbors, and remaining history incrementally.

### Exit Criteria
1. Cold import publishes `payload_generation = 1` with target commit `"ready"` and historical commits `"queued"` before parsing historical ASTs, proved via ordered event/counter assertions.
2. Long-history benchmark records time to first navigable payload, time to parent ready, time to complete backfill, snapshots parsed at first payload, and cache hits/misses.
3. Production backfill loop calls `consume_priority_backfill` and visibly reorders execution when a queued commit is prioritized.
4. Persistent `BlobAstCache` avoids re-parsing unchanged files across commits and process restarts.
5. Cockpit satisfies KBB Chapter 4 UX/UI contract: non-blocking `#backfill-status-strip`, `CLS = 0`, Timeline state legend, click-to-prioritize without blanking canvas, and no previous project rendered behind a blocking overlay as if current.
6. All 10 acceptance criteria (`AC-01` through `AC-10`) pass with reproducible evidence and Wave 30 remains intact.

## 2. Behavioral & Exact JSON Contracts

### 2.1 Top-Level Payload Contract (`atlas_synthesis`, `presentation`)

Every synthesized payload (partial or final) MUST emit:

- `payload["payload_generation"]`: monotonic `int` (`>= 1`).
- `payload["provisional_metrics"]`: `bool` (`true` while any commit is `"queued"` or `"partial"`, `false` when all commits are terminal `"ready"` or `"failed"`).
- `payload["ingestion_summary"]`:

```json
{
  "known_commits": 456,
  "ready_commits": 1,
  "queued_commits": 455,
  "partial_commits": 0,
  "failed_commits": 0,
  "target_sha": "<full-sha>",
  "complete_metrics": ["snapshot_ast", "structure", "dependencies", "symbols", "docs"],
  "provisional_metrics": ["churn", "hotspots", "dormancy", "lineage", "age", "historical_tests"],
  "cache_stats": {"hits": 0, "misses": 0, "blobs_read": 0, "files_parsed": 0},
  "phase_timings_ms": {"discover": 0, "git_history": 0, "head_ast": 0, "synthesize_head": 0, "backfill": 0}
}
```

### 2.2 Per-Commit Contract (`payload["commits"][]`)

Every commit entry MUST emit:

- `ingestion_state`: `"ready" | "queued" | "partial" | "failed"`
- `ingestion_error`: `str` (`""` unless `ingestion_state == "failed"`)
- `skipped_files`: `list[str]`

### 2.3 Status Endpoint Contract (`GET /api/projects/<slug>/status`)

Preserves all existing status keys (`slug`, `refreshing`, `status`, `updated_at`, `last_checked_at`, `branch_tips_fingerprint`, `error`, `progress`, `stages`, `elapsed_s`, `current_item`, `eta_label`, `errors`, `skipped`, `provisional_metrics`, `previous_project`) and adds:

| Field | Type | Contract |
| :--- | :--- | :--- |
| `payload_generation` | `int` | Current persisted monotonic generation (`>= 1`), or `0` before first partial payload exists. |
| `ingestion_summary` | `dict` | Exact object defined in Section 2.1. |
| `cache_stats` | `dict` | `{"hits": int, "misses": int, "blobs_read": int, "files_parsed": int}`. |
| `current_item` | `str` | Short SHA or active phase item currently executing; `""` when idle. |
| `rate_commits_per_sec` | `float \| None` | Measured commit throughput during active backfill; `None` before measurable rate exists. |
| `eta_seconds` | `float \| None` | Remaining seconds computed strictly from measured throughput. MUST be `None` until `>= 2` backfill commits are measured; NEVER invented. |

### 2.4 Mandatory Cold-Import Order

1. Discover layout, target branch, target commit (`HEAD` or explicit SHA), and minimal Commit DAG without historical AST extraction.
2. Extract AST exclusively for the target commit.
3. Synthesize and publish the initial **Partial Atlas Payload** (`payload_generation = 1`, `provisional_metrics = true`, target commit `"ready"`, remaining commits `"queued"`).
4. Release the UI for Blueprint Z0 to Z3, Inspector, search, and target snapshot documents.
5. In the background **Live Priority Backfill Worker**, extract the direct parent and immediate neighbors needed for Diff and delta computation.
6. Backfill remaining commits newest to oldest, dynamically consuming `consume_priority_backfill` before popping each next item.
7. Publish incremental updated payloads with strictly incremented `payload_generation` until all commits reach `"ready"` or `"failed"`, then flip `payload["provisional_metrics"] = false`.

### 2.5 Cache & Incremental Extraction Contract

- `BlobAstCache` key: `(sha256(source), repo_path, extractor_version, zone_policy_sig)`.
- Persistence: persisted under the Project Cache Store so restarts retain cached AST entries and invalidate cleanly on `extractor_version` or `zone_policy_sig` mismatch.
- Batched reads: use `git cat-file --batch`.
- Incremental reuse: unchanged files between parent and child commits MUST hit cache and MUST NOT increment `files_parsed`.

### 2.6 KBB Chapter 4 UX/UI Contract (`publishing`)

- **Blocking Overlay**: Visible strictly until the target commit reaches `ingestion_state == "ready"` and its **Partial Atlas Payload** renders. Never display a previous project behind a blocking overlay as if it were the project being imported.
- **Non-Blocking `#backfill-status-strip`**:
  - Reserves fixed vertical height so dismissal of the overlay and live counter updates produce **`CLS = 0`**.
  - Displays current project, branch, target SHA, partial badge, monotonic counters (`ready / known`), current phase, `current_item`, elapsed time, observed `rate_commits_per_sec`, and `eta_seconds` (or explicit unknown state when `None`).
  - Uses safe DOM APIs only (`textContent`, `setAttribute`); zero `innerHTML`.
- **Timeline State Legend**: Displays distinct visual keys for `"ready"`, `"queued"`, `"partial"`, and `"failed"` commit states.
- **Click-to-Prioritize Without Blanking Canvas**: Clicking a `"queued"` or `"partial"` commit invokes `POST /api/projects/<slug>/prioritize`, shows an explicit waiting indicator, preserves the active canvas intact, and updates seamlessly once that commit reaches `"ready"`.
- **Provisional Metric Labeling**: Historical metrics listed under `ingestion_summary["provisional_metrics"]` (`churn`, `hotspots`, `dormancy`, `lineage`, `age`, `historical_tests`) MUST display a provisional indicator, denominator, or collected window whenever `payload["provisional_metrics"]` is `true`.

## 3. Domain Invariants & Vacuity Check

- **Target-First Ordering Invariant**: When initial partial payload (`payload_generation == 1`) is published for a repository with `N >= 100` commits, `ready_commits == 1`, `queued_commits == N - 1`, and historical snapshots parsed equals `1`.
- **Sum Conservation Invariant**: `ready_commits + queued_commits + partial_commits + failed_commits == known_commits`.
- **Monotonic Generation Invariant**: For every persisted write `t2 > t1` within a run, `payload_generation(t2) > payload_generation(t1)`.
- **Provisional Flag Invariant**: `payload["provisional_metrics"] == (queued_commits > 0 or partial_commits > 0)`.
- **Honest ETA Invariant**: `eta_seconds is None` whenever fewer than 2 backfill commits have been measured in the current worker run.
- **Single-Writer & Isolation Invariant**: At most one active writer executes per `slug`; cancelling, switching projects, or rebuilding stops prior writes from overwriting active state.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover 100+ commit cold import, 456-commit equivalent long history, priority click during active backfill, unchanged files across commits, restart mid-backfill, project switch mid-backfill, failing historical commit, and incomplete historical UI state.
  - [x] Every postcondition fails on the pre-Wave-30b blocking loop, unwired `consume_priority_backfill`, synthetic ETA, blanked canvas, or leaked previous project overlay.
  - [x] Zero unreachable acceptance IDs.

## 4. Acceptance Criteria Matrix (All 10 from Source Directive)

| ID | Acceptance Criterion | Verification Target |
| :--- | :--- | :--- |
| `AC-01` | Cold import of a synthetic repository with at least 100 commits releases the navigable target commit before parsing full history. Test proves execution order by events or counters rather than phase names alone. | `presentation` integration test |
| `AC-02` | On `PES` or an equivalent long-history fixture, first usable screen of the target commit appears without waiting for 456 snapshots. Record time to first navigable payload, time to parent ready, and time to complete backfill. | Benchmark / integration evidence |
| `AC-03` | Partial payload declares target commit `"ready"`, remaining commits `"queued"` or `"partial"`, exact denominators in `ingestion_summary`, and `provisional_metrics` flags. | `atlas_synthesis` & `presentation` tests |
| `AC-04` | Clicking an unready historical commit alters real execution order in the live backfill loop. Production/integration test proves `consume_priority_backfill` consumption, not just isolated function behavior. | `presentation` live worker test |
| `AC-05` | Unchanged files across commits produce `BlobAstCache` hits and are not re-parsed. `cache_stats` counters (`hits`, `misses`, `blobs_read`, `files_parsed`) prove it. | `code_analysis` & integration tests |
| `AC-06` | Restarting during backfill resumes without losing the navigable target commit and without re-parsing blobs already persisted in `BlobAstCache`. | `presentation` & cache persistence test |
| `AC-07` | Switching projects during backfill never mixes progress counters, payloads, or selection state from the previous project. | `presentation` & `publishing` isolation test |
| `AC-08` | Failure in a historical commit never breaks the already-ready target commit. Failed commit records `ingestion_state: "failed"`, populated `ingestion_error`, and a working retry route. | `presentation` fault-injection test |
| `AC-09` | UI never presents incomplete historical metrics as final and never renders the previous project behind an overlay as if it were the project currently importing. | `publishing` DOM & layout test (`CLS = 0`) |
| `AC-10` | Relevant existing tests pass and branch/main CI after integration is green, or any remaining failure is named with root cause and owner. | Full CI / pytest suite |

### Detailed Core Scenarios (Given-When-Then)

#### `AC-01`: Target Commit Navigable Before Historical Parsing
- **Given**: A cold synthetic git repository with 120 commits and zero cached blobs.
- **When**: `load_project` begins ingestion.
- **Then**: A payload with `payload_generation == 1`, `target_sha` marked `"ready"`, `ready_commits == 1`, `queued_commits == 119`, and `provisional_metrics is True` is persisted and served while fewer than 5 historical commits have been parsed.

#### `AC-04`: Live Priority Reordering in Production Worker
- **Given**: A repository with 60 commits is actively backfilling inside the **Live Priority Backfill Worker**.
- **When**: The client calls `POST /api/projects/<slug>/prioritize` for commit `C10`.
- **Then**: The worker invokes `consume_priority_backfill` on its next iteration and parses `C10` and its immediate DAG neighbors before remaining lower-priority queued commits, without restarting the import.

#### `AC-08`: Historical Commit Failure Isolation
- **Given**: Commit `HEAD` is `"ready"` and historical commit `C05` triggers a deterministic parse failure.
- **When**: Backfill processes `C05`.
- **Then**: `HEAD` remains `"ready"` and navigable, `C05` persists `ingestion_state == "failed"` with non-empty `ingestion_error`, `failed_commits` increments by `1`, and the retry route re-queues `C05`.

## 5. Boundary & Clamp Table

| Field / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `payload_generation` | `int >= 1` | Strictly monotonic per project run. |
| `ingestion_state` | `"ready" \| "queued" \| "partial" \| "failed"` | Closed domain; zero unknown states. |
| `ingestion_error` | `str` | `""` unless `ingestion_state == "failed"`. |
| `known_commits` | `int >= 0` | Equals `ready + queued + partial + failed`. |
| `eta_seconds` | `float >= 0 \| None` | `None` until `>= 2` backfill commits are measured. |
| `rate_commits_per_sec` | `float >= 0 \| None` | `None` before measurable throughput. |
| `#backfill-status-strip` CLS | `0.0` | Fixed reserved geometry avoids layout shift. |

## 6. Resilience & Failure Mode Scenarios

- **Restart Mid-Backfill**: Reloads persisted partial payload immediately, keeps target commit `"ready"`, and resumes remaining `"queued"` commits using persisted `BlobAstCache`.
- **Concurrent Rebuild / Load**: Per-slug writer lock serializes writes and cancels superseded worker runs cleanly via `(slug, run_id)` tokens.
- **Missing Cache or Version Skew**: Mismatched `extractor_version` or `zone_policy_sig` invalidates stale `BlobAstCache` entries deterministically.
- **Retry on Failed Commit**: Re-queues the `"failed"` commit via priority route without clearing already-ready commits.

## 7. Regression Anchors

- Wave 30 ([ADR-0026](../adr/ADR-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md)) coverage SSOT (`QUALITY_DOCSTRING_THRESHOLD = 0.80`, `QUALITY_COVERAGE_THRESHOLD_PCT = 80.0`), `context["complexity_max"]`, `max_cc_owner`, and Hotspots `recent_churn_20 * complexity_max` remain intact.
- Wave 29 ([ADR-0025](../adr/ADR-0025-selection-direction-denominators-and-store-audit.md)) direction terminology, denominator honesty, and store evidence thresholds remain enforced.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: `ingestion_summary` and `GET /api/projects/<slug>/status` emit `payload_generation`, `cache_stats`, `phase_timings_ms`, `current_item`, `rate_commits_per_sec`, and honest `eta_seconds`.
- **Security (TMaC)**: Safe DOM APIs (`textContent`, `setAttribute`) across `#backfill-status-strip`, Timeline legend, and error notices; zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 30b.
