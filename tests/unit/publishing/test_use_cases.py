"""Unit tests for `atl.publishing.application.use_cases`."""

from pathlib import Path

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import CommitRecord
from atl.publishing.application.use_cases import (
    PublishCockpitUseCase,
    PublishDossiersUseCase,
)


class _InMemoryAssetLoader:
    """Stateful in-memory AssetLoaderPort double."""

    def load_template(self) -> str:
        return (
            "<title>__ATLAS_TITLE__</title>"
            "<span id='brand'>__ATLAS_BRAND__</span>"
            "<style>/*__ATLAS_CSS__*/</style>"
            "<script>/*__ATLAS_VENDOR_JS__*/</script>"
            "<script>__ATLAS_DATA_JSON__</script>"
            "<script>/*__ATLAS_JS__*/</script>"
        )

    def load_css(self) -> str:
        return "body{margin:0}"

    def load_js(self) -> str:
        return "window.app=1;"

    def load_vendor_js(self) -> str:
        return "window.vendor=1;"


class _RecordingWriter:
    """Recording OutputWriterPort double."""

    def __init__(self) -> None:
        self.files: dict[Path, str] = {}
        self.cleaned: list[Path] = []

    def write_text(self, path: Path, content: str) -> Path:
        self.files[path] = content
        return path

    def clean_dir(self, path: Path) -> None:
        self.cleaned.append(path)


def test_publish_cockpit_use_case_assembles_and_writes_html(tmp_path: Path) -> None:
    """Verify PublishCockpitUseCase writes self-contained offline HTML."""
    writer = _RecordingWriter()
    out_path = tmp_path / "atlas.html"
    payload: dict[str, object] = {
        "schema_version": "1.1",
        "repo_name": "Acme",
        "brand_mark": "AC",
        "commits": [],
    }

    result = PublishCockpitUseCase(_InMemoryAssetLoader(), writer).execute(payload, out_path)

    assert result == out_path
    html_out = writer.files[out_path]
    assert "Acme | ATL 5-Axis Code Atlas" in html_out
    assert "AC" in html_out
    assert "window.vendor=1;" in html_out


def test_publish_dossiers_use_case_writes_all_markdown_artifacts(tmp_path: Path) -> None:
    """Verify PublishDossiersUseCase writes README, overview, latest, index, and dossiers."""
    writer = _RecordingWriter()
    commit = CommitRecord(
        sha="1" * 40,
        short_sha="1111111",
        parent=None,
        parents=(),
        iso_date="2026-01-01T00:00:00Z",
        file_ts=1798718400,
        author="Dev",
        subject="feat: init",
        body="",
        refs=(),
        changed_files=(),
    )
    snap = RepoSnapshot(
        rev="1" * 40,
        commit_sha="1" * 40,
        modules=(ModuleSnapshot(module="acme.core", path="src/acme/core.py", context="core"),),
    )
    deltas = (SymbolDelta(module="acme.core", symbol="acme.core", kind="module", change="added"),)

    written = PublishDossiersUseCase(writer).execute(
        out_dir=tmp_path,
        commits=(commit,),
        snapshots=(snap,),
        deltas_list=(deltas,),
        repo_name="Acme",
        src_root="src",
        root_pkg="acme",
    )

    assert set(written.keys()) >= {
        "readme",
        "strategic_overview",
        "latest_atlas",
        "history_index",
    }
    assert tmp_path / "README.md" in writer.files
    assert tmp_path / "STRATEGIC_OVERVIEW.md" in writer.files
    assert tmp_path / "LATEST_ATLAS.md" in writer.files
    assert tmp_path / "history" / "INDEX.md" in writer.files
    assert any(
        p.parent == tmp_path / "history" and p.name.endswith("1111111.md") for p in writer.files
    )
