"""Stateful in-memory adapter implementing `GitRepositoryPort` for tests."""

from atl.contracts.git_types import WORKTREE_REV, CommitRecord
from atl.git_history.domain.errors import InvalidRevisionError


class InMemoryGitRepositoryAdapter:
    """In-memory test double faithfully modeling `GitRepositoryPort` contracts."""

    def __init__(
        self,
        *,
        commits_by_ref: dict[str, tuple[CommitRecord, ...]],
        current_branch: str | None = "main",
        files_by_rev: dict[str, dict[str, str]] | None = None,
        head_sha: str = "",
        is_dirty: bool = False,
    ) -> None:
        """Initialize adapter with deterministic branch commits and tree snapshots."""
        self._commits_by_ref = commits_by_ref
        self._current_branch = current_branch
        self._files_by_rev = files_by_rev or {}
        self._head_sha = head_sha
        self._is_dirty = is_dirty
        self.calls: list[tuple[str, str | None]] = []

    def list_local_branches(self) -> tuple[str, ...]:
        """Return sorted local branch names."""
        return tuple(sorted(self._commits_by_ref.keys()))

    def get_current_branch(self) -> str | None:
        """Return checked-out branch name, or None when detached."""
        return self._current_branch

    def resolve_ref(self, ref: str) -> str:
        """Resolve branch name, HEAD, or known commit SHA to full SHA."""
        if ref == "HEAD":
            if self._head_sha:
                return self._head_sha
            if self._current_branch and self._current_branch in self._commits_by_ref:
                branch_commits = self._commits_by_ref[self._current_branch]
                if branch_commits:
                    return branch_commits[-1].sha
            raise InvalidRevisionError(f"Cannot resolve revision: {ref}")

        if self._commits_by_ref.get(ref):
            return self._commits_by_ref[ref][-1].sha

        for commits in self._commits_by_ref.values():
            for commit in commits:
                if commit.sha == ref or commit.short_sha == ref:
                    return commit.sha

        raise InvalidRevisionError(f"Cannot resolve revision: {ref}")

    def list_commits_for_ref(
        self,
        target: str,
        base: str | None = None,
        commit_cache: dict[str, CommitRecord] | None = None,
        max_commits: int | None = None,
        include_changed_files: bool = True,
    ) -> tuple[CommitRecord, ...]:
        """Return commits reachable from `target` (excluding `base` if provided)."""
        _ = include_changed_files
        self.calls.append((target, base))
        ref_key = self._current_branch if target == "HEAD" and self._current_branch else target
        if ref_key not in self._commits_by_ref:
            raise InvalidRevisionError(f"Cannot resolve revision: {target}")

        commits = self._commits_by_ref[ref_key]
        if base is not None:
            base_sha = self.resolve_ref(base)
            excluded: set[str] = {base_sha}
            by_sha = {c.sha: c for c in commits}
            stack = [base_sha]
            while stack:
                current = stack.pop()
                record = by_sha.get(current)
                if record is not None:
                    for parent_sha in record.parents:
                        if parent_sha not in excluded:
                            excluded.add(parent_sha)
                            stack.append(parent_sha)
            commits = tuple(c for c in commits if c.sha not in excluded)

        if max_commits is not None and max_commits > 0:
            commits = commits[-max_commits:]

        if commit_cache is None:
            return commits

        resolved: list[CommitRecord] = []
        for commit in commits:
            cached = commit_cache.get(commit.sha)
            if cached is not None:
                resolved.append(cached)
            else:
                commit_cache[commit.sha] = commit
                resolved.append(commit)
        return tuple(resolved)

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative paths under `prefix` at `rev`."""
        rev_key = rev if rev == WORKTREE_REV else self.resolve_ref(rev)
        files = self._files_by_rev.get(rev_key, {})
        if not prefix:
            return tuple(sorted(files.keys()))
        normalized = prefix.rstrip("/")
        return tuple(
            sorted(
                path for path in files if path == normalized or path.startswith(f"{normalized}/")
            )
        )

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or None if absent or unsafe."""
        if rev == WORKTREE_REV:
            if repo_path.startswith("/") or ".." in repo_path.split("/") or "\\" in repo_path:
                return None
            return self._files_by_rev.get(WORKTREE_REV, {}).get(repo_path)

        rev_key = self.resolve_ref(rev)
        return self._files_by_rev.get(rev_key, {}).get(repo_path)

    def get_head_info(self) -> tuple[str, bool]:
        """Return `(short_head_sha, is_working_tree_dirty)`."""
        head = self.resolve_ref("HEAD")
        return head[:7], self._is_dirty


__all__: list[str] = ["InMemoryGitRepositoryAdapter"]
