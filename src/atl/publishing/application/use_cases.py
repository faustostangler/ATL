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
from atl.publishing.domain.html_escaping import (
    assemble_atlas_document,
    assemble_server_shell_document,
)
from atl.publishing.domain.markdown_renderer import (
    render_commit_dossier,
    render_history_index,
    render_latest_atlas,
    render_master_readme,
    render_strategic_overview,
)


class PublishCockpitUseCase:
    """Assemble and write a self-contained offline `atlas.html` Cockpit."""

    def __init__(self, asset_loader: AssetLoaderPort, writer: OutputWriterPort) -> None:
        """Bind asset loader and output writer ports."""
        self._asset_loader = asset_loader
        self._writer = writer

    def execute(self, payload: dict[str, Any], out_path: Path) -> Path:
        """Assemble offline HTML from bundled assets and `payload`, then write it."""
        document = assemble_atlas_document(
            payload=payload,
            template=self._asset_loader.load_template(),
            css=self._asset_loader.load_css(),
            vendor_js=self._asset_loader.load_vendor_js(),
            js=self._asset_loader.load_js(),
        )
        return self._writer.write_text(out_path, document)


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
        written: dict[str, Path] = {}
        dossier_names: list[str] = []

        # Write one dated Markdown dossier per commit.
        for commit, snapshot, deltas in zip(commits, snapshots, deltas_list, strict=True):
            filename = f"{commit.file_ts}_{commit.short_sha}.md"
            dossier_names.append(filename)
            dossier_path = out_dir / "history" / filename
            content = render_commit_dossier(
                commit,
                snapshot,
                deltas,
                repo_name=repo_name,
                src_root=src_root,
                root_pkg=root_pkg,
                zone_policy=zone_policy,
            )
            written[f"dossier:{commit.short_sha}"] = self._writer.write_text(dossier_path, content)

        # Write history index, latest atlas, strategic overview, and master README.
        latest_snapshot = snapshots[-1] if snapshots else RepoSnapshot(rev="EMPTY", commit_sha="")
        written["history_index"] = self._writer.write_text(
            out_dir / "history" / "INDEX.md",
            render_history_index(commits, dossier_names, repo_name=repo_name),
        )
        written["latest_atlas"] = self._writer.write_text(
            out_dir / "LATEST_ATLAS.md",
            render_latest_atlas(
                latest_snapshot,
                repo_name=repo_name,
                src_root=src_root,
                root_pkg=root_pkg,
                zone_policy=zone_policy,
            ),
        )
        written["strategic_overview"] = self._writer.write_text(
            out_dir / "STRATEGIC_OVERVIEW.md",
            render_strategic_overview(
                latest_snapshot,
                commits,
                repo_name=repo_name,
                src_root=src_root,
                root_pkg=root_pkg,
                zone_policy=zone_policy,
            ),
        )
        written["readme"] = self._writer.write_text(
            out_dir / "README.md",
            render_master_readme(
                repo_name=repo_name,
                src_root=src_root,
                commit_count=len(commits),
                module_count=len(latest_snapshot.modules),
            ),
        )
        return written


class RenderServerShellUseCase:
    """Render the lightweight Workspace Server HTML shell linking `/assets/*`."""

    def __init__(self, asset_loader: AssetLoaderPort) -> None:
        """Bind asset loader port."""
        self._asset_loader = asset_loader

    def execute(
        self,
        *,
        title: str,
        brand_mark: str,
        initial_payload: dict[str, Any] | None = None,
        default_repo: str = "",
    ) -> str:
        """Assemble and return the Server Shell HTML document."""
        return assemble_server_shell_document(
            self._asset_loader.load_template(),
            title=title,
            brand_mark=brand_mark,
            initial_payload=initial_payload,
            default_repo=default_repo,
        )


__all__: list[str] = [
    "PublishCockpitUseCase",
    "PublishDossiersUseCase",
    "RenderServerShellUseCase",
]
