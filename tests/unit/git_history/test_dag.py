"""Unit and property tests for `atl.git_history.domain.dag`."""

import re
from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.contracts.git_types import CommitRecord
from atl.git_history.domain.dag import (
    extract_adr_spec_refs,
    format_filename_timestamp,
    resolve_default_branch_name,
    toposort_commits,
)
from atl.git_history.domain.errors import TimestampFormatError


def _make_commit(
    sha: str,
    iso_date: str,
    parents: tuple[str, ...] = (),
) -> CommitRecord:
    """Build a minimal valid CommitRecord for DAG tests."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parents[0] if parents else None,
        parents=parents,
        iso_date=iso_date,
        file_ts=1798718400,
        author="Developer",
        subject=f"commit {sha[:7]}",
        body="",
        refs=(),
        changed_files=(),
    )


def test_format_filename_timestamp_normalizes_utc_and_offsets() -> None:
    """Verify ISO-8601 strings with Z or offsets normalize to UTC YYYYMMDD_HHMMSS."""
    assert format_filename_timestamp("2026-12-31T14:27:16Z") == "20261231_142716"
    assert format_filename_timestamp("2026-12-31T11:27:16-03:00") == "20261231_142716"
    assert format_filename_timestamp("2026-12-31 14:27:16 +0000") == "20261231_142716"


@pytest.mark.parametrize(
    ("raw", "expected_pattern"),
    [
        ("", r"\Atimestamp must not be empty\.\Z"),
        ("   ", r"\Atimestamp must not be empty\.\Z"),
        ("not-a-date", r"Invalid ISO-8601 timestamp"),
        ("2026-13-45T99:99:99Z", r"Invalid ISO-8601 timestamp"),
    ],
)
def test_format_filename_timestamp_rejects_invalid_strings(
    raw: str,
    expected_pattern: str,
) -> None:
    """Verify empty or malformed timestamps raise TimestampFormatError."""
    with pytest.raises(TimestampFormatError, match=expected_pattern):
        format_filename_timestamp(raw)


@given(
    dt=st.datetimes(
        min_value=datetime(2000, 1, 1),
        max_value=datetime(2099, 12, 31),
        timezones=st.just(UTC),
    )
)
def test_format_filename_timestamp_property_matches_pattern(dt: datetime) -> None:
    """Verify any valid UTC datetime produces YYYYMMDD_HHMMSS."""
    formatted = format_filename_timestamp(dt.isoformat())
    assert re.fullmatch(r"\d{8}_\d{6}", formatted) is not None
    assert formatted == dt.strftime("%Y%m%d_%H%M%S")


def test_extract_adr_spec_refs_deduplicates_preserving_order() -> None:
    """Verify unique ADR/SPEC tags of 3 or 4 digits are extracted in first-seen order."""
    text = "Implements ADR-0001 and SPEC-0002; re-references ADR-0001 and RFC-999 and ADR-12"
    assert extract_adr_spec_refs(text) == ("ADR-0001", "SPEC-0002")
    assert extract_adr_spec_refs("SPEC-123 ADR-4567 SPEC-12345") == ("SPEC-123", "ADR-4567")
    assert extract_adr_spec_refs("no tags here") == ()


def test_toposort_commits_honors_double_parent_merge_commits() -> None:
    """Verify Kahn topological sort honors every parent in --no-ff merge commits."""
    root = _make_commit("1111111", "2026-01-01T00:00:00Z")
    main_commit = _make_commit("2222222", "2026-01-02T00:00:00Z", ("1111111",))
    feat_commit = _make_commit("3333333", "2026-01-03T00:00:00Z", ("1111111",))
    # Give merge commit an earlier timestamp to prove ALL parents still precede it.
    merge_commit = _make_commit("4444444", "2026-01-01T12:00:00Z", ("2222222", "3333333"))

    ordered = toposort_commits((merge_commit, feat_commit, main_commit, root))
    shas = [c.sha for c in ordered]

    assert shas.index("1111111") < shas.index("2222222")
    assert shas.index("1111111") < shas.index("3333333")
    assert shas.index("2222222") < shas.index("4444444")
    assert shas.index("3333333") < shas.index("4444444")
    assert shas == ["1111111", "2222222", "3333333", "4444444"]


def test_toposort_commits_deduplicates_and_breaks_cycles_deterministically() -> None:
    """Verify duplicate SHAs collapse and cyclic graphs terminate deterministically."""
    node_a = _make_commit("aaaaaaa", "2026-01-02T00:00:00Z", ("bbbbbbb",))
    node_b = _make_commit("bbbbbbb", "2026-01-01T00:00:00Z", ("aaaaaaa",))

    ordered = toposort_commits((node_a, node_b, node_a))
    assert [c.sha for c in ordered] == ["bbbbbbb", "aaaaaaa"]


def test_toposort_commits_empty_returns_empty_tuple() -> None:
    """Verify empty input returns an empty tuple."""
    assert toposort_commits(()) == ()


@given(perm=st.permutations([0, 1, 2, 3, 4]))
def test_toposort_commits_property_permutation_invariance(perm: list[int]) -> None:
    """Verify any permutation of an acyclic multi-parent DAG yields identical order."""
    nodes = [
        _make_commit("a000000", "2026-01-01T00:00:00Z"),
        _make_commit("b000000", "2026-01-02T00:00:00Z", ("a000000",)),
        _make_commit("c000000", "2026-01-02T00:00:00Z", ("a000000",)),
        _make_commit("d000000", "2026-01-03T00:00:00Z", ("b000000", "c000000")),
        _make_commit("e000000", "2026-01-04T00:00:00Z", ("d000000",)),
    ]
    shuffled = [nodes[i] for i in perm]
    ordered = toposort_commits(shuffled)
    shas = [c.sha for c in ordered]

    assert shas == ["a000000", "b000000", "c000000", "d000000", "e000000"]


def test_resolve_default_branch_name_preference_order() -> None:
    """Verify default branch resolution follows target -> head -> main -> master -> first."""
    assert resolve_default_branch_name("feat", "main", ("main", "feat")) == "feat"
    assert resolve_default_branch_name("HEAD", "dev", ("main", "dev")) == "dev"
    assert resolve_default_branch_name("HEAD", "dev", ("HEAD", "dev")) == "dev"
    assert resolve_default_branch_name("HEAD", "ghost", ("dev", "main")) == "main"
    assert resolve_default_branch_name("HEAD", None, ("dev", "main")) == "main"
    assert resolve_default_branch_name("HEAD", None, ("dev", "master")) == "master"
    assert resolve_default_branch_name("HEAD", None, ("alpha", "beta")) == "alpha"
    assert resolve_default_branch_name("fallback", None, ()) == "fallback"
    assert resolve_default_branch_name("missing", None, ("alpha", "beta")) == "alpha"
