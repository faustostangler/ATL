---
id: ADR-0004
title: "Language Extractor Port and Python AST Engine"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "code_analysis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # defines AST snapshot extraction, classification, diffing, and lineage rules
  cross_context: false # confined to code_analysis emitting existing atl.contracts records
  sre: false           # zero external network I/O; file reads go through RevisionFileSourcePort
  tmac: false          # analyzes already-read in-memory source text without shell or filesystem access
  formal: false        # pure deterministic AST parsing and snapshot diffing
  llm: false           # no LLM or agent runtime interactions in code_analysis
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0003
pre_yadr_minutes: []
---

# ADR-0004: Language Extractor Port and Python AST Engine

## Context

The `code_analysis` bounded context parses source files across revisions, classifies modules into architectural contexts and Hexagonal layers, computes symbol-level deltas between `RepoSnapshot` objects, and tracks symbol lineage over commits. It must stay independent from `git_history`, `atlas_synthesis`, and `publishing` (`ADR-0001`) and emit immutable Published Language records from `atl.contracts` (`ADR-0002`).

Binding analysis directly to Python's `ast` module inside use cases would block future multi-language extraction (for example, `tree-sitter` grammars in V2) and couple `code_analysis` to `git_history`'s concrete adapter. Canonical terms live in [CONTEXT.md](../../src/atl/code_analysis/CONTEXT.md).

## Decision

> "We will define `LanguageExtractorPort` and `RevisionFileSourcePort` in `atl.code_analysis.application.ports` as the V2 `tree-sitter` multi-language extension seam, ship a pure stdlib Python 3.12+ `PythonAstExtractor` adapter in V1 that degrades gracefully on historical `SyntaxError`s, and keep context classification, Google-style docstring parsing, snapshot diffing, lineage updates, and cross-module field composition inside `atl.code_analysis.domain`."

- `domain/errors.py`: `CodeAnalysisError`, `UnsupportedLanguageError`, `SyntaxExtractionError`.
- `domain/classification.py`: repo-agnostic `classify_context_and_layer`.
- `domain/docstring_parser.py`: total `parse_docstring` returning frozen `DocInfo`.
- `domain/diff_engine.py`: pure `diff_snapshots`, `update_lineage`, and `attach_compositions`.
- `application/ports.py`: `LanguageExtractorPort` and `RevisionFileSourcePort` protocols.
- `application/use_cases.py`: `BuildRepoSnapshotUseCase`.
- `infrastructure/python_ast_extractor.py`: `PythonAstExtractor`.

## Alternatives Considered

### Alternative A: Adopt `tree-sitter` in V1
- **Pros:** Uniform CST query engine across Python, TypeScript, Go, and Rust from day one.
- **Cons:** Introduces native grammar wheel dependencies and loses exact Python 3.12+ stdlib `ast` fidelity for PEP 695 aliases and docstring node rules.
- **Why rejected:** Unnecessary V1 complexity when `LanguageExtractorPort` preserves a clean V2 `tree-sitter` extension seam.

### Alternative B: Import `GitRepositoryPort` Directly From `git_history`
- **Pros:** Reuses the existing protocol without declaring `RevisionFileSourcePort`.
- **Cons:** Violates `import-linter` bounded-context independence between `code_analysis` and `git_history`.
- **Why rejected:** Breaks ADR-0001 isolation; `RevisionFileSourcePort` uses structural typing (`Protocol`) so `presentation` wires any `GitRepositoryPort` adapter with zero coupling.

## Consequences

### Positive
- Enables future V2 `tree-sitter` extractors by adding infrastructure adapters implementing `LanguageExtractorPort`.
- Keeps historical snapshot builds resilient when older commits contain WIP `SyntaxError` files.
- Keeps domain classification, docstring parsing, diffing, and lineage pure and `mutmut`-verified.

### Negative
- Requires a thin structural protocol (`RevisionFileSourcePort`) mirroring two read methods from `GitRepositoryPort`.

### Neutral
- Repo-specific naming rules stay outside `code_analysis` and flow in dynamically through `ZonePolicy` and `root_pkg`.

---

## Domain Model & Data Classification

- **Published Language Alignment**: `code_analysis` consumes `CommitRecord` and `ZonePolicy` and produces frozen `DocInfo`, `ModuleSnapshot`, `TestModuleInfo`, `RepoSnapshot`, and `SymbolDelta` objects from `atl.contracts`.
- **Derived Data Classification**: Every snapshot, delta, and lineage table is deterministic, rebuildable derived data produced purely from source text and commit history. Zero persistent System of Record is introduced in Wave 3.
- **Error Algebra**: `CodeAnalysisError` root with `UnsupportedLanguageError` (extension has no registered extractor) and `SyntaxExtractionError` (syntax failure during strict extraction). In historical revision traversal, `PythonAstExtractor.extract_module` returns `None` on `SyntaxError` so WIP commits do not abort timeline construction.
- **Total Docstring Parsing**: `parse_docstring(raw)` accepts `None` or arbitrary Unicode text and always returns a valid frozen `DocInfo` matching Wave 1 tuple pairs (`args`, `raises`, `attributes`).
- **Diffing & Lineage Invariants**: `diff_snapshots(snap, snap)` produces an empty delta list (reflexivity). Swapping `old_snap` and `new_snap` flips `"added"` and `"removed"` deltas cleanly (symmetry).

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`LanguageExtractorPort`, `PythonAstExtractor`, and pure analysis/diff domain form one cohesive bounded context)
- [x] All `gates.*` booleans explicitly declared; only `ddia` Annex section emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (zero imports from `git_history`, `atlas_synthesis`, or `publishing`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0004`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md)
- Related Specs: [SPEC-0004](../specs/SPEC-0004-language-extractor-port-and-python-ast-engine.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/code_analysis/CONTEXT.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
