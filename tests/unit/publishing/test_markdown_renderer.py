"""Unit tests for `atl.publishing.domain.markdown_renderer`."""

from atl.contracts.ast_types import ClassInfo, ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import CommitRecord
from atl.publishing.domain.markdown_renderer import (
    render_commit_dossier,
    render_history_index,
    render_latest_atlas,
    render_master_readme,
    render_strategic_overview,
)


def _fixtures() -> tuple[CommitRecord, RepoSnapshot, tuple[SymbolDelta, ...]]:
    """Build reusable commit, snapshot, and delta fixtures."""
    commit = CommitRecord(
        sha="1" * 40,
        short_sha="1111111",
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Dev",
        subject="feat: initial",
        body="",
        refs=("ADR-0001",),
        changed_files=(),
    )
    mod = ModuleSnapshot(
        module="acme.orders.domain",
        path="src/acme/orders/domain.py",
        context="orders",
        layer="domain",
        classes=(ClassInfo(name="Order"),),
    )
    snap = RepoSnapshot(rev="1" * 40, commit_sha="1" * 40, modules=(mod,))
    deltas = (
        SymbolDelta(
            module="acme.orders.domain",
            symbol="Order",
            kind="class",
            change="added",
            summary="Order entity.",
        ),
    )
    return commit, snap, deltas


def test_markdown_renderers_are_repo_agnostic_and_complete() -> None:
    """Verify all five dossier renderers substitute repo_name and src_root cleanly."""
    commit, snap, deltas = _fixtures()

    dossier = render_commit_dossier(
        commit, snap, deltas, repo_name="Acme", src_root="src", root_pkg="acme"
    )
    assert "Acme" in dossier
    assert "1111111" in dossier
    assert "Order" in dossier
    assert "```mermaid" in dossier

    index = render_history_index((commit,), ("20260101_000000_1111111.md",), repo_name="Acme")
    assert "Acme" in index
    assert "20260101_000000_1111111.md" in index

    latest = render_latest_atlas(snap, repo_name="Acme", src_root="src", root_pkg="acme")
    assert "Acme" in latest
    assert "acme.orders.domain" in latest

    overview = render_strategic_overview(
        snap, (commit,), repo_name="Acme", src_root="src", root_pkg="acme"
    )
    assert "Acme" in overview
    assert "xychart-beta" in overview

    readme = render_master_readme(repo_name="Acme", src_root="src", commit_count=1, module_count=1)
    assert "Acme" in readme
    assert "atlas.html" in readme
