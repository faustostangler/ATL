# code_analysis

Parses source files into immutable AST snapshots, classifies modules into architectural contexts and Hexagonal layers, diffs repository snapshots, and tracks symbol lineage behind `LanguageExtractorPort`.

## Language

**LanguageExtractorPort**:
The application-layer `Protocol` defining extension-based source and test module extraction across Python (`PythonAstExtractor`) and `tree-sitter` adapters (`TypeScriptJsExtractor`, `GoExtractor`, `RustExtractor`).
_Avoid_: Parser helper, AST script

**Tree-Sitter Extractors**:
Targeted `abi3` concrete syntax tree adapters in `atl.code_analysis.infrastructure.tree_sitter_extractor` (`TypeScriptJsExtractor`, `GoExtractor`, `RustExtractor`) wired through `default_language_extractors()` alongside `PythonAstExtractor`.
_Avoid_: Regex scraper, monolithic grammar pack

**Ignored Vendor Directories**:
Generated or third-party directory segments (`node_modules/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.venv/`, `__pycache__/`, `coverage/`) excluded by `BuildRepoSnapshotUseCase` before file reads or parsing.
_Avoid_: Blacklist globs, ignore hack

**RevisionFileSourcePort**:
The minimal structural `Protocol` allowing `code_analysis` to list and read files at any revision without importing `git_history`.
_Avoid_: Git client dependency

**ModuleSnapshot**:
An immutable Published Language AST snapshot (`atl.contracts.ModuleSnapshot`) capturing a module's docstring, classes, functions, type aliases, constants, imports, and `__all__` re-exports.
_Avoid_: Parsed dict, AST dump

**Symbol Delta**:
An immutable transition record (`atl.contracts.SymbolDelta`) reporting whether a symbol was added, modified, removed, or renamed between two `RepoSnapshot` objects.
_Avoid_: Line diff, patch chunk

**Lineage Entry**:
A record keyed by `(module, kind, symbol)` tracking the commit SHA and date when a symbol was first introduced and last changed.
_Avoid_: Blame row, git log cache

**Composition Attachment**:
The pure cross-module step resolving class field type annotations against known `ModuleSnapshot` symbols to preserve architectural relationships.
_Avoid_: Runtime reflection

## Example Dialogue

**Dev:** "Should `code_analysis` import `GitRepositoryPort` directly from `git_history`?"
**Domain Expert:** "No. Depend on the local `RevisionFileSourcePort` protocol so `code_analysis` remains completely independent of `git_history` under `import-linter`."
