"""Unit and property tests for pure project cache identity and freshness logic."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.publishing.domain.errors import InvalidSlugError
from atl.publishing.domain.project_store import (
    build_project_slug,
    compute_branch_tips_fingerprint,
    is_cache_fresh,
    validate_project_slug,
)

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def test_build_project_slug_disambiguates_same_repo_name() -> None:
    """Distinct repository paths sharing the same repo_name yield distinct valid slugs."""
    slug_a = build_project_slug(Path("/workspaces/alpha/demo"), "demo")
    slug_b = build_project_slug(Path("/workspaces/beta/demo"), "demo")

    assert slug_a != slug_b
    assert _SLUG_RE.match(slug_a)
    assert _SLUG_RE.match(slug_b)


def test_build_project_slug_is_deterministic() -> None:
    """Identical path and name inputs always produce the same slug."""
    slug_first = build_project_slug("/repos/My_Project", "My Project!")
    slug_second = build_project_slug("/repos/My_Project", "My Project!")

    assert slug_first == slug_second
    assert _SLUG_RE.match(slug_first)


@pytest.mark.parametrize("bad_slug", ["", "../escape", "UPPER", "a/b", "-lead", "_lead", "a" * 65])
def test_validate_project_slug_rejects_invalid_values(bad_slug: str) -> None:
    """Invalid slugs raise InvalidSlugError."""
    with pytest.raises(InvalidSlugError):
        validate_project_slug(bad_slug)


@pytest.mark.parametrize("good_slug", ["a", "atl-1234abcd", "my_repo-01", "a" * 64])
def test_validate_project_slug_accepts_valid_values(good_slug: str) -> None:
    """Valid lowercase alphanumeric slugs pass unchanged."""
    assert validate_project_slug(good_slug) == good_slug


@given(
    repo_path=st.text(min_size=1, max_size=80),
    repo_name=st.text(max_size=80),
)
def test_build_project_slug_property_always_valid(repo_path: str, repo_name: str) -> None:
    """Generated slugs always match the strict cache slug pattern."""
    slug = build_project_slug(repo_path, repo_name)
    assert _SLUG_RE.match(slug)


@given(
    items=st.lists(
        st.tuples(
            st.text(min_size=1, max_size=20),
            st.text(min_size=1, max_size=40),
        ),
        unique_by=lambda pair: pair[0],
        max_size=15,
    )
)
def test_fingerprint_is_order_independent(items: list[tuple[str, str]]) -> None:
    """Permuting branch tip insertion order leaves the fingerprint unchanged."""
    forward = dict(items)
    reversed_map = dict(reversed(items))

    fp_forward = compute_branch_tips_fingerprint(forward)
    fp_reversed = compute_branch_tips_fingerprint(reversed_map)

    assert fp_forward == fp_reversed


def test_fingerprint_changes_with_synthesis_flags() -> None:
    """Synthesis flags and worktree markers alter the computed fingerprint."""
    tips = {"main": "deadbeef"}
    base = compute_branch_tips_fingerprint(tips, all_branches=True, include_worktree=False)
    single = compute_branch_tips_fingerprint(tips, all_branches=False, include_worktree=False)
    wt = compute_branch_tips_fingerprint(
        tips,
        all_branches=True,
        include_worktree=True,
        worktree_marker="dirty-1",
    )

    assert base != single
    assert base != wt


def test_is_cache_fresh_semantics() -> None:
    """Cache is fresh iff fingerprints match and force_rebuild is False."""
    assert is_cache_fresh("abc", "abc") is True
    assert is_cache_fresh("abc", "abc", force_rebuild=True) is False
    assert is_cache_fresh("abc", "xyz") is False
    assert is_cache_fresh(None, "abc") is False
