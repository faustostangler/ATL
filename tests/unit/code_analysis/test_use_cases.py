"""Unit tests for `atl.code_analysis.application.use_cases`."""

import inspect

from atl.code_analysis.application.use_cases import BuildRepoSnapshotUseCase
from atl.contracts.ast_types import ModuleSnapshot, TestModuleInfo
from atl.contracts.atlas_types import ZonePolicy, ZoneRule


class _InMemoryFileSource:
    """Minimal in-memory RevisionFileSourcePort double recording calls."""

    def __init__(self, files: dict[str, str | None]) -> None:
        self._files = files
        self.list_calls: list[tuple[str, str]] = []
        self.read_calls: list[tuple[str, str]] = []

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        self.list_calls.append((rev, prefix))
        if not prefix:
            return tuple(sorted(self._files))
        norm = prefix.rstrip("/")
        return tuple(sorted(p for p in self._files if p == norm or p.startswith(f"{norm}/")))

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        self.read_calls.append((rev, repo_path))
        return self._files.get(repo_path)


class _StubExtractor:
    """Minimal in-memory LanguageExtractorPort stub recording call arguments."""

    def __init__(self) -> None:
        self.module_calls: list[tuple[str, str, str, str, ZonePolicy]] = []
        self.test_calls: list[tuple[str, str, str]] = []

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
        self.module_calls.append((repo_path, source, src_root, root_pkg, zone_policy))
        if "BROKEN" in source:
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
        self.test_calls.append((repo_path, source, root_pkg))
        if "BROKEN" in source:
            return None
        return TestModuleInfo(
            module=repo_path.replace("/", ".").removesuffix(".py"),
            path=repo_path,
            test_names=("test_ok",),
        )


def test_build_repo_snapshot_routes_by_extension_and_skips_unparseable() -> None:
    """Verify BuildRepoSnapshotUseCase skips missing, broken, and unsupported files."""
    rev = "a" * 40
    files: dict[str, str | None] = {
        "src/acme/a_notes.md": "# ignored\n",
        "src/acme/b_missing.py": None,
        "src/acme/c_broken.py": "BROKEN SYNTAX\n",
        "src/acme/d_ok.py": "VALUE = 1\n",
        "tests/a_notes.md": "# ignored\n",
        "tests/b_missing.py": None,
        "tests/c_broken.py": "BROKEN\n",
        "tests/d_ok.py": "def test_ok(): pass\n",
    }
    file_source = _InMemoryFileSource(files)
    extractor = _StubExtractor()
    custom_policy = ZonePolicy(
        rules=(ZoneRule(pattern="acme.core", zone="Core", match_kind="prefix"),),
        default_zone="Custom",
    )
    use_case = BuildRepoSnapshotUseCase(
        file_source=file_source,
        extractors=(extractor,),
        zone_policy=custom_policy,
    )

    snapshot = use_case.execute(
        rev=rev,
        src_root="src",
        tests_root="tests",
        root_pkg="acme",
    )

    assert snapshot.rev == rev
    assert snapshot.commit_sha == rev
    assert [m.path for m in snapshot.modules] == ["src/acme/d_ok.py"]
    assert [t.path for t in snapshot.test_modules] == ["tests/d_ok.py"]
    assert file_source.list_calls == [
        (rev, "src"),
        (rev, "tests"),
        (rev, "docs/adr"),
        (rev, "docs/specs"),
    ]
    assert (rev, "src/acme/d_ok.py") in file_source.read_calls
    assert (rev, "tests/d_ok.py") in file_source.read_calls
    assert extractor.module_calls[-1] == (
        "src/acme/d_ok.py",
        "VALUE = 1\n",
        "src",
        "acme",
        custom_policy,
    )
    assert extractor.test_calls[-1] == (
        "tests/d_ok.py",
        "def test_ok(): pass\n",
        "acme",
    )


def test_build_repo_snapshot_defaults_to_hexagonal_zone_policy() -> None:
    """Verify default zone_policy, adr_files, and spec_files discovery."""
    rev = "b" * 40
    file_source = _InMemoryFileSource(
        {
            "src/acme/mod.py": "X = 1\n",
            "docs/adr/ADR-0001-init.md": "# ADR\n",
            "docs/adr/notes.txt": "ignored\n",
            "docs/specs/SPEC-0001-init.md": "# SPEC\n",
        }
    )
    extractor = _StubExtractor()
    use_case = BuildRepoSnapshotUseCase(file_source=file_source, extractors=(extractor,))

    snapshot = use_case.execute(
        rev=rev,
        src_root="src",
        tests_root="tests",
        root_pkg="acme",
        docs_root="docs/",
    )
    _, _, _, _, policy = extractor.module_calls[0]
    assert policy == ZonePolicy.default_hexagonal("acme")
    assert snapshot.adr_files == ("docs/adr/ADR-0001-init.md",)
    assert snapshot.spec_files == ("docs/specs/SPEC-0001-init.md",)
    assert inspect.signature(BuildRepoSnapshotUseCase.execute).parameters["docs_root"].default == (
        "docs"
    )


def test_build_repo_snapshot_skips_ignored_vendor_and_build_directories() -> None:
    """Verify ignored vendor/build segments are skipped before reading files."""
    rev = "c" * 40
    ignored_dirs = (
        "node_modules",
        "dist",
        "build",
        ".next",
        "target",
        "vendor",
        ".venv",
        "__pycache__",
        "coverage",
    )
    files: dict[str, str | None] = {
        "src/app/ok.py": "VALUE = 1\n",
        "tests/test_ok.py": "def test_ok(): pass\n",
    }
    for ignored in ignored_dirs:
        files[f"src/{ignored}/generated.py"] = "VALUE = 0\n"
        files[f"tests/{ignored}/test_gen.py"] = "def test_gen(): pass\n"

    file_source = _InMemoryFileSource(files)
    extractor = _StubExtractor()
    use_case = BuildRepoSnapshotUseCase(file_source=file_source, extractors=(extractor,))

    snapshot = use_case.execute(
        rev=rev,
        src_root="src",
        tests_root="tests",
        root_pkg="app",
    )

    assert [m.path for m in snapshot.modules] == ["src/app/ok.py"]
    assert [t.path for t in snapshot.test_modules] == ["tests/test_ok.py"]
    read_paths = {path for _, path in file_source.read_calls}
    assert read_paths == {"src/app/ok.py", "tests/test_ok.py"}
