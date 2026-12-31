"""Unit tests for `atl.presentation.composition`."""

from pathlib import Path

from atl.presentation.composition import detect_repo_layout


def test_detect_repo_layout_reads_pyproject_toml(tmp_path: Path) -> None:
    """Verify detect_repo_layout reads [project].name and hatch wheel packages."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "code-atlas"\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/atlas_pkg"]\n',
        encoding="utf-8",
    )
    (tmp_path / "src" / "atlas_pkg").mkdir(parents=True)
    (tmp_path / "src" / "atlas_pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "tests").mkdir()

    layout = detect_repo_layout(tmp_path)
    assert layout.repo_name == "code-atlas"
    assert layout.brand_mark == "CA"
    assert layout.src_root == "src"
    assert layout.root_pkg == "atlas_pkg"
    assert layout.tests_root == "tests"


def test_detect_repo_layout_supports_tool_atl_override(tmp_path: Path) -> None:
    """Verify optional [tool.atl] overrides win over inferred defaults."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n'
        '[tool.atl]\nrepo_name = "Demo Platform"\nbrand_mark = "DP"\n'
        'src_root = "lib"\nroot_pkg = "demo_core"\ntests_root = "spec"\n',
        encoding="utf-8",
    )

    layout = detect_repo_layout(tmp_path)
    assert layout.repo_name == "Demo Platform"
    assert layout.brand_mark == "DP"
    assert layout.src_root == "lib"
    assert layout.root_pkg == "demo_core"
    assert layout.tests_root == "spec"


def test_detect_repo_layout_falls_back_to_directory_scan(tmp_path: Path) -> None:
    """Verify directory scan works when pyproject.toml is absent."""
    repo = tmp_path / "sample-app"
    (repo / "src" / "demo").mkdir(parents=True)
    (repo / "src" / "demo" / "__init__.py").write_text("", encoding="utf-8")

    layout = detect_repo_layout(repo)
    assert layout.repo_name == "sample-app"
    assert layout.brand_mark == "SA"
    assert layout.src_root == "src"
    assert layout.root_pkg == "demo"
