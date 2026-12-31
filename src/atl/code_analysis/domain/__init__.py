"""Domain layer for the Code Analysis bounded context."""

from atl.code_analysis.domain.classification import classify_context_and_layer
from atl.code_analysis.domain.diff_engine import (
    attach_compositions,
    diff_snapshots,
    update_lineage,
)
from atl.code_analysis.domain.docstring_parser import parse_docstring
from atl.code_analysis.domain.errors import (
    CodeAnalysisError,
    SyntaxExtractionError,
    UnsupportedLanguageError,
)

__all__: list[str] = [
    "CodeAnalysisError",
    "SyntaxExtractionError",
    "UnsupportedLanguageError",
    "attach_compositions",
    "classify_context_and_layer",
    "diff_snapshots",
    "parse_docstring",
    "update_lineage",
]
