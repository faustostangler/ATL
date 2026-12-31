"""Application use cases for the Git History bounded context.

Orchestrates pure DAG domain rules across `GitRepositoryPort` implementations.
"""

from atl.contracts.git_types import BranchRecord, CommitRecord
from atl.git_history.application.ports import GitRepositoryPort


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
    ) -> tuple[tuple[CommitRecord, ...], tuple[BranchRecord, ...]]:
        """Collect unique topologically sorted commits and branch metadata.

        Args:
            default_target: Target branch name or ref used as default baseline.
            all_branches: When True, traverse all local branches.
            base: Optional exclusive lower-bound git ref.

        Returns:
            Pair `(ordered_commits, branch_records)` with deduplicated commits.
        """

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("CollectBranchGraphUseCase.execute is not implemented yet.")


__all__: list[str] = ["CollectBranchGraphUseCase"]
