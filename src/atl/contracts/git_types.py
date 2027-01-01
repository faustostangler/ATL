"""Published Language contracts for git history data.

Responsibility:
    Define immutable, slotted data transfer objects describing git revisions,
    file changes, commit records, and branch lineage exchanged between ATL
    bounded contexts.

Key dependencies:
    Standard library only (`dataclasses`).

Public exports:
    `WORKTREE_REV`, `FileChange`, `CommitRecord`, `BranchRecord`.

Import side effects:
    None.
"""

from __future__ import annotations

from dataclasses import dataclass

WORKTREE_REV: str = "WORKTREE"


@dataclass(frozen=True, slots=True)
class FileChange:
    """Single file-level change entry recorded in a commit.

    Object invariant:
        Both `status` and `repo_path` are non-empty after stripping whitespace.
        When provided, `previous_path` is also non-empty after stripping.

    Attributes:
        status: Git status code (for example, `"A"`, `"M"`, `"MM"`, `"D"`, or `"R100"`).
        repo_path: POSIX repository-relative path affected by the change.
        previous_path: Prior POSIX repository-relative path for renames or copies.
    """

    status: str
    repo_path: str
    previous_path: str | None = None

    def __post_init__(self) -> None:
        """Validate required fields on construction.

        Raises:
            ValueError: If `status`, `repo_path`, or a provided `previous_path`
                is empty or whitespace-only.
        """
        if not self.status.strip():
            raise ValueError("status must be a non-empty string")

        if not self.repo_path.strip():
            raise ValueError("repo_path must be a non-empty string")

        if self.previous_path is not None and not self.previous_path.strip():
            raise ValueError("previous_path must be non-empty when provided")


@dataclass(frozen=True, slots=True)
class CommitRecord:
    """Immutable Published Language record representing a single git commit.

    Object invariant:
        `sha` and `short_sha` are non-empty strings, and `file_ts` is
        non-negative. Both `parent` (primary first parent for single-parent
        callers) and `parents` (complete tuple preserving merge topology) are
        retained without mutation.

    Attributes:
        sha: Full commit SHA identifier.
        short_sha: Abbreviated commit SHA identifier.
        parent: Primary parent SHA, or `None` for a root commit.
        parents: Ordered tuple of all parent SHAs (empty for root, length >= 2 for merges).
        iso_date: Commit timestamp formatted as an ISO-8601 string.
        file_ts: Non-negative integer timestamp suitable for sorting or filenames.
        author: Author display name or attribution string.
        subject: First line of the commit message.
        body: Remaining commit message body text.
        refs: Tuple of git ref decorations attached to the commit.
        changed_files: Tuple of `FileChange` entries introduced by the commit.
    """

    sha: str
    short_sha: str
    parent: str | None
    parents: tuple[str, ...]
    iso_date: str
    file_ts: int
    author: str
    subject: str
    body: str
    refs: tuple[str, ...]
    changed_files: tuple[FileChange, ...]

    def __post_init__(self) -> None:
        """Validate core commit identity invariants on construction.

        Raises:
            ValueError: If `sha` or `short_sha` is empty, or if `file_ts` is
                a boolean or negative.
        """
        if not self.sha.strip():
            raise ValueError("sha must be a non-empty string")

        if not self.short_sha.strip():
            raise ValueError("short_sha must be a non-empty string")

        if isinstance(self.file_ts, bool) or self.file_ts < 0:
            raise ValueError("file_ts must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class BranchRecord:
    """Immutable Published Language record describing a git branch reference.

    Object invariant:
        `name`, `tip_sha`, and `full_tip_sha` are non-empty strings.

    Attributes:
        name: Canonical branch name.
        tip_sha: Abbreviated SHA of the branch tip commit.
        full_tip_sha: Full SHA of the branch tip commit.
        is_default: Whether this branch is the repository default branch.
        is_current: Whether this branch is currently checked out.
        commit_shas: Ordered tuple of commit SHAs reachable along the branch.
    """

    name: str
    tip_sha: str
    full_tip_sha: str
    is_default: bool
    is_current: bool
    commit_shas: tuple[str, ...]

    def __post_init__(self) -> None:
        """Validate required branch identity fields on construction.

        Raises:
            ValueError: If `name`, `tip_sha`, or `full_tip_sha` is empty or
                whitespace-only.
        """
        if not self.name.strip():
            raise ValueError("name must be a non-empty string")

        if not self.tip_sha.strip():
            raise ValueError("tip_sha must be a non-empty string")

        if not self.full_tip_sha.strip():
            raise ValueError("full_tip_sha must be a non-empty string")
