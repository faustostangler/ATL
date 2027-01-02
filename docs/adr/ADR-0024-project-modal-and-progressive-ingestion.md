---
id: ADR-0024
title: "Reorganized Project Repertoire Modal, Progressive Ingestion, Blob AST Cache, Batched Git Reads, and Multiphase Progress"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "git_history, code_analysis, presentation, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Project Repertoire DTOs, status payloads, and content-addressed BlobAstCache keyed by immutable source digests
  cross_context: true  # git_history provides persistent batched blob reads; code_analysis caches parsed blobs; presentation coordinates progressive phases and priority queue; publishing renders modal sections and multiphase progress
  sre: true            # eliminates per-blob subprocess storms, avoids redundant AST parses across commits, enforces clean close() lifecycle, and surfaces honest ETA/error/skipped telemetry
  tmac: true           # pre-load validation for Local path, Git URL, and Tracked folders; explicit non-destructive vs cache-deleting remove semantics; pure-DOM rendering with zero innerHTML
  formal: false        # deterministic cache keying, phase ordering, and single-writer priority queue over loopback HTTP without distributed consensus protocols
  llm: false           # zero LLM inference; strictly deterministic static parsing and git object retrieval
supersedes: []
related:
  - ADR-0002
  - ADR-0006
  - ADR-0007
  - ADR-0008
  - ADR-0009
  - ADR-0010
  - ADR-0012
  - ADR-0014
  - ADR-0021
  - ADR-0022
  - ADR-0023
pre_yadr_minutes: []
---

# ADR-0024: Reorganized Project Repertoire Modal, Progressive Ingestion, Blob AST Cache, Batched Git Reads, and Multiphase Progress

## Context

Following Wave 27 ([ADR-0023](./ADR-0023-lens-truth-and-natural-levels.md)), analytical lens truthfulness is ratified. Two operational bottlenecks remain in project onboarding, multi-repository management, and ingestion latency:

1. **Flat Project Repertoire Modal (Item 5)**: Recent cached repositories, auto-discovered local repositories, remote repositories, and add-project inputs share a single crowded list. Homonymous repositories lack disambiguation. Cache size can render as a misleading `"0.0 MB"` final state when metadata or cache files are absent. Removal actions do not separate unregistering from the list versus purging derived cache bytes. Project status lacks persistent per-project health fields (`ready`, `updating`, `stale`, `failed`, `not_built`) with `last_checked_at` and `last_error`.
2. **Synchronous Whole-History Ingestion (Item 6)**: Reading blobs via one `git show` subprocess per file per commit incurs severe fork/exec overhead on large histories. Unchanged files are re-parsed into AST snapshots on every commit that carries them. Blocking the Cockpit until every historical commit completes hides usable HEAD structure behind a single monolithic wait state with unreliable percentages.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will reorganize the **Project Repertoire Modal** into four explicit sections (`Continue`, collapsible `Discovered locally`, `Remote repositories`, and `Add`) with search, sort, homonym disambiguation, explicit remove scopes, honest size formatting (forbidding `"0.0 MB"` as a final state), and persistent per-project status; and we will adopt **Progressive Ingestion** backed by a thread-safe persistent `git cat-file --batch` reader in `SubprocessGitAdapter`, a content-addressed **`BlobAstCache`** inside `ExtractSnapshotUseCase` (integrating with `BuildRepoSnapshotUseCase` in `src/atl/code_analysis/application/use_cases.py`), commit prioritization (`POST /api/projects/<slug>/prioritize`), scoped removal (`POST /api/projects/<slug>/remove`), and a **Multiphase Progress** contract that flags provisional metrics explicitly."

### 1. Reorganized Project Repertoire Modal (Item 5)

- **Four distinct sections**:
  - **`Continue`**: Compact rows for recent and cached projects (default focal entry point).
  - **`Discovered locally`**: Collapsible `<details>` section housing auto-discovered repositories from tracked folders, preventing unbuilt scans from crowding cached projects.
  - **`Remote repositories`**: Separate section dedicated to remote URL entries and clone/probe freshness.
  - **`Add`**: Dedicated section with three explicit inputs (`Local path`, `Git URL`, `Tracked folders`), each guarded by pre-load validation before dispatching registration or scanning.
- **Search and sort at top**: Top bar filters projects across sections by name, parent folder, path, or URL and sorts deterministically (recent activity, name, size, status).
- **Homonym disambiguation**: When two or more entries share the same basename/display name, each row surfaces its parent folder and full path (or canonical remote URL) so identical names remain distinguishable.
- **Overflow menu with explicit scope**:
  - `Rename`
  - `Rebuild`
  - `Remove from list` (unregisters project while preserving cached Atlas artifacts and never deleting repository files on disk)
  - `Remove list & cache` (unregisters project and deletes its derived directory inside the Project Cache Store; never deletes repository files on disk)
- **Forbid `"0.0 MB"` as a final state**: Size display MUST show real formatted bytes (`B`, `KB`, `MB`, `GB`) when cache artifacts exist, `"Not built"` when the project has never been synthesized, or `"Metadata missing"` when registry/cache metadata is unreadable or absent. Zero-byte misleading `"0.0 MB"` strings are prohibited as terminal UI states.
- **Persistent per-project status**: Every project entry persists and exposes:
  - `status`: closed domain `"ready" | "updating" | "stale" | "failed" | "not_built"`
  - `last_checked_at`: ISO-8601 UTC timestamp string or `null`
  - `last_error`: bounded plain-text diagnostic string or `null`

### 2. Persistent Batched Git Reader (`SubprocessGitAdapter`)

- Add a thread-safe persistent `git cat-file --batch` reader inside `SubprocessGitAdapter` (`src/atl/git_history/infrastructure/subprocess_git.py`).
- Guard stdin/stdout protocol framing with a lock so concurrent readers serialize safely without interleaving headers or blob bytes.
- Auto-restart the child process transparently if the pipe closes or exits unexpectedly.
- Fall back to single-shot `git show` when the batched process cannot start or fails on a specific object specification.
- Expose an explicit idempotent `close()` method (and context-manager support) to terminate the subprocess cleanly and reclaim file descriptors.

### 3. Content-Addressed `BlobAstCache`

- Introduce `BlobAstCache` inside `ExtractSnapshotUseCase` (coexisting with or backing `BuildRepoSnapshotUseCase` in `src/atl/code_analysis/application/use_cases.py`).
- Cache key tuple: `(sha256(source), repo_path, extractor_version, zone_policy_sig)`.
  - `sha256(source)`: hex digest of exact UTF-8 source bytes.
  - `repo_path`: canonical `RepoRelPath` string so path-dependent metadata and classification remain accurate.
  - `extractor_version`: version string of the active `LanguageExtractor` so parser upgrades invalidate stale entries automatically.
  - `zone_policy_sig`: deterministic signature of the active `ZonePolicy` so zone reclassifications never reuse outdated snapshots.
- Identical file contents at the same path under identical extractor and policy versions are parsed exactly once across all commits in a repository run.
- Cache entries are immutable parsed snapshots with hit/miss counters surfaced to synthesis progress diagnostics.

### 4. Progressive Ingestion Phases & Commit Prioritization

- Execute repository ingestion in four ordered phases so the Cockpit becomes navigable quickly while older history fills in asynchronously:
  1. **`skeleton`**: Commit DAG topology, branch records, refs, and commit metadata (no full AST extraction yet).
  2. **`head_ast`**: Full AST snapshot extraction for HEAD / active branch tip so structural exploration starts immediately.
  3. **`parent_diff`**: Incremental diff/extraction for immediate parent and active branch working window.
  4. **`backfill`**: Background extraction across remaining historical commits (oldest or lowest-priority commits last).
- Commit records keep explicit `ingestion_state` (`"ready" | "queued" | "partial" | "failed"`) as established in [ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md).
- **Click-to-prioritize**: `POST /api/projects/<slug>/prioritize` accepts a target `commit_sha` and moves that commit to the front of the active backfill queue so user clicks on queued timeline nodes preempt background order.
- **Scoped removal**: `POST /api/projects/<slug>/remove` accepts JSON body `{"delete_cache": bool}` to distinguish `Remove from list` (`false`) from `Remove list & cache` (`true`).

### 5. Multiphase Progress Contract

- `GET /api/projects/<slug>/status` returns a structured multiphase progress payload:
  - `stages[]`: ordered stage records containing `name`, `state`, `current`, `total` (nullable), `pct` (included or numeric only when `total` is known and `> 0`; `null` otherwise), and `elapsed_s`.
  - `elapsed_s`: total elapsed seconds for the active or last run.
  - `current_item`: bounded plain-text identifier of the active commit SHA, file path, or step (or `null`).
  - `eta_label`: human-readable estimate when rate and `total` are known, otherwise explicitly `"ETA unknown"`.
  - `errors[]`: bounded list of non-fatal or fatal stage error records.
  - `skipped[]`: bounded list of skipped paths or commits with explicit reason.
  - `provisional_metrics`: boolean flagging whether displayed counts or graphs derive from an incomplete progressive ingestion (`skeleton`, `head_ast`, or `parent_diff` before `backfill` finishes).

## Alternatives Considered

### Alternative A: Keep Flat Single List With Inline Add Form
- **Pros:** Fewer DOM sections and minimal modal refactoring.
- **Cons:** Cached projects vanish beneath dozens of unbuilt local discoveries; homonyms collide visually; `"0.0 MB"` obscures missing metadata.
- **Why rejected:** Explicit grouping, homonym disambiguation, and honest size/status states are prerequisites for multi-project usability.

### Alternative B: Spawn Parallel `git show` Worker Pools
- **Pros:** Simple stateless subprocess calls.
- **Cons:** Fork/exec overhead still dominates on large commit DAGs and exhausts file descriptors under high concurrency.
- **Why rejected:** A persistent thread-safe `git cat-file --batch` reader removes repeated process creation while keeping `git show` as a resilient fallback.

### Alternative C: Key AST Cache Solely by `git blob SHA`
- **Pros:** Available directly from git metadata.
- **Cons:** Misses zone policy changes, extractor version upgrades, and path-dependent classification differences.
- **Why rejected:** Keying by `(sha256(source), repo_path, extractor_version, zone_policy_sig)` guarantees exact semantic equivalence across commits and extractors.

## Consequences

### Positive
- Users open cached projects immediately from `Continue` without wading through unbuilt local folders.
- `"0.0 MB"` terminal ambiguity disappears in favor of real sizes, `"Not built"`, or `"Metadata missing"`.
- Persistent `git cat-file --batch` reads plus `BlobAstCache` sharply cut repeated subprocess and AST parsing cost across multi-commit repositories.
- Progressive ingestion makes HEAD navigable before full history backfill completes while disclosing `provisional_metrics` honestly.
- Users can click any queued commit to prioritize its extraction via `POST /api/projects/<slug>/prioritize`.

### Negative
- Modal rendering, workspace status persistence, and HTTP API tests require updates in Wave 28.
- Background backfill introduces explicit transient `provisional_metrics: true` states that UI legends and badges must communicate clearly.

### Neutral
- Repository files on disk are never deleted by either `Remove from list` or `Remove list & cache`.
- All new status and project fields are additive relative to legacy cached metadata.

---

## Domain Model & Data Classification

- **Project Entry Status**: Persistent `status` (`"ready" | "updating" | "stale" | "failed" | "not_built"`), `last_checked_at`, and `last_error` stored in workspace registry/metadata.
- **`BlobAstCache` Entry**: Immutable parsed snapshot indexed by `(sha256(source), repo_path, extractor_version, zone_policy_sig)`.
- **Multiphase Progress Snapshot**: Immutable status DTO exposing `stages[]`, `elapsed_s`, `current_item`, `eta_label`, `errors[]`, `skipped[]`, and `provisional_metrics`.
- **Derived Data Classification**: Strictly derived from local/remote git repositories and ASTs; cache entries are rebuildable and isolated inside the Project Cache Store.

## Resilience, SRE & Capacity

- **Batch Reader Recovery**: Broken `git cat-file --batch` pipe triggers automatic restart; persistent failure degrades transparently to `git show`.
- **Descriptor Hygiene**: `SubprocessGitAdapter.close()` terminates the child process and closes stdin/stdout pipes deterministically.
- **Pre-Load Validation**: `Local path`, `Git URL`, and `Tracked folders` inputs reject empty, malformed, nonexistent, or traversal-unsafe values before invoking synthesis.
- **Honest ETA & Percentage**: `pct` is `null` whenever `total` is unknown; `eta_label` reports `"ETA unknown"` until measurable progress exists.
- **SLO Bucket**: `NO_SLO` (local developer tooling and loopback Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| Destructive deletion of user source repository on remove | Both `delete_cache: false` and `delete_cache: true` touch only ATL registry entries and `~/.cache/atl/projects/<slug>/`; repository paths on disk are never deleted. |
| Path traversal or invalid URL injection in `Add` inputs | Validate `Local path`, `Git URL`, and `Tracked folders` server-side before scanning or cloning; reject unsafe schemes and traversal segments. |
| XSS via `current_item`, `last_error`, `errors[]`, or project paths in modal/spinner | Render every dynamic string through pure-DOM `createElement` and `textContent`; zero `innerHTML`. |
| Subprocess deadlock in `git cat-file --batch` | Serialize access with a lock, read exact declared byte counts from header lines, support `close()`, and fall back to `git show` on protocol errors. |

## Compliance Gate

- [x] Project Repertoire Modal separates `Continue`, collapsible `Discovered locally` (`<details>`), `Remote repositories`, and `Add` (`Local path`, `Git URL`, `Tracked folders` with pre-load validation)
- [x] Top search and sort plus parent-folder/full-path homonym disambiguation specified
- [x] Overflow menu (`Rename`, `Rebuild`, `Remove from list`, `Remove list & cache`) with explicit scope specified
- [x] `"0.0 MB"` forbidden as final state (real bytes/KB/MB, `"Not built"`, or `"Metadata missing"`)
- [x] Persistent status (`ready`, `updating`, `stale`, `failed`, `not_built`) with `last_checked_at` and `last_error` specified
- [x] Thread-safe persistent `git cat-file --batch` reader in `SubprocessGitAdapter` (auto-restart, `git show` fallback, clean `close()`) specified
- [x] Content-addressed `BlobAstCache` keyed by `(sha256(source), repo_path, extractor_version, zone_policy_sig)` specified
- [x] Progressive ingestion phases (`skeleton`, `head_ast`, `parent_diff`, `backfill`), `POST /api/projects/<slug>/prioritize`, and `POST /api/projects/<slug>/remove` (`{"delete_cache": bool}`) specified
- [x] Multiphase progress contract (`stages[]` with `pct` only when `total` known, `elapsed_s`, `current_item`, `eta_label` or `"ETA unknown"`, `errors[]`, `skipped[]`, `provisional_metrics`) specified
- [x] Aligned with [SPEC-0024](../specs/SPEC-0024-project-modal-and-progressive-ingestion.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0006](./ADR-0006-multi-project-workspace-server-and-project-cache.md), [ADR-0007](./ADR-0007-ephemeral-remote-git-ingestion-and-github-api-fallback.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md), [ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md), [ADR-0022](./ADR-0022-config-content-chrome-and-permanent-inspector.md), [ADR-0023](./ADR-0023-lens-truth-and-natural-levels.md)
- Related Specs: [SPEC-0024](../specs/SPEC-0024-project-modal-and-progressive-ingestion.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
