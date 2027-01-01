---
id: ADR-0009
title: "Ephemeral Bare Clone and GitHub API Fallback"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "git_history"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # eliminates persistent remote clones under ~/.cache/atl/clones/; retains rebuildable derived cache artifacts only
  cross_context: false # git_history stays isolated behind GitRepositoryPort; presentation remains the sole Composition Root
  sre: true            # adds ls-remote zero-clone freshness probe, ephemeral bare clone with timeout, partial-clone fallback, and GitHub API fallback
  tmac: true           # enforces GIT_TERMINAL_PROMPT=0, option-injection delimiter (--), temp dir cleanup, HTTPS stdlib GitHub API, and token hygiene
  formal: false        # deterministic cache probe, context-managed temp clone lifecycle, and synchronous HTTP fallback without consensus or locks
  llm: false           # no LLM or agent runtime interactions in remote git probing, bare cloning, or GitHub API adapter
supersedes: []
related:
  - ADR-0001
  - ADR-0003
  - ADR-0008
pre_yadr_minutes: []
---

# ADR-0009: Ephemeral Bare Clone and GitHub API Fallback

## Context

`WorkspaceProjectService` currently clones remote repositories into persistent directories under `<data_dir>/clones/<slug>/` to inspect branch tips and synthesize Atlas payloads. Persistent clones consume unnecessary disk space, accumulate stale working trees, leave artifacts behind even for read-only inspection, and fail completely when `git clone` is blocked or times out in restricted networks.

Remote analysis needs only read-only object access to compute **Branch Tips Fingerprint** values, traverse a bounded **Commit DAG**, and read repository files. Introducing a **Remote Branch Probe** (`git ls-remote --heads`), an **Ephemeral Bare Clone** context manager (`tempfile.TemporaryDirectory` auto-deleted in `finally`), and a **GitHub API Fallback** adapter (`GitRepositoryPort` over stdlib `urllib.request`) eliminates persistent clones while preserving offline cache hits and resilient GitHub inspection. Canonical terms live in [GLOSSARY.md](../GLOSSARY.md) and [CONTEXT.md](../../src/atl/git_history/CONTEXT.md).

## Decision

> "We will replace persistent remote clones with a zero-clone `git ls-remote --heads` freshness probe, a self-cleaning Ephemeral Bare Clone context manager supporting bare repos in `SubprocessGitAdapter`, and a stdlib `GitHubApiRepositoryAdapter` fallback on GitHub URLs, persisting only derived JSON cache files under `<data_dir>/projects/<slug>/`."

- `AtlasSettings` (`src/atl/config.py`): add `remote_max_commits: int = Field(default=100, ge=0, le=10000)` (`ATL_REMOTE_MAX_COMMITS`, `0` = unlimited) and `github_token: str | None = None` (`ATL_GITHUB_TOKEN`).
- `atl.git_history.domain.remote`: add pure `parse_ls_remote_heads(stdout: str) -> dict[str, str]` and `parse_github_owner_repo(url: str) -> tuple[str, str] | None`.
- `GitRepositoryPort` & `CollectBranchGraphUseCase`: add backward-compatible optional `max_commits: int | None = None`.
- `SubprocessGitAdapter`: support both normal worktrees and bare repositories (`git rev-parse --is-inside-work-tree --is-bare-repository`), return `(short_sha, False)` from `get_head_info()` on bare repos, support `max_commits` in `list_commits_for_ref`, and omit `-- <prefix>` when `prefix in ("", ".")`.
- `atl.git_history.infrastructure.remote_git`: add `probe_remote_branch_tips(url, *, timeout_seconds=15.0)` and `ephemeral_bare_clone(url, *, timeout_seconds=120.0)` context manager (trying `git clone --bare --filter=blob:limit=256k`, falling back to plain `git clone --bare`, always removing temp dir in `finally`).
- `atl.git_history.infrastructure.github_api_git`: add `GitHubApiRepositoryAdapter(owner, repo, *, token=None, max_commits=40, timeout_seconds=15.0)` implementing `GitRepositoryPort` via stdlib `urllib.request`, with memoized `blob_sha` caching and clean `403`/`429` rate-limit `GitCommandError`.
- `presentation`: add `detect_repo_layout_from_git(git_repo, rev, fallback_name, repo_root)`, extend `AtlasOrchestrator.synthesize_payload(..., git_repo_override=None, layout_override=None, max_commits=None)`, and update `WorkspaceProjectService` to store `repo_path = url`, `source_kind = "remote"`, and `source_url = url` with zero files in `~/.cache/atl/clones/`.

## Alternatives Considered

### Alternative A: Keep Persistent Clones and Add Periodic Cleanup
- **Pros:** Reuses existing incremental `git fetch` flows.
- **Cons:** Continues occupying disk under `~/.cache/atl/clones/`, introduces stale checkout bugs, and still fails when `git clone` is unavailable or blocked.
- **Why rejected:** Derived `atlas_data.json` already serves instant cache hits; persistent clones duplicate state with no durability benefit.

### Alternative B: Add Third-Party HTTP or Git Libraries (`httpx`, `GitPython`, `PyGithub`)
- **Pros:** Slightly shorter adapter code for REST pagination.
- **Cons:** Expands runtime dependency footprint and supply-chain surface for a narrow read-only `GitRepositoryPort` adapter.
- **Why rejected:** Stdlib `urllib.request` and subprocess `git` keep zero extra dependencies and reuse `GitCommandError`.

## Consequences

### Positive
- Zero persistent remote clones left on disk; `<data_dir>/projects/<slug>/` holds only `project.json`, `atlas_data.json`, and `.atlas_state.json`.
- Cache hits require only a lightweight `git ls-remote --heads` probe with no clone step.
- GitHub URLs remain analyzable via `GitHubApiRepositoryAdapter` when bare cloning fails.

### Negative
- Cache misses on large non-GitHub repositories re-download bare commit metadata (mitigated by `--filter=blob:limit=256k` and `remote_max_commits`).

### Neutral
- Local repository inspection and `SubprocessGitAdapter` callers omitting `max_commits` remain 100% backward-compatible.

---

## Domain Model & Data Classification

- **Pure Domain Module (`src/atl/git_history/domain/remote.py`)**:
  - `parse_ls_remote_heads(stdout: str) -> dict[str, str]`: parses `<sha>\trefs/heads/<branch>` lines into `{branch_name: full_sha}`, ignoring blank, malformed, or non-head lines.
  - `parse_github_owner_repo(url: str) -> tuple[str, str] | None`: extracts `(owner, repo)` from HTTPS or SSH GitHub URLs (stripping trailing `.git`), returning `None` for non-GitHub or malformed URLs.
- **Configuration (`src/atl/config.py`)**:
  - `remote_max_commits: int = Field(default=100, ge=0, le=10000)` loaded from `ATL_REMOTE_MAX_COMMITS` (`0` = unlimited).
  - `github_token: str | None = None` loaded from `ATL_GITHUB_TOKEN`.
- **System of Record vs. Derived Data (DDIA)**:
  - Remote git repositories are the authoritative System of Record.
  - Per-project cache directories (`<data_dir>/projects/<slug>/`) store only rebuildable Derived Data: `project.json`, `atlas_data.json`, and `.atlas_state.json`, recording `repo_path = url`, `source_kind = "remote"`, and `source_url = url`.
  - Ephemeral bare clones created via `tempfile.TemporaryDirectory(prefix="atl-bare-")` are transient execution scratch state deleted deterministically on context exit; persistent `~/.cache/atl/clones/` directories are no longer created.

## Resilience, SRE & Capacity

- **Zero-Clone Freshness Probe**: `probe_remote_branch_tips(url, *, timeout_seconds=15.0)` runs `git ls-remote --heads -- <url>` to compute the current **Branch Tips Fingerprint**. Matching cached fingerprints return immediately without cloning.
- **Ephemeral Bare Clone Lifecycle**: `ephemeral_bare_clone(url, *, timeout_seconds=120.0)` attempts partial clone `git clone --bare --filter=blob:limit=256k -- <url> <tmp>`, falls back to plain `git clone --bare -- <url> <tmp>` if partial clone is rejected by the remote or git version, and guarantees temp directory deletion inside `finally`.
- **GitHub API Fallback**: On remote cache miss/rebuild when bare clone fails for a GitHub URL, `WorkspaceProjectService` constructs `GitHubApiRepositoryAdapter(owner, repo, token=settings.github_token, max_commits=..., timeout_seconds=15.0)` implementing `GitRepositoryPort`.
- **Memoization & Rate-Limit Handling**: `GitHubApiRepositoryAdapter` caches fetched file content by `blob_sha` to avoid redundant HTTP calls across commits and converts HTTP `403`/`429` responses into actionable `GitCommandError` messages without leaking tokens.
- **Bounded Traversal**: `remote_max_commits` (default `100`, range `0..10000`, `0` = unlimited) and adapter default `max_commits=40` bound memory, latency, and API quota consumption.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling).

## Security, Privacy & Threat Modeling (TMaC)

- **Trust Boundary**: User-supplied remote URLs, stdout from `git ls-remote`, GitHub REST API JSON payloads, and optional `ATL_GITHUB_TOKEN` credentials.
- **Argument / Option Injection (`STRIDE`: Tampering)**: Both `probe_remote_branch_tips` and `ephemeral_bare_clone` pass `--` before `<url>` and run subprocesses with `shell=False` and `GIT_TERMINAL_PROMPT=0` to prevent interactive credential hangs and flag injection.
- **Secret Hygiene (`STRIDE`: Information Disclosure)**: `github_token` is passed solely via the `Authorization` HTTP header in `GitHubApiRepositoryAdapter`, never embedded in URLs, never written to `project.json` or `.atlas_state.json`, and never echoed in `GitCommandError` messages.
- **Resource & Disk Exhaustion (`STRIDE`: Denial of Service)**: Finite timeouts (`15.0s` probe/API, `120.0s` bare clone), `blob:limit=256k` partial clone filter, `remote_max_commits` upper bound (`10000`), and guaranteed `finally` temp-dir removal prevent orphaned disk usage and hung worker threads.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (zero-clone probe, ephemeral bare clone, bare-repo adapter support, and GitHub API fallback together eliminate persistent clones)
- [x] All `gates.*` booleans explicitly declared; only `ddia`, `sre`, and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (`git_history` owns remote domain parsers and adapters; `presentation` composes `WorkspaceProjectService` and `AtlasOrchestrator`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0009`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md)
- Related Specs: [SPEC-0009](../specs/SPEC-0009-ephemeral-bare-clone-and-github-api-fallback.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/git_history/CONTEXT.md)
