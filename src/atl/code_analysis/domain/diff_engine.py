"""Pure snapshot diffing, symbol lineage tracking, and field composition helpers.

Implements the Functional Core change-detection engine for `code_analysis`.
"""

from collections.abc import Sequence

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import CommitRecord


def diff_snapshots(
    old_snap: RepoSnapshot | None,
    new_snap: RepoSnapshot,
) -> list[SymbolDelta]:
    """Compute deterministic symbol-level deltas between two repository snapshots.

    When `old_snap` is `None`, every symbol in `new_snap` emits an `"added"` delta.

    Args:
        old_snap: Previous repository snapshot, or `None` for initial commit.
        new_snap: Current repository snapshot.

    Returns:
        Deterministically ordered list of `SymbolDelta` entries.
    """

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("diff_snapshots is not implemented yet.")


def update_lineage(
    lineage: dict[tuple[str, str, str], dict[str, str]],
    commit: CommitRecord,
    deltas: Sequence[SymbolDelta],
) -> None:
    """Update symbol lineage metadata in place from a commit and its deltas.

    Records `introduced_sha`, `introduced_date` on first sighting and advances
    `last_sha`, `last_date`, and `last_change` on every delta.

    Args:
        lineage: Mutable map keyed by `(module, kind, symbol)`.
        commit: Commit record associated with the deltas.
        deltas: Symbol deltas introduced by `commit`.
    """

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("update_lineage is not implemented yet.")


def attach_compositions(
    modules: dict[str, ModuleSnapshot],
) -> dict[str, ModuleSnapshot]:
    """Return a copy of `modules` preserving immutability after composition analysis.

    Inspects class field type annotations across `modules` without mutating any
    frozen `ModuleSnapshot` instance in place.

    Args:
        modules: Mapping of dotted module name to `ModuleSnapshot`.

    Returns:
        New mapping of dotted module name to `ModuleSnapshot`.
    """

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("attach_compositions is not implemented yet.")


__all__: list[str] = [
    "attach_compositions",
    "diff_snapshots",
    "update_lineage",
]
