---
id: ADR-0002
title: "Shared Kernel and Published Language Contracts"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "cross-cutting"
subdomain_tier: core-custom
kiss_tier: modular-monolith
gates:
  ddia: true           # defines immutable value objects and Published Language data contracts
  cross_context: false # Wave 1 defines immutable types only; isolation rules live in ADR-0001
  sre: false           # zero I/O adapters, network calls, or runtime services in Wave 1
  tmac: true           # RepoRelPath enforces path traversal safety at the trust boundary
  formal: false        # no distributed consensus, sagas, locks, or multi-step state machines
  llm: false           # no LLM or agent runtime interactions in Wave 1
supersedes: []
related:
  - ADR-0001
pre_yadr_minutes: []
---

# ADR-0002: Shared Kernel and Published Language Contracts

## Context

[ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md) established four independent Hexagonal Bounded Contexts (`git_history`, `code_analysis`, `atlas_synthesis`, `publishing`) that cannot import one another directly. Without shared primitives and immutable interchange contracts, every bounded context would duplicate SHA validation, path sanitization, `Result` error handling, and git/AST/atlas transfer records.

Canonical terms are maintained in [GLOSSARY.md](../GLOSSARY.md). All contract modules must stay pure (zero CLI, `subprocess`, `config`, or `pydantic_settings` imports), deeply immutable, strictly typed under `mypy --strict`, and compatible with `mutmut` 3.x mutation testing.

## Decision

> "We will populate `atl.shared_kernel` with pure validation helpers, a typed `Result` algebra, and frozen slotted value objects, and populate `atl.contracts` with deeply immutable frozen slotted Published Language dataclasses covering git history, AST snapshots, and atlas synthesis/rendering, so all four bounded contexts communicate exclusively through validated, hashable value types."

- `atl.shared_kernel` exposes `_validation` (`require_trimmed_non_empty`, `require_valid_sha`, `require_positive_int`), `result` (`Ok`, `Err`, `Result` via `TypeAlias` for `mutmut` compatibility), and `value_objects` (`CommitSha`, `BranchName`, `RepoRelPath`, `ModuleName`, `RefTag`).
- `atl.contracts` exposes `git_types` (`WORKTREE_REV`, `FileChange`, `CommitRecord`, `BranchRecord`), `ast_types` (`DocInfo`, `EMPTY_DOC`, `FieldInfo`, `FunctionInfo`, `ClassInfo`, `TypeAliasInfo`, `ConstantInfo`, `ModuleSnapshot`, `TestModuleInfo`, `RepoSnapshot`, `SymbolDelta`), and `atlas_types` (`SCHEMA_VERSION`, `ZoneRule`, `ZonePolicy`, `AtlasStats`, `RenderJob`).

## Alternatives Considered

### Alternative A: Mutable `dict` and Untyped Dataclasses
- **Pros:** Faster initial typing with fewer tuple conversions.
- **Cons:** Allows accidental cross-context mutation, breaks hashability, hides schema drift, and weakens `mypy --strict` guarantees.
- **Why rejected:** Undermines Published Language immutability and deterministic synthesis.

### Alternative B: Pydantic Models in `shared_kernel` and `contracts`
- **Pros:** Built-in JSON schema export and validation helpers.
- **Cons:** Adds runtime framework coupling inside the pure domain kernel and complicates `mutmut` 3.x runs.
- **Why rejected:** Violates purity of `shared_kernel` and `contracts`; stdlib frozen slotted dataclasses provide zero-overhead immutability.

## Consequences

### Positive
- Eliminates duplicate validation and error-handling boilerplate across all four bounded contexts.
- Guarantees path traversal safety for repository-relative paths at construction time via `RepoRelPath`.
- Supports deterministic equality, safe sharing across contexts, and zero-mock unit and property testing.

### Negative
- Requires converting mutable collections (`list`, `dict`) into immutable `tuple` structures at adapter boundaries.

### Neutral
- `CommitRecord` carries both `parent: str | None` and `parents: tuple[str, ...]` to preserve backward compatibility with single-parent callers while modeling merge commits accurately.

---

## Domain Model & Data Classification

- **Value Objects & Invariants (`atl.shared_kernel.value_objects`)**: Every value object uses `@dataclass(frozen=True, slots=True)` and validates in `__post_init__`.
  - `CommitSha`: 7 to 40 hexadecimal characters validated via `require_valid_sha`.
  - `BranchName`: trimmed non-empty string validated via `require_trimmed_non_empty`.
  - `RepoRelPath`: normalized POSIX relative path rejecting empty strings, leading `/`, `..` traversal segments, `\`, and NUL bytes.
  - `ModuleName`: trimmed non-empty dotted Python module identifier.
  - `RefTag`: matches `^(?:ADR|SPEC)-\d{3,4}$`.
- **Error Algebra (`atl.shared_kernel.result`)**: `Ok[T]` and `Err[E]` frozen slotted containers combined under `Result` (`TypeAlias` union rather than PEP 695 `type` statement to guarantee `mutmut` 3.x AST compatibility). Invalid value object construction raises `ValueError`.
- **Data Classification (`atl.contracts`)**: All contract DTOs represent deterministic, rebuildable derived data extracted from local git repositories. Zero persistent database or System of Record is introduced in Wave 1. `DocInfo` uses immutable `tuple[tuple[str, str], ...]` pairs instead of mutable `dict` fields. `SCHEMA_VERSION` starts at `"1.1"`.

## Security, Privacy & Threat Modeling (TMaC)

- **Trust Boundary**: Strings entering `RepoRelPath` originate from untrusted git output, CLI arguments, or external repository metadata.
- **Path Traversal Mitigation (`STRIDE`: Tampering / Information Disclosure)**: `RepoRelPath` rejects leading `/` (absolute paths), any `..` path component (directory traversal), backslashes `\` (cross-platform separator smuggling), and `\x00` (NUL byte injection) before any downstream filesystem adapter reads or writes artifacts.
- **Zero PII / Secrets**: Wave 1 contracts carry code metadata and git commit headers only, with no credentials, tokens, or network transport.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`shared_kernel` primitives and `contracts` Published Language jointly define ATL's pure cross-context type boundary)
- [x] All `gates.*` booleans explicitly declared; only `ddia` and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` constraints respected (`shared_kernel` and `contracts` import zero bounded contexts, `presentation`, `config`, or `pydantic_settings`)
- [x] Executable SDD and Classical TDD + `Hypothesis` + `mutmut` verification path clear for Phase 2 (`SPEC-0002`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md)
- Related Specs: [SPEC-0002](../specs/SPEC-0002-shared-kernel-and-published-language-contracts.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
- Context Map: [CONTEXT-MAP.md](../../CONTEXT-MAP.md)
