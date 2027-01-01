"""Integration tests for merge-aware and rename-aware churn file parsing in SubprocessGitAdapter."""

from __future__ import annotations

import subprocess
from pathlib import Path

from atl.contracts.git_types import FileChange
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter


def _git(repo: Path, *args: str) -> str:
    """Run git inside a temporary repository and return stripped stdout."""
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    """Initialize a temporary git repository on branch main."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def test_root_commit_reports_added_status(tmp_path: Path) -> None:
    """Root commit returns A status for initially added files."""
    repo = _init_repo(tmp_path)
    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-m", "feat: root")
    root_sha = _git(repo, "rev-parse", "HEAD")

    adapter = SubprocessGitAdapter(repo)
    commits = {c.sha: c for c in adapter.list_commits_for_ref("main")}

    assert commits[root_sha].changed_files == (FileChange(status="A", repo_path="app.py"),)


def test_clean_no_ff_merge_reports_empty_changed_files(tmp_path: Path) -> None:
    """Clean --no-ff merge emits empty changed_files under --cc."""
    repo = _init_repo(tmp_path)
    (repo / "base.py").write_text("BASE = 1\n", encoding="utf-8")
    _git(repo, "add", "base.py")
    _git(repo, "commit", "-m", "feat: base")

    _git(repo, "checkout", "-b", "feat")
    (repo / "feat.py").write_text("FEAT = 1\n", encoding="utf-8")
    _git(repo, "add", "feat.py")
    _git(repo, "commit", "-m", "feat: branch file")

    _git(repo, "checkout", "main")
    (repo / "main_only.py").write_text("MAIN = 1\n", encoding="utf-8")
    _git(repo, "add", "main_only.py")
    _git(repo, "commit", "-m", "feat: main file")

    _git(repo, "merge", "--no-ff", "feat", "-m", "merge: clean feat")
    merge_sha = _git(repo, "rev-parse", "HEAD")

    adapter = SubprocessGitAdapter(repo)
    commits = {c.sha: c for c in adapter.list_commits_for_ref("main")}

    assert len(commits[merge_sha].parents) == 2
    assert commits[merge_sha].changed_files == ()


def test_conflict_resolution_no_ff_merge_reports_mm_on_resolved_file_only(
    tmp_path: Path,
) -> None:
    """Conflict-resolution --no-ff merge emits MM status only for the resolved file."""
    repo = _init_repo(tmp_path)
    (repo / "shared.py").write_text("VALUE = 0\n", encoding="utf-8")
    (repo / "untouched.py").write_text("KEEP = True\n", encoding="utf-8")
    _git(repo, "add", "shared.py", "untouched.py")
    _git(repo, "commit", "-m", "feat: root")

    _git(repo, "checkout", "-b", "feat")
    (repo / "shared.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "feat_extra.py").write_text("EXTRA = 1\n", encoding="utf-8")
    _git(repo, "add", "shared.py", "feat_extra.py")
    _git(repo, "commit", "-m", "feat: change shared to 1")

    _git(repo, "checkout", "main")
    (repo / "shared.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(repo, "add", "shared.py")
    _git(repo, "commit", "-m", "feat: change shared to 2")

    merge_proc = subprocess.run(
        ["git", "merge", "--no-ff", "feat"],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert merge_proc.returncode != 0

    (repo / "shared.py").write_text("VALUE = 3\n", encoding="utf-8")
    _git(repo, "add", "shared.py")
    _git(repo, "commit", "-m", "merge: resolve conflict in shared.py")
    merge_sha = _git(repo, "rev-parse", "HEAD")

    adapter = SubprocessGitAdapter(repo)
    commits = {c.sha: c for c in adapter.list_commits_for_ref("main")}

    assert len(commits[merge_sha].parents) == 2
    assert commits[merge_sha].changed_files == (FileChange(status="MM", repo_path="shared.py"),)


def test_git_mv_rename_reports_r100_with_previous_path(tmp_path: Path) -> None:
    """git mv rename reports R100 with previous_path and new repo_path."""
    repo = _init_repo(tmp_path)
    (repo / "old.py").write_text("def hello() -> str:\n    return 'hi'\n", encoding="utf-8")
    _git(repo, "add", "old.py")
    _git(repo, "commit", "-m", "feat: add old.py")

    _git(repo, "mv", "old.py", "new.py")
    _git(repo, "commit", "-m", "refactor: rename old.py to new.py")
    rename_sha = _git(repo, "rev-parse", "HEAD")

    adapter = SubprocessGitAdapter(repo)
    commits = {c.sha: c for c in adapter.list_commits_for_ref("main")}

    assert commits[rename_sha].changed_files == (
        FileChange(status="R100", repo_path="new.py", previous_path="old.py"),
    )
