"""Application ports for the Git History bounded context.

Defines the `GitRepositoryPort` protocol separating DAG orchestration from
concrete git CLI or in-memory adapters.
"""

from typing import Protocol

from atl.contracts.git_types import CommitRecord


class GitRepositoryPort(Protocol):
    """Port interface for read-only multi-branch git repository inspection."""

    def list_local_branches(self) -> tuple[str, ...]:
        """Return sorted local branch names under `refs/heads`."""
        ...

    def get_current_branch(self) -> str | None:
        """Return the checked-out branch name, or None when HEAD is detached."""
        ...

    def resolve_ref(self, ref: str) -> str:
        """Resolve a branch, tag, or revision expression to a full commit SHA."""
        ...

    def list_commits_for_ref(
        self,
        target: str,
        base: str | None = None,
        commit_cache: dict[str, CommitRecord] | None = None,
        max_commits: int | None = None,
        include_changed_files: bool = True,
    ) -> tuple[CommitRecord, ...]:
        """Return commits reachable from `target` (excluding `base` if provided)."""
        ...

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative POSIX paths under `prefix` at `rev`."""
        ...

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or None if absent or unsafe."""
        ...

    def get_head_info(self) -> tuple[str, bool]:
        """Return `(short_head_sha, is_working_tree_dirty)`."""
        ...


__all__: list[str] = ["GitRepositoryPort"]
