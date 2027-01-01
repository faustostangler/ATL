"""Unit tests for `atl.contracts.git_types`."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from atl.contracts.git_types import WORKTREE_REV, BranchRecord, CommitRecord, FileChange


def test_worktree_rev_constant() -> None:
    """WORKTREE_REV exposes the canonical sentinel string."""
    assert WORKTREE_REV == "WORKTREE"


def test_file_change_valid_and_frozen() -> None:
    """FileChange stores status and repo_path and rejects mutation."""
    change = FileChange(status="M", repo_path="src/atl/contracts/git_types.py")

    assert change.status == "M"
    assert change.repo_path == "src/atl/contracts/git_types.py"
    assert change.previous_path is None
    with pytest.raises(FrozenInstanceError):
        change.status = "D"  # type: ignore[misc]


def test_file_change_previous_path_rename_and_validation() -> None:
    """FileChange accepts non-empty previous_path and rejects blank strings."""
    rename = FileChange(status="R100", repo_path="src/new.py", previous_path="src/old.py")

    assert rename.status == "R100"
    assert rename.repo_path == "src/new.py"
    assert rename.previous_path == "src/old.py"

    with pytest.raises(ValueError, match="previous_path must be non-empty when provided"):
        FileChange(status="R100", repo_path="src/new.py", previous_path="   ")

    with pytest.raises(ValueError, match="previous_path must be non-empty when provided"):
        FileChange(status="R100", repo_path="src/new.py", previous_path="")


@pytest.mark.parametrize(
    ("status", "repo_path", "expected_field"),
    [
        ("", "src/a.py", "status"),
        ("   ", "src/a.py", "status"),
        ("A", "", "repo_path"),
        ("A", "   ", "repo_path"),
    ],
)
def test_file_change_rejects_blank_fields(status: str, repo_path: str, expected_field: str) -> None:
    """FileChange raises ValueError naming the blank field."""
    with pytest.raises(ValueError, match=f"\\A{expected_field} must be a non-empty string\\Z"):
        FileChange(status=status, repo_path=repo_path)


def test_commit_record_merge_preserves_both_parent_fields() -> None:
    """CommitRecord preserves primary parent and full merge parent tuple."""
    changes = (FileChange(status="A", repo_path="docs/adr/ADR-0002.md"),)
    record = CommitRecord(
        sha="aaa1111222233334444555566667777888899990",
        short_sha="aaa1111",
        parent="bbb2222",
        parents=("bbb2222", "ccc3333"),
        iso_date="2026-12-31T12:00:00Z",
        file_ts=1798718400,
        author="Author Name",
        subject="merge: feature branch",
        body="Full merge details.",
        refs=("HEAD -> main", "origin/main"),
        changed_files=changes,
    )

    assert record.parent == "bbb2222"
    assert record.parents == ("bbb2222", "ccc3333")
    assert record.file_ts == 1798718400
    assert record.changed_files == changes
    assert record.refs == ("HEAD -> main", "origin/main")
    with pytest.raises(FrozenInstanceError):
        record.subject = "changed"  # type: ignore[misc]


def test_commit_record_root_commit_allows_zero_file_ts_and_no_parents() -> None:
    """Root commits allow parent=None, empty parents tuple, and file_ts=0."""
    record = CommitRecord(
        sha="1234567",
        short_sha="1234567",
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=0,
        author="Init",
        subject="chore: init",
        body="",
        refs=(),
        changed_files=(),
    )

    assert record.parent is None
    assert record.parents == ()
    assert record.file_ts == 0


@pytest.mark.parametrize(
    ("sha", "short_sha", "file_ts", "expected_field"),
    [
        ("", "1234567", 1, "sha"),
        ("   ", "1234567", 1, "sha"),
        ("1234567", "", 1, "short_sha"),
        ("1234567", "  ", 1, "short_sha"),
        ("1234567", "1234567", -1, "file_ts"),
        ("1234567", "1234567", True, "file_ts"),
        ("1234567", "1234567", False, "file_ts"),
    ],
)
def test_commit_record_rejects_invalid_identity_fields(
    sha: str, short_sha: str, file_ts: int, expected_field: str
) -> None:
    """CommitRecord raises ValueError naming the offending field."""
    expected_msg = (
        "file_ts must be a non-negative integer"
        if expected_field == "file_ts"
        else f"{expected_field} must be a non-empty string"
    )
    with pytest.raises(ValueError, match=f"\\A{expected_msg}\\Z"):
        CommitRecord(
            sha=sha,
            short_sha=short_sha,
            parent=None,
            parents=(),
            iso_date="2026-01-01T00:00:00Z",
            file_ts=file_ts,
            author="Author",
            subject="Subject",
            body="",
            refs=(),
            changed_files=(),
        )


def test_branch_record_valid_and_frozen() -> None:
    """BranchRecord stores lineage metadata and rejects mutation."""
    branch = BranchRecord(
        name="main",
        tip_sha="aaa1111",
        full_tip_sha="aaa1111222233334444555566667777888899990",
        is_default=True,
        is_current=True,
        commit_shas=("aaa1111", "bbb2222"),
    )

    assert branch.name == "main"
    assert branch.is_default is True
    assert branch.is_current is True
    assert branch.commit_shas == ("aaa1111", "bbb2222")
    with pytest.raises(FrozenInstanceError):
        branch.name = "dev"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("name", "tip_sha", "full_tip_sha", "expected_field"),
    [
        ("", "aaa1111", "aaa1111", "name"),
        ("   ", "aaa1111", "aaa1111", "name"),
        ("main", "", "aaa1111", "tip_sha"),
        ("main", "  ", "aaa1111", "tip_sha"),
        ("main", "aaa1111", "", "full_tip_sha"),
        ("main", "aaa1111", "   ", "full_tip_sha"),
    ],
)
def test_branch_record_rejects_blank_fields(
    name: str, tip_sha: str, full_tip_sha: str, expected_field: str
) -> None:
    """BranchRecord raises ValueError naming the blank field."""
    with pytest.raises(ValueError, match=f"\\A{expected_field} must be a non-empty string\\Z"):
        BranchRecord(
            name=name,
            tip_sha=tip_sha,
            full_tip_sha=full_tip_sha,
            is_default=False,
            is_current=False,
            commit_shas=(),
        )
