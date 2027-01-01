"""Infrastructure adapters for the `code_analysis` bounded context.

Responsibility:
    Expose concrete language extraction adapters implementing
    `LanguageExtractorPort` for static source analysis.

Key dependencies:
    `atl.code_analysis.infrastructure.python_ast_extractor`,
    `atl.code_analysis.infrastructure.tree_sitter_extractor`.

Public exports:
    `GoExtractor`, `PythonAstExtractor`, `RustExtractor`,
    `TypeScriptJsExtractor`, `default_language_extractors`.

Import side effects:
    None.
"""

from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
from atl.code_analysis.infrastructure.tree_sitter_extractor import (
    GoExtractor,
    RustExtractor,
    TypeScriptJsExtractor,
    default_language_extractors,
)

__all__: list[str] = [
    "GoExtractor",
    "PythonAstExtractor",
    "RustExtractor",
    "TypeScriptJsExtractor",
    "default_language_extractors",
]
