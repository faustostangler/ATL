# code_analysis

Parses source files into immutable AST snapshots, classifies modules into architectural contexts and Hexagonal layers, diffs repository snapshots, and tracks symbol lineage behind `LanguageExtractorPort`.

## Language

**LanguageExtractorPort**:
The application-layer `Protocol` defining extension-based source and test module extraction, serving as the V2 `tree-sitter` multi-language extension seam.
_Avoid_: Parser helper, AST script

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
