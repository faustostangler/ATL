---
id: ADR-0005
title: "Temporal Atlas Schema v1.1 and Branch Isolation"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # defines schema v1.1 derived payload and DAG-isolated cumulative state
  cross_context: false # confined to atlas_synthesis consuming atl.contracts records
  sre: true            # memoized single-read source lookup and atomic UTF-8 JSON persistence
  tmac: false          # reads already-authorized files via port; no new external trust boundary
  formal: false        # deterministic parent-cloned accumulator over topologically sorted commits
  llm: false           # no LLM or agent runtime interactions in atlas_synthesis
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0003
  - ADR-0004
pre_yadr_minutes: []
---

# ADR-0005: Temporal Atlas Schema v1.1 and Branch Isolation

## Context

The `atlas_synthesis` bounded context combines ordered `CommitRecord` graphs, `BranchRecord` descriptors, `RepoSnapshot` AST captures, and `SymbolDelta` transitions into a deterministic `schema_version: "1.1"` JSON payload consumed by the interactive Cockpit (`publishing`). It must remain independent from sibling contexts (`ADR-0001`) and emit repo-agnostic payloads with zero hardcoded repository names.

Walking commits with a single mutable global accumulator leaks churn counts and ADR/SPEC references across sibling branches. Reading source files repeatedly for every function snippet multiplies I/O cost. Canonical terms live in [CONTEXT.md](../../src/atl/atlas_synthesis/CONTEXT.md).

## Decision

> "We will implement `atl.atlas_synthesis` as a Hexagonal bounded context that synthesizes `schema_version: "1.1"` JSON payloads (adding `brand_mark`, `root_pkg`, and commit `parents`) using parent-cloned `CumulativeState` accumulators for strict sibling-branch isolation, memoized `(rev, repo_path)` single-read source lookup via `SourceReaderPort`, and deterministic UTF-8 JSON writing via `AtlasPayloadStorePort` / `JsonAtlasWriter`."

- `domain/errors.py`: `AtlasSynthesisError`, `EmptyHistoryError`, `SnapshotMismatchError`.
- `domain/metrics.py`: `CumulativeState`, `update_cumulative_metrics`, `compute_docstring_coverage`, `classify_commit_category`, `derive_brand_mark`.
- `domain/graph_builder.py`: `build_edges` (`context_deps`, `module_deps`, `class_relations`, `call_edges`, `raise_edges`) and `slice_snippet`.
- `domain/payload_builder.py`: pure `build_atlas_payload`.
- `application/ports.py`: `SourceReaderPort` and `AtlasPayloadStorePort`.
- `application/use_cases.py`: `SynthesizeAtlasUseCase` with memoized `(rev, repo_path)` caching.
- `infrastructure/json_writer.py`: `JsonAtlasWriter`.

## Alternatives Considered

### Alternative A: Single Shared Mutable Accumulator Across the Timeline
- **Pros:** Marginally lower memory allocation during timeline walk.
- **Cons:** Leaks churn counts and ADR/SPEC reference counts from feature branch A into sibling feature branch B.
- **Why rejected:** Corrupts per-branch historical telemetry in multi-branch repositories.

### Alternative B: Inline File Reads Inside Serialization Helpers
- **Pros:** Avoids `SourceReaderPort` and memoization dictionary wiring.
- **Cons:** Re-reads identical `(rev, repo_path)` files once per callable and couples `domain` to git/filesystem I/O.
- **Why rejected:** Breaks Hexagonal purity and degrades performance on large modules.

## Consequences

### Positive
- Guarantees strict sibling-branch isolation for cumulative churn and ADR/SPEC reference metrics.
- Reads every `(rev, repo_path)` pair at most once during synthesis.
- Preserves full `schema_version: "1.1"` compatibility for the interactive Cockpit while adding `brand_mark`, `root_pkg`, and `parents`.

### Negative
- Holds a per-commit `CumulativeState` snapshot map in memory during synthesis proportional to branch/commit count.

### Neutral
- `WORKTREE` snapshots attach strictly to the currently checked out branch tip (or resolved default branch when branch metadata is absent).

---

## Domain Model & Data Classification

- **Derived Data Contract (`schema_version: "1.1"`)**: All synthesized payloads are deterministic, rebuildable derived views over git history and AST snapshots. Zero authoritative System of Record is stored inside `atlas_synthesis`.
- **Top-Level Payload Keys**: `schema_version`, `repo_name`, `brand_mark`, `root_pkg`, `repo_root`, `generated_at`, `head_sha`, `default_branch`, `branches`, `commits`, `lineage`.
- **Edge Groups & ID Prefixes**: `context_deps` (`ctx:`), `module_deps` (`mod:`), `class_relations` (`cls:`), `call_edges` (`fn:`), and `raise_edges` (`fn:` → `exc:`).
- **Branch Isolation Invariant**: For every commit `c`, its `CumulativeState` is initialized by deep-cloning `state_by_sha[c.parent]` (or empty state when `c.parent` is `None` or missing). Mutations on branch A never affect sibling branch B.
- **Error Algebra**: `AtlasSynthesisError` base with `EmptyHistoryError` (empty commits/snapshots when required) and `SnapshotMismatchError` (misaligned lengths across `commits`, `snapshots`, and `deltas_list`).

## Resilience, SRE & Capacity

- **Memoized Single-Read I/O**: `SynthesizeAtlasUseCase` wraps `SourceReaderPort.read_file_at_rev` with a `(rev, repo_path)` cache so each revision/file pair is fetched at most once, even when a module defines dozens of functions and methods.
- **Snippet Bounds**: `slice_snippet` caps extracted snippets at `max_lines = 45` with a `# ... (truncated)` marker, bounding output payload size per callable.
- **Graceful Missing Source**: When `SourceReaderPort` returns `None`, `slice_snippet` returns `""` without aborting synthesis.
- **SLO Bucket**: `NO_SLO` (local CLI batch synthesis context).

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`atlas_synthesis` metrics, graph edges, schema v1.1 builder, memoized use case, and JSON writer form one cohesive bounded context)
- [x] All `gates.*` booleans explicitly declared; only `ddia` and `sre` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (zero imports from `git_history`, `code_analysis`, or `publishing`)
- [x] Executable SDD, `Hypothesis`, and `mutmut` verification path clear for Phase 2 (`SPEC-0005`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md)
- Related Specs: [SPEC-0005](../specs/SPEC-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/atlas_synthesis/CONTEXT.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
