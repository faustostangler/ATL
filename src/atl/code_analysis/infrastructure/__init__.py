"""Infrastructure adapters for the `code_analysis` bounded context.

Responsibility:
    Expose concrete language extraction adapters implementing
    `LanguageExtractorPort` for static source analysis.

Key dependencies:
    `atl.code_analysis.infrastructure.python_ast_extractor`.

Public exports:
    `PythonAstExtractor`.

Import side effects:
    None.
"""

from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor

__all__ = ["PythonAstExtractor"]
