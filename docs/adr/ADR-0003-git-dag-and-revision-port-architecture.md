---
id: ADR-0003
title: "Git DAG and Revision Port Architecture"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "git_history"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # defines Commit DAG ordering, branch lineage, and revision read contracts
  cross_context: false # confined to git_history emitting existing atl.contracts records
  sre: true            # introduces subprocess git I/O adapter and local filesystem access
  tmac: true           # mitigates git flag injection, arbitrary cwd access, and WORKTREE path traversal
  formal: false        # pure in-process Kahn toposort with deterministic cycle fallback
  llm: false           # no LLM or agent runtime interactions in git_history
supersedes: []
related:
  - ADR-0001
  - ADR-0002
pre_yadr_minutes: []
---

# ADR-0003: Git DAG and Revision Port Architecture

## Context

The `git_history` bounded context extracts multi-branch commit graphs, file trees, and revision contents from local git repositories while staying isolated from sibling contexts (`ADR-0001`) and reusing immutable Published Language records from `atl.contracts` (`ADR-0002`).

Without a Hexagonal port boundary, `subprocess.run(["git", ...])` calls leak into DAG sorting and branch collection logic, making tests slow and fragile and exposing CLI callers to flag injection or `WORKTREE` path traversal. Canonical context terms live in [CONTEXT.md](../../src/atl/git_history/CONTEXT.md).

## Decision

> "We will isolate git execution behind `GitRepositoryPort` in `atl.git_history.application.ports`, implement pure multi-branch DAG algorithms and typed errors in `atl.git_history.domain`, orchestrate multi-branch deduplication via `CollectBranchGraphUseCase`, and encapsulate local git CLI calls in `SubprocessGitAdapter` using explicit `cwd=repo_root`, `--` separators, UTF-8 replacement decoding, and `WORKTREE` path containment."

- `domain/errors.py`: `GitHistoryError` base plus `RepositoryNotFoundError`, `InvalidRevisionError`, `TimestampFormatError`, and `GitCommandError`.
- `domain/dag.py`: pure `format_filename_timestamp`, `extract_adr_spec_refs`, `toposort_commits` (Kahn algorithm honoring every parent including `--no-ff` merges), and `resolve_default_branch_name`.
- `application/ports.py`: `GitRepositoryPort(Protocol)` covering branch listing, current branch lookup, ref resolution, commit listing with optional cache, tree listing, file reads, and HEAD info.
- `application/use_cases.py`: `CollectBranchGraphUseCase` returning deduplicated, topologically sorted `(commits, branches)`.
- `infrastructure/subprocess_git.py`: `SubprocessGitAdapter(repo_root: Path)`.

## Alternatives Considered

### Alternative A: Direct `pygit2` / `libgit2` Native Dependency
- **Pros:** In-process C bindings avoid subprocess spawn overhead.
- **Cons:** Adds native wheel compilation risk across platforms and diverges from standard local git config/behavior.
- **Why rejected:** Unjustified packaging complexity for a Wave 2 CLI tool; `SubprocessGitAdapter` stays swappable behind `GitRepositoryPort`.

### Alternative B: Inline `subprocess` Calls Inside Use Cases
- **Pros:** Fewer files and no Protocol indirection.
- **Cons:** Violates `import-linter` domain/application purity and prevents fast `InMemoryGitRepositoryAdapter` unit testing.
- **Why rejected:** Breaks Hexagonal isolation and Shared Port Contract verification.

## Consequences

### Positive
- Runs identical Shared Port Contract tests against `InMemoryGitRepositoryAdapter` and `SubprocessGitAdapter`.
- Preserves full merge topology (`parents` tuple) during deterministic Kahn topological sorting.
- Keeps `domain` and `application` pure and mutation-testable under `mutmut`.

### Negative
- Subprocess invocation adds per-command fork overhead on very large repositories (mitigated by `commit_cache` reuse).

### Neutral
- Future git backends (for example `libgit2` or remote APIs) can implement `GitRepositoryPort` without altering domain or use-case code.

---

## Domain Model & Data Classification

- **Published Language Reuse**: `git_history` emits frozen `CommitRecord`, `BranchRecord`, and `FileChange` records from `atl.contracts.git_types` and uses `WORKTREE_REV` for live working-tree reads.
- **System of Record vs. Derived Data**: The target `.git` object store is the authoritative external System of Record (read-only). Returned `CommitRecord` and `BranchRecord` tuples are deterministic, rebuildable derived snapshots.
- **Error Algebra**: Explicit exception hierarchy rooted at `GitHistoryError`: `RepositoryNotFoundError` (missing or non-repository path), `InvalidRevisionError` (unresolvable ref/revision), `TimestampFormatError` (unparseable ISO-8601 timestamp), and `GitCommandError` (non-zero git subprocess exit).
- **DAG Ordering Invariant**: `toposort_commits` applies Kahn's algorithm honoring all `parents` entries (not solely `parent`), breaking ties deterministically by `(iso_date, sha)`, and appending any remaining cycle members deterministically by `(iso_date, sha)` without looping indefinitely.

## Resilience, SRE & Capacity

- **Resilience Controls**: Subprocess execution runs read-only git commands with bounded `commit_cache` reuse across branches to avoid duplicate commit log parsing. Missing files at a given revision return `None` from `read_file_at_rev` instead of crashing the caller.
- **Encoding Safety**: All git stdout/stderr streams decode with UTF-8 `errors="replace"` so repositories containing legacy or binary-adjacent commit messages never abort collection.
- **SLO Bucket**: `NO_SLO` (local CLI library bounded context; no persistent daemon or network endpoint).

## Security, Privacy & Threat Modeling (TMaC)

- **Trust Boundary**: Revision strings, branch names, file paths, and commit contents originate from untrusted repositories or CLI flags.
- **Command & Flag Injection (`STRIDE`: Tampering / Elevation of Privilege)**:
  - Every `subprocess.run` invocation passes an argument list (`shell=False`) with explicit `cwd=self._repo_root`.
  - Every path-bearing git command separates revision arguments from path specs using `--` so filenames starting with `-` cannot be interpreted as git flags.
- **Path Traversal (`STRIDE`: Information Disclosure)**: `WORKTREE_REV` operations resolve candidate paths relative to `self._repo_root` and verify containment inside `self._repo_root.resolve()`, rejecting absolute escapes and `..` traversal sequences.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`git_history` domain DAG rules, `GitRepositoryPort`, and `SubprocessGitAdapter` form one cohesive bounded context)
- [x] All `gates.*` booleans explicitly declared; only `ddia`, `sre`, and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` rules respected (`domain` imports zero `subprocess`, `typer`, `rich`, `config`, or `pydantic_settings`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0003`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md)
- Related Specs: [SPEC-0003](../specs/SPEC-0003-git-dag-and-revision-port-architecture.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/git_history/CONTEXT.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
