"""Application use cases for the Code Analysis bounded context.

Orchestrates revision file enumeration and extension-routed language extraction
to construct immutable `RepoSnapshot` objects.
"""

from collections.abc import Sequence
from pathlib import PurePosixPath

from atl.code_analysis.application.ports import LanguageExtractorPort, RevisionFileSourcePort
from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, TestModuleInfo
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

    def _find_extractor(self, repo_path: str) -> LanguageExtractorPort | None:
        """Return the first extractor matching `repo_path`'s suffix, or `None`."""
        suffix = PurePosixPath(repo_path).suffix.lower()
        for extractor in self._extractors:
            if suffix in extractor.supported_extensions:
                return extractor
        return None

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
        del docs_root
        zone_policy = self._zone_policy or ZonePolicy.default_hexagonal(root_pkg)

        # Extract source modules routed by file extension while skipping unparseable files.
        modules: list[ModuleSnapshot] = []
        for repo_path in self._file_source.list_tree_files(rev, src_root):
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue
            parsed = extractor.extract_module(repo_path, source, src_root, root_pkg, zone_policy)
            if parsed is not None:
                modules.append(parsed)

        # Extract test modules routed by file extension while skipping unparseable files.
        test_modules: list[TestModuleInfo] = []
        for repo_path in self._file_source.list_tree_files(rev, tests_root):
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue
            parsed_test = extractor.extract_test_module(repo_path, source, root_pkg)
            if parsed_test is not None:
                test_modules.append(parsed_test)

        return RepoSnapshot(
            rev=rev,
            commit_sha=rev,
            modules=tuple(modules),
            test_modules=tuple(test_modules),
        )


__all__: list[str] = ["BuildRepoSnapshotUseCase"]
