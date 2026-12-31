"""Automated architectural fitness functions for ATL Wave 0."""

import ast
import subprocess
import sys
from pathlib import Path

import atl

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "src" / "atl"


def _find_forbidden_src_imports(package_root: Path) -> list[str]:
    """Return violations where a module under package_root imports from `src.`."""
    violations: list[str] = []

    # Parse each Python module AST to ignore comments and docstrings.
    for path in sorted(package_root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "src" or node.module.startswith("src."):
                    violations.append(f"{path}:{node.lineno}: from {node.module} import ...")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "src" or alias.name.startswith("src."):
                        violations.append(f"{path}:{node.lineno}: import {alias.name}")
    return violations


def _defines_dunder_all(init_path: Path) -> bool:
    """Return True when the module explicitly assigns `__all__`."""
    tree = ast.parse(init_path.read_text(encoding="utf-8"), filename=str(init_path))

    # Accept both plain and annotated module-level `__all__` assignments.
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                return True
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "__all__"
        ):
            return True
    return False


def test_import_linter_contracts_pass() -> None:
    """Verify all import-linter contracts declared in pyproject.toml pass."""
    lint_imports = Path(sys.executable).parent / "lint-imports"
    command = [str(lint_imports)] if lint_imports.exists() else ["lint-imports"]

    # Execute import-linter against repository root configuration.
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"lint-imports failed:\n{result.stdout}\n{result.stderr}"


def test_no_src_prefix_imports_inside_package() -> None:
    """Verify zero modules inside src/atl/ import using the `src.` prefix."""
    violations = _find_forbidden_src_imports(PACKAGE_ROOT)
    assert violations == [], f"Forbidden src. imports found: {violations}"


def test_every_package_defines_dunder_all() -> None:
    """Verify every __init__.py under src/atl/ explicitly defines `__all__`."""
    init_files = sorted(PACKAGE_ROOT.rglob("__init__.py"))
    assert init_files, "Expected package __init__.py files under src/atl/."

    missing = [
        str(path.relative_to(REPO_ROOT)) for path in init_files if not _defines_dunder_all(path)
    ]
    assert missing == [], f"Packages missing __all__: {missing}"


def test_root_package_exports_version() -> None:
    """Verify atl.__version__ is 0.1.0 and explicitly exported."""
    assert atl.__version__ == "0.1.0"
    assert "__version__" in atl.__all__
