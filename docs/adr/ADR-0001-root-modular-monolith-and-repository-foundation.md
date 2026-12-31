---
id: ADR-0001
title: "Root Modular Monolith and Repository Foundation"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "cross-cutting"
subdomain_tier: core-genesis
kiss_tier: modular-monolith
gates:
  ddia: false          # no persistent database or domain store created in Wave 0
  cross_context: true  # defines dependency rules across 4 bounded contexts and shared layers
  sre: false           # no external network I/O adapters or runtime services in Wave 0
  tmac: false          # no trust boundaries, PII, secrets, or external auth flows in Wave 0
  formal: false        # no distributed consensus, sagas, locks, or critical state machines
  llm: false           # no LLM or agent runtime interactions in ATL Wave 0
supersedes: []
related: []
pre_yadr_minutes: []
---

# ADR-0001: Root Modular Monolith and Repository Foundation

## Context

ATL (Code Atlas) analyzes git repositories, extracts historical and static structural signals, synthesizes an Atlas model, and publishes navigable documentation artifacts. As a Day-0 Genesis repository, ATL needs an initial architecture and toolchain that prevents accidental coupling across analysis, synthesis, and publishing concerns while keeping local execution fast and deployment free of distributed infrastructure.

The four core capabilities evolve at different cadences and depend on distinct technical mechanisms: git history traversal, source code analysis, cross-signal Atlas synthesis, and artifact publishing. Putting all logic in a flat package invites cyclic imports and leaks CLI or I/O details into pure domain logic. Canonical terms are defined in [GLOSSARY.md](../GLOSSARY.md), and context relationships live in [CONTEXT-MAP.md](../../CONTEXT-MAP.md).

## Decision

> "We will structure ATL as an evolutionary modular monolith on Python 3.12+ using `uv` and `hatchling`, partitioned into four independent Hexagonal Bounded Contexts (`git_history`, `code_analysis`, `atlas_synthesis`, `publishing`), a pure `shared_kernel`, a pure Published Language `contracts` package, a root `config.py` (`pydantic-settings`), and a thin `presentation` Composition Root with a Typer/Rich CLI, enforced from Wave 0 by automated `import-linter`, `ruff`, `mypy --strict`, `pytest`, `hypothesis`, `mutmut`, and `pip-audit` fitness checks."

| Layer / Package | Responsibility | Allowed Internal Dependencies |
| :--- | :--- | :--- |
| `atl.shared_kernel` | Pure cross-context primitives and value types | None |
| `atl.contracts` | Pure Published Language DTOs and boundary schemas | `atl.shared_kernel` |
| `atl.<bc>.domain` | Entities, value objects, domain rules, and ports | `atl.shared_kernel`, `atl.contracts` |
| `atl.<bc>.application` | Use cases orchestrating domain ports | Own `domain`, `shared_kernel`, `contracts` |
| `atl.<bc>.infrastructure` | Concrete adapters (git, parsers, renderers, filesystem) | Own `application`, own `domain`, `shared_kernel`, `contracts` |
| `atl.presentation` | Composition Root and Typer/Rich CLI wiring | All bounded contexts, `contracts`, `shared_kernel`, `config` |
| `atl.config` | Typed runtime settings (`AtlasSettings`, prefix `ATL_`) | `pydantic-settings` only |

## Alternatives Considered

### Alternative A: Flat Single-Package CLI
- **Pros:** Minimal initial boilerplate and fewer `__init__.py` files.
- **Cons:** Allows unchecked imports between git parsing, synthesis, publishing, and CLI rendering; high refactoring cost once real adapters arrive.
- **Why rejected:** Violates Hexagonal isolation and makes Stage 3 boundary fitness functions unenforceable.

### Alternative B: Multi-Service / Distributed Microservices
- **Pros:** Independent runtime deployment and OS-level process isolation.
- **Cons:** Excessive operational overhead, serialization latency, and deployment complexity for a local CLI tool and static artifact generator.
- **Why rejected:** Unjustified cognitive and operational cost relative to a local evolutionary modular monolith.

## Consequences

### Positive
- Enforces strict Hexagonal layering and bounded-context independence from the very first commit via `import-linter`.
- Keeps domain logic pure, fast to unit test, and free of CLI, subprocess, and settings dependencies.
- Provides reproducible Python 3.12+ builds, strict static typing, formatting, mutation testing, and dependency auditing via `uv`.

### Negative
- Increases initial directory count and requires explicit `__all__` exports across skeleton packages.
- Requires all cross-context data exchange to pass through `atl.contracts`, adding explicit mapping steps later.

### Neutral
- Dual CLI entry points (`atl` and `code-atlas`) point to `atl.presentation.cli.app:main` once implemented in later waves.

---

## Cross-Context State Strategy

- **Boundary Violations Check**: Direct cross-context imports and direct cross-module persistence reads or writes are prohibited. `import-linter` enforces complete independence across `git_history`, `code_analysis`, `atlas_synthesis`, and `publishing`.
- **Shared Language & Published Language**: `atl.shared_kernel` holds pure foundational types with zero dependencies on any bounded context, `contracts`, `presentation`, `config`, or `pydantic_settings`. `atl.contracts` holds pure Published Language interchange schemas with the same isolation guarantee.
- **Event Segregation & Consistency Model**: Wave 0 defines no asynchronous broker, Transactional Outbox, or Inbox tables because all four bounded contexts run in-process inside a single CLI execution. Subsequent waves that introduce inter-context pipelines will exchange immutable `contracts` payloads orchestrated exclusively by `atl.presentation` (or a dedicated future application orchestrator ADR).
- **Failure Isolation**: Each bounded context stays stateless in Wave 0. Any future persistence or external I/O adapter will introduce its own YADR with `gates.sre: true` and `gates.ddia: true`.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (Day-0 Genesis topology, package layout, and enforcement toolchain are mutually defining and inseparable at repository creation)
- [x] All `gates.*` booleans explicitly declared; `gates.cross_context: true` has its complete Annex section, and zero `N/A` boilerplate sections are emitted
- [x] Hexagonal layers and `import-linter` boundary rules specified for `src/atl/` with zero `src.` prefix inside package imports
- [x] Executable SDD and Classical TDD verification path clear for Phase 2 (`SPEC-0001`)

## References

- Related Specs: [SPEC-0001](../specs/SPEC-0001-root-modular-monolith-and-repository-foundation.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
- Context Map: [CONTEXT-MAP.md](../../CONTEXT-MAP.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
- C4 Architecture Diagram: [c4-context-and-containers.md](../architecture/c4-context-and-containers.md)
