"""Unit tests for `atl.code_analysis.application.use_cases`."""

from atl.code_analysis.application.use_cases import BuildRepoSnapshotUseCase
from atl.contracts.ast_types import ModuleSnapshot, TestModuleInfo
from atl.contracts.atlas_types import ZonePolicy


class _InMemoryFileSource:
    """Minimal in-memory RevisionFileSourcePort double."""

    def __init__(self, files: dict[str, str | None]) -> None:
        self._files = files

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        del rev
        if not prefix:
            return tuple(sorted(self._files))
        norm = prefix.rstrip("/")
        return tuple(sorted(p for p in self._files if p == norm or p.startswith(f"{norm}/")))

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        del rev
        return self._files.get(repo_path)


class _StubExtractor:
    """Minimal in-memory LanguageExtractorPort stub for `.py` files."""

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
        del src_root, root_pkg, zone_policy
        if "BROKEN" in source:
            return None
        return ModuleSnapshot(module=repo_path.replace("/", ".").removesuffix(".py"), path=repo_path)

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        del root_pkg
        if "BROKEN" in source:
            return None
        return TestModuleInfo(
            module=repo_path.replace("/", ".").removesuffix(".py"),
            path=repo_path,
            test_names=("test_ok",),
        )


def test_build_repo_snapshot_routes_by_extension_and_skips_unparseable() -> None:
    """Verify BuildRepoSnapshotUseCase skips missing, broken, and unsupported files."""
    files: dict[str, str | None] = {
        "src/acme/ok.py": "VALUE = 1\n",
        "src/acme/broken.py": "BROKEN SYNTAX\n",
        "src/acme/missing.py": None,
        "src/acme/notes.md": "# ignored\n",
        "tests/test_ok.py": "def test_ok(): pass\n",
        "tests/test_broken.py": "BROKEN\n",
    }
    use_case = BuildRepoSnapshotUseCase(
        file_source=_InMemoryFileSource(files),
        extractors=(_StubExtractor(),),
    )

    snapshot = use_case.execute(
        rev="a" * 40,
        src_root="src",
        tests_root="tests",
        root_pkg="acme",
    )

    assert snapshot.rev == "a" * 40
    assert snapshot.commit_sha == "a" * 40
    assert [m.path for m in snapshot.modules] == ["src/acme/ok.py"]
    assert [t.path for t in snapshot.test_modules] == ["tests/test_ok.py"]
