"""Pure input validation helpers for ATL shared kernel primitives.

Provides reusable guard functions used by value objects to enforce invariants
at construction time. No import side effects occur when importing this module.
"""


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

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("require_trimmed_non_empty is not implemented yet.")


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

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("require_valid_sha is not implemented yet.")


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

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("require_positive_int is not implemented yet.")


__all__: list[str] = [
    "require_positive_int",
    "require_trimmed_non_empty",
    "require_valid_sha",
]
