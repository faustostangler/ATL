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
from atl.code_analysis.infrastructure import (
    GoExtractor,
    PythonAstExtractor,
    RustExtractor,
    TypeScriptJsExtractor,
    default_language_extractors,
)

__all__: list[str] = [
    "BuildRepoSnapshotUseCase",
    "CodeAnalysisError",
    "GoExtractor",
    "LanguageExtractorPort",
    "PythonAstExtractor",
    "RevisionFileSourcePort",
    "RustExtractor",
    "SyntaxExtractionError",
    "TypeScriptJsExtractor",
    "UnsupportedLanguageError",
    "attach_compositions",
    "classify_context_and_layer",
    "default_language_extractors",
    "diff_snapshots",
    "parse_docstring",
    "update_lineage",
]
