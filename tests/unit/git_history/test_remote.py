"""Unit, Hypothesis, and bare-repo integration tests for Wave 12 remote git support."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from atl.config import AtlasSettings
from atl.git_history.domain.errors import GitCommandError
from atl.git_history.domain.remote import (
    parse_github_owner_repo,
    parse_ls_remote_heads,
)
from atl.git_history.infrastructure.remote_git import (
    ephemeral_bare_clone,
    probe_remote_branch_tips,
)
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter


def _init_repo_with_commits(repo_dir: Path, count: int = 3) -> Path:
    """Create a local git repository with `count` commits on main."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True)
    for idx in range(count):
        (repo_dir / f"mod_{idx}.py").write_text(f"VAL = {idx}\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
        subprocess.run(
            ["git", "commit", "-m", f"feat: commit {idx}"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )
    return repo_dir


def test_atlas_settings_remote_defaults_and_bounds() -> None:
    """AtlasSettings validates remote_max_commits bounds and exposes github_token."""
    cfg = AtlasSettings()
    assert cfg.remote_max_commits == 100
    assert cfg.github_token is None

    unlimited = AtlasSettings(remote_max_commits=0, github_token="tok_example")
    assert unlimited.remote_max_commits == 0
    assert unlimited.github_token == "tok_example"

    with pytest.raises(ValidationError):
        AtlasSettings.model_validate({"remote_max_commits": -1})

    with pytest.raises(ValidationError):
        AtlasSettings.model_validate({"remote_max_commits": 10001})


def test_parse_ls_remote_heads_filters_valid_head_lines() -> None:
    """parse_ls_remote_heads returns only valid refs/heads entries."""
    raw = "\n".join(
        [
            "",
            "malformed line without tab",
            "abc123\trefs/tags/v1.0.0",
            "def456\trefs/heads/",
            "\trefs/heads/empty-sha",
            "1111111111111111111111111111111111111111\trefs/heads/main",
            "2222222222222222222222222222222222222222\trefs/heads/feature/wave-12",
            "  4444444444444444444444444444444444444444  \t  refs/heads/trimmed  ",
            "5555555555555555555555555555555555555555\trefs/heads/with\ttab",
            "3333333333333333333333333333333333333333\tHEAD",
        ]
    )

    assert parse_ls_remote_heads(raw) == {
        "main": "1111111111111111111111111111111111111111",
        "feature/wave-12": "2222222222222222222222222222222222222222",
        "trimmed": "4444444444444444444444444444444444444444",
        "with\ttab": "5555555555555555555555555555555555555555",
    }


def test_parse_github_owner_repo_variants() -> None:
    """parse_github_owner_repo accepts HTTPS/HTTP/SSH GitHub URLs and rejects others."""
    assert parse_github_owner_repo("https://github.com/octocat/hello-world") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_owner_repo("https://github.com/octocat/hello-world.git") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_owner_repo("http://github.com/octocat/hello-world.git/") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_owner_repo("git@github.com:octocat/hello-world.git") == (
        "octocat",
        "hello-world",
    )
    assert parse_github_owner_repo("https://gitlab.com/octocat/hello-world.git") is None
    assert parse_github_owner_repo("https://github.com/octocat") is None
    assert parse_github_owner_repo("https://github.com/octocat/repo/extra") is None
    assert parse_github_owner_repo("") is None


@given(
    st.dictionaries(
        st.text(
            alphabet="abcdefghijklmnopqrstuvwxyz0123456789/_-",
            min_size=1,
            max_size=24,
        ),
        st.text(alphabet="0123456789abcdef", min_size=40, max_size=40),
        max_size=10,
    )
)
def test_parse_ls_remote_heads_roundtrip_property(heads: dict[str, str]) -> None:
    """Generated {branch: sha} maps round-trip cleanly through parse_ls_remote_heads."""
    stdout = "\n".join(f"{sha}\trefs/heads/{branch}" for branch, sha in heads.items())
    assert parse_ls_remote_heads(stdout) == heads


@given(
    st.from_regex(r"[A-Za-z0-9_.-]{1,16}", fullmatch=True),
    st.from_regex(r"[A-Za-z0-9_-]{1,16}", fullmatch=True),
    st.booleans(),
    st.booleans(),
)
def test_parse_github_owner_repo_idempotent_suffix_property(
    owner: str,
    repo: str,
    add_git: bool,
    add_slash: bool,
) -> None:
    """Optional .git and trailing slash never change the parsed (owner, repo) tuple."""
    suffix = (".git" if add_git else "") + ("/" if add_slash else "")
    url = f"https://github.com/{owner}/{repo}{suffix}"
    assert parse_github_owner_repo(url) == (owner, repo)


def test_subprocess_git_adapter_supports_bare_repo_and_max_commits(tmp_path: Path) -> None:
    """SubprocessGitAdapter reads bare repos, handles ''/'.' prefix, and honors max_commits."""
    work_repo = _init_repo_with_commits(tmp_path / "work", count=4)
    bare_repo = tmp_path / "bare.git"
    subprocess.run(
        ["git", "clone", "--bare", str(work_repo), str(bare_repo)],
        check=True,
        capture_output=True,
    )

    adapter = SubprocessGitAdapter(bare_repo)
    short_head, is_dirty = adapter.get_head_info()
    assert len(short_head) >= 7
    assert is_dirty is False

    assert adapter.list_tree_files("main", "") == (
        "mod_0.py",
        "mod_1.py",
        "mod_2.py",
        "mod_3.py",
    )
    assert adapter.list_tree_files("main", ".") == (
        "mod_0.py",
        "mod_1.py",
        "mod_2.py",
        "mod_3.py",
    )

    limited = adapter.list_commits_for_ref("main", max_commits=2)
    assert len(limited) == 2
    assert limited[0].subject == "feat: commit 2"
    assert limited[1].subject == "feat: commit 3"

    all_commits = adapter.list_commits_for_ref("main")
    assert len(all_commits) == 4


def test_probe_remote_branch_tips_uses_ls_remote_and_raises_on_error(tmp_path: Path) -> None:
    """probe_remote_branch_tips reads branch tips from a local bare remote via ls-remote."""
    work_repo = _init_repo_with_commits(tmp_path / "work", count=1)
    expected_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=work_repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    tips = probe_remote_branch_tips(str(work_repo))
    assert tips == {"main": expected_sha}

    with pytest.raises(GitCommandError):
        probe_remote_branch_tips(str(tmp_path / "missing-remote.git"))


def test_ephemeral_bare_clone_cleans_up_on_success_and_error(tmp_path: Path) -> None:
    """ephemeral_bare_clone deletes temp directory in finally on both normal and error exits."""
    work_repo = _init_repo_with_commits(tmp_path / "work", count=2)
    seen_dirs: list[Path] = []

    with ephemeral_bare_clone(str(work_repo)) as bare_dir:
        seen_dirs.append(bare_dir)
        assert bare_dir.is_dir()
        adapter = SubprocessGitAdapter(bare_dir)
        assert len(adapter.list_commits_for_ref("main")) == 2

    assert not seen_dirs[0].exists()

    def _enter_and_raise() -> None:
        with ephemeral_bare_clone(str(work_repo)) as bare_dir:
            seen_dirs.append(bare_dir)
            assert bare_dir.is_dir()
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        _enter_and_raise()

    assert not seen_dirs[1].exists()


def test_ephemeral_bare_clone_falls_back_from_partial_clone(tmp_path: Path) -> None:
    """ephemeral_bare_clone retries plain git clone --bare when --filter is rejected."""
    work_repo = _init_repo_with_commits(tmp_path / "work", count=1)
    calls: list[list[str]] = []
    real_run = subprocess.run

    def _reject_filter(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        calls.append(list(cmd))
        if "--filter=blob:limit=256k" in cmd:
            return subprocess.CompletedProcess(cmd, 128, "", "filter not supported")
        return real_run(cmd, **kwargs)

    with (
        patch(
            "atl.git_history.infrastructure.remote_git.subprocess.run",
            side_effect=_reject_filter,
        ),
        ephemeral_bare_clone(str(work_repo)) as bare_dir,
    ):
        assert bare_dir.is_dir()
        assert len(calls) == 2
        assert "--filter=blob:limit=256k" in calls[0]
        assert "--filter=blob:limit=256k" not in calls[1]
        assert "--" in calls[1]

    assert not bare_dir.exists()
