"""Code Analysis bounded context package.

Responsibility:
    Parse multi-language source and test files (Python, TypeScript/JavaScript,
    Go, Rust) into immutable `ModuleSnapshot` and `TestModuleInfo` contracts,
    extract structured docstrings and import evidences, and diff snapshots.

Start here if:
    You are modifying Python AST extraction, tree-sitter language adapters,
    structured docstring parsing, or snapshot diffing.

Entry points:
    - `atl.code_analysis.infrastructure.python_ast_extractor.PythonAstExtractor`
    - `atl.code_analysis.infrastructure.tree_sitter_extractor.TypeScriptJsExtractor`
    - `atl.code_analysis.domain.docstring_parser.parse_docstring`
    - `atl.code_analysis.domain.diff_engine.diff_snapshots`

Inputs:
    Repository-relative file paths, UTF-8 source text, `ZonePolicy`, and
    revision file sources.

Outputs:
    Immutable `ModuleSnapshot`, `TestModuleInfo`, `DocInfo`, `ImportEvidence`,
    and `SymbolDelta` records.

Non-responsibilities:
    Does not run Git commands, assemble cockpit HTML assets, or build final
    temporal Atlas payloads.

See also:
    - ADR-0010
    - ADR-0013
    - SPEC-0013
"""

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
