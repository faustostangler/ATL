# Context Map

This document indexes the bounded contexts and shared packages of ATL (Code Atlas) and defines their allowed dependency relationships. Canonical domain terms live in [GLOSSARY.md](./docs/GLOSSARY.md).

## Contexts

- **`shared_kernel`** (`src/atl/shared_kernel/`) — Pure cross-context primitives, identifiers, and foundational value types with zero dependencies on other ATL packages or settings.
- **`contracts`** (`src/atl/contracts/`) — Pure Published Language interchange schemas and immutable DTOs shared across bounded-context boundaries.
- **`git_history`** (`src/atl/git_history/`) — Hexagonal bounded context that models and extracts repository history signals (`Commit DAG`, `Branch Record`, `Repo Snapshot`).
- **`code_analysis`** (`src/atl/code_analysis/`) — Hexagonal bounded context that parses source artifacts and produces structural code signals (`Symbol Delta`, `Zone Policy` inputs).
- **`atlas_synthesis`** (`src/atl/atlas_synthesis/`) — Hexagonal bounded context that correlates historical and structural signals into the unified `Atlas` model, including `Lineage` tracking.
- **`publishing`** (`src/atl/publishing/`) — Hexagonal bounded context that renders and writes navigable documentation outputs (`Cockpit`, `Dossier`, static site artifacts).
- **`presentation`** (`src/atl/presentation/`) — Thin Composition Root and Typer/Rich CLI shell that wires configuration, adapters, and cross-context execution flows.
- **`config`** (`src/atl/config.py`) — Root runtime configuration module exposing frozen `AtlasSettings` (`pydantic-settings`, prefix `ATL_`).

## Relationships

- **`shared_kernel` → All other packages** (*Shared Kernel*): Provides pure primitive types; `shared_kernel` imports none of the bounded contexts, `contracts`, `presentation`, `config`, or `pydantic_settings`.
- **`contracts` → Bounded contexts & `presentation`** (*Published Language*): Exposes immutable cross-context interchange models; `contracts` depends only on `shared_kernel` and imports none of the bounded contexts, `presentation`, `config`, or `pydantic_settings`.
- **`git_history` ∥ `code_analysis` ∥ `atlas_synthesis` ∥ `publishing`** (*Strict Independence*): The four bounded contexts never import one another directly; `import-linter` enforces isolation across all four contexts and layers (`infrastructure -> application -> domain`).
- **`presentation` → `git_history`, `code_analysis`, `atlas_synthesis`, `publishing`, `contracts`, `shared_kernel`, `config`** (*Composition Root / Orchestrator*): Instantiates concrete infrastructure adapters, reads `AtlasSettings`, and passes immutable `contracts` payloads across contexts during CLI execution.
- **Internal Hexagonal Rule (per bounded context)**: `infrastructure` depends on `application` and `domain`; `application` depends on `domain`; `domain` remains pure and never imports `presentation`, `config`, `pydantic_settings`, `subprocess`, `typer`, or `rich`.
