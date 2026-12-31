"""Pure temporal `schema_version: "1.1"` Atlas payload builder.

Transforms aligned commit records, snapshots, deltas, and branch descriptors
into the JSON-serializable Cockpit payload with strict sibling-branch isolation.
"""

from collections.abc import Callable, Sequence
from typing import Any

from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import BranchRecord, CommitRecord

SourceLookup = Callable[[str, str], str | None]


def build_atlas_payload(
    commits: Sequence[CommitRecord],
    snapshots: Sequence[RepoSnapshot],
    deltas_list: Sequence[Sequence[SymbolDelta]],
    external_lineage: dict[tuple[str, str, str], dict[str, str]] | None = None,
    *,
    branches: Sequence[BranchRecord] | None = None,
    default_branch: str | None = None,
    repo_name: str = "ATL",
    brand_mark: str | None = None,
    repo_root: str = "",
    root_pkg: str = "atl",
    zone_policy: ZonePolicy | None = None,
    source_lookup: SourceLookup | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build the complete `schema_version: "1.1"` temporal Atlas JSON payload."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_atlas_payload is not implemented yet.")


__all__: list[str] = ["SourceLookup", "build_atlas_payload"]
