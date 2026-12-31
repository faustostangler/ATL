"""Application use cases for the Publishing bounded context.

Orchestrates offline Cockpit assembly and Markdown/Mermaid dossier generation.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import ZonePolicy
from atl.contracts.git_types import CommitRecord
from atl.publishing.application.ports import AssetLoaderPort, OutputWriterPort


class PublishCockpitUseCase:
    """Assemble and write a self-contained offline `atlas.html` Cockpit."""

    def __init__(self, asset_loader: AssetLoaderPort, writer: OutputWriterPort) -> None:
        """Bind asset loader and output writer ports."""
        self._asset_loader = asset_loader
        self._writer = writer

    def execute(self, payload: dict[str, Any], out_path: Path) -> Path:
        """Assemble offline HTML from bundled assets and `payload`, then write it."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("PublishCockpitUseCase.execute is not implemented yet.")


class PublishDossiersUseCase:
    """Generate master README, strategic overview, latest atlas, and commit dossiers."""

    def __init__(self, writer: OutputWriterPort) -> None:
        """Bind output writer port."""
        self._writer = writer

    def execute(
        self,
        out_dir: Path,
        commits: Sequence[CommitRecord],
        snapshots: Sequence[RepoSnapshot],
        deltas_list: Sequence[Sequence[SymbolDelta]],
        *,
        repo_name: str = "ATL",
        src_root: str = "src",
        root_pkg: str = "atl",
        zone_policy: ZonePolicy | None = None,
    ) -> dict[str, Path]:
        """Write all Markdown dossier artifacts under `out_dir`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("PublishDossiersUseCase.execute is not implemented yet.")


__all__: list[str] = ["PublishCockpitUseCase", "PublishDossiersUseCase"]
