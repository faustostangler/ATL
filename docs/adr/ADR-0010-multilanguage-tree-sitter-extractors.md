---
id: ADR-0010
title: "Multi-Language Tree-Sitter Extractors and Polyglot Layout Detection"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "code_analysis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends derived AST snapshots across JS/TS/Go/Rust and excludes vendor/build artifacts from snapshot state
  cross_context: false # new extractors live inside code_analysis behind LanguageExtractorPort; presentation remains the sole Composition Root
  sre: true            # targeted abi3 wheels bound install footprint and vendor-dir filtering bounds per-commit parse latency and memory
  tmac: false          # static CST parsing of already-read in-memory source strings with zero code execution, shell calls, or network I/O
  formal: false        # deterministic single-file CST traversal, path classification, and vendor-prefix filtering without consensus or locks
  llm: false           # zero LLM or agent runtime interactions in tree-sitter extraction or layout detection
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0004
  - ADR-0009
pre_yadr_minutes: []
---

# ADR-0010: Multi-Language Tree-Sitter Extractors and Polyglot Layout Detection

## Context

`code_analysis` ships `LanguageExtractorPort` as the extension seam for non-Python languages (`ADR-0004`), yet `AtlasOrchestrator` wires only `PythonAstExtractor`. Real repositories inspected via local paths or remote URLs (`ADR-0009`) frequently contain TypeScript, JavaScript, Go, or Rust codebases whose manifests are `package.json`, `Cargo.toml`, or `go.mod` rather than `pyproject.toml`, and whose trees often hold large vendor or build directories (`node_modules/`, `dist/`, `target/`, `vendor/`).

Extracting symbols across those ecosystems requires native parser grammars without bloating installation size, polluting snapshots with generated artifacts, or coupling `code_analysis` to `presentation`. Canonical terms live in [GLOSSARY.md](../GLOSSARY.md) and [CONTEXT.md](../../src/atl/code_analysis/CONTEXT.md).

## Decision

> "We will add targeted `abi3` `tree-sitter` binary wheel dependencies and implement `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` behind `LanguageExtractorPort` inside `atl.code_analysis.infrastructure.tree_sitter_extractor`, filter ignored vendor/build directories inside `BuildRepoSnapshotUseCase`, generalize `classify_context_and_layer` for non-Python root packages, and extend `detect_repo_layout` / `detect_repo_layout_from_git` for polyglot manifests."

- Dependencies: targeted `abi3` binary wheels (`tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`, `tree-sitter-go`, `tree-sitter-rust`) instead of monolithic multi-language packs.
- `atl.code_analysis.infrastructure.tree_sitter_extractor`: `TypeScriptJsExtractor` (`.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`), `GoExtractor` (`.go`), `RustExtractor` (`.rs`), and `default_language_extractors() -> tuple[LanguageExtractorPort, ...]`.
- `atl.code_analysis.domain.classification`: generalize `classify_context_and_layer(module_name, root_pkg, zone_policy)` so empty/`"."` `root_pkg` classifies top-level directory (`services`, `pages`, `lib`, `cmd`, `internal`, `crates`, etc.) as `context` and detects Hexagonal layers when present.
- `atl.code_analysis.application.use_cases`: `BuildRepoSnapshotUseCase` skips ignored vendor/build paths (`node_modules/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.venv/`, `__pycache__/`, `coverage/`).
- `atl.presentation.composition`: polyglot `detect_repo_layout` and `detect_repo_layout_from_git` inspect `pyproject.toml`, `package.json`, `Cargo.toml`, and `go.mod` with `.` fallback; `AtlasOrchestrator.synthesize_payload(...)` wires `default_language_extractors()`.

## Alternatives Considered

### Alternative A: Monolithic Language Pack (`tree-sitter-language-pack` / `tree-sitter-languages`)
- **Pros:** Single package dependency bundling dozens of grammars.
- **Cons:** Ships large unused native binaries (tens of megabytes), carries heavier transitive wheel churn, and lags individual grammar releases or Python `abi3` compatibility.
- **Why rejected:** Targeted `abi3` wheels (`tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`, `tree-sitter-go`, `tree-sitter-rust`) cover ATL's required ecosystems with minimal footprint, deterministic ABI compatibility across Python 3.12+, and fast installs.

### Alternative B: Regex / Line-Based Static Heuristics
- **Pros:** Zero native wheel dependencies.
- **Cons:** Fragile on multiline signatures, nested generics, JSX/TSX syntax, doc comments, McCabe branches, and test annotations; high false-positive rate in call/import graphs.
- **Why rejected:** Tree-sitter concrete syntax trees provide exact node spans, deterministic structural extraction, and error-tolerant parsing on WIP commits.

## Consequences

### Positive
- Polyglot repositories (Python, TypeScript, JavaScript, Go, Rust) produce unified `ModuleSnapshot` and `TestModuleInfo` contracts without changing `atlas_synthesis` or `publishing`.
- Skipping vendor/build directories keeps snapshots compact and prevents generated files from skewing metrics or lineage deltas.
- `PythonAstExtractor` remains unchanged for Python 3.12+ fidelity (PEP 695 aliases, `ast` docstrings).

### Negative
- Adds five small native `abi3` wheel runtime dependencies for `tree-sitter` grammar bindings.

### Neutral
- Single-language Python repositories retain identical layout detection, classification, and snapshot outputs.

---

## Domain Model & Data Classification

- **Published Language Alignment**: `TypeScriptJsExtractor`, `GoExtractor`, and `RustExtractor` emit the existing frozen `ModuleSnapshot`, `ClassInfo`, `FunctionInfo`, `FieldInfo`, `DocInfo`, and `TestModuleInfo` contracts from `atl.contracts.ast_types`. Zero schema-breaking fields are added.
- **Derived Data Classification**: All multi-language module snapshots, symbol deltas, and lineage entries remain deterministic, rebuildable derived data produced purely from source text and commit history. No new persistent System of Record is introduced.
- **Unified Structural Mapping**:
  - Container declarations (`class`, `interface`, `struct`, `trait`, `enum`, `type` alias where applicable) map to `ClassInfo` with `kind`, `type_params`, `fields`, `methods`, `enum_members`, `doc`, and `[lineno, end_lineno]`.
  - Functions and methods map to `FunctionInfo` with `signature`, `is_async`, `is_method`, `lineno`, `end_lineno`, `doc`, `calls`, `raises` (throws/panics), and McCabe `complexity`.
  - Relative imports (`./`, `../`, module-local crate/package paths) populate `internal_imports`; bare/external package specifiers populate `external_imports`.
  - Test discovery maps `*.test.*`, `*.spec.*`, `__tests__/*`, `*_test.go`, and Rust `#[test]` functions into `TestModuleInfo`.
- **Polyglot Classification Rules**: When `root_pkg` is empty or `"."`, `classify_context_and_layer` treats the first module segment (such as `services`, `pages`, `lib`, `cmd`, `internal`, `crates`) as `context`, recognizes Hexagonal sublayers (`domain`, `application`, `infrastructure`, `presentation`) at segment index 1 when present, and applies `ZonePolicy` overrides identically.
- **Ignored Vendor/Build Artifact Filtering**: `BuildRepoSnapshotUseCase` excludes any repository path containing an ignored segment (`node_modules`, `dist`, `build`, `.next`, `target`, `vendor`, `.venv`, `__pycache__`, `coverage`) before invoking `read_file_at_rev` or extractors.

## Resilience, SRE & Capacity

- **Dependency Footprint & ABI Stability**: Selecting targeted `abi3` binary wheels (`tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`, `tree-sitter-go`, `tree-sitter-rust`) keeps wheel downloads small, avoids C compiler toolchains at install time, and stays ABI-compatible across Python 3.12+ minor upgrades without pulling unused grammars from monolithic packs.
- **Per-Commit Latency & Memory Bounding**: Filtering ignored vendor/build directories (`node_modules/`, `dist/`, `build/`, `.next/`, `target/`, `vendor/`, `.venv/`, `__pycache__/`, `coverage/`) before file reads prevents traversing thousands of generated or third-party files per revision snapshot, bounding both git/GitHub API I/O and CST memory allocation.
- **Graceful Degradation on Syntax Errors**: Tree-sitter parsers recover cleanly from partial syntax errors inside historical WIP commits; extractors return `None` only on unrecoverable/empty failures so timeline synthesis never aborts.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and CLI synthesis).

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (targeted `abi3` `tree-sitter` adapters, vendor filtering, polyglot classification, and manifest layout detection together enable multi-language Atlas synthesis)
- [x] All `gates.*` booleans explicitly declared; only `ddia` and `sre` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (`code_analysis` remains decoupled from `git_history`, `atlas_synthesis`, and `publishing`; `presentation` wires `default_language_extractors()`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0010`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0009](./ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md)
- Related Specs: [SPEC-0010](../specs/SPEC-0010-multilanguage-tree-sitter-extractors.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/code_analysis/CONTEXT.md)
