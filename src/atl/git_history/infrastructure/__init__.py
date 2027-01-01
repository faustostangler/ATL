"""Infrastructure layer for the Git History bounded context."""

from atl.git_history.infrastructure.github_api_git import GitHubApiRepositoryAdapter
from atl.git_history.infrastructure.remote_git import (
    ephemeral_bare_clone,
    probe_remote_branch_tips,
)
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter

__all__: list[str] = [
    "GitHubApiRepositoryAdapter",
    "SubprocessGitAdapter",
    "ephemeral_bare_clone",
    "probe_remote_branch_tips",
]
