---
id: ADR-0027
title: "Real HEAD-First Progressive Ingestion and Live Priority Backfill"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "presentation, code_analysis, atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # separates fast-path target commit persistence from single-writer durable backfill with monotonic payload_generation
  cross_context: true  # presentation owns Live Priority Backfill Worker; code_analysis owns persistent BlobAstCache; atlas_synthesis emits partial payloads; publishing renders non-blocking strip and timeline legend
  sre: true            # measured phase timings, honest eta_seconds (None until >= 2 backfill commits measured), cooperative cancellation, restart resumption
  tmac: true           # pure-DOM rendering with zero innerHTML, project-switch isolation, single-writer lock per project slug
  formal: false        # deterministic state machine for ingestion_state transitions and monotonic payload_generation
  llm: false           # strictly deterministic git DAG traversal, AST extraction, cache lookup, and UI rendering
supersedes: []
related:
  - ADR-0011
  - ADR-0012
  - ADR-0024
  - ADR-0025
  - ADR-0026
pre_yadr_minutes: []
---

# ADR-0027: Real HEAD-First Progressive Ingestion and Live Priority Backfill

## Context

Observed in production on 1 Jan 2027 against repository `PES` (456 snapshots, cold import): the Cockpit overlay stalled in `Synthesize` for `11962.7s` (3h19) with counter `456 / 456`, zero ETA, zero throughput rate, zero current commit indicator, zero error message, and the previous project (`ATL Wave 22 a35d1c5`) still visible behind the blocking overlay.

Root-cause inspection of Wave 30 (`ADR-0026`) confirmed three concrete architectural gaps:

1. **Blocking Full-History Synthesis**: `AtlasOrchestrator.synthesize_payload` in `src/atl/presentation/composition.py` still collects the entire Commit DAG, runs `BuildRepoSnapshotUseCase.execute` in a loop across every commit in history, and only then invokes `SynthesizeAtlasUseCase` to publish a payload. No navigable payload exists until every historical snapshot completes.
2. **Unwired Priority Queue**: `WorkspaceProjectService.consume_priority_backfill` in `src/atl/presentation/workspace_service.py` exists and passes isolated unit tests, yet zero production code calls it. Changing priority on the frontend cannot alter background execution order.
3. **Cosmetic Multiphase Status**: Status labels (`skeleton`, `head_ast`, `parent_diff`, `backfill`) map progress percentages without proving real incremental delivery, without persisting `payload_generation` or `ingestion_summary`, and without persisting `BlobAstCache` entries across process restarts.

This P0 defect invalidates the primary purpose of Code Atlas: visually navigating the syntactic tree of a repository immediately without waiting for centuries of historical snapshots. Wave 30 work remains preserved and integrated; this ADR executes in parallel as a focused P0 correction.

Canonical terms live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will decouple **Fast-Path HEAD Ingestion** from a **Live Priority Backfill Worker** so cold imports publish a navigable **Partial Atlas Payload** (`payload_generation = 1`, `provisional_metrics = true`) immediately after extracting AST only for the target commit (`HEAD` or selected SHA). A single-writer background worker per project slug then consumes `consume_priority_backfill` in production: extracting the direct parent and immediate neighbors first, draining remaining commits newest to oldest (or user-prioritized commits and their neighbors first), persisting incremental `payload_generation` increments and durable `BlobAstCache` entries across restarts, isolating cancellation and project switches cleanly, and emitting honest `ingestion_summary`, `cache_stats`, `phase_timings_ms`, `rate_commits_per_sec`, and `eta_seconds` (`None` until at least 2 backfill commits are measured). The Cockpit closes the blocking overlay once the target commit is navigable and transitions to a non-blocking `#backfill-status-strip` with `CLS = 0`, a Timeline state legend, and click-to-prioritize without blanking the canvas."

### 1. Strict Cold-Import Execution Order (`presentation`, `code_analysis`, `atlas_synthesis`)

Every cold import MUST execute steps in the following mandatory order without blocking target commit publication on historical AST extraction, full churn, historical hotspots, lineage, historical coverage, or old ADR/SPEC records:

1. **Discover & Skeleton**: Detect repository layout, target branch, target commit (`HEAD` or explicit SHA), and minimal Commit DAG without parsing historical ASTs.
2. **Target AST Only**: Extract AST snapshot exclusively for the target commit via `BuildRepoSnapshotUseCase`.
3. **Synthesize & Publish Partial Payload**: Run `SynthesizeAtlasUseCase` over the target snapshot plus queued Commit DAG stubs, emitting `payload_generation = 1`, `provisional_metrics = true`, target commit `ingestion_state = "ready"`, and remaining commits `ingestion_state = "queued"`.
4. **Release UI Immediately**: Close the blocking overlay so Blueprint Z0 to Z3, Inspector, search, and target snapshot documents become interactive immediately.
5. **Parent & Immediate Neighbors**: In the background worker, extract the direct parent and immediate DAG neighbors needed for Diff and delta computation first.
6. **Live Backfill**: Drain remaining commits from newest to oldest, dynamically honoring `consume_priority_backfill` whenever the user clicks a queued commit without restarting the import.
7. **Incremental Versioned Publication**: After each commit or small batch completes, publish an atomic updated payload with strictly incremented `payload_generation` and updated `ingestion_summary`. When every commit reaches a terminal state (`"ready"` or `"failed"`), set `payload["provisional_metrics"] = false`.

### 2. Honest Partial Payload & Status Contracts

Verbatim shared JSON contracts (enforced identically in `SPEC-0027`):

- Top-level payload keys:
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
- Per-commit keys inside `payload["commits"][]`:
  - `ingestion_state`: `"ready" | "queued" | "partial" | "failed"`
  - `ingestion_error`: `str` (`""` unless `"failed"`)
  - `skipped_files`: `list[str]`
- `GET /api/projects/<slug>/status`:
  Preserves all existing keys (`slug`, `refreshing`, `status`, `updated_at`, `last_checked_at`, `branch_tips_fingerprint`, `error`, `progress`, `stages`, `elapsed_s`, `current_item`, `eta_label`, `errors`, `skipped`, `provisional_metrics`, `previous_project`) and adds or refines:
  - `payload_generation`: `int`
  - `ingestion_summary`: exact object above
  - `cache_stats`: `{"hits": int, "misses": int, "blobs_read": int, "files_parsed": int}`
  - `current_item`: `str` (short SHA or active phase item)
  - `rate_commits_per_sec`: `float | None`
  - `eta_seconds`: `float | None` (`None` until at least 2 backfill commits are measured; never invented)

### 3. Production Live Priority Backfill Worker (`presentation`)

- Wire `consume_priority_backfill` directly into the production background worker loop executing inside `WorkspaceProjectService`.
- Clicking a non-ready commit calls `POST /api/projects/<slug>/prioritize`, pushing that commit and its immediate DAG neighbors to the front of the live queue. The worker reads updated priorities before popping its next item, without restarting ingestion.
- **Single Writer Per Project**: Maintain one active writer lock and one generation counter per `slug` inside `WorkspaceProjectService` so concurrent loads, retries, or rebuilds never race on cached payload writes.
- **Project Switch, Cancel, and Rebuild Isolation**: Switching projects, cancelling, or rebuilding signals the previous worker's cooperative `threading.Event` and binds every persisted write and status update to its originating `(slug, run_id)` token so stale progress never leaks into another project.
- **Historical Failure Isolation**: An exception while parsing a historical commit marks only that commit `ingestion_state = "failed"` with populated `ingestion_error` and exposes a retry route without corrupting the already navigable target commit.

### 4. Durable Cache & Incremental Extraction (`code_analysis`, `git_history`)

- Keep and persist `BlobAstCache` keyed by `(sha256(source), repo_path, extractor_version, zone_policy_sig)` across process restarts inside the Project Cache Store, with explicit invalidation when `extractor_version` or `zone_policy_sig` changes.
- Use `git cat-file --batch` for batched blob reads during extraction.
- Support incremental snapshot construction reusing unchanged files between parent and child commits whenever determinism is preserved.
- Emit exact `cache_stats` (`hits`, `misses`, `blobs_read`, `files_parsed`) and `phase_timings_ms` (`discover`, `git_history`, `head_ast`, `synthesize_head`, `backfill`) in `ingestion_summary` and status polling.

### 5. KBB Chapter 4 UX/UI Contract (`publishing`)

- **Blocking Overlay Scope**: Render the blocking loading overlay strictly until the target commit reaches `ingestion_state == "ready"` and the first **Partial Atlas Payload** loads. Never keep the previous project displayed behind the overlay as if it were the project being imported.
- **Non-Blocking `#backfill-status-strip`**: Once the target commit is navigable, dismiss the overlay and display a fixed-height `#backfill-status-strip` with reserved layout space (`CLS = 0`) showing current project, branch, target SHA, partial state badge, monotonic counters (`ready / known`), current phase, `current_item`, elapsed time, observed `rate_commits_per_sec`, and `eta_seconds` (or explicit unknown state when `None`).
- **Timeline State Legend**: Render a clear legend distinguishing `ready`, `queued`, `partial`, and `failed` commit states inside the Git-Graph Timeline.
- **Click-to-Prioritize Without Blanking Canvas**: Clicking a `queued` or `partial` commit calls `prioritize`, displays an explicit waiting notice in `#backfill-status-strip` and Inspector, keeps the active canvas populated, and never transitions to an empty screen.

## Alternatives Considered

### Alternative A: Keep Full-History Loop and Rely Only on BlobAstCache + `git cat-file --batch`
- **Pros:** Fewer orchestration changes inside `AtlasOrchestrator`.
- **Cons:** Caching accelerates repeat imports and identical blobs, but cold imports of large repositories still block for hours before displaying even the latest commit.
- **Why rejected:** Delivery order, not just raw throughput, causes the 3h19 wait before first usable frame.

### Alternative B: Cosmetic Status Phases Without Partial Payload Publication
- **Pros:** Simpler frontend polling state.
- **Cons:** Spinner transitions provide zero navigable value and mislead users about readiness.
- **Why rejected:** Usable AST navigation for the target commit is the only valid completion signal for Phase 1.

### Alternative C: Synthetic ETA Estimation Before Backfill Measurements Exist
- **Pros:** Always shows a numeric countdown.
- **Cons:** Invented estimates mislead users when commit sizes vary widely.
- **Why rejected:** `eta_seconds` must remain `None` until at least 2 backfill commits are measured from real wall-clock throughput.

## Consequences

### Positive
- Large repositories become visually navigable in seconds at the target commit while history fills in progressively.
- `consume_priority_backfill` becomes an active production control plane rather than dead test code.
- Users always see honest denominators, provisional labels, cache hit telemetry, measured throughput, and explicit failure isolation.
- Restarts resume seamlessly without re-parsing blobs already stored in the durable `BlobAstCache`.

### Negative
- Two distinct ingestion paths (fast-path target synthesis and incremental backfill publication) add orchestration complexity requiring strict single-writer locking and generation guards.
- Historical metrics (`churn`, `hotspots`, `dormancy`, `lineage`, `age`, `historical_tests`) remain explicitly provisional until backfill completes.

### Neutral
- All existing synchronous CLI flows (`atl sync`, `atl rebuild`) remain supported by running fast-path followed by backfill completion before exiting.

---

## Domain Model & Data Classification

- **Fast-Path HEAD Ingestion**: Cold-import path executing discover, minimal Commit DAG, target-commit AST extraction, and **Partial Atlas Payload** publication before any historical commit AST is parsed.
- **Partial Atlas Payload**: Versioned, navigable Atlas JSON payload containing the target commit in `"ready"` state, remaining DAG commits in `"queued"` or `"partial"` state, explicit `complete_metrics` and `provisional_metrics` lists, and `ingestion_summary`.
- **Payload Generation**: Strictly monotonic positive integer (`payload_generation >= 1`) preventing the Cockpit from silently mixing metrics generated across different ingestion snapshots.
- **Live Priority Backfill Worker**: Single-writer background worker per project slug that consumes `consume_priority_backfill` in production, persists incremental `payload_generation` updates and durable `BlobAstCache` entries, honors cancellation and project switches, and finalizes `provisional_metrics = false`.

## Resilience, SRE & Capacity

- **Single Writer Per Project**: Per-slug writer lock serializes atomic payload persistence and generation increments.
- **Restart Resumption**: Durable per-commit progress and persistent `BlobAstCache` preserve already-ready target payloads and prevent re-parsing cached blobs after restart.
- **Fault Isolation**: Corrupt or unparseable historical commits transition to `"failed"` with `ingestion_error` without disrupting the navigable target commit.
- **SLO Bucket**: `NO_SLO` (local developer tooling and loopback Workspace Server / Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via `ingestion_error`, `skipped_files`, or `current_item` | Render all telemetry strings strictly via safe DOM APIs (`textContent`, `setAttribute`); zero `innerHTML`. |
| Cross-project progress or payload leakage on rapid switch | Scope worker tokens by `(slug, run_id)` and cancel prior cooperative events before starting new loads. |
| Poisoned persistent cache after extractor or policy change | Include `extractor_version` and `zone_policy_sig` in every `BlobAstCache` key and invalidate on mismatch. |

## Compliance Gate

- [x] Cold-import mandatory 7-step execution order defined separating fast-path target commit from background backfill
- [x] Exact shared JSON contracts recorded verbatim (`payload_generation`, `provisional_metrics`, `ingestion_summary`, per-commit fields, `GET /api/projects/<slug>/status`)
- [x] `consume_priority_backfill` wired into production single-writer background worker
- [x] Durable `BlobAstCache`, `git cat-file --batch`, incremental parent-child extraction, and `cache_stats` telemetry specified
- [x] KBB Chapter 4 UX/UI contract (`#backfill-status-strip`, `CLS = 0`, Timeline state legend, click-to-prioritize without blanking canvas) specified
- [x] All 10 acceptance criteria preserved and traceable in [SPEC-0027](../specs/SPEC-0027-head-first-progressive-ingestion-and-live-backfill.md)
- [x] Glossary terms added to [GLOSSARY.md](../GLOSSARY.md)

## References

- Source directive: `/mnt/gamer_d/Fausto Stangler/Downloads/002-prioridade-alta-importacao-agil-ultimo-commit.md`
- Related ADRs: [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0024](./ADR-0024-project-modal-and-progressive-ingestion.md), [ADR-0025](./ADR-0025-selection-direction-denominators-and-store-audit.md), [ADR-0026](./ADR-0026-progressive-ingestion-coverage-ssot-and-hotspots-truth.md)
- Related Specs: [SPEC-0027](../specs/SPEC-0027-head-first-progressive-ingestion-and-live-backfill.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
