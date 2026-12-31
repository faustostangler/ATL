"""Pure input validation helpers for ATL shared kernel primitives.

Provides reusable guard functions used by value objects to enforce invariants
at construction time. No import side effects occur when importing this module.
"""

import re

_SHA_PATTERN = re.compile(r"\A[0-9a-f]{7,40}\Z")


def require_trimmed_non_empty(value: str, field_name: str) -> str:
    """Return stripped value or raise ValueError if blank.

    Args:
        value: Raw string candidate.
        field_name: Field label included in validation error messages.

    Returns:
        The trimmed non-empty string.

    Raises:
        ValueError: If the stripped string is empty.
    """

    # Trim surrounding whitespace before enforcing non-empty invariant.
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name} must not be empty.")
    return normalized


def require_valid_sha(value: str, field_name: str) -> str:
    """Return normalized lowercase SHA or raise ValueError if invalid.

    Accepts 7 to 40 hexadecimal characters after trimming whitespace.

    Args:
        value: Raw git commit SHA candidate.
        field_name: Field label included in validation error messages.

    Returns:
        Lowercase hexadecimal SHA string of length 7 to 40.

    Raises:
        ValueError: If value does not match `^[0-9a-f]{7,40}$`.
    """

    # Normalize case and surrounding whitespace prior to pattern check.
    normalized = value.strip().lower()
    if not _SHA_PATTERN.fullmatch(normalized):
        raise ValueError(f"{field_name} must be 7 to 40 hexadecimal characters.")
    return normalized


def require_positive_int(value: int, field_name: str) -> int:
    """Return value or raise ValueError if boolean or non-positive.

    Args:
        value: Candidate integer.
        field_name: Field label included in validation error messages.

    Returns:
        The validated strictly positive integer.

    Raises:
        ValueError: If value is a `bool` or less than or equal to zero.
    """

    # Reject bool explicitly because bool subclasses int in Python.
    if isinstance(value, bool) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer.")
    return value


__all__: list[str] = [
    "require_positive_int",
    "require_trimmed_non_empty",
    "require_valid_sha",
]
