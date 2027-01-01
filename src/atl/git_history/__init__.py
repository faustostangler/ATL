"""Git History bounded context package.

Responsibility:
    Collect commit DAGs, branch graphs, changed files, and ADR/SPEC references
    from local or ephemeral remote Git repositories via safe subprocess adapters.

Start here if:
    You are debugging branch discovery, topological commit ordering, GitHub URL
    parsing, or historical file reading.

Entry points:
    - `atl.git_history.application.use_cases.CollectBranchGraphUseCase`
    - `atl.git_history.infrastructure.subprocess_git.SubprocessGitAdapter`
    - `atl.git_history.domain.dag.toposort_commits`
    - `atl.git_history.domain.dag.extract_adr_spec_refs`

Inputs:
    Local Git repository paths or remote clone URLs and revision specifications.

Outputs:
    Immutable `BranchRecord`, `CommitRecord`, and `FileChange` collections plus
    historical UTF-8 file contents.

Non-responsibilities:
    Does not parse source ASTs, compute symbol deltas, or render UI artifacts.

See also:
    - ADR-0009
    - ADR-0013
    - SPEC-0013
"""

from atl.git_history.application import CollectBranchGraphUseCase, GitRepositoryPort
from atl.git_history.domain import (
    GitCommandError,
    GitHistoryError,
    InvalidRevisionError,
    RepositoryNotFoundError,
    TimestampFormatError,
    extract_adr_spec_refs,
    format_filename_timestamp,
    parse_github_owner_repo,
    parse_ls_remote_heads,
    resolve_default_branch_name,
    toposort_commits,
)
from atl.git_history.infrastructure import SubprocessGitAdapter

__all__: list[str] = [
    "CollectBranchGraphUseCase",
    "GitCommandError",
    "GitHistoryError",
    "GitRepositoryPort",
    "InvalidRevisionError",
    "RepositoryNotFoundError",
    "SubprocessGitAdapter",
    "TimestampFormatError",
    "extract_adr_spec_refs",
    "format_filename_timestamp",
    "parse_github_owner_repo",
    "parse_ls_remote_heads",
    "resolve_default_branch_name",
    "toposort_commits",
]
