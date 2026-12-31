"""Application ports for the Code Analysis bounded context.

Defines `LanguageExtractorPort` (the V2 `tree-sitter` multi-language extension
seam) and `RevisionFileSourcePort` (structural protocol decoupled from
`git_history`).
"""

from typing import Protocol

from atl.contracts.ast_types import ModuleSnapshot, TestModuleInfo
from atl.contracts.atlas_types import ZonePolicy


class LanguageExtractorPort(Protocol):
    """Port interface for static source-code symbol extraction by language."""

    @property
    def language_name(self) -> str:
        """Return canonical lowercase language identifier (for example, `'python'`)."""
        ...

    @property
    def supported_extensions(self) -> frozenset[str]:
        """Return lowercase dotted file extensions supported by this extractor."""
        ...

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Extract a `ModuleSnapshot` from source text, or `None` on unparseable input."""
        ...

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        """Extract a `TestModuleInfo` from test source text, or `None` if unparseable."""
        ...


class RevisionFileSourcePort(Protocol):
    """Minimal read-only file-source port decoupled from `git_history`."""

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative POSIX paths under `prefix` at `rev`."""
        ...

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or `None` if absent."""
        ...


__all__: list[str] = ["LanguageExtractorPort", "RevisionFileSourcePort"]
