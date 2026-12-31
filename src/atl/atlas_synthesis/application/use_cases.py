"""Application use cases for the Atlas Synthesis bounded context.

Orchestrates memoized single-read source lookup, payload synthesis, and optional
JSON persistence behind abstract ports.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.application.ports import AtlasPayloadStorePort, SourceReaderPort
from atl.atlas_synthesis.domain.payload_builder import build_atlas_payload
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

        # Memoize source reads per (rev, repo_path) so every file is fetched once.
        cache: dict[tuple[str, str], str | None] = {}

        def _cached_lookup(rev: str, repo_path: str) -> str | None:
            key = (rev, repo_path)
            if key not in cache:
                cache[key] = self._source_reader.read_file_at_rev(rev, repo_path)
            return cache[key]

        payload = build_atlas_payload(
            commits,
            snapshots,
            deltas_list,
            external_lineage,
            branches=branches,
            default_branch=default_branch,
            repo_name=repo_name,
            brand_mark=brand_mark,
            repo_root=repo_root,
            root_pkg=root_pkg,
            zone_policy=zone_policy,
            source_lookup=_cached_lookup,
            generated_at=generated_at,
        )

        # Persist payload only when both persistence adapter and target path exist.
        if self._store is not None and out_path is not None:
            self._store.write_payload(payload, out_path)

        return payload


__all__: list[str] = ["SynthesizeAtlasUseCase"]
