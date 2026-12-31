"""Subprocess-backed adapter implementing `GitRepositoryPort`.

Runs read-only local `git` CLI commands with `shell=False`, explicit `cwd`,
`--` path separators, UTF-8 replacement decoding, and `WORKTREE_REV` path
containment validation.
"""

from pathlib import Path

from atl.contracts.git_types import CommitRecord


class SubprocessGitAdapter:
    """Read-only git repository adapter backed by the local `git` executable.

    Attributes:
        _repo_root: Resolved filesystem path to the target git repository root.
    """

    def __init__(self, repo_root: Path) -> None:
        """Initialize adapter targeting `repo_root`."""
        self._repo_root = repo_root

    def list_local_branches(self) -> tuple[str, ...]:
        """Return sorted local branch names under `refs/heads`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("list_local_branches is not implemented yet.")

    def get_current_branch(self) -> str | None:
        """Return the checked-out branch name, or None when HEAD is detached."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("get_current_branch is not implemented yet.")

    def resolve_ref(self, ref: str) -> str:
        """Resolve a branch, tag, or revision expression to a full commit SHA."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("resolve_ref is not implemented yet.")

    def list_commits_for_ref(
        self,
        target: str,
        base: str | None = None,
        commit_cache: dict[str, CommitRecord] | None = None,
    ) -> tuple[CommitRecord, ...]:
        """Return commits reachable from `target` (excluding `base` if provided)."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("list_commits_for_ref is not implemented yet.")

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative POSIX paths under `prefix` at `rev`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("list_tree_files is not implemented yet.")

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or None if absent or unsafe."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("read_file_at_rev is not implemented yet.")

    def get_head_info(self) -> tuple[str, bool]:
        """Return `(short_head_sha, is_working_tree_dirty)`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("get_head_info is not implemented yet.")


__all__: list[str] = ["SubprocessGitAdapter"]
