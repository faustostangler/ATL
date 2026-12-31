"""Typed domain error hierarchy for the Git History bounded context.

All domain and adapter failures raised by `atl.git_history` derive from
`GitHistoryError`. No import side effects occur when importing this module.
"""


class GitHistoryError(Exception):
    """Base exception for all Git History bounded context failures."""


class RepositoryNotFoundError(GitHistoryError):
    """Raised when the target directory does not exist or is not a git repository."""


class InvalidRevisionError(GitHistoryError):
    """Raised when a git revision or ref cannot be resolved."""


class TimestampFormatError(GitHistoryError):
    """Raised when an ISO-8601 timestamp string cannot be parsed."""


class GitCommandError(GitHistoryError):
    """Raised when a git subprocess invocation exits with a non-zero status."""


__all__: list[str] = [
    "GitCommandError",
    "GitHistoryError",
    "InvalidRevisionError",
    "RepositoryNotFoundError",
    "TimestampFormatError",
]
