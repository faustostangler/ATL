"""Unit tests for content-addressed `BlobAstCache` in `ExtractSnapshotUseCase`."""

from __future__ import annotations

from atl.code_analysis.application.use_cases import (
    BlobAstCache,
    BuildRepoSnapshotUseCase,
    ExtractSnapshotUseCase,
)
from atl.contracts.ast_types import ModuleSnapshot, TestModuleInfo
from atl.contracts.atlas_types import ZonePolicy, ZoneRule


class _MultiRevFileSource:
    """In-memory `RevisionFileSourcePort` storing distinct file trees per revision."""

    def __init__(self, trees: dict[str, dict[str, str]]) -> None:
        self._trees = trees

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        files = self._trees.get(rev, {})
        if not prefix:
            return tuple(sorted(files))
        norm = prefix.rstrip("/")
        return tuple(sorted(path for path in files if path == norm or path.startswith(f"{norm}/")))

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        return self._trees.get(rev, {}).get(repo_path)


class _CountingExtractor:
    """Stub extractor counting invocations and exposing configurable `extractor_version`."""

    def __init__(self, version: str = "1.0") -> None:
        self.extractor_version = version
        self.parse_calls: list[tuple[str, str]] = []

    @property
    def language_name(self) -> str:
        return "python"

    @property
    def supported_extensions(self) -> frozenset[str]:
        return frozenset({".py"})

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        self.parse_calls.append((repo_path, source))
        if "UNPARSEABLE" in source:
            return None
        return ModuleSnapshot(
            module=repo_path.replace("/", ".").removesuffix(".py"),
            path=repo_path,
        )

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        return None


def test_extract_snapshot_alias_points_to_build_repo_snapshot() -> None:
    """ExtractSnapshotUseCase aliases BuildRepoSnapshotUseCase."""
    assert ExtractSnapshotUseCase is BuildRepoSnapshotUseCase


def test_blob_ast_cache_parses_unchanged_file_once_across_commits() -> None:
    """Identical file content across 3 commits invokes extractor exactly once."""
    source = "def greet() -> str:\n    return 'hello'\n"
    trees = {
        "c1": {"src/app/mod.py": source},
        "c2": {"src/app/mod.py": source},
        "c3": {"src/app/mod.py": source},
    }
    extractor = _CountingExtractor(version="1.0")
    use_case = ExtractSnapshotUseCase(
        file_source=_MultiRevFileSource(trees),
        extractors=(extractor,),
    )

    for rev in ("c1", "c2", "c3"):
        snap = use_case.execute(rev=rev, src_root="src", tests_root="tests", root_pkg="app")
        assert [m.path for m in snap.modules] == ["src/app/mod.py"]

    assert len(extractor.parse_calls) == 1
    assert use_case.cache_misses == 1
    assert use_case.cache_hits == 2
    assert use_case.blob_cache.stats() == {
        "hits": 2,
        "misses": 1,
        "blobs_read": 3,
        "files_parsed": 1,
    }


def test_blob_ast_cache_invalidates_on_content_path_version_and_policy_change() -> None:
    """Changing any key component forces re-extraction."""
    cache = BlobAstCache()
    base_source = "VALUE = 1\n"
    trees = {
        "c1": {"src/app/a.py": base_source, "src/app/b.py": base_source},
        "c2": {"src/app/a.py": "VALUE = 2\n"},
    }
    file_source = _MultiRevFileSource(trees)

    # Initial extraction parses both distinct paths even though content matches.
    ext_v1 = _CountingExtractor(version="1.0")
    uc_v1 = ExtractSnapshotUseCase(
        file_source=file_source,
        extractors=(ext_v1,),
        blob_cache=cache,
    )
    uc_v1.execute(rev="c1", src_root="src", tests_root="tests", root_pkg="app")
    assert len(ext_v1.parse_calls) == 2

    # Content change on c2 invalidates key for a.py.
    uc_v1.execute(rev="c2", src_root="src", tests_root="tests", root_pkg="app")
    assert len(ext_v1.parse_calls) == 3

    # Extractor version change forces re-extraction of unchanged c1 files.
    ext_v2 = _CountingExtractor(version="2.0")
    uc_v2 = ExtractSnapshotUseCase(
        file_source=file_source,
        extractors=(ext_v2,),
        blob_cache=cache,
    )
    uc_v2.execute(rev="c1", src_root="src", tests_root="tests", root_pkg="app")
    assert len(ext_v2.parse_calls) == 2

    # ZonePolicy change forces re-extraction of unchanged c1 files.
    custom_policy = ZonePolicy(
        rules=(ZoneRule(pattern="app.a", zone="Core", match_kind="prefix"),),
        default_zone="Other",
    )
    uc_policy = ExtractSnapshotUseCase(
        file_source=file_source,
        extractors=(ext_v2,),
        zone_policy=custom_policy,
        blob_cache=cache,
    )
    uc_policy.execute(rev="c1", src_root="src", tests_root="tests", root_pkg="app")
    assert len(ext_v2.parse_calls) == 4


def test_blob_ast_cache_caches_none_for_unparseable_files_and_supports_clear() -> None:
    """Unparseable None results are cached to avoid repeated failing parses."""
    trees = {
        "c1": {"src/app/bad.py": "UNPARSEABLE\n"},
        "c2": {"src/app/bad.py": "UNPARSEABLE\n"},
    }
    extractor = _CountingExtractor()
    use_case = ExtractSnapshotUseCase(
        file_source=_MultiRevFileSource(trees),
        extractors=(extractor,),
    )

    s1 = use_case.execute(rev="c1", src_root="src", tests_root="tests", root_pkg="app")
    s2 = use_case.execute(rev="c2", src_root="src", tests_root="tests", root_pkg="app")
    assert s1.modules == ()
    assert s2.modules == ()
    assert len(extractor.parse_calls) == 1
    assert use_case.cache_hits == 1
    assert use_case.cache_misses == 1

    use_case.blob_cache.clear()
    assert use_case.blob_cache.stats() == {
        "hits": 0,
        "misses": 0,
        "blobs_read": 0,
        "files_parsed": 0,
    }
