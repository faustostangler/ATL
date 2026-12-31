"""Code Analysis bounded context package."""

from atl.code_analysis.application import (
    BuildRepoSnapshotUseCase,
    LanguageExtractorPort,
    RevisionFileSourcePort,
)
from atl.code_analysis.domain import (
    CodeAnalysisError,
    SyntaxExtractionError,
    UnsupportedLanguageError,
    attach_compositions,
    classify_context_and_layer,
    diff_snapshots,
    parse_docstring,
    update_lineage,
)

__all__: list[str] = [
    "BuildRepoSnapshotUseCase",
    "CodeAnalysisError",
    "LanguageExtractorPort",
    "RevisionFileSourcePort",
    "SyntaxExtractionError",
    "UnsupportedLanguageError",
    "attach_compositions",
    "classify_context_and_layer",
    "diff_snapshots",
    "parse_docstring",
    "update_lineage",
]
