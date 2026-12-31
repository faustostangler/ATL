# SPEC-0003: Git DAG and Revision Port Architecture

**Linked ADR:** [ADR-0003](../adr/ADR-0003-git-dag-and-revision-port-architecture.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** git_history

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 2 of ATL (Code Atlas), implementing the `git_history` bounded context decided in [ADR-0003](../adr/ADR-0003-git-dag-and-revision-port-architecture.md):

1. Typed domain error hierarchy in `src/atl/git_history/domain/errors.py`.
2. Pure multi-branch DAG, ref extraction, timestamp formatting, and default branch resolution functions in `src/atl/git_history/domain/dag.py`.
3. `GitRepositoryPort` protocol in `src/atl/git_history/application/ports.py`.
4. `CollectBranchGraphUseCase` in `src/atl/git_history/application/use_cases.py`.
5. `SubprocessGitAdapter` in `src/atl/git_history/infrastructure/subprocess_git.py`.
6. Shared Port Contract suite (`tests/contracts/test_git_repository_port.py`) run against both `InMemoryGitRepositoryAdapter` and `SubprocessGitAdapter`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Error Algebra (`src/atl/git_history/domain/errors.py`)**:
  - `GitHistoryError(Exception)`: base exception for all `git_history` failures.
  - `RepositoryNotFoundError(GitHistoryError)`: target path does not exist or is not a git repository.
  - `InvalidRevisionError(GitHistoryError)`: revision or ref cannot be resolved.
  - `TimestampFormatError(GitHistoryError)`: ISO-8601 timestamp string cannot be parsed.
  - `GitCommandError(GitHistoryError)`: git subprocess returned a non-zero exit code.
- **Pure Domain Functions (`src/atl/git_history/domain/dag.py`)**:
  - `format_filename_timestamp(iso_date: str) -> str`: parses ISO-8601 timestamp (including trailing `Z` and explicit offsets) and returns compact UTC-preserving or normalized sortable filename timestamp (`YYYYMMDD_HHMMSS`); raises `TimestampFormatError` on empty or invalid input.
  - `extract_adr_spec_refs(text: str) -> tuple[str, ...]`: extracts unique ordered tags matching `\b(?:ADR|SPEC)-\d{3,4}\b`.
  - `toposort_commits(commits: Sequence[CommitRecord]) -> tuple[CommitRecord, ...]`: Kahn topological sort placing every in-set parent commit before its child commit, honoring ALL entries in `commit.parents` (including `--no-ff` merge commits), deduplicating by `sha`, breaking ties deterministically by `(iso_date, sha)`, and emitting any remaining cycle members deterministically by `(iso_date, sha)`.
  - `resolve_default_branch_name(target: str, head_branch: str | None, branch_names: Sequence[str]) -> str`: resolves canonical default branch name preferring explicit non-`HEAD` target when present, then `head_branch` when present in `branch_names`, then standard names (`"main"`, `"master"`), then first available branch name, or falling back to `target`.
- **Application Port (`src/atl/git_history/application/ports.py`)**:
  - `GitRepositoryPort(Protocol)` defines:
    - `list_local_branches(self) -> tuple[str, ...]`
    - `get_current_branch(self) -> str | None`
    - `resolve_ref(self, ref: str) -> str`
    - `list_commits_for_ref(self, target: str, base: str | None = None, commit_cache: dict[str, CommitRecord] | None = None) -> tuple[CommitRecord, ...]`
    - `list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]`
    - `read_file_at_rev(self, rev: str, repo_path: str) -> str | None`
    - `get_head_info(self) -> tuple[str, bool]`
- **Application Use Case (`src/atl/git_history/application/use_cases.py`)**:
  - `CollectBranchGraphUseCase(git_repo: GitRepositoryPort)`:
    - `execute(self, default_target: str = "HEAD", all_branches: bool = True, base: str | None = None) -> tuple[tuple[CommitRecord, ...], tuple[BranchRecord, ...]]`
    - Deduplicates commits across branches by `sha`, reuses a shared `commit_cache` dictionary across branch calls, orders combined commits via `toposort_commits`, and emits `BranchRecord` entries with accurate `is_default` and `is_current` flags.
- **Infrastructure Adapter (`src/atl/git_history/infrastructure/subprocess_git.py`)**:
  - `SubprocessGitAdapter(repo_root: Path)` implements `GitRepositoryPort` using `subprocess.run(..., shell=False, cwd=self._repo_root, encoding="utf-8", errors="replace")`.
  - Uses `--` before path specs in all git commands that accept paths.
  - Supports `WORKTREE_REV` in `list_tree_files` and `read_file_at_rev`, verifying resolved paths stay strictly inside `self._repo_root.resolve()`.
  - Raises `RepositoryNotFoundError` when `repo_root` is missing or not a git repository.
  - Raises `InvalidRevisionError` when `resolve_ref` fails.
  - Raises `GitCommandError` on unexpected non-zero git exit codes.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+, local `git` binary for integration tests, valid ISO-8601 strings, in-memory `CommitRecord` graphs).
  - [x] Every postcondition can fail on a buggy implementation (ignoring second merge parent breaks topological invariant; omitting `--` breaks flag-like filenames; missing `WORKTREE` containment leaks parent files; dropping `commit_cache` duplicates work; non-deterministic tie-breaking changes order).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/git_history/test_dag.py` tests pure DAG, ref extraction, timestamp formatting, and branch resolution functions with zero mocks.
- **State-Based Unit**: `tests/unit/git_history/test_use_cases.py` tests `CollectBranchGraphUseCase` with `InMemoryGitRepositoryAdapter`.
- **Property-Based (`Hypothesis`)**: Tests `toposort_commits` parent-before-child invariant, permutation invariance/determinism, and `format_filename_timestamp` format invariants across generated inputs.
- **Shared Port Contract Suite**: `tests/contracts/test_git_repository_port.py` runs identical contract assertions against both `InMemoryGitRepositoryAdapter` and `SubprocessGitAdapter` using a real temporary multi-branch git repository with `--no-ff` merge commits.
- **Mutation Testing (`mutmut`)**: Zero surviving mutants across `src/atl/git_history/domain` and `src/atl/git_history/application`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: `toposort_commits` honors merge commits with multiple parents
- **Given**: A commit graph containing a root commit, a branch commit, a main commit, and a `--no-ff` merge commit listing both parents in `parents`.
- **When**: `toposort_commits(commits)` is called.
- **Then**: Every parent commit appears strictly before every child commit that references it in `parents`, with deterministic `(iso_date, sha)` tie-breaking.

### Scenario 2: `toposort_commits` handles cycles safely without looping
- **Given**: A synthetic commit graph containing a cycle `A -> B -> A`.
- **When**: `toposort_commits(commits)` is called.
- **Then**: It terminates and returns all unique commits in deterministic `(iso_date, sha)` order.

### Scenario 3: `extract_adr_spec_refs` extracts unique ordered ADR/SPEC tags
- **Given**: Text `"Implements ADR-0001 and SPEC-0002; re-references ADR-0001 and RFC-999 and ADR-12"`.
- **When**: `extract_adr_spec_refs(text)` is called.
- **Then**: It returns `("ADR-0001", "SPEC-0002")`.

### Scenario 4: `format_filename_timestamp` parses valid ISO-8601 and rejects invalid input
- **Given**: `"2026-12-31T14:27:16Z"` and invalid inputs `""` / `"not-a-date"`.
- **When**: `format_filename_timestamp(value)` is called.
- **Then**: Valid input returns `"20261231_142716"`; invalid inputs raise `TimestampFormatError`.

### Scenario 5: `CollectBranchGraphUseCase` deduplicates commits across branches
- **Given**: A repository with `main` and `feature/a` sharing ancestor commits and diverging tips.
- **When**: `CollectBranchGraphUseCase(adapter).execute(all_branches=True)` runs.
- **Then**: Shared ancestor commits appear once in the returned commit tuple, commits are topologically ordered, and `BranchRecord` entries mark `is_default` and `is_current` accurately.

### Scenario 6: Shared Port Contract passes on both in-memory and subprocess adapters
- **Given**: Equivalent multi-branch git history with a `--no-ff` merge commit loaded into `InMemoryGitRepositoryAdapter` and created in a temporary git repository wrapped by `SubprocessGitAdapter`.
- **When**: `tests/contracts/test_git_repository_port.py` executes.
- **Then**: Both adapters pass identical assertions for `list_local_branches`, `get_current_branch`, `resolve_ref`, `list_commits_for_ref`, `list_tree_files`, `read_file_at_rev`, `get_head_info`, and `WORKTREE_REV` reads.

### Scenario 7: `SubprocessGitAdapter` blocks `WORKTREE` path traversal and missing repos
- **Given**: A `SubprocessGitAdapter` pointing to a valid temp repo and another pointing to a non-repo directory.
- **When**: `read_file_at_rev(WORKTREE_REV, "../outside.txt")` or repository initialization/query runs.
- **Then**: Path traversal returns `None` or raises `ValueError` without reading outside `repo_root`, and non-repo queries raise `RepositoryNotFoundError`.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `toposort_commits(dag)` | Any acyclic graph with single or multiple parents | For every edge `p in c.parents` where `p` is in graph, `index(p) < index(c)` |
| `toposort_commits(shuffled)` | Any permutation of same acyclic commit set | Exact same ordered SHA tuple |
| `toposort_commits(commits)` | Duplicate commits with identical `sha` | Deduplicated output preserving count of unique SHAs |
| `format_filename_timestamp(dt)` | Any valid ISO-8601 datetime | Matches `^\d{8}_\d{6}$` |
| `format_filename_timestamp(bad)` | Empty or malformed string | Raises `TimestampFormatError` |

## 6. Resilience & Failure Mode Scenarios

- **Non-existent file at revision**: `read_file_at_rev(rev, "missing.py")` returns `None` cleanly.
- **Unresolvable revision**: `resolve_ref("no-such-ref")` raises `InvalidRevisionError`.
- **Missing or non-git directory**: Raising `RepositoryNotFoundError` prevents silent empty output.
- **Non-UTF-8 bytes in commit messages or files**: Decoded with `errors="replace"` without aborting traversal.

## 7. Regression Anchors

Not applicable. Wave 2 introduces the `git_history` bounded context for the first time.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero runtime telemetry emitted inside `git_history` in Wave 2.
- **Security**: `shell=False`, explicit `cwd=self._repo_root`, `--` path separator, and `WORKTREE_REV` containment check per [ADR-0003](../adr/ADR-0003-git-dag-and-revision-port-architecture.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 2. Pure domain and application invariants are verified via static typing, `Hypothesis` properties, Shared Port Contracts, and `mutmut` with zero surviving mutants.
