"""Application use cases for the Atlas Synthesis bounded context.

Orchestrates memoized single-read source lookup, payload synthesis, and optional
JSON persistence behind abstract ports.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.application.ports import AtlasPayloadStorePort, SourceReaderPort
from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import BranchRecord, CommitRecord


class SynthesizeAtlasUseCase:
    """Synthesize a `schema_version: "1.1"` Atlas payload with memoized file reads."""

    def __init__(
        self,
        source_reader: SourceReaderPort,
        store: AtlasPayloadStorePort | None = None,
    ) -> None:
        """Bind source reader and optional payload persistence adapter."""
        self._source_reader = source_reader
        self._store = store

    def execute(
        self,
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
        generated_at: str | None = None,
        out_path: Path | None = None,
    ) -> dict[str, Any]:
        """Synthesize payload reading each `(rev, repo_path)` at most once."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("SynthesizeAtlasUseCase.execute is not implemented yet.")


__all__: list[str] = ["SynthesizeAtlasUseCase"]
