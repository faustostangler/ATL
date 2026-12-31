# SPEC-0001: Root Modular Monolith and Repository Foundation

**Linked ADR:** [ADR-0001](../adr/ADR-0001-root-modular-monolith-and-repository-foundation.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** cross-cutting

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 0 of ATL (Code Atlas), implementing the Day-0 Genesis modular monolith approved in [ADR-0001](../adr/ADR-0001-root-modular-monolith-and-repository-foundation.md):

1. Repository hygiene files (`.gitignore` and MIT `LICENSE`).
2. Reproducible Python 3.12+ packaging and Stage 3 verification toolchain in `pyproject.toml` and `uv.lock`.
3. Hexagonal package skeleton under `src/atl/` with explicit `__all__` exports and zero `src.` imports inside `src/atl/`.
4. Fail-fast runtime configuration via `AtlasSettings` in `src/atl/config.py`.
5. Automated architectural fitness functions (`import-linter` contracts and `tests/architecture/test_fitness_functions.py`).

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Configuration Object**: `AtlasSettings` (`pydantic_settings.BaseSettings`)
  - Invariants: Uses `env_prefix="ATL_"`; validates typed field defaults at instantiation; rejects invalid environment overrides with `pydantic.ValidationError`; ignores or forbids unknown inputs according to explicit `model_config`; remains immutable once constructed (`frozen=True`).
- **Package Boundary Invariants**:
  - `atl.__version__` equals `"0.1.0"` and is listed in `atl.__all__`.
  - Every package `__init__.py` under `src/atl/` defines an explicit `__all__`.
  - Zero files under `src/atl/` contain `from src.` or `import src.`.
  - All four bounded contexts (`git_history`, `code_analysis`, `atlas_synthesis`, `publishing`) follow `infrastructure -> application -> domain` layering and remain mutually independent.
  - `atl.shared_kernel` and `atl.contracts` never import bounded contexts, `atl.presentation`, `atl.config`, or `pydantic_settings`.
  - No `atl.<bc>.domain` module imports `atl.presentation`, `atl.config`, `pydantic_settings`, `subprocess`, `typer`, or `rich`.
- **Error Algebra**: Wave 0 introduces no custom domain error hierarchy yet. Invalid `AtlasSettings` values raise `pydantic.ValidationError` deterministically.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+, `uv`, clean git working tree, valid env vars).
  - [x] Every postcondition can fail on a buggy implementation (missing `__all__`, forbidden import, `src.` prefix, wrong `ATL_` env prefix, ignored `*.js` or `vendor/`, or invalid setting type all trigger test failures).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **State-Based Unit (`tests/unit/test_config.py`)**: Verifies `AtlasSettings` defaults, `ATL_` environment variable overrides, immutability, and validation failures without mocks.
- **Architectural Fitness Functions (`tests/architecture/test_fitness_functions.py`)**: Invokes `lint-imports` against `pyproject.toml` contracts, scans `src/atl/` for forbidden `src.` imports, and asserts every package `__init__.py` declares `__all__`.
- **Static & Supply-Chain Gates**: `ruff check .`, `ruff format --check .`, `mypy src tests` (`strict = true`), `mutmut` configuration validation (`uv run mutmut --help`), and `pip-audit` readiness.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: `.gitignore` preserves editor config and static web assets
- **Given**: The repository root contains `.gitignore`.
- **When**: `.gitignore` rules are evaluated with `git check-ignore`.
- **Then**: `.vscode/settings.json`, `foo.js`, and `vendor/lib.js` are NOT ignored, while Python bytecode, `.venv/`, `dist/`, `build/`, `*.egg-info/`, `.pytest_cache/`, `.coverage`, `htmlcov/`, `.mutmut-cache`, `mutants/`, `.ruff_cache/`, `.mypy_cache/`, `.env`, `debug.log`, `data.sqlite`, `_site/`, `.atlas_state.json`, and `sandbox/exp/scratch/` ARE ignored.

### Scenario 2: `LICENSE` specifies MIT License for 2026
- **Given**: The repository root contains `LICENSE`.
- **When**: Its text is inspected.
- **Then**: It contains the standard MIT License text with `Copyright (c) 2026 Fausto Stangler`.

### Scenario 3: `pyproject.toml` defines package metadata, scripts, and toolchain
- **Given**: The repository root contains `pyproject.toml`.
- **When**: `pyproject.toml` is parsed and synced with `uv sync`.
- **Then**:
  - `project.name == "atl"`, `project.version == "0.1.0"`, `requires-python == ">=3.12"`, `readme == "README.md"`, `license == { text = "MIT" }`.
  - Runtime dependencies include `pydantic>=2.10.0`, `pydantic-settings>=2.7.0`, `rich>=13.9.0`, and `typer>=0.15.0`.
  - `project.scripts` defines both `atl = "atl.presentation.cli.app:main"` and `code-atlas = "atl.presentation.cli.app:main"`.
  - `project.urls` points `Homepage` and `Repository` to `https://github.com/faustostangler/ATL` and `Documentation` to `https://faustostangler.github.io/ATL/`.
  - `dependency-groups.dev` includes `hypothesis>=6.124.0`, `import-linter>=2.3`, `mutmut>=3.2.0`, `mypy>=1.14.0`, `pip-audit>=2.7.0`, `polyfactory>=2.18.0`, `pytest>=8.3.0`, `pytest-cov>=6.0.0`, and `ruff>=0.9.0`.
  - `hatchling` builds wheel package `src/atl`.
  - `[tool.ruff]`, `[tool.mypy]`, `[tool.pytest.ini_options]`, `[tool.importlinter]`, and valid `mutmut` 3.x configuration sections are present.
  - `uv.lock` is generated and consistent.

### Scenario 4: Hexagonal package skeleton exists with explicit exports
- **Given**: `src/atl/` is inspected recursively.
- **When**: Package files are checked.
- **Then**:
  - `src/atl/__init__.py` exports `__version__ = "0.1.0"` via `__all__ = ["__version__"]`.
  - `src/atl/shared_kernel/__init__.py`, `src/atl/contracts/__init__.py`, `src/atl/presentation/__init__.py`, and `src/atl/presentation/cli/__init__.py` exist with docstrings and `__all__`.
  - For each bounded context in `git_history`, `code_analysis`, `atlas_synthesis`, and `publishing`, `__init__.py`, `domain/__init__.py`, `application/__init__.py`, and `infrastructure/__init__.py` exist with docstrings and `__all__`.
  - Zero modules under `src/atl/` import using a `src.` prefix.

### Scenario 5: `AtlasSettings` loads defaults and honors `ATL_` env overrides
- **Given**: No `ATL_*` environment variables are set.
- **When**: `AtlasSettings()` is instantiated.
- **Then**: Typed defaults load cleanly without raising, the instance is immutable (`frozen=True`), and setting valid `ATL_`-prefixed environment variables overrides the corresponding fields.

### Scenario 6: `AtlasSettings` rejects invalid configuration values
- **Given**: An `ATL_`-prefixed environment variable or constructor argument violates its declared field type or constraint.
- **When**: `AtlasSettings()` is instantiated.
- **Then**: `pydantic.ValidationError` is raised immediately.

### Scenario 7: Architectural fitness functions enforce all five `import-linter` contracts
- **Given**: The repository passes `uv sync`.
- **When**: `uv run pytest tests/architecture/test_fitness_functions.py` and `uv run lint-imports` execute.
- **Then**: All five contracts pass with exit code `0`:
  1. Layers (`infrastructure -> application -> domain`) for `git_history`, `code_analysis`, `atlas_synthesis`, and `publishing`.
  2. Independence across `git_history`, `code_analysis`, `atlas_synthesis`, and `publishing`.
  3. Forbidden imports from `atl.shared_kernel` to bounded contexts, `contracts`, `presentation`, `config`, or `pydantic_settings`.
  4. Forbidden imports from `atl.contracts` to bounded contexts, `presentation`, `config`, or `pydantic_settings`.
  5. Forbidden imports from any bounded context `domain` layer to `atl.presentation`, `atl.config`, `pydantic_settings`, `subprocess`, `typer`, or `rich`.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `ATL_` env var override | Valid typed value | Field reflects overridden value on `AtlasSettings` |
| `ATL_` env var override | Invalid type / constraint | Raises `pydantic.ValidationError` |
| `AtlasSettings` mutation | Attempt to reassign attribute | Raises `pydantic.ValidationError` (frozen model) |
| Any file under `src/atl/` | Import statement AST | Zero `src.` prefix imports |
| Any `__init__.py` under `src/atl/` | Module namespace | Defines explicit `__all__` list |

## 6. Resilience & Failure Mode Scenarios

Wave 0 contains zero network, filesystem pipeline, or subprocess I/O adapters. Runtime resilience scenarios (Idempotency, Circuit Breaker, Bulkhead, Backpressure) apply to future bounded-context adapter specifications. Wave 0 verifies fail-fast startup rejection on invalid configuration (`AtlasSettings`).

## 7. Regression Anchors

Not applicable. Wave 0 is a Day-0 Genesis foundation with no prior bug fixes.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Deferred to future CLI and adapter waves. Wave 0 emits no runtime telemetry.
- **Security**: `pip-audit` is installed in `dependency-groups.dev` for supply-chain auditing. Zero secrets, tokens, or external credentials exist in Wave 0.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 0. All active Wave 0 invariants are statically or structurally verified by `import-linter`, `mypy --strict`, `ruff`, and `pytest`.
