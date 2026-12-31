"""Frozen, self-validating value objects shared across ATL bounded contexts.

All value objects use `@dataclass(frozen=True, slots=True)` and enforce invariants
at construction time, raising `ValueError` on invalid input.
"""

import re
from dataclasses import dataclass

from atl.shared_kernel._validation import require_trimmed_non_empty, require_valid_sha

_REF_TAG_PATTERN = re.compile(r"\A(?:ADR|SPEC)-\d{3,4}\Z")


@dataclass(frozen=True, slots=True)
class CommitSha:
    """Normalized lowercase git commit SHA (7 to 40 hexadecimal characters)."""

    value: str

    def __post_init__(self) -> None:
        """Validate and normalize SHA string at construction."""

        # Store normalized lowercase SHA on the frozen instance.
        object.__setattr__(self, "value", require_valid_sha(self.value, "sha"))


@dataclass(frozen=True, slots=True)
class BranchName:
    """Trimmed non-empty git branch identifier."""

    value: str

    def __post_init__(self) -> None:
        """Validate and trim branch name at construction."""

        # Store trimmed branch identifier on the frozen instance.
        object.__setattr__(self, "value", require_trimmed_non_empty(self.value, "branch"))


@dataclass(frozen=True, slots=True)
class RepoRelPath:
    """Normalized POSIX path guaranteed to stay within repository root.

    Rejects empty strings, leading `/`, any `..` traversal segment, `\\`, and NUL bytes.
    """

    value: str

    def __post_init__(self) -> None:
        """Validate path traversal safety at construction."""

        # Reject blank input first before inspecting separators and segments.
        normalized = require_trimmed_non_empty(self.value, "path")

        # Block NUL byte injection and cross-platform backslash smuggling.
        if "\x00" in normalized or "\\" in normalized:
            raise ValueError("path must not contain backslashes or NUL bytes.")

        # Block absolute POSIX paths escaping repository root.
        if normalized.startswith("/"):
            raise ValueError("path must be relative, not absolute.")

        # Block parent-directory traversal segments.
        if ".." in normalized.split("/"):
            raise ValueError("path must not contain '..' traversal segments.")

        object.__setattr__(self, "value", normalized)


@dataclass(frozen=True, slots=True)
class ModuleName:
    """Trimmed non-empty dotted Python module identifier."""

    value: str

    def __post_init__(self) -> None:
        """Validate and trim module name at construction."""

        # Store trimmed module identifier on the frozen instance.
        object.__setattr__(self, "value", require_trimmed_non_empty(self.value, "module"))


@dataclass(frozen=True, slots=True)
class RefTag:
    """Canonical architecture reference tag matching `^(?:ADR|SPEC)-\\d{3,4}$`."""

    value: str

    def __post_init__(self) -> None:
        """Validate canonical ADR/SPEC reference tag format at construction."""

        # Trim surrounding whitespace before validating canonical identifier format.
        normalized = require_trimmed_non_empty(self.value, "ref_tag")
        if not _REF_TAG_PATTERN.fullmatch(normalized):
            raise ValueError("ref_tag must match ^(?:ADR|SPEC)-\\d{3,4}$.")

        object.__setattr__(self, "value", normalized)


__all__: list[str] = [
    "BranchName",
    "CommitSha",
    "ModuleName",
    "RefTag",
    "RepoRelPath",
]
