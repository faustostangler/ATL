"""Unit and property tests for pure project cache identity and freshness logic."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.publishing.domain.errors import InvalidSlugError
from atl.publishing.domain.project_store import (
    build_project_slug,
    compute_branch_tips_fingerprint,
    derive_repo_name_from_url,
    is_cache_fresh,
    is_remote_git_url,
    validate_project_slug,
)

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def test_build_project_slug_disambiguates_same_repo_name() -> None:
    """Distinct repository paths sharing the same repo_name yield distinct valid slugs."""
    slug_a = build_project_slug(Path("/workspaces/alpha/demo"), "demo")
    slug_b = build_project_slug(Path("/workspaces/beta/demo"), "demo")

    expected_a = "demo-" + hashlib.sha256(b"/workspaces/alpha/demo").hexdigest()[:8]
    expected_b = "demo-" + hashlib.sha256(b"/workspaces/beta/demo").hexdigest()[:8]
    assert slug_a == expected_a
    assert slug_b == expected_b
    assert slug_a != slug_b
    assert _SLUG_RE.match(slug_a)
    assert _SLUG_RE.match(slug_b)


def test_build_project_slug_normalizes_separators_and_edge_names() -> None:
    """Slugs normalize backslashes, case, punctuation, blanks, and long names."""
    digest_abc = hashlib.sha256(b"a/b/c").hexdigest()[:8]
    assert build_project_slug(r"a\b\c", "  My_Repo!  ") == f"my_repo-{digest_abc}"
    assert build_project_slug("a/b/c", "  My_Repo!  ") == f"my_repo-{digest_abc}"
    assert build_project_slug("a/b/c", "!!!___---") == f"repo-{digest_abc}"
    assert build_project_slug("a/b/c", "") == f"repo-{digest_abc}"

    long_name = "a" * 54 + "_-" + "b" * 20
    long_slug = build_project_slug("a/b/c", long_name)
    assert long_slug == f"{'a' * 54}-{digest_abc}"
    assert len(long_slug) <= 64

    exact_cut = "a" * 55 + "b" * 10
    assert build_project_slug("a/b/c", exact_cut) == f"{'a' * 55}-{digest_abc}"

    trailing_punct = "a" * 50 + "___" + "b" * 20
    assert build_project_slug("a/b/c", trailing_punct) == f"{'a' * 50}___{'b' * 2}-{digest_abc}"


def test_build_project_slug_is_deterministic() -> None:
    """Identical path and name inputs always produce the same slug."""
    slug_first = build_project_slug("/repos/My_Project", "My Project!")
    slug_second = build_project_slug("/repos/My_Project", "My Project!")

    assert slug_first == slug_second
    assert _SLUG_RE.match(slug_first)


@pytest.mark.parametrize("bad_slug", ["", "../escape", "UPPER", "a/b", "-lead", "_lead", "a" * 65])
def test_validate_project_slug_rejects_invalid_values(bad_slug: str) -> None:
    """Invalid slugs raise InvalidSlugError with the offending slug."""
    with pytest.raises(InvalidSlugError, match=re.escape(f"Invalid project slug: {bad_slug!r}")):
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
    """Synthesis flags and worktree markers match the exact canonical SHA-256 digest."""
    tips = {"main": "deadbeef", "feat": "cafebabe"}
    expected_json = json.dumps(
        {
            "all_branches": True,
            "include_worktree": False,
            "worktree_marker": "",
            "tips": [["feat", "cafebabe"], ["main", "deadbeef"]],
        },
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    expected_base = hashlib.sha256(expected_json).hexdigest()

    base = compute_branch_tips_fingerprint(tips, all_branches=True, include_worktree=False)
    default_call = compute_branch_tips_fingerprint(tips)
    single = compute_branch_tips_fingerprint(tips, all_branches=False, include_worktree=False)
    wt_a = compute_branch_tips_fingerprint(
        tips,
        all_branches=True,
        include_worktree=True,
        worktree_marker="dirty-1",
    )
    wt_b = compute_branch_tips_fingerprint(
        tips,
        all_branches=True,
        include_worktree=True,
        worktree_marker="dirty-2",
    )

    assert base == expected_base
    assert default_call == expected_base
    assert base != single
    assert base != wt_a
    assert wt_a != wt_b

    unicode_tips = {"café": "deadbeef"}
    expected_unicode = hashlib.sha256(
        json.dumps(
            {
                "all_branches": True,
                "include_worktree": False,
                "worktree_marker": "",
                "tips": [["café", "deadbeef"]],
            },
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    assert compute_branch_tips_fingerprint(unicode_tips) == expected_unicode


def test_is_cache_fresh_semantics() -> None:
    """Cache is fresh iff fingerprints match and force_rebuild is False."""
    assert is_cache_fresh("abc", "abc") is True
    assert is_cache_fresh("abc", "abc", force_rebuild=True) is False
    assert is_cache_fresh("abc", "xyz") is False
    assert is_cache_fresh(None, "abc") is False


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/faustostangler/FLY",
        "https://github.com/faustostangler/FLY.git",
        "http://example.com/org/repo.git",
        "ssh://git@github.com/org/repo.git",
        "git@github.com:faustostangler/FLY.git",
    ],
)
def test_is_remote_git_url_accepts_valid_remotes(url: str) -> None:
    """Valid https, http, ssh, and SCP-style git URLs are accepted."""
    assert is_remote_git_url(url) is True


@pytest.mark.parametrize(
    "value",
    [
        "",
        "/home/user/repo",
        "relative/path",
        "file:///tmp/repo.git",
        "ext::sh -c whoami",
        "-u/tmp/evil",
        "https://github.com/owner/repo with space",
        "https://github.com/owner/repo\nnewline",
        "https://",
    ],
)
def test_is_remote_git_url_rejects_unsafe_or_local_inputs(value: str) -> None:
    """Local paths, file/ext schemes, leading dashes, and whitespace are rejected."""
    assert is_remote_git_url(value) is False


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/faustostangler/FLY", "FLY"),
        ("https://github.com/faustostangler/FLY.git", "FLY"),
        ("https://github.com/faustostangler/FLY/", "FLY"),
        ("git@github.com:faustostangler/my-repo.git", "my-repo"),
        ("ssh://git@host/org/sub/pkg.git", "pkg"),
    ],
)
def test_derive_repo_name_from_url_extracts_clean_name(url: str, expected: str) -> None:
    """Repository names are extracted cleanly without trailing slashes or `.git`."""
    assert derive_repo_name_from_url(url) == expected
