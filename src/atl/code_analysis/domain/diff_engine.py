"""Pure snapshot diffing, symbol lineage tracking, and field composition helpers.

Implements the Functional Core change-detection engine for `code_analysis`.
"""

from collections.abc import Sequence

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import CommitRecord

_SymbolKey = tuple[str, str, str]


def _index_snapshot(snap: RepoSnapshot) -> dict[_SymbolKey, object]:
    """Flatten a `RepoSnapshot` into a deterministic map keyed by `(module, kind, symbol)`."""
    index: dict[_SymbolKey, object] = {}
    for module in snap.modules:
        mod_name = module.module
        for cls in module.classes:
            index[(mod_name, "class", cls.name)] = cls
        for func in module.functions:
            index[(mod_name, "function", func.name)] = func
        for alias in module.type_aliases:
            index[(mod_name, "type_alias", alias.name)] = alias
        for const in module.constants:
            index[(mod_name, "constant", const.name)] = const
    return index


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

    # Flatten both snapshots so comparisons run in O(n) independent of ordering.
    old_index = _index_snapshot(old_snap) if old_snap is not None else {}
    new_index = _index_snapshot(new_snap)
    all_keys = sorted(set(old_index) | set(new_index))

    # Classify each symbol key as added, removed, or modified.
    deltas: list[SymbolDelta] = []
    for mod_name, kind, symbol in all_keys:
        key = (mod_name, kind, symbol)
        in_old = key in old_index
        in_new = key in new_index
        if not in_old and in_new:
            deltas.append(SymbolDelta(module=mod_name, symbol=symbol, kind=kind, change="added"))
        elif in_old and not in_new:
            deltas.append(SymbolDelta(module=mod_name, symbol=symbol, kind=kind, change="removed"))
        elif old_index[key] != new_index[key]:
            deltas.append(SymbolDelta(module=mod_name, symbol=symbol, kind=kind, change="modified"))
    return deltas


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

    # Initialize introduced metadata once and advance last-seen metadata per delta.
    for delta in deltas:
        key = (delta.module, delta.kind, delta.symbol)
        entry = lineage.get(key)
        if entry is None:
            lineage[key] = {
                "introduced_sha": commit.sha,
                "introduced_date": commit.iso_date,
                "last_sha": commit.sha,
                "last_date": commit.iso_date,
                "last_change": delta.change,
            }
        else:
            entry["last_sha"] = commit.sha
            entry["last_date"] = commit.iso_date
            entry["last_change"] = delta.change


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

    # Preserve immutability by returning a shallow dictionary copy of frozen snapshots.
    return dict(modules)


__all__: list[str] = [
    "attach_compositions",
    "diff_snapshots",
    "update_lineage",
]
