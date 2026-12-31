"""Shared Port Contract tests for `GitRepositoryPort` adapters.

Executes identical behavioral assertions against both
`InMemoryGitRepositoryAdapter` and `SubprocessGitAdapter` backed by a real
temporary multi-branch git repository with a `--no-ff` merge commit.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from atl.contracts.git_types import WORKTREE_REV, CommitRecord, FileChange
from atl.git_history.application.ports import GitRepositoryPort
from atl.git_history.domain.errors import InvalidRevisionError, RepositoryNotFoundError
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter
from tests.unit.git_history.in_memory_adapter import InMemoryGitRepositoryAdapter


@dataclass(frozen=True)
class RepoFixture:
    """Shared expected metadata for both contract adapters."""

    adapter: GitRepositoryPort
    root_sha: str
    feat_sha: str
    merge_sha: str


def _git(repo: Path, *args: str) -> str:
    """Run git inside temporary repo returning stripped stdout."""
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.stdout.strip()


def _build_real_repo_fixture(tmp_path: Path) -> RepoFixture:
    """Create a real multi-branch git repository containing a --no-ff merge commit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")

    # Create initial root commit on main.
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "src/app.py")
    _git(repo, "commit", "-m", "feat: initial root (ADR-0001)")
    root_sha = _git(repo, "rev-parse", "HEAD")

    # Create feature branch commit.
    _git(repo, "checkout", "-b", "feature/merge-test")
    (repo / "src" / "feature.py").write_text("FEAT = True\n", encoding="utf-8")
    _git(repo, "add", "src/feature.py")
    _git(repo, "commit", "-m", "feat: add feature (SPEC-0002)")
    feat_sha = _git(repo, "rev-parse", "HEAD")

    # Merge feature back into main preserving double parent via --no-ff.
    _git(repo, "checkout", "main")
    _git(repo, "merge", "--no-ff", "feature/merge-test", "-m", "merge: feature branch")
    merge_sha = _git(repo, "rev-parse", "HEAD")

    # Add an uncommitted file in WORKTREE for live reads and dirty-flag checks.
    (repo / "notes.txt").write_text("live worktree content\n", encoding="utf-8")

    return RepoFixture(
        adapter=SubprocessGitAdapter(repo),
        root_sha=root_sha,
        feat_sha=feat_sha,
        merge_sha=merge_sha,
    )


def _build_in_memory_fixture() -> RepoFixture:
    """Create equivalent in-memory repository state matching the real temp repo."""
    root_sha = "1" * 40
    feat_sha = "2" * 40
    merge_sha = "3" * 40

    root = CommitRecord(
        sha=root_sha,
        short_sha=root_sha[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1767225600,
        author="Test User",
        subject="feat: initial root (ADR-0001)",
        body="",
        refs=("ADR-0001",),
        changed_files=(FileChange(status="A", repo_path="src/app.py"),),
    )
    feat = CommitRecord(
        sha=feat_sha,
        short_sha=feat_sha[:7],
        parent=root_sha,
        parents=(root_sha,),
        iso_date="2026-01-02T00:00:00Z",
        file_ts=1767312000,
        author="Test User",
        subject="feat: add feature (SPEC-0002)",
        body="",
        refs=("SPEC-0002",),
        changed_files=(FileChange(status="A", repo_path="src/feature.py"),),
    )
    merge = CommitRecord(
        sha=merge_sha,
        short_sha=merge_sha[:7],
        parent=root_sha,
        parents=(root_sha, feat_sha),
        iso_date="2026-01-03T00:00:00Z",
        file_ts=1767398400,
        author="Test User",
        subject="merge: feature branch",
        body="",
        refs=(),
        changed_files=(),
    )

    files_by_rev = {
        root_sha: {"src/app.py": "VALUE = 1\n"},
        feat_sha: {"src/app.py": "VALUE = 1\n", "src/feature.py": "FEAT = True\n"},
        merge_sha: {"src/app.py": "VALUE = 1\n", "src/feature.py": "FEAT = True\n"},
        WORKTREE_REV: {
            "src/app.py": "VALUE = 1\n",
            "src/feature.py": "FEAT = True\n",
            "notes.txt": "live worktree content\n",
        },
    }

    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={
            "main": (root, feat, merge),
            "feature/merge-test": (root, feat),
        },
        current_branch="main",
        files_by_rev=files_by_rev,
        head_sha=merge_sha,
        is_dirty=True,
    )
    return RepoFixture(
        adapter=adapter,
        root_sha=root_sha,
        feat_sha=feat_sha,
        merge_sha=merge_sha,
    )


@pytest.fixture(params=["in_memory", "subprocess"])
def repo_fixture(request: pytest.FixtureRequest, tmp_path: Path) -> RepoFixture:
    """Provide both InMemory and Subprocess GitRepositoryPort fixtures."""
    if request.param == "in_memory":
        return _build_in_memory_fixture()
    return _build_real_repo_fixture(tmp_path)


def test_branch_and_head_inspection_contract(repo_fixture: RepoFixture) -> None:
    """Verify branch enumeration, current branch, ref resolution, and HEAD status."""
    adapter = repo_fixture.adapter

    assert adapter.list_local_branches() == ("feature/merge-test", "main")
    assert adapter.get_current_branch() == "main"
    assert adapter.resolve_ref("HEAD") == repo_fixture.merge_sha
    assert adapter.resolve_ref("main") == repo_fixture.merge_sha
    assert adapter.resolve_ref("feature/merge-test") == repo_fixture.feat_sha

    short_head, is_dirty = adapter.get_head_info()
    assert short_head == repo_fixture.merge_sha[:7]
    assert is_dirty is True

    with pytest.raises(InvalidRevisionError, match="no-such-ref"):
        adapter.resolve_ref("no-such-ref")


def test_commit_listing_preserves_merge_parents_and_cache(repo_fixture: RepoFixture) -> None:
    """Verify --no-ff merge commits expose two parents and share cache entries."""
    adapter = repo_fixture.adapter
    cache: dict[str, CommitRecord] = {}

    main_commits = adapter.list_commits_for_ref("main", commit_cache=cache)
    feat_commits = adapter.list_commits_for_ref("feature/merge-test", commit_cache=cache)

    by_sha = {c.sha: c for c in main_commits}
    assert repo_fixture.merge_sha in by_sha
    assert len(by_sha[repo_fixture.merge_sha].parents) == 2
    assert by_sha[repo_fixture.merge_sha].parents == (repo_fixture.root_sha, repo_fixture.feat_sha)
    assert by_sha[repo_fixture.root_sha].refs == ("ADR-0001",)
    assert {c.sha for c in feat_commits} == {repo_fixture.root_sha, repo_fixture.feat_sha}


def test_tree_listing_and_file_reads_contract(repo_fixture: RepoFixture) -> None:
    """Verify committed rev reads, WORKTREE reads, missing files, and traversal blocking."""
    adapter = repo_fixture.adapter

    assert adapter.list_tree_files(repo_fixture.root_sha, "src") == ("src/app.py",)
    assert adapter.list_tree_files(repo_fixture.merge_sha, "src") == (
        "src/app.py",
        "src/feature.py",
    )
    assert "notes.txt" in adapter.list_tree_files(WORKTREE_REV)
    assert adapter.read_file_at_rev(repo_fixture.root_sha, "src/app.py") == "VALUE = 1\n"
    assert adapter.read_file_at_rev(repo_fixture.root_sha, "missing.py") is None
    assert adapter.read_file_at_rev(WORKTREE_REV, "notes.txt") == "live worktree content\n"
    assert adapter.read_file_at_rev(WORKTREE_REV, "../outside.txt") is None


def test_subprocess_adapter_raises_for_non_repository(tmp_path: Path) -> None:
    """Verify SubprocessGitAdapter fails with RepositoryNotFoundError on non-git dirs."""
    non_repo = tmp_path / "plain_dir"
    non_repo.mkdir()
    adapter = SubprocessGitAdapter(non_repo)

    with pytest.raises(RepositoryNotFoundError):
        adapter.list_local_branches()

    missing = tmp_path / "does_not_exist"
    missing_adapter = SubprocessGitAdapter(missing)
    with pytest.raises(RepositoryNotFoundError):
        missing_adapter.get_head_info()
