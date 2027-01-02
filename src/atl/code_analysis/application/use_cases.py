"""Application use cases for the Code Analysis bounded context.

Orchestrates revision file enumeration, extension-routed language extraction,
cross-module composition resolution, and ADR/SPEC discovery to construct
immutable `RepoSnapshot` objects.
"""

import hashlib
import json
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath

from atl.code_analysis.application.ports import LanguageExtractorPort, RevisionFileSourcePort
from atl.code_analysis.domain.diff_engine import attach_compositions
from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, TestModuleInfo
from atl.contracts.atlas_types import ZonePolicy

_IGNORED_PATH_SEGMENTS: frozenset[str] = frozenset(
    {
        "node_modules",
        "dist",
        "build",
        ".next",
        "target",
        "vendor",
        ".venv",
        "__pycache__",
        "coverage",
    }
)


def _is_ignored_path(repo_path: str) -> bool:
    """Return True when any path segment matches the ignored vendor/build set."""
    parts = PurePosixPath(repo_path.replace("\\", "/")).parts
    return any(part in _IGNORED_PATH_SEGMENTS for part in parts)


BlobCacheKey = tuple[str, str, str, str]


class BlobAstCache:
    """In-memory content-addressed cache of extracted `ModuleSnapshot` entries.

    Keys combine `(sha256(source), repo_path, extractor_version, zone_policy_sig)`
    so identical files across commits are parsed once while extractor upgrades or
    zone reclassifications invalidate cached entries automatically.

    Attributes:
        cache_hits: Count of cache lookups served without invoking the extractor.
        cache_misses: Count of cache lookups requiring extractor invocation.
    """

    def __init__(self) -> None:
        """Initialize an empty blob AST cache with zeroed telemetry counters."""
        self._entries: dict[BlobCacheKey, ModuleSnapshot | None] = {}
        self.cache_hits: int = 0
        self.cache_misses: int = 0

    @staticmethod
    def zone_policy_signature(zone_policy: ZonePolicy) -> str:
        """Compute deterministic SHA-256 signature for a `ZonePolicy`."""
        payload = {
            "default_zone": zone_policy.default_zone,
            "rules": [
                {"pattern": r.pattern, "zone": r.zone, "match_kind": r.match_kind}
                for r in zone_policy.rules
            ],
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def build_key(
        source: str,
        repo_path: str,
        extractor_version: str,
        zone_policy_sig: str,
    ) -> BlobCacheKey:
        """Build the immutable content-addressed cache key tuple."""
        digest = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()
        return (digest, repo_path, extractor_version, zone_policy_sig)

    def get_or_extract(
        self,
        key: BlobCacheKey,
        parse_fn: Callable[[], ModuleSnapshot | None],
    ) -> ModuleSnapshot | None:
        """Return cached extraction result for `key`, or compute and store via `parse_fn`."""
        if key in self._entries:
            self.cache_hits += 1
            return self._entries[key]

        self.cache_misses += 1
        result = parse_fn()
        self._entries[key] = result
        return result

    def clear(self) -> None:
        """Evict all cached entries and reset hit/miss counters."""
        self._entries.clear()
        self.cache_hits = 0
        self.cache_misses = 0

    def stats(self) -> dict[str, int]:
        """Return snapshot dictionary of hits, misses, and entry count."""
        return {
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "size": len(self._entries),
        }


class BuildRepoSnapshotUseCase:
    """Build an immutable `RepoSnapshot` for a revision using registered extractors.

    Attributes:
        _file_source: Revision file reader satisfying `RevisionFileSourcePort`.
        _extractors: Ordered sequence of language extractor ports.
        _zone_policy: Optional zone classification policy override.
        _blob_cache: Content-addressed AST cache shared across revisions.
    """

    def __init__(
        self,
        file_source: RevisionFileSourcePort,
        extractors: Sequence[LanguageExtractorPort],
        zone_policy: ZonePolicy | None = None,
        blob_cache: BlobAstCache | None = None,
    ) -> None:
        """Bind file source, extractors, optional zone policy, and optional blob cache."""
        self._file_source = file_source
        self._extractors = tuple(extractors)
        self._zone_policy = zone_policy
        self._blob_cache = blob_cache if blob_cache is not None else BlobAstCache()

    @property
    def blob_cache(self) -> BlobAstCache:
        """Return the active content-addressed `BlobAstCache`."""
        return self._blob_cache

    @property
    def cache_hits(self) -> int:
        """Return total `BlobAstCache` hits recorded by this use case."""
        return self._blob_cache.cache_hits

    @property
    def cache_misses(self) -> int:
        """Return total `BlobAstCache` misses recorded by this use case."""
        return self._blob_cache.cache_misses

    def _find_extractor(self, repo_path: str) -> LanguageExtractorPort | None:
        """Return the first extractor matching `repo_path`'s suffix, or `None`."""
        suffix = PurePosixPath(repo_path).suffix.lower()
        for extractor in self._extractors:
            if suffix in extractor.supported_extensions:
                return extractor
        return None

    def _list_markdown_docs(self, rev: str, prefix: str) -> tuple[str, ...]:
        """Return sorted POSIX `.md` file paths under `prefix` at `rev`."""
        files = self._file_source.list_tree_files(rev, prefix)
        return tuple(sorted(path for path in files if path.lower().endswith(".md")))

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
            Immutable `RepoSnapshot` containing enriched modules, test modules,
            and discovered ADR/SPEC Markdown files.
        """
        zone_policy = self._zone_policy or ZonePolicy.default_hexagonal(root_pkg)
        zone_policy_sig = self._blob_cache.zone_policy_signature(zone_policy)

        # Extract source modules routed by file extension while reusing cached blobs.
        raw_modules: dict[str, ModuleSnapshot] = {}
        for repo_path in self._file_source.list_tree_files(rev, src_root):
            if _is_ignored_path(repo_path):
                continue
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue
            extractor_version = str(
                getattr(extractor, "extractor_version", f"{extractor.language_name}:1")
            )
            cache_key = self._blob_cache.build_key(
                source=source,
                repo_path=repo_path,
                extractor_version=extractor_version,
                zone_policy_sig=zone_policy_sig,
            )

            def _extract(
                ext: LanguageExtractorPort = extractor,
                path: str = repo_path,
                src: str = source,
            ) -> ModuleSnapshot | None:
                return ext.extract_module(path, src, src_root, root_pkg, zone_policy)

            parsed = self._blob_cache.get_or_extract(cache_key, _extract)
            if parsed is not None:
                raw_modules[parsed.module] = parsed

        # Attach cross-module field compositions across all extracted modules.
        enriched_modules = attach_compositions(raw_modules)

        # Extract test modules routed by file extension while skipping unparseable files.
        test_modules: list[TestModuleInfo] = []
        for repo_path in self._file_source.list_tree_files(rev, tests_root):
            if _is_ignored_path(repo_path):
                continue
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue
            parsed_test = extractor.extract_test_module(repo_path, source, root_pkg)
            if parsed_test is not None:
                test_modules.append(parsed_test)

        # Discover ADR and SPEC Markdown files under docs_root.
        norm_docs = docs_root.rstrip("/")
        adr_files = self._list_markdown_docs(rev, f"{norm_docs}/adr")
        spec_files = self._list_markdown_docs(rev, f"{norm_docs}/specs")

        return RepoSnapshot(
            rev=rev,
            commit_sha=rev,
            modules=tuple(enriched_modules[k] for k in sorted(enriched_modules)),
            test_modules=tuple(test_modules),
            adr_files=adr_files,
            spec_files=spec_files,
        )


ExtractSnapshotUseCase = BuildRepoSnapshotUseCase

__all__: list[str] = [
    "BlobAstCache",
    "BlobCacheKey",
    "BuildRepoSnapshotUseCase",
    "ExtractSnapshotUseCase",
]
