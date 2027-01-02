"""Application use cases for the Git History bounded context.

Orchestrates pure DAG domain rules across `GitRepositoryPort` implementations.
"""

from atl.contracts.git_types import BranchRecord, CommitRecord
from atl.git_history.application.ports import GitRepositoryPort
from atl.git_history.domain.dag import resolve_default_branch_name, toposort_commits


class CollectBranchGraphUseCase:
    """Collect a deduplicated multi-branch commit DAG and branch lineage metadata.

    Attributes:
        _git_repo: Read-only repository adapter satisfying `GitRepositoryPort`.
    """

    def __init__(self, git_repo: GitRepositoryPort) -> None:
        """Bind the use case to a `GitRepositoryPort` adapter."""
        self._git_repo = git_repo

    def execute(
        self,
        default_target: str = "HEAD",
        all_branches: bool = True,
        base: str | None = None,
        max_commits: int | None = None,
        include_changed_files: bool = True,
    ) -> tuple[tuple[CommitRecord, ...], tuple[BranchRecord, ...]]:
        """Collect unique topologically sorted commits and branch metadata.

        Args:
            default_target: Target branch name or ref used as default baseline.
            all_branches: When True, traverse all local branches.
            base: Optional exclusive lower-bound git ref.
            max_commits: Optional maximum number of commits collected per branch.
            include_changed_files: When False, skip per-commit diff-tree hydration
                for fast DAG discovery during HEAD-first ingestion.

        Returns:
            Pair `(ordered_commits, branch_records)` with deduplicated commits.
        """

        # Handle single-branch mode or repositories without local branch refs.
        local_branches = self._git_repo.list_local_branches() if all_branches else ()
        if not all_branches or not local_branches:
            if include_changed_files:
                commits = self._git_repo.list_commits_for_ref(
                    default_target,
                    base=base,
                    max_commits=max_commits,
                )
            else:
                commits = self._git_repo.list_commits_for_ref(
                    default_target,
                    base=base,
                    max_commits=max_commits,
                    include_changed_files=False,
                )
            ordered = toposort_commits(commits)
            if not ordered:
                return (), ()
            tip = ordered[-1]
            single = BranchRecord(
                name=default_target,
                tip_sha=tip.short_sha,
                full_tip_sha=tip.sha,
                is_default=True,
                is_current=True,
                commit_shas=tuple(c.sha for c in ordered),
            )
            return ordered, (single,)

        # Resolve baseline branch and walk each local branch reusing a shared cache.
        current_branch = self._git_repo.get_current_branch()
        default_name = resolve_default_branch_name(default_target, current_branch, local_branches)
        commit_cache: dict[str, CommitRecord] = {}
        branch_records: list[BranchRecord] = []

        for branch_name in local_branches:
            if include_changed_files:
                branch_commits = self._git_repo.list_commits_for_ref(
                    branch_name,
                    base=base,
                    commit_cache=commit_cache,
                    max_commits=max_commits,
                )
            else:
                branch_commits = self._git_repo.list_commits_for_ref(
                    branch_name,
                    base=base,
                    commit_cache=commit_cache,
                    max_commits=max_commits,
                    include_changed_files=False,
                )
            if not branch_commits:
                continue
            tip = branch_commits[-1]
            branch_records.append(
                BranchRecord(
                    name=branch_name,
                    tip_sha=tip.short_sha,
                    full_tip_sha=tip.sha,
                    is_default=(branch_name == default_name),
                    is_current=(branch_name == current_branch),
                    commit_shas=tuple(c.sha for c in branch_commits),
                )
            )

        # Order unique commits topologically and sort branches with default/current first.
        ordered_commits = toposort_commits(tuple(commit_cache.values()))
        branch_records.sort(key=lambda b: (not b.is_default, not b.is_current, b.name))
        return ordered_commits, tuple(branch_records)


__all__: list[str] = ["CollectBranchGraphUseCase"]
