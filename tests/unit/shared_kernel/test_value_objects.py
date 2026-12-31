"""Unit and property tests for `atl.shared_kernel.value_objects`."""

import re
from dataclasses import FrozenInstanceError
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.shared_kernel import (
    BranchName,
    CommitSha,
    ModuleName,
    RefTag,
    RepoRelPath,
)


def test_commit_sha_normalizes_and_rejects_invalid() -> None:
    """Verify CommitSha normalizes valid hex SHAs and rejects malformed ones."""
    sha = CommitSha("  DeadBEEF12  ")
    assert sha.value == "deadbeef12"

    with pytest.raises(ValueError, match=r"\Asha must be 7 to 40 hexadecimal characters\.\Z"):
        CommitSha("12345")


@given(
    raw=st.text(
        alphabet="0123456789abcdefABCDEF",
        min_size=7,
        max_size=40,
    )
)
def test_commit_sha_property_lowercase(raw: str) -> None:
    """Verify CommitSha stores any valid 7-to-40 hex SHA in lowercase."""
    sha = CommitSha(raw)
    assert sha.value == raw.lower()
    assert 7 <= len(sha.value) <= 40


def test_branch_name_trims_and_rejects_blank() -> None:
    """Verify BranchName trims valid names and rejects blank input."""
    assert BranchName("  main  ").value == "main"

    with pytest.raises(ValueError, match=r"\Abranch must not be empty\.\Z"):
        BranchName("   ")


def test_module_name_trims_and_rejects_blank() -> None:
    """Verify ModuleName trims valid module identifiers and rejects blank input."""
    assert ModuleName("  atl.shared_kernel  ").value == "atl.shared_kernel"

    with pytest.raises(ValueError, match=r"\Amodule must not be empty\.\Z"):
        ModuleName("")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("src/atl/config.py", "src/atl/config.py"),
        ("  docs/GLOSSARY.md  ", "docs/GLOSSARY.md"),
        ("a/b..c/file.py", "a/b..c/file.py"),
    ],
)
def test_repo_rel_path_accepts_safe_relative_paths(raw: str, expected: str) -> None:
    """Verify safe POSIX repository-relative paths succeed and trim whitespace."""
    assert RepoRelPath(raw).value == expected


@pytest.mark.parametrize(
    ("unsafe_path", "expected_message"),
    [
        ("", "path must not be empty."),
        ("   ", "path must not be empty."),
        ("/etc/passwd", "path must be relative, not absolute."),
        ("../secret.py", "path must not contain '..' traversal segments."),
        ("a/../../b.py", "path must not contain '..' traversal segments."),
        ("a/..", "path must not contain '..' traversal segments."),
        ("dir\\file.py", "path must not contain backslashes or NUL bytes."),
        ("a\x00b", "path must not contain backslashes or NUL bytes."),
    ],
)
def test_repo_rel_path_blocks_traversal_and_unsafe_paths(
    unsafe_path: str,
    expected_message: str,
) -> None:
    """Verify RepoRelPath rejects blank, absolute, traversal, backslash, and NUL paths."""
    with pytest.raises(ValueError, match=f"\\A{re.escape(expected_message)}\\Z"):
        RepoRelPath(unsafe_path)


@given(segment=st.text(alphabet="abcde", min_size=1, max_size=5))
def test_repo_rel_path_property_rejects_leading_slash(segment: str) -> None:
    """Verify RepoRelPath always rejects absolute paths starting with `/`."""
    with pytest.raises(ValueError, match="path"):
        RepoRelPath(f"/{segment}")


@pytest.mark.parametrize("tag", ["ADR-001", "ADR-0002", "SPEC-0001", "SPEC-123"])
def test_ref_tag_accepts_canonical_identifiers(tag: str) -> None:
    """Verify RefTag accepts canonical ADR/SPEC identifiers with 3 or 4 digits."""
    assert RefTag(f"  {tag}  ").value == tag


@pytest.mark.parametrize(
    ("tag", "expected_message"),
    [
        ("", "ref_tag must not be empty."),
        ("RFC-001", "ref_tag must match ^(?:ADR|SPEC)-\\d{3,4}$."),
        ("ADR-12", "ref_tag must match ^(?:ADR|SPEC)-\\d{3,4}$."),
        ("SPEC-12345", "ref_tag must match ^(?:ADR|SPEC)-\\d{3,4}$."),
        ("adr-001", "ref_tag must match ^(?:ADR|SPEC)-\\d{3,4}$."),
    ],
)
def test_ref_tag_rejects_non_canonical_identifiers(tag: str, expected_message: str) -> None:
    """Verify RefTag rejects non-canonical reference tags."""
    with pytest.raises(ValueError, match=f"\\A{re.escape(expected_message)}\\Z"):
        RefTag(tag)


def test_value_objects_are_frozen() -> None:
    """Verify all shared kernel value objects reject attribute reassignment."""
    vo_samples: list[Any] = [
        CommitSha("abcdef1"),
        BranchName("main"),
        RepoRelPath("src/atl/config.py"),
        ModuleName("atl.config"),
        RefTag("ADR-0002"),
    ]
    for sample in vo_samples:
        with pytest.raises(FrozenInstanceError):
            sample.value = "mutated"
