# SPEC-0010: Multi-Language Tree-Sitter Extractors and Polyglot Layout Detection

**Linked ADR:** [ADR-0010](../adr/ADR-0010-multilanguage-tree-sitter-extractors.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** code_analysis / presentation

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 13 of ATL (Code Atlas), implementing multi-language `tree-sitter` extraction, vendor/build filtering, polyglot classification, and manifest layout detection decided in [ADR-0010](../adr/ADR-0010-multilanguage-tree-sitter-extractors.md):

1. Targeted `abi3` binary wheel dependencies in `pyproject.toml`: `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`, `tree-sitter-go`, and `tree-sitter-rust`.
2. Generalized `classify_context_and_layer(module_name, root_pkg, zone_policy)` in `src/atl/code_analysis/domain/classification.py`.
3. Ignored vendor/build directory filtering in `BuildRepoSnapshotUseCase` (`src/atl/code_analysis/application/use_cases.py`).
4. Multi-language CST extractors in `src/atl/code_analysis/infrastructure/tree_sitter_extractor.py`:
   - `TypeScriptJsExtractor` (`.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`)
   - `GoExtractor` (`.go`)
   - `RustExtractor` (`.rs`)
   - `default_language_extractors() -> tuple[LanguageExtractorPort, ...]`
5. Polyglot `detect_repo_layout` and `detect_repo_layout_from_git` inspecting `pyproject.toml`, `package.json`, `Cargo.toml`, and `go.mod` with `.` fallback, and wiring `default_language_extractors()` into `AtlasOrchestrator.synthesize_payload(...)`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Polyglot Classification (`src/atl/code_analysis/domain/classification.py`)**:
  - `classify_context_and_layer(module_name: str, root_pkg: str, zone_policy: ZonePolicy | None = None) -> tuple[str, str]`
  - When `root_pkg` is empty (`""`) or `"."`, no prefix is stripped; the first non-empty path/module segment (for example `services`, `pages`, `lib`, `cmd`, `internal`, `crates`) is returned as `context`.
  - When `len(parts) >= 2` and `parts[1]` is a canonical Hexagonal layer (`domain`, `application`, `infrastructure`, `presentation`), that layer is returned; otherwise `zone_policy.classify_zone(module_name)` (when supplied) or `"module"` applies.
  - When `root_pkg` is a non-empty Python package name (not `"."`), existing prefix-stripping and root-special context behavior remains preserved.
- **Vendor & Build Path Filtering (`src/atl/code_analysis/application/use_cases.py`)**:
  - `BuildRepoSnapshotUseCase` skips any `repo_path` containing a path segment matching the ignored set:
    `node_modules`, `dist`, `build`, `.next`, `target`, `vendor`, `.venv`, `__pycache__`, `coverage`.
  - Filtering executes before `read_file_at_rev` and before extractor dispatch for both source and test enumeration.
- **Tree-Sitter Extractors (`src/atl/code_analysis/infrastructure/tree_sitter_extractor.py`)**:
  - `TypeScriptJsExtractor`:
    - `language_name == "typescript"`
    - `supported_extensions == frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})`
    - Extracts classes, interfaces, type aliases, enums, functions, methods, signatures, `[lineno, end_lineno]`, JSDoc/doc comments, McCabe CC, call targets, `throw` expressions, relative `internal_imports` vs bare `external_imports`, and test files matching `*.test.*`, `*.spec.*`, or `__tests__/*`.
  - `GoExtractor`:
    - `language_name == "go"`
    - `supported_extensions == frozenset({".go"})`
    - Extracts structs, interfaces, receiver methods, package functions, signatures, `[lineno, end_lineno]`, leading `//` doc comments, McCabe CC, call targets, `panic`/error return markers as raises when present, module/local `internal_imports` vs external `external_imports`, and `*_test.go` test functions (`Test*`, `Benchmark*`, `Fuzz*`).
  - `RustExtractor`:
    - `language_name == "rust"`
    - `supported_extensions == frozenset({".rs"})`
    - Extracts structs, enums, traits, `impl` methods, free functions, signatures, `[lineno, end_lineno]`, `///`/`//!` doc comments, McCabe CC, call targets, `panic!` calls as raises when present, `crate::`/`super::`/`self::` `internal_imports` vs external crate `external_imports`, and `#[test]` functions (including inline `#[cfg(test)]` modules or test files).
  - `default_language_extractors() -> tuple[LanguageExtractorPort, ...]`:
    - Returns `(PythonAstExtractor(), TypeScriptJsExtractor(), GoExtractor(), RustExtractor())`.
  - All three new extractors conform structurally to `LanguageExtractorPort`, perform zero code execution, and return `ModuleSnapshot | None` and `TestModuleInfo | None` using immutable `atl.contracts.ast_types` records.
- **Polyglot Layout Detection & Wiring (`src/atl/presentation/composition.py`)**:
  - `detect_repo_layout(repo_root: Path) -> RepoLayout` and `detect_repo_layout_from_git(git_repo, rev, fallback_name, repo_root) -> RepoLayout` inspect manifests in deterministic order:
    1. `pyproject.toml` (existing Python rules and `[tool.atl]` overrides).
    2. `package.json` (reads `name`; chooses `src` if present else `.`; sets `root_pkg = "."` when no Python package exists).
    3. `Cargo.toml` (reads `[package].name`; chooses `src` or `crates` if present else `.`; sets `root_pkg = "."`).
    4. `go.mod` (reads `module` path basename; chooses `.` root; sets `root_pkg = "."`).
    5. Fallback `.` root when none of the manifests define a Python package layout.
  - `AtlasOrchestrator.synthesize_payload(...)` passes `default_language_extractors()` to `BuildRepoSnapshotUseCase`.
- **Error Algebra**: Reuses `CodeAnalysisError` hierarchy; zero new generic exception classes.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (targeted `abi3` wheels installed, standard UTF-8 source strings, local or git-tree manifests).
  - [x] Every postcondition can fail on a buggy implementation (missing vendor filter lets `node_modules/` through, empty `root_pkg` breaks `classify_context_and_layer`, missing extractor extension fails routing, relative imports misclassified as external, missing manifest detection fails to set `.` root, `AtlasOrchestrator` still hardcodes `(PythonAstExtractor(),)`).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/code_analysis/` tests generalized `classify_context_and_layer` with empty/`"."` `root_pkg` and non-Python directory layouts (`services`, `pages`, `lib`, `cmd`, `internal`, `crates`), plus Hexagonal sublayer detection.
- **State-Based Unit**: Tests `BuildRepoSnapshotUseCase` with ignored vendor/build paths verifying `read_file_at_rev` is never called for excluded segments.
- **Shared Port Contract Suite**: `tests/contracts/test_language_extractor_port.py` runs `LanguageExtractorPort` contract checks against `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` alongside `PythonAstExtractor`.
- **Extractor Feature Tests**: Dedicated unit tests exercise TS/TSX/JS classes, interfaces, methods, doc comments, McCabe CC, calls, throws, relative vs bare imports, and `*.test.*`/`*.spec.*`/`__tests__/*`; Go structs, interfaces, methods, comments, CC, imports, and `*_test.go`; Rust structs, traits, enums, impl methods, doc comments, CC, `crate::` vs external imports, and `#[test]`.
- **Property-Based (`Hypothesis`)**: Verifies `classify_context_and_layer` never raises on arbitrary slash/dot module identifiers and always returns non-empty `(context, layer)` tuples when input contains a valid segment.
- **Composition Root Integration**: Tests `detect_repo_layout` and `detect_repo_layout_from_git` for `pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod`, and fallback `.` root, plus `AtlasOrchestrator.synthesize_payload` routing multi-language files through `default_language_extractors()`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: Polyglot `classify_context_and_layer` with empty or `"."` `root_pkg`
- **Given**: Module names such as `services.billing.domain.invoice`, `cmd.server.main`, `crates.core.lib`, and `pages.home`.
- **When**: `classify_context_and_layer(module_name, root_pkg, zone_policy)` is called with `root_pkg=""` or `root_pkg="."`.
- **Then**: Returns `("services", "domain")`, `("cmd", "module")`, `("crates", "module")`, and `("pages", "module")` (or the `ZonePolicy`-assigned layer when overridden).

### Scenario 2: `BuildRepoSnapshotUseCase` skips ignored vendor and build directories
- **Given**: A `RevisionFileSourcePort` listing valid source files alongside paths under `node_modules/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.venv/`, `__pycache__/`, and `coverage/`.
- **When**: `execute(...)` runs.
- **Then**: Only non-ignored source and test files are read and parsed; `read_file_at_rev` is never called for any ignored path.

### Scenario 3: `TypeScriptJsExtractor` extracts symbols, imports, metrics, and tests
- **Given**: TypeScript/TSX/JS source containing a JSDoc comment, exported class/interface, async method with conditional branches, call expression, `throw new Error(...)`, relative import (`./helper`), and bare import (`react`); plus `auth.test.ts`, `nav.spec.tsx`, and `__tests__/util.js`.
- **When**: `extract_module(...)` and `extract_test_module(...)` execute.
- **Then**: Returned `ModuleSnapshot` captures classes/interfaces, methods with signatures, line ranges, doc comments, McCabe CC `> 1`, calls, raises, relative imports in `internal_imports`, and bare imports in `external_imports`; `TestModuleInfo` captures discovered test names.

### Scenario 4: `GoExtractor` extracts structs, interfaces, methods, imports, and `*_test.go`
- **Given**: Go source with package doc comment, struct, interface, receiver method containing `if`/`for`, call expressions, local and stdlib/third-party imports, and a `*_test.go` file with `func TestHandle(t *testing.T)`.
- **When**: `extract_module(...)` and `extract_test_module(...)` execute.
- **Then**: Returned `ModuleSnapshot` records struct/interface `ClassInfo`, receiver method `FunctionInfo`, line ranges, doc comment, McCabe CC `> 1`, calls, and classified imports; `TestModuleInfo` includes `TestHandle`.

### Scenario 5: `RustExtractor` extracts structs, traits, enums, impl methods, imports, and `#[test]`
- **Given**: Rust source with `///` doc comments, struct, enum, trait, `impl` block method with `match`/`if`, `panic!`, `use crate::domain::User;` and `use serde::Serialize;`, and a `#[test] fn parses_valid_input()`.
- **When**: `extract_module(...)` and `extract_test_module(...)` execute.
- **Then**: Returned `ModuleSnapshot` captures struct/enum/trait `ClassInfo`, impl method `FunctionInfo`, line ranges, doc comments, McCabe CC `> 1`, calls, raises, `crate::` in `internal_imports`, `serde` in `external_imports`; `TestModuleInfo` includes `parses_valid_input`.

### Scenario 6: Polyglot `detect_repo_layout` and `detect_repo_layout_from_git`
- **Given**: Repositories (local and git-tree) containing `package.json`, `Cargo.toml`, `go.mod`, `pyproject.toml`, or no manifest at all.
- **When**: `detect_repo_layout` and `detect_repo_layout_from_git` execute.
- **Then**: Each manifest resolves the canonical `repo_name`, `src_root`, `root_pkg`, and `tests_root`, falling back to `.` root when no Python package root exists.

### Scenario 7: `default_language_extractors()` wired into `AtlasOrchestrator`
- **Given**: A polyglot repository containing `.py`, `.ts`, `.go`, and `.rs` files.
- **When**: `AtlasOrchestrator.synthesize_payload(...)` executes.
- **Then**: `BuildRepoSnapshotUseCase` receives `default_language_extractors()` and the resulting payload includes extracted modules across all four languages.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `classify_context_and_layer(name, "")` | Empty `root_pkg` | First non-empty segment becomes `context`; never raises |
| `classify_context_and_layer(name, ".")` | Dot `root_pkg` | Same behavior as empty `root_pkg`; detects Hexagonal layer at index 1 |
| Ignored path prefix/segment | `node_modules/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.venv/`, `__pycache__/`, `coverage/` | Excluded before `read_file_at_rev` |
| Relative vs bare import (TS/JS) | `./foo`, `../bar` vs `lodash` | Relative -> `internal_imports`; bare -> `external_imports` |
| Local vs external import (Rust) | `crate::*`, `super::*`, `self::*` vs `tokio::*` | Local -> `internal_imports`; external -> `external_imports` |
| `default_language_extractors()` | Extension lookup | Covers `.py`, `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.go`, `.rs` |

## 6. Resilience & Failure Mode Scenarios

- **Partial syntax errors in historical commits**: `tree-sitter` parses tolerant CSTs; empty/unrecoverable failures return `None` without aborting snapshot history.
- **Large vendor/build trees**: Segment filtering stops `BuildRepoSnapshotUseCase` from fetching or parsing vendor/generated artifacts.
- **Malformed manifests (`package.json`, `Cargo.toml`, `go.mod`, `pyproject.toml`)**: Layout detectors catch decode/parse errors and fall back cleanly to `.` root and repository folder name.
- **Missing `tests/` directory**: Layout detectors avoid failing when tests are colocated (such as `*_test.go`, `*.test.ts`, or inline Rust `#[test]` modules).

## 7. Regression Anchors

- Existing Python repositories using `pyproject.toml` and `src/<pkg>/__init__.py` continue producing identical `RepoLayout`, `classify_context_and_layer`, and `PythonAstExtractor` outputs.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero new runtime network calls or external telemetry emitted inside `code_analysis`.
- **Security**: Static CST parsing only (zero `exec`, `eval`, subprocess calls, or imports of analyzed repositories). Native dependencies are limited to targeted `abi3` `tree-sitter` binary wheels per [ADR-0010](../adr/ADR-0010-multilanguage-tree-sitter-extractors.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 13.
