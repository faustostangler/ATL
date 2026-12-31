"""Application use cases for the Code Analysis bounded context.

Orchestrates revision file enumeration and extension-routed language extraction
to construct immutable `RepoSnapshot` objects.
"""

from collections.abc import Sequence

from atl.code_analysis.application.ports import LanguageExtractorPort, RevisionFileSourcePort
from atl.contracts.ast_types import RepoSnapshot
from atl.contracts.atlas_types import ZonePolicy


class BuildRepoSnapshotUseCase:
    """Build an immutable `RepoSnapshot` for a revision using registered extractors.

    Attributes:
        _file_source: Revision file reader satisfying `RevisionFileSourcePort`.
        _extractors: Ordered sequence of language extractor ports.
        _zone_policy: Optional zone classification policy override.
    """

    def __init__(
        self,
        file_source: RevisionFileSourcePort,
        extractors: Sequence[LanguageExtractorPort],
        zone_policy: ZonePolicy | None = None,
    ) -> None:
        """Bind file source, extractors, and optional zone policy."""
        self._file_source = file_source
        self._extractors = tuple(extractors)
        self._zone_policy = zone_policy

    def execute(
        self,
        rev: str,
        src_root: str,
        tests_root: str,
        root_pkg: str,
        docs_root: str = "docs",
    ) -> RepoSnapshot:
        """Enumerate files at `rev`, route to extractors, and build `RepoSnapshot`.

        Args:
            rev: Revision label or commit SHA to inspect.
            src_root: Repository-relative source root directory.
            tests_root: Repository-relative tests root directory.
            root_pkg: Root package identifier passed to extractors.
            docs_root: Repository-relative documentation root directory.

        Returns:
            Immutable `RepoSnapshot` containing parsed modules and test modules.
        """

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("BuildRepoSnapshotUseCase.execute is not implemented yet.")


__all__: list[str] = ["BuildRepoSnapshotUseCase"]
