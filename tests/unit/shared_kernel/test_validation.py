"""Unit and property tests for `atl.shared_kernel._validation`."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.shared_kernel._validation import (
    require_positive_int,
    require_trimmed_non_empty,
    require_valid_sha,
)


def test_require_trimmed_non_empty_strips_whitespace() -> None:
    """Verify leading and trailing whitespace are stripped."""
    assert require_trimmed_non_empty("  hello  ", "name") == "hello"


@pytest.mark.parametrize("raw", ["", " ", "\t\n"])
def test_require_trimmed_non_empty_rejects_blank_values(raw: str) -> None:
    """Verify empty and whitespace-only strings raise ValueError naming the field."""
    with pytest.raises(ValueError, match="branch"):
        require_trimmed_non_empty(raw, "branch")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("abcdef1", "abcdef1"),
        ("  ABCDEF1234567890  ", "abcdef1234567890"),
        ("  abcdef1\n", "abcdef1"),
        ("0" * 40, "0" * 40),
    ],
)
def test_require_valid_sha_normalizes_valid_hex(raw: str, expected: str) -> None:
    """Verify valid 7-to-40 character hex SHAs are stripped and lowercased."""
    assert require_valid_sha(raw, "sha") == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "abc123",
        "a" * 41,
        "abcdefg",
        "1234567\n8",
        "123 5678",
    ],
)
def test_require_valid_sha_rejects_invalid_values(raw: str) -> None:
    """Verify malformed SHAs raise ValueError naming the field."""
    with pytest.raises(ValueError, match="commit_sha"):
        require_valid_sha(raw, "commit_sha")


@given(
    sha=st.text(
        alphabet="0123456789abcdefABCDEF",
        min_size=7,
        max_size=40,
    )
)
def test_require_valid_sha_property_normalizes_valid_range(sha: str) -> None:
    """Verify any 7-to-40 hex string normalizes to lowercase with equal length."""
    result = require_valid_sha(sha, "sha")
    assert result == sha.lower()
    assert len(result) == len(sha)


@pytest.mark.parametrize("value", [1, 7, 1024])
def test_require_positive_int_accepts_positive_integers(value: int) -> None:
    """Verify strictly positive integers pass unchanged."""
    assert require_positive_int(value, "count") == value


@pytest.mark.parametrize("value", [True, False, 0, -1, -100])
def test_require_positive_int_rejects_bools_and_non_positive(value: int) -> None:
    """Verify booleans, zero, and negative ints raise ValueError naming the field."""
    with pytest.raises(ValueError, match="limit"):
        require_positive_int(value, "limit")
