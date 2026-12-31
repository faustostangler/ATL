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


def test_collect_branch_graph_deduplicates_and_orders_branches() -> None:
    """Verify deduplication, branch ordering (default, current, name), and base passthrough."""
    root = _commit("1111111", "2026-01-01T00:00:00Z")
    main_tip = _commit("2222222", "2026-01-02T00:00:00Z", ("1111111",))
    feat_a_tip = _commit("3333333", "2026-01-03T00:00:00Z", ("1111111",))
    feat_b_tip = _commit("4444444", "2026-01-04T00:00:00Z", ("1111111",))
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={
            "main": (root, main_tip),
            "feature/b": (root, feat_b_tip),
            "feature/a": (root, feat_a_tip),
        },
        current_branch="feature/b",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=True,
        base="1111111",
    )

    assert [c.sha for c in commits] == ["2222222", "3333333", "4444444"]
    assert [(b.name, b.is_default, b.is_current) for b in branches] == [
        ("main", True, False),
        ("feature/b", False, True),
        ("feature/a", False, False),
    ]
    assert branches[0].tip_sha == "2222222"
    assert branches[0].full_tip_sha == "2222222"
    assert branches[1].commit_shas == ("4444444",)
    assert adapter.calls == [
        ("feature/a", "1111111"),
        ("feature/b", "1111111"),
        ("main", "1111111"),
    ]


def test_collect_branch_graph_single_branch_mode_and_base() -> None:
    """Verify all_branches=False walks only default_target and forwards base."""
    root = _commit("1111111", "2026-01-01T00:00:00Z")
    main_tip = _commit("2222222", "2026-01-02T00:00:00Z", ("1111111",))
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (root, main_tip)},
        current_branch="main",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=False,
        base="1111111",
    )

    assert [c.sha for c in commits] == ["2222222"]
    assert len(branches) == 1
    assert branches[0].name == "main"
    assert branches[0].is_default is True
    assert branches[0].is_current is True
    assert branches[0].tip_sha == "2222222"
    assert branches[0].full_tip_sha == "2222222"
    assert branches[0].commit_shas == ("2222222",)
    assert adapter.calls == [("main", "1111111")]


def test_collect_branch_graph_handles_empty_repository() -> None:
    """Verify empty branch sets return empty tuples without invalid BranchRecords."""
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": ()},
        current_branch="main",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=True,
    )
    assert commits == ()
    assert branches == ()

    single_commits, single_branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=False,
    )
    assert single_commits == ()
    assert single_branches == ()


def test_collect_branch_graph_skips_empty_branch_without_stopping() -> None:
    """Verify an empty branch is skipped while subsequent branches are still collected."""
    root = _commit("1111111", "2026-01-01T00:00:00Z")
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"alpha": (), "main": (root,)},
        current_branch="main",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=True,
    )
    assert [c.sha for c in commits] == ["1111111"]
    assert [b.name for b in branches] == ["main"]


def test_collect_branch_graph_default_arguments_resolve_current_branch() -> None:
    """Verify default execute() uses HEAD so current_branch becomes default over main."""
    main_commit = _commit("1111111", "2026-01-01T00:00:00Z")
    dev_commit = _commit("2222222", "2026-01-02T00:00:00Z")
    adapter = InMemoryGitRepositoryAdapter(
        commits_by_ref={"main": (main_commit,), "dev": (dev_commit,)},
        current_branch="dev",
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute()
    assert [c.sha for c in commits] == ["1111111", "2222222"]
    assert [(b.name, b.is_default, b.is_current) for b in branches] == [
        ("dev", True, True),
        ("main", False, False),
    ]
    assert adapter.calls == [("dev", None), ("main", None)]


def test_collect_branch_graph_all_branches_false_skips_branch_listing() -> None:
    """Verify all_branches=False does not call list_local_branches()."""

    class RecordingAdapter(InMemoryGitRepositoryAdapter):
        def __init__(self) -> None:
            super().__init__(
                commits_by_ref={"main": (_commit("1111111", "2026-01-01T00:00:00Z"),)},
                current_branch="main",
            )
            self.listed = False

        def list_local_branches(self) -> tuple[str, ...]:
            self.listed = True
            return super().list_local_branches()

    adapter = RecordingAdapter()
    commits, branches = CollectBranchGraphUseCase(adapter).execute(
        default_target="main",
        all_branches=False,
    )
    assert adapter.listed is False
    assert [c.sha for c in commits] == ["1111111"]
    assert [b.name for b in branches] == ["main"]


def test_collect_branch_graph_all_branches_empty_local_falls_back() -> None:
    """Verify all_branches=True with zero local branches falls back to default_target."""

    class FallbackAdapter(InMemoryGitRepositoryAdapter):
        def list_local_branches(self) -> tuple[str, ...]:
            return ()

    root = _commit("1111111", "2026-01-01T00:00:00Z")
    adapter = FallbackAdapter(
        commits_by_ref={"HEAD": (root,)},
        current_branch=None,
    )

    commits, branches = CollectBranchGraphUseCase(adapter).execute(all_branches=True)
    assert [c.sha for c in commits] == ["1111111"]
    assert [b.name for b in branches] == ["HEAD"]
