# SPEC-0002: Shared Kernel and Published Language Contracts

**Linked ADR:** [ADR-0002](../adr/ADR-0002-shared-kernel-and-published-language-contracts.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** cross-cutting

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 1 of ATL (Code Atlas), implementing the pure `atl.shared_kernel` primitives and `atl.contracts` Published Language DTOs decided in [ADR-0002](../adr/ADR-0002-shared-kernel-and-published-language-contracts.md):

1. Validation helpers in `src/atl/shared_kernel/_validation.py`.
2. Explicit typed `Result` algebra (`Ok`, `Err`, `Result`) in `src/atl/shared_kernel/result.py`.
3. Frozen slotted value objects (`CommitSha`, `BranchName`, `RepoRelPath`, `ModuleName`, `RefTag`) in `src/atl/shared_kernel/value_objects.py`.
4. Published Language contract modules: `git_types.py`, `ast_types.py`, and `atlas_types.py` under `src/atl/contracts/`.
5. Sorted `__all__` exports in `src/atl/shared_kernel/__init__.py` and `src/atl/contracts/__init__.py`.
6. Scoped `[tool.mutmut]` configuration achieving zero surviving mutants across `shared_kernel` and `contracts`.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Shared Kernel Validation (`src/atl/shared_kernel/_validation.py`)**:
  - `require_trimmed_non_empty(value: str, field_name: str) -> str`: strips whitespace; raises `ValueError` if empty.
  - `require_valid_sha(value: str, field_name: str) -> str`: strips and lowercases; accepts 7–40 hexadecimal characters (`^[0-9a-f]{7,40}$`); raises `ValueError` otherwise.
  - `require_positive_int(value: int, field_name: str) -> int`: rejects `bool` and integers `<= 0` with `ValueError`.
- **Result Algebra (`src/atl/shared_kernel/result.py`)**:
  - `Ok[T](value: T)` and `Err[E](error: E)` are frozen slotted dataclasses.
  - `Result: TypeAlias = Ok[T] | Err[E]` (uses `TypeAlias` rather than PEP 695 `type` statement for `mutmut` 3.x compatibility).
  - Properties & methods: `is_ok`, `is_err`, `unwrap`, `unwrap_err`, `map`, `map_err`, `and_then`.
  - Calling `Ok.unwrap_err()` or `Err.unwrap()` raises `ValueError`.
- **Value Objects (`src/atl/shared_kernel/value_objects.py`)**:
  - All frozen and slotted (`@dataclass(frozen=True, slots=True)`).
  - `CommitSha(value: str)`: validated via `require_valid_sha`.
  - `BranchName(value: str)`: validated via `require_trimmed_non_empty`.
  - `RepoRelPath(value: str)`: rejects empty/whitespace, leading `/`, any `..` segment, `\`, and `\x00` with `ValueError`.
  - `ModuleName(value: str)`: validated via `require_trimmed_non_empty`.
  - `RefTag(value: str)`: trimmed non-empty string matching `^(?:ADR|SPEC)-\d{3,4}$`; raises `ValueError` otherwise.
- **Published Language Contracts (`src/atl/contracts/`)**:
  - All contract DTOs use `@dataclass(frozen=True, slots=True)` and immutable `tuple` collections.
  - `git_types.py`:
    - `WORKTREE_REV: str = "WORKTREE"`
    - `FileChange(status: str, repo_path: str)`
    - `CommitRecord(sha: str, short_sha: str, parent: str | None, parents: tuple[str, ...], iso_date: str, file_ts: int, author: str, subject: str, body: str, refs: tuple[str, ...], changed_files: tuple[FileChange, ...])`
    - `BranchRecord(name: str, tip_sha: str, full_tip_sha: str, is_default: bool, is_current: bool, commit_shas: tuple[str, ...])`
  - `ast_types.py`:
    - `DocInfo(summary: str = "", args: tuple[tuple[str, str], ...] = (), returns: str = "", raises: tuple[tuple[str, str], ...] = (), attributes: tuple[tuple[str, str], ...] = (), notes: str = "")`
    - `EMPTY_DOC: DocInfo = DocInfo()`
    - `FieldInfo(name: str, type_annotation: str = "", default: str | None = None, description: str = "")`
    - `FunctionInfo(name: str, signature: str, doc: DocInfo = EMPTY_DOC, is_async: bool = False, is_method: bool = False, is_classmethod: bool = False, is_staticmethod: bool = False, is_property: bool = False, decorators: tuple[str, ...] = (), lineno: int = 1)`
    - `ClassInfo(name: str, bases: tuple[str, ...] = (), doc: DocInfo = EMPTY_DOC, fields: tuple[FieldInfo, ...] = (), methods: tuple[FunctionInfo, ...] = (), is_dataclass: bool = False, is_protocol: bool = False, is_enum: bool = False, lineno: int = 1)`
    - `TypeAliasInfo(name: str, value: str, doc: DocInfo = EMPTY_DOC, lineno: int = 1)`
    - `ConstantInfo(name: str, value: str, type_annotation: str = "", doc: DocInfo = EMPTY_DOC, lineno: int = 1)`
    - `ModuleSnapshot(module: str, path: str, doc: DocInfo = EMPTY_DOC, classes: tuple[ClassInfo, ...] = (), functions: tuple[FunctionInfo, ...] = (), type_aliases: tuple[TypeAliasInfo, ...] = (), constants: tuple[ConstantInfo, ...] = (), imports: tuple[str, ...] = (), re_exports: tuple[str, ...] = ())` with `@property def is_populated(self) -> bool` returning `True` iff at least one of `classes`, `functions`, `type_aliases`, or `constants` is non-empty.
    - `TestModuleInfo(module: str, path: str, test_names: tuple[str, ...] = (), doc: DocInfo = EMPTY_DOC)`
    - `RepoSnapshot(rev: str, commit_sha: str, modules: tuple[ModuleSnapshot, ...] = (), test_modules: tuple[TestModuleInfo, ...] = ())`
    - `SymbolDelta(module: str, symbol: str, kind: str, change: Literal["added", "modified", "removed", "renamed"], detail: str = "")`
  - `atlas_types.py`:
    - `SCHEMA_VERSION: str = "1.1"`
    - `ZoneRule(pattern: str, zone: str, match_kind: Literal["exact", "prefix", "suffix"] = "exact")`
    - `ZonePolicy(rules: tuple[ZoneRule, ...], default_zone: str = "Bounded Contexts")` with `@classmethod def default_hexagonal(cls, root_pkg: str) -> ZonePolicy` and `def classify_zone(self, context: str) -> str`
    - `AtlasStats(commit_count: int, branch_count: int, module_count: int, class_count: int, function_count: int, test_count: int)`
    - `RenderJob(output_dir: str, title: str, schema_version: str = SCHEMA_VERSION, rev: str = WORKTREE_REV)`
- **Error Algebra**: Validation failures raise `ValueError` with a descriptive message naming the offending field. Runtime recoverable failures in later waves return `Result[T, E]`.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard strings, ints, tuples, Python 3.12+).
  - [x] Every postcondition can fail on a buggy implementation (missing strip, allowing `..` or `/`, allowing `bool` in `require_positive_int`, inverted `is_ok`/`is_err`, broken `is_populated`, wrong `ZonePolicy` match order, missing merge parent in `CommitRecord`, or surviving mutant).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/shared_kernel/` and `tests/unit/contracts/` test pure helpers, `Result` combinators, value objects, and contract DTOs with zero mocks.
- **State-Based Unit**: Verifies immutability (`FrozenInstanceError`), `EMPTY_DOC`, `ModuleSnapshot.is_populated`, double-parent `CommitRecord`, and `ZonePolicy.classify_zone`.
- **Property-Based (`Hypothesis`)**: Verifies `Result` functor/monad laws (`map`, `map_err`, `and_then`), `CommitSha` normalization/rejection, and `RepoRelPath` traversal rejection across generated inputs.
- **Mutation Testing (`mutmut`)**: Zero surviving mutants across `src/atl/shared_kernel` and `src/atl/contracts` using scoped `[tool.mutmut]` configuration.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: Validation helpers reject empty, malformed, and non-positive inputs
- **Given**: Raw string or integer inputs.
- **When**: `require_trimmed_non_empty`, `require_valid_sha`, or `require_positive_int` is called.
- **Then**: Valid inputs return normalized values; whitespace-only strings, non-hex or wrong-length SHAs, `bool` values, `0`, and negative ints raise `ValueError`.

### Scenario 2: `Result` algebra enforces Ok/Err semantics and combinators
- **Given**: An `Ok(value)` or `Err(error)` instance.
- **When**: `is_ok`, `is_err`, `unwrap`, `unwrap_err`, `map`, `map_err`, and `and_then` are invoked.
- **Then**: `Ok` transforms values via `map` and `and_then`, passes `map_err` unchanged, and raises `ValueError` on `unwrap_err`; `Err` transforms errors via `map_err`, short-circuits `map` and `and_then`, and raises `ValueError` on `unwrap`.

### Scenario 3: `RepoRelPath` blocks absolute paths and traversal sequences
- **Given**: Candidate path strings `"/etc/passwd"`, `"../secret.py"`, `"a/../../b.py"`, `"dir\\file.py"`, `"a\x00b"`, and `"   "`.
- **When**: `RepoRelPath(candidate)` is constructed.
- **Then**: Every unsafe candidate raises `ValueError`, while `"src/atl/config.py"` and `"docs/GLOSSARY.md"` succeed and are frozen.

### Scenario 4: `RefTag` accepts only canonical ADR and SPEC identifiers
- **Given**: Candidate tag strings `"ADR-001"`, `"ADR-0002"`, `"SPEC-0001"`, `"SPEC-123"`, `"RFC-001"`, `"ADR-12"`, and `"SPEC-12345"`.
- **When**: `RefTag(candidate)` is constructed.
- **Then**: The first four succeed; the last three raise `ValueError`.

### Scenario 5: `CommitRecord` preserves single and merge parent topology
- **Given**: A merge commit with two parent SHAs `("aaa1111", "bbb2222")`, `parent="aaa1111"`, and a `FileChange` tuple.
- **When**: `CommitRecord` is constructed.
- **Then**: `record.parent == "aaa1111"`, `record.parents == ("aaa1111", "bbb2222")`, and `WORKTREE_REV == "WORKTREE"`.

### Scenario 6: `ModuleSnapshot.is_populated` distinguishes empty and populated modules
- **Given**: One `ModuleSnapshot` with empty symbol tuples and another containing at least one class, function, type alias, or constant.
- **When**: `snapshot.is_populated` is accessed.
- **Then**: It returns `False` for the empty module and `True` for every populated variant.

### Scenario 7: `ZonePolicy` classifies exact, prefix, and suffix rules with default fallback
- **Given**: `ZonePolicy.default_hexagonal(root_pkg)` or a custom `ZonePolicy` containing exact, prefix, and suffix `ZoneRule` entries.
- **When**: `classify_zone(context)` is called.
- **Then**: Rules evaluate in declared order and return the first matching `rule.zone`, or `default_zone` when no rule matches.

### Scenario 8: Contract DTOs and `EMPTY_DOC` are deeply immutable
- **Given**: `EMPTY_DOC`, `DocInfo`, `AtlasStats`, `RenderJob`, `BranchRecord`, `RepoSnapshot`, and `SymbolDelta`.
- **When**: An attribute reassignment is attempted.
- **Then**: Python raises `FrozenInstanceError`.

### Scenario 9: Exports and Stage 3 fitness gates remain green with zero surviving mutants
- **Given**: Wave 1 packages and tests are complete.
- **When**: `uv run pytest --cov`, `uv run lint-imports`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, and `uv run mutmut run` execute.
- **Then**: All checks pass with exit code `0`, both `shared_kernel.__init__` and `contracts.__init__` expose sorted `__all__`, and `mutmut` reports zero surviving mutants in `shared_kernel` and `contracts`.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `CommitSha` | 7–40 hex chars (upper or lower) | Stored lowercase, unchanged length |
| `CommitSha` | `< 7` or `> 40` chars or non-hex | Raises `ValueError` |
| `RepoRelPath` | Leading `/`, `..` segment, `\`, `\x00`, blank | Raises `ValueError` |
| `require_positive_int` | `True`, `False`, `0`, `< 0` | Raises `ValueError` |
| `Ok(x).map(f)` | Any `x`, pure `f` | Equals `Ok(f(x))` |
| `Err(e).map(f)` | Any `e`, pure `f` | Equals `Err(e)` without calling `f` |
| `ZonePolicy.classify_zone` | Unmatched context string | Returns `default_zone` |
| `ModuleSnapshot.is_populated` | Non-empty `classes`/`functions`/`type_aliases`/`constants` | Returns `True`; all empty returns `False` |

## 6. Resilience & Failure Mode Scenarios

Wave 1 contains zero external I/O, network, or subprocess adapters. All contracts fail fast at construction time on invalid data.

## 7. Regression Anchors

Not applicable. Wave 1 adds new foundational primitives and contracts.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero runtime telemetry in pure kernel/contracts layers.
- **Security**: `RepoRelPath` enforces path traversal mitigation directly at construction time per [ADR-0002](../adr/ADR-0002-shared-kernel-and-published-language-contracts.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 1. All invariants are verified via static typing, Classical TDD, `Hypothesis` properties, and `mutmut` mutation testing.
