# git_history

Extracts multi-branch commit graphs, branch records, file trees, and revision contents from local git repositories behind a pure Hexagonal port boundary.

## Language

**Commit DAG**:
The directed acyclic graph of commits and parent edges extracted from a git repository's history, preserving all parent links for merge commits.
_Avoid_: Commit list, git log array

**Branch Record**:
An immutable Published Language snapshot (`atl.contracts.BranchRecord`) describing a branch reference, tip SHA, default/current flags, and ordered commit SHAs.
_Avoid_: Ref dict, branch row

**GitRepositoryPort**:
The application-layer `Protocol` defining read-only operations over branches, refs, commits, trees, and revision file contents.
_Avoid_: Git wrapper, git helper

**WORKTREE Revision**:
The sentinel revision (`WORKTREE_REV = "WORKTREE"`) representing live tracked/untracked files inside `repo_root` rather than a committed git object.
_Avoid_: Uncommitted mode, dirty rev

**Topological Commit Order**:
A deterministic ordering of commits produced by Kahn's algorithm where every in-set parent appears before its children and ties break by `(iso_date, sha)`.
_Avoid_: Reverse log order, date sort

**RefTag Extraction**:
Scanning commit messages and text for unique ordered architectural references matching `\b(?:ADR|SPEC)-\d{3,4}\b`.
_Avoid_: Ticket parsing, keyword scraping

**Ephemeral Bare Clone**:
A transient bare git repository created inside a `tempfile.TemporaryDirectory` context manager (`--filter=blob:limit=256k` with plain `--bare` fallback) and deleted unconditionally in `finally` after read-only synthesis.
_Avoid_: Persistent clone, temp checkout

**Remote Branch Probe**:
A zero-clone `git ls-remote --heads -- <url>` check that resolves remote branch tip SHAs to compute cache freshness without downloading repository objects.
_Avoid_: Pre-fetch, remote pull

**GitHub API Fallback**:
A stdlib `urllib.request` implementation of `GitRepositoryPort` (`GitHubApiRepositoryAdapter`) invoked automatically for GitHub URLs when an Ephemeral Bare Clone fails, using memoized `blob_sha` caching and rate-limit error mapping.
_Avoid_: REST scraper, GitHub sync

## Example Dialogue

**Dev:** "Can I sort commits by `iso_date` only and drop the second parent of a merge commit?"
**Domain Expert:** "No. Use the full `parents` tuple in `toposort_commits` so every ancestor precedes its merge commit, and break ties deterministically with `(iso_date, sha)`."
