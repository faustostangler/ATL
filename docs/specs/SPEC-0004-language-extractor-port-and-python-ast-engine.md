# SPEC-0004: Language Extractor Port and Python AST Engine

**Linked ADR:** [ADR-0004](../adr/ADR-0004-language-extractor-port-and-python-ast-engine.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** code_analysis

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 3 of ATL (Code Atlas), implementing the `code_analysis` bounded context decided in [ADR-0004](../adr/ADR-0004-language-extractor-port-and-python-ast-engine.md):

1. Domain error hierarchy in `src/atl/code_analysis/domain/errors.py`.
2. Repo-agnostic context and Hexagonal layer classification in `src/atl/code_analysis/domain/classification.py`.
3. Total Google-style docstring parser returning frozen `DocInfo` in `src/atl/code_analysis/domain/docstring_parser.py`.
4. Pure snapshot diffing, lineage tracking, and field composition resolver in `src/atl/code_analysis/domain/diff_engine.py`.
5. `LanguageExtractorPort` and `RevisionFileSourcePort` protocols in `src/atl/code_analysis/application/ports.py`.
6. `BuildRepoSnapshotUseCase` in `src/atl/code_analysis/application/use_cases.py`.
7. Stdlib Python 3.12+ `PythonAstExtractor` adapter in `src/atl/code_analysis/infrastructure/python_ast_extractor.py`.
8. Shared Port Contract suite (`tests/contracts/test_language_extractor_port.py`) run against both `InMemoryLanguageExtractorAdapter` and `PythonAstExtractor`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Error Algebra (`src/atl/code_analysis/domain/errors.py`)**:
  - `CodeAnalysisError(Exception)`: base exception for `code_analysis`.
  - `UnsupportedLanguageError(CodeAnalysisError)`: raised when no extractor handles a requested file extension.
  - `SyntaxExtractionError(CodeAnalysisError)`: raised for strict syntax extraction failures.
- **Classification (`src/atl/code_analysis/domain/classification.py`)**:
  - `classify_context_and_layer(module_name: str, root_pkg: str, zone_policy: ZonePolicy | None = None) -> tuple[str, str]`
  - Repo-agnostic (zero hardcoded repository names): classifies `shared_kernel`, `contracts`, `presentation`, `config`, Hexagonal layers (`domain`, `application`, `infrastructure`, `presentation`), optional `ZonePolicy` overrides, and generic module layouts.
- **Docstring Parser (`src/atl/code_analysis/domain/docstring_parser.py`)**:
  - `parse_docstring(raw: str | None) -> DocInfo`
  - Parses Google-style `Args:`, `Arguments:`, `Attributes:`, `Returns:`, `Raises:`, and indented continuation lines.
  - Returns `EMPTY_DOC` for `None` or blank strings.
  - Populates exact Wave 1 `DocInfo` fields: `summary: str`, `args: tuple[tuple[str, str], ...]`, `returns: str`, `raises: tuple[tuple[str, str], ...]`, `attributes: tuple[tuple[str, str], ...]`, `notes: str`.
- **Diff & Lineage Engine (`src/atl/code_analysis/domain/diff_engine.py`)**:
  - `diff_snapshots(old_snap: RepoSnapshot | None, new_snap: RepoSnapshot) -> list[SymbolDelta]`: compares classes, functions, type aliases, and constants across matching modules; emits `"added"` deltas for all symbols when `old_snap` is `None`; emits `"added"`, `"modified"`, and `"removed"` deltas deterministically when `old_snap` is provided.
  - `update_lineage(lineage: dict[tuple[str, str, str], dict[str, str]], commit: CommitRecord, deltas: Sequence[SymbolDelta]) -> None`: records first-seen (`introduced_sha`, `introduced_date`) and last-seen (`last_sha`, `last_date`, `last_change`) commit metadata keyed by `(module, kind, symbol)`.
  - `attach_compositions(modules: dict[str, ModuleSnapshot]) -> dict[str, ModuleSnapshot]`: pure resolver that inspects class field type annotations across `modules` and returns a mapping of `ModuleSnapshot` entries (preserving immutability).
- **Application Ports (`src/atl/code_analysis/application/ports.py`)**:
  - `LanguageExtractorPort(Protocol)`:
    - `language_name: str`
    - `supported_extensions: frozenset[str]`
    - `extract_module(self, repo_path: str, source: str, src_root: str, root_pkg: str, zone_policy: ZonePolicy) -> ModuleSnapshot | None`
    - `extract_test_module(self, repo_path: str, source: str, root_pkg: str) -> TestModuleInfo | None`
  - `RevisionFileSourcePort(Protocol)`:
    - `list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]`
    - `read_file_at_rev(self, rev: str, repo_path: str) -> str | None`
- **Application Use Case (`src/atl/code_analysis/application/use_cases.py`)**:
  - `BuildRepoSnapshotUseCase(file_source: RevisionFileSourcePort, extractors: Sequence[LanguageExtractorPort], zone_policy: ZonePolicy | None = None)`
  - `execute(self, rev: str, src_root: str, tests_root: str, root_pkg: str, docs_root: str = "docs") -> RepoSnapshot`
  - Lists files under `src_root` and `tests_root`, routes each file by extension to the first matching extractor, skips `None` results (such as historical syntax errors), and returns an immutable `RepoSnapshot`.
- **Infrastructure Adapter (`src/atl/code_analysis/infrastructure/python_ast_extractor.py`)**:
  - `PythonAstExtractor` implements `LanguageExtractorPort` (`language_name = "python"`, `supported_extensions = frozenset({".py"})`).
  - Uses stdlib `ast` and `tokenize` to extract PEP 695 `type` aliases, generic `type_params`, classes (`dataclass`, `protocol`, `enum`), fields, functions/methods (async, decorators, signatures), constants, imports, `__all__` re-exports, and test modules.
  - Reuses `parse_docstring` and `classify_context_and_layer` from `atl.code_analysis.domain`.
  - Returns `None` gracefully on `SyntaxError` during historical commit extraction.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+ source strings, frozen `RepoSnapshot` inputs, `ZonePolicy`).
  - [x] Every postcondition can fail on a buggy implementation (missing `Args:`/`Raises:`/`Returns:` parsing, non-reflexive diff, dropped `SyntaxError` guard, broken `classify_context_and_layer`, missing PEP 695 extraction).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/code_analysis/` tests `classification`, `docstring_parser`, and `diff_engine` with zero mocks.
- **State-Based Unit**: Tests `BuildRepoSnapshotUseCase` using in-memory `RevisionFileSourcePort` and `LanguageExtractorPort` fakes.
- **Property-Based (`Hypothesis`)**: Tests `diff_snapshots` reflexivity/symmetry and `parse_docstring` totality on arbitrary Unicode strings.
- **Shared Port Contract Suite**: `tests/contracts/test_language_extractor_port.py` runs identical assertions against both `InMemoryLanguageExtractorAdapter` and `PythonAstExtractor`, plus deep Python 3.12 AST feature tests.
- **Mutation Testing (`mutmut`)**: Zero surviving mutants across `src/atl/code_analysis/domain` and `src/atl/code_analysis/application`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: `classify_context_and_layer` works without repo-specific hardcoding
- **Given**: Module names under an arbitrary `root_pkg = "acme"` covering `shared_kernel`, `contracts`, `presentation`, `config`, and `<bc>.{domain,application,infrastructure}`.
- **When**: `classify_context_and_layer(module_name, "acme", zone_policy)` is called.
- **Then**: It returns the canonical `(context, layer)` tuple accurately with zero assumptions about any specific repository name.

### Scenario 2: `parse_docstring` parses Google-style sections into frozen `DocInfo`
- **Given**: A multi-line Google-style docstring with summary, `Args:`/`Arguments:`, `Attributes:`, `Returns:`, `Raises:`, and indented continuations.
- **When**: `parse_docstring(raw)` is called.
- **Then**: Returns a frozen `DocInfo` with structured tuple pairs for `args`, `attributes`, and `raises`, trimmed `summary`, and `returns` text.

### Scenario 3: `diff_snapshots` satisfies reflexivity and symmetry
- **Given**: Snapshots `snap_a` and `snap_b` with added, modified, and removed symbols.
- **When**: `diff_snapshots(snap_a, snap_a)`, `diff_snapshots(snap_a, snap_b)`, and `diff_snapshots(snap_b, snap_a)` execute.
- **Then**: Self-diff returns `[]`; forward `"added"` symbols match reverse `"removed"` symbols and forward `"removed"` symbols match reverse `"added"` symbols.

### Scenario 4: `update_lineage` tracks introduced and latest commit metadata
- **Given**: An empty lineage map and two ordered `CommitRecord` objects with overlapping `SymbolDelta` entries.
- **When**: `update_lineage` runs for each commit.
- **Then**: First commit sets `introduced_sha` and `last_sha`; second commit preserves `introduced_sha` and advances `last_sha` and `last_change`.

### Scenario 5: `BuildRepoSnapshotUseCase` skips unparseable files and routes by extension
- **Given**: A `RevisionFileSourcePort` containing a valid `.py` module, a broken-syntax `.py` module, a `.md` file, and a `test_*.py` module.
- **When**: `execute(...)` runs with `PythonAstExtractor`.
- **Then**: Valid source and test modules populate the returned `RepoSnapshot`, while broken `.py` and unsupported `.md` files are skipped cleanly without raising.

### Scenario 6: Shared Port Contract passes on both `InMemoryLanguageExtractorAdapter` and `PythonAstExtractor`
- **Given**: Both adapters implementing `LanguageExtractorPort`.
- **When**: `tests/contracts/test_language_extractor_port.py` runs.
- **Then**: Both pass identical assertions for `language_name`, `supported_extensions`, `extract_module`, `extract_test_module`, and `SyntaxError` resilience.

### Scenario 7: `PythonAstExtractor` extracts Python 3.12+ features
- **Given**: Python 3.12+ source containing PEP 695 `type Alias = ...`, generic classes, dataclasses, protocols, enums, async functions, decorators, constants, `__all__`, and relative imports.
- **When**: `PythonAstExtractor.extract_module(...)` runs.
- **Then**: Returned `ModuleSnapshot` captures all classes, functions, type aliases, constants, imports, and `re_exports` accurately.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `parse_docstring(raw)` | Any Unicode string or `None` | Never raises; returns valid frozen `DocInfo` |
| `diff_snapshots(s, s)` | Any `RepoSnapshot` | Returns `[]` (reflexivity) |
| `diff_snapshots(a, b)` vs `(b, a)` | Any pair of `RepoSnapshot` | `"added"` set of `(a, b)` equals `"removed"` set of `(b, a)` (symmetry) |
| `diff_snapshots(None, s)` | Any populated `RepoSnapshot` | Every symbol in `s` emits an `"added"` delta |
| `PythonAstExtractor.extract_module` | Syntactically invalid Python text | Returns `None` without raising |

## 6. Resilience & Failure Mode Scenarios

- **Broken WIP commit syntax**: `PythonAstExtractor.extract_module` and `extract_test_module` return `None` instead of aborting historical snapshot traversal.
- **Missing files in `RevisionFileSourcePort`**: `BuildRepoSnapshotUseCase` skips `None` file contents cleanly.

## 7. Regression Anchors

Not applicable. Wave 3 introduces the `code_analysis` bounded context for the first time.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero runtime telemetry emitted inside `code_analysis` in Wave 3.
- **Security**: `PythonAstExtractor` parses text statically with `ast.parse` (never executes code via `exec`/`eval` or imports analyzed modules).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 3. Pure domain and application logic is verified via static typing, `Hypothesis` properties, Shared Port Contracts, and `mutmut` with zero surviving mutants.
