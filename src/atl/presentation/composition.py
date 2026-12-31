"""Composition Root and repository layout detection for ATL.

Wires all four independent Hexagonal bounded contexts (`git_history`,
`code_analysis`, `atlas_synthesis`, `publishing`) together without introducing
cross-context imports inside bounded contexts.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from atl.contracts.atlas_types import AtlasStats


@dataclass(frozen=True, slots=True)
class RepoLayout:
    """Detected repository layout metadata consumed by `AtlasOrchestrator`."""

    repo_root: Path
    repo_name: str
    brand_mark: str
    src_root: str
    root_pkg: str
    tests_root: str


def detect_repo_layout(repo_root: Path) -> RepoLayout:
    """Detect repository name, brand mark, source root, package, and tests root."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("detect_repo_layout is not implemented yet.")


class AtlasOrchestrator:
    """Composition Root orchestrating the end-to-end ATL pipeline."""

    def __init__(self, repo_root: Path | None = None) -> None:
        """Bind orchestrator to target repository root (defaults to cwd)."""
        self._repo_root = (repo_root or Path.cwd()).resolve()

    def run_sync(
        self,
        *,
        out_dir: Path,
        target: str = "main",
        all_branches: bool = True,
        base: str | None = None,
        include_worktree: bool = False,
        markdown: bool = False,
        clean: bool = False,
    ) -> AtlasStats:
        """Collect git history, analyze snapshots, synthesize JSON, and publish Cockpit."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.run_sync is not implemented yet.")

    def run_diff_bundle(
        self,
        *,
        out_dir: Path,
        base: str,
        target: str = "HEAD",
        markdown: bool = False,
    ) -> AtlasStats:
        """Publish a diff-scoped Atlas bundle comparing `base` against `target`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.run_diff_bundle is not implemented yet.")

    def run_watch(
        self,
        *,
        out_dir: Path,
        interval_seconds: float = 2.0,
        target: str = "main",
        all_branches: bool = True,
        markdown: bool = False,
    ) -> None:
        """Poll working tree and regenerate the Atlas when changes are detected."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.run_watch is not implemented yet.")

    def run_serve(
        self,
        *,
        out_dir: Path,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        """Serve generated `atlas.html` over loopback HTTP."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.run_serve is not implemented yet.")

    def install_hook(self, *, command: str = "atl sync") -> Path:
        """Install the idempotent git post-commit hook inside the target repository."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.install_hook is not implemented yet.")

    def inspect_repo(self, repo_root: Path) -> dict[str, Any]:
        """Return diagnostic metadata describing repository layout and git status."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("AtlasOrchestrator.inspect_repo is not implemented yet.")


__all__: list[str] = ["AtlasOrchestrator", "RepoLayout", "detect_repo_layout"]
