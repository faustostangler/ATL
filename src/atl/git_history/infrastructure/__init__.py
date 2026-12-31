"""Infrastructure layer for the Git History bounded context."""

from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter

__all__: list[str] = ["SubprocessGitAdapter"]
