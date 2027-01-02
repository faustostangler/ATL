"""Unit tests for `atl.atlas_synthesis.application.use_cases`."""

from pathlib import Path
from typing import Any

from atl.atlas_synthesis.application.use_cases import SynthesizeAtlasUseCase
from atl.contracts.ast_types import ClassInfo, FunctionInfo, ModuleSnapshot, RepoSnapshot
from atl.contracts.git_types import CommitRecord


class _CountingReader:
    """In-memory SourceReaderPort counting read invocations per (rev, path)."""

    def __init__(self, files: dict[tuple[str, str], str]) -> None:
        self._files = files
        self.counts: dict[tuple[str, str], int] = {}

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        key = (rev, repo_path)
        self.counts[key] = self.counts.get(key, 0) + 1
        return self._files.get(key)


class _RecordingStore:
    """In-memory AtlasPayloadStorePort recording persisted payloads."""

    def __init__(self) -> None:
        self.saved: list[tuple[Path, dict[str, Any]]] = []

    def write_payload(self, payload: dict[str, Any], out_path: Path) -> Path:
        self.saved.append((out_path, payload))
        return out_path


def test_synthesize_atlas_memoizes_source_reads_and_persists(tmp_path: Path) -> None:
    """Verify each (rev, repo_path) is read at most once even with multiple callables."""
    rev = "a" * 40
    reader = _CountingReader({(rev, "src/atl/mod.py"): "def f1(): pass\ndef f2(): pass\n"})
    store = _RecordingStore()

    commit = CommitRecord(
        sha=rev,
        short_sha=rev[:7],
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Author",
        subject="feat: init",
        body="",
        refs=(),
        changed_files=(),
    )
    snap = RepoSnapshot(
        rev=rev,
        commit_sha=rev,
        modules=(
            ModuleSnapshot(
                module="atl.mod",
                path="src/atl/mod.py",
                classes=(
                    ClassInfo(
                        name="C",
                        methods=(
                            FunctionInfo(name="m1", qualified_name="C.m1", signature="m1()"),
                            FunctionInfo(name="m2", qualified_name="C.m2", signature="m2()"),
                        ),
                    ),
                ),
                functions=(
                    FunctionInfo(name="f1", qualified_name="f1", signature="f1()"),
                    FunctionInfo(name="f2", qualified_name="f2", signature="f2()"),
                ),
            ),
        ),
    )

    out_path = tmp_path / "atlas_data.json"
    payload = SynthesizeAtlasUseCase(reader, store=store).execute(
        (commit,),
        (snap,),
        ((),),
        external_lineage={("atl.ext", "class", "Ext"): {"created_sha": "1234567"}},
        default_branch="trunk",
        repo_name="code-atlas",
        brand_mark="CA",
        repo_root="/repo",
        root_pkg="atl",
        generated_at="2026-12-31T00:00:00Z",
        out_path=out_path,
    )

    assert reader.counts == {
        (rev, "src/atl/mod.py"): 1,
        (rev, "pyproject.toml"): 1,
        (rev, ".atl-rules.json"): 1,
        (rev, "coverage.xml"): 1,
        (rev, "coverage.json"): 1,
        (rev, "lcov.info"): 1,
        (rev, "uv.lock"): 1,
        (rev, "package.json"): 1,
        (rev, "package-lock.json"): 1,
        (rev, "THIRD_PARTY_NOTICES.md"): 1,
        (rev, "sbom.cdx.json"): 1,
        (rev, "sbom.spdx.json"): 1,
        (rev, "vulns.json"): 1,
        (rev, "CODEOWNERS"): 1,
        (rev, ".github/CODEOWNERS"): 1,
        (rev, "docs/CODEOWNERS"): 1,
        (rev, ".github/workflows/ci.yml"): 1,
        (rev, ".github/workflows/pages.yml"): 1,
        (rev, ".github/workflows/release.yml"): 1,
        (rev, "Makefile"): 1,
        (rev, "ci_results.json"): 1,
        (rev, "runtime_overlay.json"): 1,
        (rev, ".atl/mutation.json"): 1,
        (rev, ".atl/suite.json"): 1,
        (rev, "README.md"): 1,
        (rev, "CONTEXT-MAP.md"): 1,
        (rev, "docs/CONTEXT-MAP.md"): 1,
        (rev, "docs/GLOSSARY.md"): 1,
    }
    assert len(store.saved) == 1
    assert store.saved[0][0] == out_path
    assert store.saved[0][1] is payload
    assert payload["repo_name"] == "code-atlas"
    assert payload["brand_mark"] == "CA"
    assert payload["repo_root"] == "/repo"
    assert payload["default_branch"] == "trunk"
    assert payload["generated_at"] == "2026-12-31T00:00:00Z"
    assert "atl.ext::class::Ext" in payload["lineage"]
