"""Unit tests for persistent `git cat-file --batch` reader in `SubprocessGitAdapter`."""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from atl.contracts.git_types import WORKTREE_REV
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter


def _init_repo(repo_dir: Path) -> str:
    """Initialize a temporary git repo with two files and return HEAD SHA."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "alpha.py").write_text("ALPHA = 1\n", encoding="utf-8")
    (repo_dir / "beta.py").write_text("BETA = 'hello'\n", encoding="utf-8")
    (repo_dir / "empty.py").write_text("", encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo_dir, check=True)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: initial files"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_batch_reader_reads_blobs_missing_and_empty_with_single_process(tmp_path: Path) -> None:
    """Repeated reads reuse one persistent `git cat-file --batch` subprocess and close cleanly."""
    head = _init_repo(tmp_path / "repo")
    with SubprocessGitAdapter(tmp_path / "repo") as adapter:
        assert adapter.read_file_at_rev(head, "alpha.py") == "ALPHA = 1\n"
        first_proc = adapter._batch_proc
        assert first_proc is not None
        assert first_proc.poll() is None

        assert adapter.read_file_at_rev(head, "beta.py") == "BETA = 'hello'\n"
        assert adapter.read_file_at_rev(head, "empty.py") == ""
        assert adapter.read_file_at_rev(head, "does_not_exist.py") is None
        assert adapter._batch_proc is first_proc

        # WORKTREE reads bypass batch reader and read directly from disk.
        (tmp_path / "repo" / "alpha.py").write_text("ALPHA = 2\n", encoding="utf-8")
        assert adapter.read_file_at_rev(WORKTREE_REV, "alpha.py") == "ALPHA = 2\n"
        assert adapter.read_file_at_rev(head, "alpha.py") == "ALPHA = 1\n"

    # Exiting context closes the batch process idempotently.
    assert first_proc.poll() is not None
    assert adapter.__dict__["_batch_proc"] is None
    adapter.close()


def test_batch_reader_is_thread_safe(tmp_path: Path) -> None:
    """Concurrent calls to `read_file_at_rev` serialize safely without framing corruption."""
    head = _init_repo(tmp_path / "repo")
    targets = [("alpha.py", "ALPHA = 1\n"), ("beta.py", "BETA = 'hello'\n")] * 15
    with (
        SubprocessGitAdapter(tmp_path / "repo") as adapter,
        ThreadPoolExecutor(max_workers=6) as pool,
    ):
        results = list(pool.map(lambda item: adapter.read_file_at_rev(head, item[0]), targets))

    assert results == [expected for _, expected in targets]


def test_batch_reader_restarts_after_killed_process(tmp_path: Path) -> None:
    """Adapter transparently restarts `git cat-file --batch` after unexpected process exit."""
    head = _init_repo(tmp_path / "repo")
    with SubprocessGitAdapter(tmp_path / "repo") as adapter:
        assert adapter.read_file_at_rev(head, "alpha.py") == "ALPHA = 1\n"
        old_proc = adapter._batch_proc
        assert old_proc is not None
        old_proc.kill()
        old_proc.wait(timeout=2.0)

        assert adapter.read_file_at_rev(head, "beta.py") == "BETA = 'hello'\n"
        new_proc = adapter._batch_proc
        assert new_proc is not None
        assert new_proc is not old_proc
        assert new_proc.poll() is None


def test_batch_reader_falls_back_to_git_show_when_popen_fails(tmp_path: Path) -> None:
    """When `git cat-file --batch` cannot spawn, adapter falls back cleanly to `git show`."""
    head = _init_repo(tmp_path / "repo")
    real_popen = subprocess.Popen

    def _selective_popen(*args: object, **kwargs: object) -> object:
        cmd = args[0] if args else kwargs.get("args")
        if isinstance(cmd, list) and "cat-file" in cmd:
            raise OSError("cannot spawn batch reader")
        return real_popen(*args, **kwargs)  # type: ignore[call-overload]

    with (
        SubprocessGitAdapter(tmp_path / "repo") as adapter,
        patch(
            "atl.git_history.infrastructure.subprocess_git.subprocess.Popen",
            side_effect=_selective_popen,
        ),
    ):
        assert adapter.read_file_at_rev(head, "alpha.py") == "ALPHA = 1\n"
        assert adapter.read_file_at_rev(head, "missing.py") is None
