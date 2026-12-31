"""Frozen, self-validating value objects shared across ATL bounded contexts.

All value objects use `@dataclass(frozen=True, slots=True)` and enforce invariants
at construction time, raising `ValueError` on invalid input.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CommitSha:
    """Normalized lowercase git commit SHA (7 to 40 hexadecimal characters)."""

    value: str

    def __post_init__(self) -> None:
        """Validate and normalize SHA string at construction."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("CommitSha is not implemented yet.")


@dataclass(frozen=True, slots=True)
class BranchName:
    """Trimmed non-empty git branch identifier."""

    value: str

    def __post_init__(self) -> None:
        """Validate and trim branch name at construction."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("BranchName is not implemented yet.")


@dataclass(frozen=True, slots=True)
class RepoRelPath:
    """Normalized POSIX path guaranteed to stay within repository root.

    Rejects empty strings, leading `/`, any `..` traversal segment, `\\`, and NUL bytes.
    """

    value: str

    def __post_init__(self) -> None:
        """Validate path traversal safety at construction."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("RepoRelPath is not implemented yet.")


@dataclass(frozen=True, slots=True)
class ModuleName:
    """Trimmed non-empty dotted Python module identifier."""

    value: str

    def __post_init__(self) -> None:
        """Validate and trim module name at construction."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("ModuleName is not implemented yet.")


@dataclass(frozen=True, slots=True)
class RefTag:
    """Canonical architecture reference tag matching `^(?:ADR|SPEC)-\\d{3,4}$`."""

    value: str

    def __post_init__(self) -> None:
        """Validate canonical ADR/SPEC reference tag format at construction."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("RefTag is not implemented yet.")


__all__: list[str] = [
    "BranchName",
    "CommitSha",
    "ModuleName",
    "RefTag",
    "RepoRelPath",
]
