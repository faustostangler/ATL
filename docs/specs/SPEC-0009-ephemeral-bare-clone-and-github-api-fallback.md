# SPEC-0009: Ephemeral Bare Clone and GitHub API Fallback

**Linked ADR:** [ADR-0009](../adr/ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** git_history / presentation

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 12 of ATL (Code Atlas), replacing persistent remote clones with a zero-clone **Remote Branch Probe**, a self-cleaning **Ephemeral Bare Clone** context manager, bare-repository support in `SubprocessGitAdapter`, and a stdlib **GitHub API Fallback** adapter decided in [ADR-0009](../adr/ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md):

1. Configuration fields `remote_max_commits` and `github_token` in `src/atl/config.py`.
2. Pure remote URL and `ls-remote` parsing functions in `src/atl/git_history/domain/remote.py`.
3. Backward-compatible optional `max_commits: int | None = None` on `GitRepositoryPort` and `CollectBranchGraphUseCase`.
4. Bare repository and `max_commits` support in `SubprocessGitAdapter` (`src/atl/git_history/infrastructure/subprocess_git.py`).
5. `probe_remote_branch_tips` and `ephemeral_bare_clone` context manager in `src/atl/git_history/infrastructure/remote_git.py`.
6. `GitHubApiRepositoryAdapter` implementing `GitRepositoryPort` via stdlib `urllib.request` in `src/atl/git_history/infrastructure/github_api_git.py`.
7. `detect_repo_layout_from_git` and extended `AtlasOrchestrator.synthesize_payload` in `src/atl/presentation/composition.py`.
8. Updated `WorkspaceProjectService` using zero-clone probe, ephemeral bare clone, GitHub API fallback, and zero persistent clones in `~/.cache/atl/clones/`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Configuration (`src/atl/config.py`)**:
  - `AtlasSettings.remote_max_commits: int = Field(default=100, ge=0, le=10000)` (env var `ATL_REMOTE_MAX_COMMITS`; `0` means unlimited).
  - `AtlasSettings.github_token: str | None = None` (env var `ATL_GITHUB_TOKEN`).
- **Pure Domain Module (`src/atl/git_history/domain/remote.py`)**:
  - `parse_ls_remote_heads(stdout: str) -> dict[str, str]`:
    - Extracts `<sha>\trefs/heads/<branch>` entries into `{branch: sha}`.
    - Ignores empty lines, lines without a tab separator, refs not starting with `refs/heads/`, and empty branch names.
    - Pure function, zero I/O.
  - `parse_github_owner_repo(url: str) -> tuple[str, str] | None`:
    - Accepts `https://github.com/<owner>/<repo>(.git)?`, `http://github.com/<owner>/<repo>(.git)?`, and `git@github.com:<owner>/<repo>(.git)?` (stripping trailing `/` and `.git`).
    - Returns `(owner, repo)` or `None` for non-GitHub hosts, missing segments, or extra path depth.
    - Pure function, zero I/O.
- **Port & Use Case (`src/atl/git_history/application/`)**:
  - `GitRepositoryPort.list_commits_for_ref(self, target: str, base: str | None = None, commit_cache: dict[str, CommitRecord] | None = None, max_commits: int | None = None) -> tuple[CommitRecord, ...]`.
  - `CollectBranchGraphUseCase.execute(self, default_target: str = "HEAD", all_branches: bool = True, base: str | None = None, max_commits: int | None = None) -> tuple[tuple[CommitRecord, ...], tuple[BranchRecord, ...]]`.
  - Omitting `max_commits` preserves identical existing behavior (`None` = unlimited).
- **Bare-Capable Subprocess Adapter (`src/atl/git_history/infrastructure/subprocess_git.py`)**:
  - Validates repository via `git rev-parse --is-inside-work-tree --is-bare-repository`, accepting either a normal worktree (`is_inside_work_tree == "true"`) or a bare repository (`is_bare_repository == "true"`).
  - `get_head_info()` returns `(short_sha, False)` on bare repositories without running worktree status checks.
  - `list_commits_for_ref(..., max_commits=...)` applies `-n <max_commits>` when `max_commits is not None and max_commits > 0`.
  - `list_tree_files(rev, prefix="")` omits `-- <prefix>` when `prefix in ("", ".")`.
- **Remote Git Infrastructure (`src/atl/git_history/infrastructure/remote_git.py`)**:
  - `probe_remote_branch_tips(url: str, *, timeout_seconds: float = 15.0) -> dict[str, str]`:
    - Runs `git ls-remote --heads -- <url>` with `GIT_TERMINAL_PROMPT=0` and `timeout=timeout_seconds`.
    - Parses stdout via `parse_ls_remote_heads`.
    - Raises `GitCommandError` on non-zero exit, timeout, or OS error.
  - `ephemeral_bare_clone(url: str, *, timeout_seconds: float = 120.0) -> Iterator[Path]`:
    - Context manager creating `tempfile.TemporaryDirectory(prefix="atl-bare-")`.
    - Runs `git clone --bare --filter=blob:limit=256k -- <url> <target>` first; on failure falls back to plain `git clone --bare -- <url> <target>`.
    - Yields the bare repository `Path`; always deletes the temp directory in `finally`, whether the caller succeeds or raises.
    - Raises `GitCommandError` if both clone attempts fail.
- **GitHub API Adapter (`src/atl/git_history/infrastructure/github_api_git.py`)**:
  - `GitHubApiRepositoryAdapter(owner: str, repo: str, *, token: str | None = None, max_commits: int = 40, timeout_seconds: float = 15.0)` implements `GitRepositoryPort` using stdlib `urllib.request`.
  - Memoizes decoded file contents by `blob_sha` in an internal cache to avoid redundant HTTP fetches.
  - Sends `Authorization: Bearer <token>` only when `token` is provided; never includes the token in URLs or raised error messages.
  - Converts HTTP `403` and `429` responses into clear rate-limit `GitCommandError` messages.
- **Composition Root (`src/atl/presentation/`)**:
  - `detect_repo_layout_from_git(git_repo: GitRepositoryPort, rev: str, fallback_name: str, repo_root: Path) -> RepoLayout`.
  - `AtlasOrchestrator.synthesize_payload(..., git_repo_override: GitRepositoryPort | None = None, layout_override: RepoLayout | None = None, max_commits: int | None = None)`.
  - `WorkspaceProjectService`:
    - Remote URL load runs `probe_remote_branch_tips(url)` first; if cached fingerprint matches and `not force_rebuild`, returns cached `atlas_data.json` with zero clone.
    - On cache miss or `force_rebuild=True`, opens `ephemeral_bare_clone(url)` and synthesizes via `SubprocessGitAdapter` + `detect_repo_layout_from_git` + `AtlasOrchestrator.synthesize_payload(..., git_repo_override=..., layout_override=..., max_commits=...)`.
    - If `ephemeral_bare_clone` raises `GitCommandError` and `parse_github_owner_repo(url)` returns `(owner, repo)`, automatically falls back to `GitHubApiRepositoryAdapter(owner, repo, token=settings.github_token, max_commits=...)`.
    - Persists only `project.json`, `atlas_data.json`, and `.atlas_state.json` under `<data_dir>/projects/<slug>/` with `repo_path = url`, `source_kind = "remote"`, and `source_url = url`. Creates zero persistent directories under `<data_dir>/clones/`.
- **Error Algebra**: Reuses `GitCommandError` (and `RepositoryNotFoundError` / `InvalidRevisionError` from `atl.git_history.domain.errors`); zero new generic exception classes.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+ stdlib `urllib.request`, `tempfile`, `subprocess`, local bare git repo support).
  - [x] Every postcondition can fail on a buggy implementation (temp dir leaked on exception, `--` omitted before URL, `max_commits` ignored, bare repo rejected by `SubprocessGitAdapter`, `403`/`429` not mapped to `GitCommandError`, token leaked in error text, persistent dir created in `clones/`).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/git_history/test_remote_domain.py` tests `parse_ls_remote_heads` and `parse_github_owner_repo` with zero mocks.
- **State-Based Unit / Local Git Integration**: Tests `SubprocessGitAdapter` against a real temporary bare git repository (`git init --bare` / `git clone --bare`), `CollectBranchGraphUseCase` with `max_commits`, and `ephemeral_bare_clone` against a local `file://` bare remote verifying cleanup on both success and exception.
- **Property-Based (`Hypothesis`)**: Verifies `parse_ls_remote_heads` round-trips generated valid `{branch: sha}` maps and rejects non-head refs, and `parse_github_owner_repo` strips `.git` idempotently.
- **Shared Port Contract / Restricted Communication-Based**: Verifies `GitHubApiRepositoryAdapter` satisfies `GitRepositoryPort` using stubbed `urllib.request` responses (unmanaged external API), including `blob_sha` memoization and `403`/`429` rate-limit errors.
- **Workspace Integration**: Verifies `WorkspaceProjectService` performs zero-clone cache hit on matching `ls-remote` tips, deletes temp dir after rebuild, falls back to `GitHubApiRepositoryAdapter` when bare clone fails on a GitHub URL, and leaves `<data_dir>/clones/` absent.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: Pure `ls-remote` and GitHub URL parsers
- **Given**: Raw `git ls-remote --heads` stdout containing valid `refs/heads/*` lines, `refs/tags/*` lines, and blank lines; plus HTTPS, SSH, `.git`-suffixed, and non-GitHub URLs.
- **When**: `parse_ls_remote_heads` and `parse_github_owner_repo` execute.
- **Then**: `parse_ls_remote_heads` returns only `{branch: sha}` entries from `refs/heads/`; `parse_github_owner_repo` returns `(owner, repo)` without `.git` for GitHub URLs and `None` for non-GitHub URLs.

### Scenario 2: `SubprocessGitAdapter` supports bare repositories and `max_commits`
- **Given**: A local bare git repository containing multiple commits on `main`.
- **When**: `SubprocessGitAdapter(bare_path)` runs `get_head_info()`, `list_tree_files(rev, "")`, `list_tree_files(rev, ".")`, and `list_commits_for_ref("main", max_commits=2)`.
- **Then**: Construction succeeds, `get_head_info()` returns `(short_sha, False)`, `list_tree_files` returns all tracked files without passing `-- ` empty/dot pathspecs, and `list_commits_for_ref` returns at most 2 commits.

### Scenario 3: `ephemeral_bare_clone` falls back from partial clone and always cleans up
- **Given**: A remote URL where `--filter=blob:limit=256k` fails on the first attempt and plain `git clone --bare` succeeds on the second attempt.
- **When**: Entering and exiting `ephemeral_bare_clone(url)` normally and again while raising a `RuntimeError` inside the `with` block.
- **Then**: The adapter falls back to plain `git clone --bare`, yields a valid bare repository path, and deletes the temporary `atl-bare-*` directory on exit in both normal and exception paths.

### Scenario 4: `GitHubApiRepositoryAdapter` memoizes blobs and handles rate limits
- **Given**: A GitHub owner/repo adapter with stubbed HTTP transport returning a repeated `blob_sha` across two reads, and separately returning HTTP `403` / `429`.
- **When**: `read_file_at_rev` is called twice for the same `blob_sha`, and later called when the API returns `403` or `429`.
- **Then**: The underlying blob endpoint is requested only once per `blob_sha`; `403`/`429` raises `GitCommandError` with a rate-limit message containing zero secret token characters.

### Scenario 5: Zero-clone cache hit and zero persistent clones in `WorkspaceProjectService`
- **Given**: A remote project previously synthesized and cached under `<data_dir>/projects/<slug>/` with matching `ls-remote` branch tips.
- **When**: `WorkspaceProjectService.load_project(url)` runs without `force_rebuild`.
- **Then**: `probe_remote_branch_tips` runs, `ephemeral_bare_clone` is NOT called, cached `atlas_data.json` is returned, `project.json` records `repo_path = url`, `source_kind = "remote"`, `source_url = url`, and `<data_dir>/clones/` does not exist.

### Scenario 6: Automatic GitHub API fallback when bare clone fails
- **Given**: A GitHub remote URL where `ephemeral_bare_clone` raises `GitCommandError`.
- **When**: `WorkspaceProjectService.load_project(url, force_rebuild=True)` runs.
- **Then**: The service falls back to `GitHubApiRepositoryAdapter`, synthesizes via `AtlasOrchestrator.synthesize_payload(..., git_repo_override=..., layout_override=...)`, persists `project.json`, `atlas_data.json`, and `.atlas_state.json`, and creates zero persistent clones.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `AtlasSettings(remote_max_commits=-1)` or `10001` | Outside `[0, 10000]` | Pydantic `ValidationError` |
| `AtlasSettings(remote_max_commits=0)` | Zero sentinel | Accepted; interpreted as unlimited |
| `parse_ls_remote_heads(lines)` | Non-`refs/heads/` or malformed lines | Ignored cleanly; valid head lines preserved |
| `parse_github_owner_repo(url)` | Trailing `/` or `.git` | Idempotently returns clean `(owner, repo)` |
| `ephemeral_bare_clone(url)` | Body raises exception | Temp `atl-bare-*` directory still deleted in `finally` |
| `GitHubApiRepositoryAdapter` HTTP `403`/`429` | Rate limit response | Raises `GitCommandError` without leaking `token` |

## 6. Resilience & Failure Mode Scenarios

- **Partial clone unsupported**: `ephemeral_bare_clone` retries automatically with plain `git clone --bare -- <url>`.
- **Both bare clone attempts fail on GitHub URL**: `WorkspaceProjectService` falls back to `GitHubApiRepositoryAdapter`.
- **GitHub API rate limit (`403` / `429`)**: Raises descriptive `GitCommandError` so HTTP/CLI callers report quota exhaustion cleanly.
- **Probe / API / clone timeout**: Enforces `15.0s` for `ls-remote` and GitHub API calls and `120.0s` for bare clones, raising `GitCommandError` instead of hanging indefinitely.
- **Temp directory leak prevention**: `tempfile.TemporaryDirectory(prefix="atl-bare-")` cleanup executes unconditionally inside `finally`.

## 7. Regression Anchors

Not applicable. Wave 12 extends remote repository handling while preserving existing local `SubprocessGitAdapter` and `CollectBranchGraphUseCase` behavior when `max_commits` is omitted.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Existing Workspace Server HTTP status codes and structured JSON errors surface `GitCommandError` details cleanly.
- **Security**: `GIT_TERMINAL_PROMPT=0`, `shell=False`, `--` option-injection delimiter before `<url>`, `Authorization` header-only `github_token` with zero URL/error/disk leakage, finite timeouts, and deterministic temp-dir removal per [ADR-0009](../adr/ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 12.
