"""Typed domain error hierarchy for the Code Analysis bounded context.

All code analysis failures derive from `CodeAnalysisError`.
No import side effects occur when importing this module.
"""


class CodeAnalysisError(Exception):
    """Base exception for all Code Analysis bounded context failures."""


class UnsupportedLanguageError(CodeAnalysisError):
    """Raised when no registered extractor supports a requested file extension."""


class SyntaxExtractionError(CodeAnalysisError):
    """Raised when strict syntax extraction fails for a source file."""


__all__: list[str] = [
    "CodeAnalysisError",
    "SyntaxExtractionError",
    "UnsupportedLanguageError",
]
