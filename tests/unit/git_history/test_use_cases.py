"""Unit tests for `atl.git_history.application.use_cases`."""

from atl.contracts.git_types import CommitRecord
from atl.git_history.application.use_cases import CollectBranchGraphUseCase
from tests.unit.git_history.in_memory_adapter import InMemoryGitRepositoryAdapter


def _commit(sha: str, iso_date: str, parents: tuple[str, ...] = ()) -> CommitRecord:
    """Build a test CommitRecord helper."""
    return CommitRecord(
        sha=sha,
        short_sha=sha[:7],
        parent=parents[0] if parents else None,
        parents=parents,
        iso_date=iso_date,
        file_ts=1798718400,
        author="Author",
        subject=f"msg {sha[:7]}",
        body="",
        refs=(),
        changed_files=(),
    )


def test_collect_branch_graph_deduplicates_and_marks_default_current() -> None:
    """Verify CollectBranchGraphUseCase deduplicates shared commits across branches."""
    root = _commit("1111111", "2026-01-01T00:00:00Z")
    main_tip = _commit("2222222", "2026-01-02T00:00:00Z", ("1111111",))
    feat_tip = _commit("3333333", "2026-01-03T00:00:00Z", ("1111111",))
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={
            "main": (root, main_tip),
            "feature/a": (root, feat_tip),
        },
        current_branch="feature/a",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=True,
    )

    assert [c.sha for c in commits] == ["1111111", "2222222", "3333333"]
    assert len(branches) == 2
    assert branches[0].name == "main"
    assert branches[0].is_default is True
    assert branches[0].is_current is False
    assert branches[1].name == "feature/a"
    assert branches[1].is_default is False
    assert branches[1].is_current is True
    assert branches[1].commit_shas == ("1111111", "3333333")


def test_collect_branch_graph_single_branch_mode() -> None:
    """Verify all_branches=False walks only default_target."""
    root = _commit("1111111", "2026-01-01T00:00:00Z")
    main_tip = _commit("2222222", "2026-01-02T00:00:00Z", ("1111111",))
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (root, main_tip)},
        current_branch="main",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=False,
    )

    assert [c.sha for c in commits] == ["1111111", "2222222"]
    assert len(branches) == 1
    assert branches[0].is_default is True
    assert branches[0].is_current is True
    assert branches[0].tip_sha == "2222222"
    assert branches[0].full_tip_sha == "2222222"
