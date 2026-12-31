"""Pure snapshot diffing, symbol lineage tracking, and field composition helpers.

Implements the Functional Core change-detection engine for `code_analysis`.
"""

import re
from collections.abc import Sequence
from dataclasses import replace

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import CommitRecord

_SymbolKey = tuple[str, str, str]
_TYPE_TOKEN_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")


def _index_snapshot(snap: RepoSnapshot) -> dict[_SymbolKey, tuple[object, str, str]]:
    """Flatten a `RepoSnapshot` into `(module, kind, symbol) -> (obj, detail, summary)`."""
    index: dict[_SymbolKey, tuple[object, str, str]] = {}
    for module in snap.modules:
        mod_name = module.module
        if not module.is_populated:
            index[(mod_name, "module", mod_name)] = (module, module.path, module.doc.summary)
            continue

        for cls in module.classes:
            bases_detail = f"({', '.join(cls.bases)})" if cls.bases else ""
            index[(mod_name, "class", cls.name)] = (cls, bases_detail, cls.doc.summary)
            for field in cls.fields:
                field_sym = f"{cls.name}.{field.name}"
                index[(mod_name, "field", field_sym)] = (
                    field,
                    field.type_annotation,
                    field.description,
                )
            for method in cls.methods:
                method_sym = f"{cls.name}.{method.name}"
                index[(mod_name, "method", method_sym)] = (
                    method,
                    method.signature,
                    method.doc.summary,
                )

        for func in module.functions:
            index[(mod_name, "function", func.name)] = (func, func.signature, func.doc.summary)
        for alias in module.type_aliases:
            index[(mod_name, "type_alias", alias.name)] = (alias, alias.value, alias.doc.summary)
        for const in module.constants:
            detail = const.type_annotation or const.value
            index[(mod_name, "constant", const.name)] = (const, detail, const.doc.summary)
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

    # Classify each symbol key as added, removed, or modified with detail/summary.
    deltas: list[SymbolDelta] = []
    for mod_name, kind, symbol in all_keys:
        key = (mod_name, kind, symbol)
        old_entry = old_index.get(key)
        new_entry = new_index.get(key)
        if old_entry is None and new_entry is not None:
            _, detail, summary = new_entry
            deltas.append(
                SymbolDelta(
                    module=mod_name,
                    symbol=symbol,
                    kind=kind,
                    change="added",
                    detail=detail,
                    summary=summary,
                )
            )
        elif old_entry is not None and new_entry is None:
            _, detail, summary = old_entry
            deltas.append(
                SymbolDelta(
                    module=mod_name,
                    symbol=symbol,
                    kind=kind,
                    change="removed",
                    detail=detail,
                    summary=summary,
                )
            )
        elif old_entry is not None and new_entry is not None and old_entry[0] != new_entry[0]:
            _, detail, summary = new_entry
            deltas.append(
                SymbolDelta(
                    module=mod_name,
                    symbol=symbol,
                    kind=kind,
                    change="modified",
                    detail=detail,
                    summary=summary,
                )
            )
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
    """Resolve cross-module class compositions from field type annotations.

    Returns new frozen `ModuleSnapshot` and `ClassInfo` instances with populated
    `compositions: tuple[tuple[str, str], ...]` entries mapping
    `(field_name, f"{target_module}.{target_class}")` without mutating input.

    Args:
        modules: Mapping of dotted module name to `ModuleSnapshot`.

    Returns:
        New mapping of dotted module name to enriched `ModuleSnapshot`.
    """

    # Index all known class names to their declaring module name deterministically.
    class_index: dict[str, str] = {}
    for mod_name in sorted(modules):
        for cls in modules[mod_name].classes:
            class_index.setdefault(cls.name, mod_name)

    # Resolve field annotation tokens against known classes across modules.
    resolved: dict[str, ModuleSnapshot] = {}
    for mod_name, module in modules.items():
        updated_classes = []
        for cls in module.classes:
            comps: list[tuple[str, str]] = []
            seen: set[tuple[str, str]] = set()
            for field in cls.fields:
                for token in _TYPE_TOKEN_RE.findall(field.type_annotation):
                    target_mod = class_index.get(token)
                    if target_mod is None or (target_mod == mod_name and token == cls.name):
                        continue
                    pair = (field.name, f"{target_mod}.{token}")
                    if pair not in seen:
                        seen.add(pair)
                        comps.append(pair)
            updated_classes.append(replace(cls, compositions=tuple(comps)))
        resolved[mod_name] = replace(module, classes=tuple(updated_classes))
    return resolved


__all__: list[str] = [
    "attach_compositions",
    "diff_snapshots",
    "update_lineage",
]
