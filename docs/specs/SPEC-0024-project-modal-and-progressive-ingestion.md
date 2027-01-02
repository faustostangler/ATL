# SPEC-0024: Reorganized Project Repertoire Modal, Progressive Ingestion, Blob AST Cache, Batched Git Reads, and Multiphase Progress

**Linked ADR:** [ADR-0024](../adr/ADR-0024-project-modal-and-progressive-ingestion.md)
**Status:** Approved
**Date:** 2027-01-02
**Bounded Context:** `git_history`, `code_analysis`, `presentation`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 28** of ATL (Code Atlas), implementing [ADR-0024](../adr/ADR-0024-project-modal-and-progressive-ingestion.md):

- **Project Repertoire Modal (Item 5)**: Separates `Continue` (recent and cached compact rows), collapsible `Discovered locally` (`<details>`), `Remote repositories`, and `Add` (`Local path`, `Git URL`, `Tracked folders` with pre-load validation). Places search and sort at the top. Disambiguates homonyms by parent folder and full path. Provides overflow menu (`Rename`, `Rebuild`, `Remove from list`, `Remove list & cache` with explicit scope). Forbids `"0.0 MB"` as a final state (real formatted bytes/KB/MB, `"Not built"`, or `"Metadata missing"`). Persists `status`, `last_checked_at`, and `last_error` per project.
- **Batched Git Reads (`SubprocessGitAdapter`)**: Thread-safe persistent `git cat-file --batch` reader with lock-protected protocol framing, automatic restart on broken pipe, fallback to `git show`, and idempotent `close()`.
- **Content-Addressed `BlobAstCache`**: Keyed by `(sha256(source), repo_path, extractor_version, zone_policy_sig)` inside `ExtractSnapshotUseCase` (integrating with `BuildRepoSnapshotUseCase` in `src/atl/code_analysis/application/use_cases.py`) so unchanged files across commits are parsed once.
- **Progressive Ingestion & Prioritization**: Four ordered phases (`skeleton`, `head_ast`, `parent_diff`, `backfill`), click-to-prioritize endpoint (`POST /api/projects/<slug>/prioritize`), and scoped remove endpoint (`POST /api/projects/<slug>/remove` with `{"delete_cache": bool}`).
- **Multiphase Progress Contract**: Structured `stages[]`, `elapsed_s`, `current_item`, `eta_label` (estimate or `"ETA unknown"`), `errors[]`, `skipped[]`, and `provisional_metrics`.

### Exit Criteria
1. Backend unit and integration tests verify `SubprocessGitAdapter` persistent `git cat-file --batch` reads, auto-restart, `git show` fallback, and clean `close()`.
2. `BlobAstCache` tests verify hit reuse across commits, invalidation on content, `repo_path`, `extractor_version`, or `zone_policy_sig` change.
3. HTTP API tests verify exact JSON contracts for `GET /api/projects`, `POST /api/projects/<slug>/remove`, `POST /api/projects/<slug>/prioritize`, and `GET /api/projects/<slug>/status`.
4. Frontend/DOM tests verify modal sections, collapsible `Discovered locally` `<details>`, homonym disambiguation, forbidden `"0.0 MB"` terminal state, overflow menu scopes, and multiphase spinner rendering with zero `innerHTML`.

## 2. Exact JSON HTTP Contracts

### 2.1 `GET /api/projects`

Returns persisted and discovered project entries with explicit section classification, honest size representation, and persistent status metadata.

```json
{
  "projects": [
    {
      "slug": "atl-main",
      "display_name": "ATL",
      "parent_folder": "Python",
      "full_path": "/home/user/Documents/Python/ATL",
      "remote_url": null,
      "source_kind": "local",
      "section": "continue",
      "is_cached": true,
      "size_bytes": 1482752,
      "size_label": "1.4 MB",
      "status": "ready",
      "last_checked_at": "2027-01-02T12:00:00Z",
      "last_error": null,
      "last_opened_at": "2027-01-02T11:58:00Z"
    },
    {
      "slug": "sample-unbuilt",
      "display_name": "sample",
      "parent_folder": "sandbox",
      "full_path": "/home/user/sandbox/sample",
      "remote_url": null,
      "source_kind": "local",
      "section": "discovered_local",
      "is_cached": false,
      "size_bytes": null,
      "size_label": "Not built",
      "status": "not_built",
      "last_checked_at": null,
      "last_error": null,
      "last_opened_at": null
    },
    {
      "slug": "remote-demo",
      "display_name": "demo",
      "parent_folder": "org",
      "full_path": null,
      "remote_url": "https://github.com/org/demo.git",
      "source_kind": "remote",
      "section": "remote",
      "is_cached": false,
      "size_bytes": null,
      "size_label": "Metadata missing",
      "status": "stale",
      "last_checked_at": "2027-01-01T09:15:00Z",
      "last_error": "Remote branch probe timed out",
      "last_opened_at": null
    }
  ],
  "tracked_folders": [
    "/home/user/Documents/Python"
  ]
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `projects[].slug` | `str` | Validated Project Slug (`^[a-z0-9][a-z0-9_-]{0,63}$`). |
| `projects[].display_name` | `str` | Human-readable project label. |
| `projects[].parent_folder` | `str` | Immediate parent directory name (or remote owner/org) used for homonym disambiguation. |
| `projects[].full_path` | `str \| null` | Absolute local repository path for local entries; `null` for remote entries. |
| `projects[].remote_url` | `str \| null` | Canonical git URL for remote entries; `null` for local entries. |
| `projects[].source_kind` | `str` | Closed enum: `"local"` or `"remote"`. |
| `projects[].section` | `str` | Closed enum: `"continue"`, `"discovered_local"`, or `"remote"`. |
| `projects[].is_cached` | `bool` | `true` iff a readable cache payload exists in the Project Cache Store. |
| `projects[].size_bytes` | `int \| null` | Exact derived cache size in bytes when measurable; `null` when absent or unreadable. |
| `projects[].size_label` | `str` | Formatted real bytes (`B`, `KB`, `MB`, `GB`), `"Not built"`, or `"Metadata missing"`. NEVER `"0.0 MB"` as a final state. |
| `projects[].status` | `str` | Closed enum: `"ready"`, `"updating"`, `"stale"`, `"failed"`, or `"not_built"`. |
| `projects[].last_checked_at` | `str \| null` | ISO-8601 UTC timestamp of last status probe/build, or `null`. |
| `projects[].last_error` | `str \| null` | Bounded plain-text error string for failed or degraded checks, or `null`. |
| `projects[].last_opened_at` | `str \| null` | ISO-8601 UTC timestamp of last user open, or `null`. |
| `tracked_folders` | `list[str]` | Persisted local folders scanned for `Discovered locally`. |

### 2.2 `POST /api/projects/<slug>/remove`

Removes a registered project from the Atlas list, optionally purging its derived cache directory. Repository files on disk are NEVER deleted.

**Request Body:**
```json
{
  "delete_cache": false
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `delete_cache` | `bool` | Optional (defaults to `false`). `false` corresponds to `Remove from list`; `true` corresponds to `Remove list & cache`. |

**Response (`200 OK`):**
```json
{
  "slug": "atl-main",
  "removed": true,
  "delete_cache": false,
  "cache_deleted": false,
  "repo_files_deleted": false
}
```

**Error Responses:**
- `400 Bad Request`: Invalid JSON payload or non-boolean `delete_cache`.
- `404 Not Found`: Unknown `slug` or project not registered.

### 2.3 `POST /api/projects/<slug>/prioritize`

Moves a requested commit to the front of the active progressive ingestion backfill queue so clicking an unready commit node accelerates its extraction.

**Request Body:**
```json
{
  "commit_sha": "abc1234def5678"
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `commit_sha` | `str` | Validated lowercase hexadecimal `CommitSha` (7 to 40 chars). |

**Response (`200 OK`):**
```json
{
  "slug": "atl-main",
  "commit_sha": "abc1234def5678",
  "prioritized": true,
  "position": 0,
  "ingestion_state": "queued"
}
```

**Error Responses:**
- `400 Bad Request`: Missing or malformed `commit_sha`.
- `404 Not Found`: Unknown project `slug` or commit SHA not present in DAG.

### 2.4 `GET /api/projects/<slug>/status`

Returns persistent project status together with multiphase progressive ingestion telemetry.

```json
{
  "slug": "atl-main",
  "status": "updating",
  "last_checked_at": "2027-01-02T12:00:05Z",
  "last_error": null,
  "elapsed_s": 4.2,
  "current_item": "commit abc1234 · src/atl/publishing/infrastructure/http_server.py",
  "eta_label": "~12s remaining",
  "provisional_metrics": true,
  "stages": [
    {
      "name": "skeleton",
      "state": "done",
      "current": 1,
      "total": 1,
      "pct": 100.0,
      "elapsed_s": 0.4
    },
    {
      "name": "head_ast",
      "state": "done",
      "current": 48,
      "total": 48,
      "pct": 100.0,
      "elapsed_s": 1.6
    },
    {
      "name": "parent_diff",
      "state": "running",
      "current": 3,
      "total": 10,
      "pct": 30.0,
      "elapsed_s": 2.2
    },
    {
      "name": "backfill",
      "state": "pending",
      "current": 0,
      "total": null,
      "pct": null,
      "elapsed_s": 0.0
    }
  ],
  "errors": [],
  "skipped": [
    {
      "item": "assets/vendor/cytoscape.min.js",
      "reason": "generated_or_minified"
    }
  ]
}
```

| Field | Type | Contract |
| :--- | :--- | :--- |
| `slug` | `str` | Validated Project Slug. |
| `status` | `str` | Closed enum: `"ready"`, `"updating"`, `"stale"`, `"failed"`, or `"not_built"`. |
| `last_checked_at` | `str \| null` | ISO-8601 UTC timestamp or `null`. |
| `last_error` | `str \| null` | Bounded plain-text error string or `null`. |
| `elapsed_s` | `float` | Total elapsed wall seconds (`>= 0.0`). |
| `current_item` | `str \| null` | Active commit SHA or file path being processed, or `null` when idle. |
| `eta_label` | `str` | Estimated time string when rate and `total` are known, otherwise strictly `"ETA unknown"`. |
| `provisional_metrics` | `bool` | `true` whenever displayed metrics are derived before `backfill` completes. |
| `stages` | `list[dict]` | Ordered progressive phases (`skeleton`, `head_ast`, `parent_diff`, `backfill`). |
| `stages[].name` | `str` | Closed enum: `"skeleton"`, `"head_ast"`, `"parent_diff"`, `"backfill"`. |
| `stages[].state` | `str` | Closed enum: `"pending"`, `"running"`, `"done"`, `"failed"`, `"skipped"`. |
| `stages[].current` | `int` | Completed units in stage (`>= 0`). |
| `stages[].total` | `int \| null` | Known total units, or `null` when unknown. |
| `stages[].pct` | `float \| null` | Computed percentage (`0.0..100.0`) ONLY when `total` is a positive integer; strictly `null` when `total` is `null` or `0`. |
| `stages[].elapsed_s` | `float` | Elapsed wall seconds for that stage (`>= 0.0`). |
| `errors` | `list[dict]` | Bounded list of `{item, message}` records encountered during ingestion. |
| `skipped` | `list[dict]` | Bounded list of `{item, reason}` records skipped during ingestion. |

## 3. Component & Runtime Contracts

### 3.1 `SubprocessGitAdapter` Persistent `git cat-file --batch`
- Thread-safe via explicit `threading.Lock` around write/read framing.
- Lazy start on first batched read; transparent single restart on `BrokenPipeError` / EOF / unexpected exit.
- Fallback to single-shot `git show` if batched reader cannot start or returns protocol failure.
- Idempotent `close()` terminates child process cleanly and drains/closes pipes without raising on already-closed state.

### 3.2 `BlobAstCache`
- Key: `(sha256(source), repo_path, extractor_version, zone_policy_sig)`.
- Lives inside `ExtractSnapshotUseCase` (backing/integrating with `BuildRepoSnapshotUseCase`).
- Guarantee: Identical `(source_bytes, repo_path, extractor_version, zone_policy_sig)` across N commits triggers exactly 1 extractor parse call.

### 3.3 Project Repertoire Modal UI
- Top controls: search input and sort selector.
- Sections in order: `Continue`, collapsible `<details>` `Discovered locally`, `Remote repositories`, `Add` (`Local path`, `Git URL`, `Tracked folders` with pre-load validation).
- Homonyms display `parent_folder` and `full_path` (or `remote_url`).
- Overflow menu entries: `Rename`, `Rebuild`, `Remove from list`, `Remove list & cache` (explicit scope notice: repository files on disk are never deleted).
- Size badge never displays `"0.0 MB"` as a final state.

## 4. Domain Invariants & Vacuity Check

- **No Zero-MB Final State Invariant**: For every project entry in `GET /api/projects` and rendered modal row, `size_label != "0.0 MB"`.
- **Safe Remove Invariant**: `POST /api/projects/<slug>/remove` always returns `repo_files_deleted: false` regardless of `delete_cache`.
- **Unknown-Total Percentage Invariant**: For every stage in `stages[]`, `pct is None` whenever `total is None` or `total <= 0`.
- **ETA Honesty Invariant**: When no measurable rate/total exists, `eta_label == "ETA unknown"`.
- **Cache Key Exactness Invariant**: Changing any single element of `(sha256(source), repo_path, extractor_version, zone_policy_sig)` produces a distinct cache key and forces re-extraction.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions cover unbuilt local discoveries, missing metadata, homonymous repositories, remote URLs, broken `git cat-file --batch` pipes, unchanged blobs across commits, unknown-total backfill stages, and prioritized queued commits.
  - [x] Every postcondition fails on defective implementations (`"0.0 MB"` output, missing `<details>`, `pct: 0` when `total: null`, duplicate AST parses of identical blobs, or leaked subprocesses after `close()`).
  - [x] Zero unreachable acceptance IDs.

## 5. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T28-1` | Modal separates `Continue`, collapsible `<details>` `Discovered locally`, `Remote repositories`, and `Add` (`Local path`, `Git URL`, `Tracked folders` with pre-load validation) plus top search and sort | `publishing` DOM tests |
| `T28-2` | Homonymous repositories are disambiguated by parent folder and full path (or remote URL) | `publishing` DOM tests |
| `T28-3` | Overflow menu offers `Rename`, `Rebuild`, `Remove from list`, `Remove list & cache` with explicit non-destructive scope | `publishing` DOM & HTTP tests |
| `T28-4` | `size_label` forbids `"0.0 MB"` as a final state (real bytes/KB/MB, `"Not built"`, or `"Metadata missing"`); persistent `status`, `last_checked_at`, `last_error` returned | `presentation` & `publishing` tests |
| `T28-5` | `SubprocessGitAdapter` persistent `git cat-file --batch` reader is thread-safe, auto-restarts on pipe failure, falls back to `git show`, and cleans up via `close()` | `git_history` unit tests |
| `T28-6` | `BlobAstCache` keyed by `(sha256(source), repo_path, extractor_version, zone_policy_sig)` parses unchanged files across commits exactly once | `code_analysis` unit tests |
| `T28-7` | Progressive ingestion emits ordered phases (`skeleton`, `head_ast`, `parent_diff`, `backfill`), `POST /api/projects/<slug>/prioritize` reorders queued commits, and `POST /api/projects/<slug>/remove` honors `{"delete_cache": bool}` | `presentation` & `publishing` HTTP tests |
| `T28-8` | `GET /api/projects/<slug>/status` returns `stages[]` (`pct` null when `total` unknown), `elapsed_s`, `current_item`, `eta_label` (or `"ETA unknown"`), `errors[]`, `skipped[]`, and `provisional_metrics` | `presentation` & `publishing` tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T28-4`: Absent Cache Never Renders `"0.0 MB"`
- **Given**: A discovered local repository has never been built (`is_cached = false`, `size_bytes = null`).
- **When**: `GET /api/projects` returns the entry and the modal renders it.
- **Then**: `size_label` is `"Not built"`, `status` is `"not_built"`, and rendered text never shows `"0.0 MB"`.

#### `T28-6`: Identical Blob Parsed Once Across Commits
- **Given**: Three commits share an unchanged file `src/app.py` under identical `extractor_version` and `zone_policy_sig`.
- **When**: `ExtractSnapshotUseCase` runs across all three commits with `BlobAstCache`.
- **Then**: The underlying language extractor executes exactly 1 parse for that `(sha256(source), repo_path, extractor_version, zone_policy_sig)` key.

#### `T28-8`: Unknown Total Leaves `pct` Null and ETA Honest
- **Given**: The `backfill` stage has `total = null` and no measurable throughput.
- **When**: `GET /api/projects/<slug>/status` is polled.
- **Then**: `backfill.pct` is `null`, `eta_label` is `"ETA unknown"`, and `provisional_metrics` is `true`.

## 6. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `projects[].status` | Closed set | `"ready"`, `"updating"`, `"stale"`, `"failed"`, `"not_built"` |
| `projects[].section` | Closed set | `"continue"`, `"discovered_local"`, `"remote"` |
| `projects[].size_label` | Formatted size or absence label | Never `"0.0 MB"` as a final state |
| `stages[].name` | Closed ordered set | `"skeleton"`, `"head_ast"`, `"parent_diff"`, `"backfill"` |
| `stages[].pct` | `total > 0` vs `total is null \| 0` | `0.0..100.0` only when `total > 0`; `null` otherwise |
| `eta_label` | Measurable vs unknown | Estimate string or `"ETA unknown"` |
| `POST .../remove` `delete_cache` | `bool` | Always `repo_files_deleted: false` |

## 7. Resilience & Failure Mode Scenarios

- **Broken `git cat-file --batch` Pipe**: Adapter restarts batch process once and retries; if restart fails, reads fall back transparently to `git show`.
- **Corrupted or Missing Cache Metadata**: Entry surfaces `size_label: "Metadata missing"` and `last_error` without failing `GET /api/projects`.
- **Invalid `Add` Input**: Server returns `400` with explicit validation message prior to scanning or cloning.
- **Partial Ingestion Failure**: Failed or skipped files/commits accumulate in `errors[]` and `skipped[]` while progressive stages continue cleanly.

## 8. Regression Anchors

- Wave 25 Git-graph timeline (`#timeline-graph-svg`) commit `ingestion_state` styling remains aligned with progressive phases.
- Wave 26 chrome separation (`#config-strip`, `#content-stage`, Permanent Project Home Inspector) and Wave 27 lens truthfulness contracts remain intact.

## 9. Observability, Security & TCB Debt Ledger

- **Telemetry**: Purely local loopback status endpoints; zero external telemetry.
- **Security (TMaC)**: Pre-load validation on `Local path`, `Git URL`, and `Tracked folders`; pure-DOM rendering (`textContent`, zero `innerHTML`) for paths, errors, and spinner progress; repository files on disk never deleted.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 28.
