# SPEC-0007: CLI Composition Root and CI/Pages Automation

**Linked ADR:** [ADR-0007](../adr/ADR-0007-cli-composition-root-and-ci-pages-automation.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** presentation

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 6 (final wave) of ATL (Code Atlas), implementing the thin `presentation` Composition Root, 8-command Typer/Rich CLI, and CI/Pages/Release automation decided in [ADR-0007](../adr/ADR-0007-cli-composition-root-and-ci-pages-automation.md):

1. Layout detection and Composition Root in `src/atl/presentation/composition.py`.
2. 8-command Typer/Rich CLI in `src/atl/presentation/cli/app.py`.
3. End-to-end integration tests in `tests/integration/test_end_to_end_pipeline.py` and CLI/layout unit tests in `tests/unit/presentation/`.
4. GitHub Actions workflows (`.github/workflows/ci.yml`, `.github/workflows/pages.yml`, `.github/workflows/release.yml`) and star-ready `README.md`.
5. Isolated wheel bundling smoke test and self-hosting dogfood verification on ATL itself.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Repository Layout (`src/atl/presentation/composition.py`)**:
  - `RepoLayout` (frozen slotted dataclass): `repo_root: Path`, `repo_name: str`, `brand_mark: str`, `src_root: str`, `root_pkg: str`, `tests_root: str`.
  - `detect_repo_layout(repo_root: Path) -> RepoLayout`: reads `pyproject.toml` via stdlib `tomllib` (`[project].name`, `[tool.hatch.build.targets.wheel].packages`, optional `[tool.atl]` table overrides), falls back to scanning `src/<pkg>/__init__.py` or `<pkg>/__init__.py`, detects `tests` directory, derives `brand_mark` using `derive_brand_mark(repo_name)`.
- **Composition Root (`AtlasOrchestrator`)**:
  - Wires `SubprocessGitAdapter`, `CollectBranchGraphUseCase`, `PythonAstExtractor`, `BuildRepoSnapshotUseCase`, `diff_snapshots`, `update_lineage`, `SynthesizeAtlasUseCase`, `JsonAtlasWriter`, `PublishCockpitUseCase`, `PublishDossiersUseCase`, `PackageAssetLoader`, `FilesystemWriter`, `JsonStateCache`, `install_post_commit_hook`, and `serve_atlas_directory`.
  - Methods: `run_sync(...) -> AtlasStats`, `run_diff_bundle(...) -> AtlasStats`, `run_watch(...) -> None`, `run_serve(...) -> None`, `install_hook(...) -> Path`, `inspect_repo(repo_root: Path) -> dict[str, Any]`.
  - Branch fallback invariant: if target defaults to `"main"` and no local `"main"` branch exists, fall back cleanly to current branch or `"HEAD"`.
- **CLI (`src/atl/presentation/cli/app.py`)**:
  - Exposes `app: typer.Typer` and `main(argv: list[str] | None = None) -> int`.
  - Matches `[project.scripts]` entries: `atl = "atl.presentation.cli.app:main"` and `code-atlas = "atl.presentation.cli.app:main"`.
  - 8 subcommands: `sync`, `rebuild`, `diff`, `serve`, `open`, `watch`, `install-hook`, `info`.
  - Renders clean Rich output; prints a friendly Rich error Panel and exits with code `1` on domain/git errors or missing `atlas.html`.
- **CI/CD & Documentation**:
  - `.github/workflows/ci.yml`: `permissions: { contents: read }`, `uv sync --locked`, `ruff check`, `ruff format --check`, `mypy src tests`, `lint-imports`, `pytest --cov=atl`, `pip-audit`, `uv build`, and isolated wheel smoke test verifying all 4 vendor JS bundles + `atlas_template.html` + `atlas.css` + `atlas.js` and running `atl info` + `atl rebuild`.
  - `.github/workflows/pages.yml`: `permissions: { contents: read, pages: write, id-token: write }`, `fetch-depth: 0`, remote branch materialization, `atl rebuild --out-dir _site --all-branches --target main --markdown`, `index.html` + `.nojekyll`, Pages deploy.
  - `.github/workflows/release.yml`: tag-triggered `v*` build, GitHub Release (`contents: write`), and PyPI OIDC publish (`id-token: write`, `environment: pypi`).
  - `README.md`: badges, Live Demo link, quickstart, 5-Axis tour, CLI table, Mermaid architecture diagram, V2 roadmap, verification commands.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+, valid git repos, `pyproject.toml`).
  - [x] Every postcondition can fail on a buggy implementation (missing vendor bundle in wheel, wrong branch fallback, missing CLI subcommand, exit code 0 on missing repo, overly broad workflow permissions, missing `index.html`).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **State-Based Unit (`tests/unit/presentation/`)**: Verifies `detect_repo_layout` (`tomllib` + fallback + `[tool.atl]` override), branch fallback logic, and all 8 CLI subcommands via Typer `CliRunner`.
- **End-to-End Integration (`tests/integration/test_end_to_end_pipeline.py`)**: Runs `AtlasOrchestrator` and CLI against a real temporary multi-branch git repository with `--no-ff` merge commits, asserting `atlas_data.json` (`schema_version == "1.1"`), self-contained `atlas.html`, and Markdown dossiers.
- **Wheel Smoke Test & Self-Hosting Dogfood**: Verifies `dist/atl-*.whl` contents and runs `atl rebuild --all-branches --target HEAD --markdown` against ATL itself.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: `detect_repo_layout` reads `pyproject.toml` and supports fallback
- **Given**: A repository with `pyproject.toml` defining `[project].name` and `[tool.hatch.build.targets.wheel].packages`, and a second repository without `pyproject.toml` containing `src/demo/__init__.py`.
- **When**: `detect_repo_layout(repo_root)` runs on both.
- **Then**: It returns accurate `RepoLayout` instances with derived `brand_mark`, `src_root`, `root_pkg`, and `tests_root`.

### Scenario 2: Branch fallback handles repositories without `main`
- **Given**: A temporary git repository whose default branch is `master` (no local `main` branch).
- **When**: `AtlasOrchestrator.run_sync(...)` runs with default target `"main"`.
- **Then**: It falls back cleanly to `"master"` or `"HEAD"` and succeeds without raising `InvalidRevisionError`.

### Scenario 3: End-to-end pipeline produces offline Cockpit, JSON, and dossiers
- **Given**: A temporary multi-branch git repository with `--no-ff` merge commits and ADR/SPEC references.
- **When**: `atl rebuild --all-branches --target HEAD --markdown` executes.
- **Then**: Output contains `atlas_data.json` (`schema_version == "1.1"`), self-contained `atlas.html` (zero external CDN links), and Markdown dossier files (`README.md`, `STRATEGIC_OVERVIEW.md`, `LATEST_ATLAS.md`, `history/INDEX.md`).

### Scenario 4: All 8 CLI subcommands are registered and handle errors cleanly
- **Given**: `atl.presentation.cli.app.app`.
- **When**: `--help` is invoked and `serve` runs against a directory missing `atlas.html`.
- **Then**: All 8 subcommands (`sync`, `rebuild`, `diff`, `serve`, `open`, `watch`, `install-hook`, `info`) are listed, and missing `atlas.html` returns exit code `1` with a Rich error Panel.

### Scenario 5: Wheel bundle contains all web assets and runs in isolation
- **Given**: `uv build` produces `dist/atl-*.whl`.
- **When**: Wheel entries are inspected with `zipfile` and installed into an isolated virtual environment.
- **Then**: `atlas_template.html`, `atlas.css`, `atlas.js`, and all four `vendor/*.js` bundles are present, and `atl info` + `atl rebuild` succeed from the isolated install.

### Scenario 6: Self-hosting dogfood check passes on ATL itself
- **Given**: The complete ATL repository on `wave-6-cli-server-ci-and-pages`.
- **When**: `uv run atl rebuild --all-branches --target HEAD --out-dir /tmp/atl-self-dogfood --markdown` executes.
- **Then**: `atlas_data.json` reports `schema_version == "1.1"`, contains `main` and wave branches, captures ADR/SPEC refs, includes all four bounded contexts plus `shared_kernel`, `contracts`, and `presentation`, and `atlas.html` has zero external CDN links or legacy repo references.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `detect_repo_layout(root)` | Missing `pyproject.toml` | Falls back cleanly to package directory scan |
| `run_sync` target fallback | No local `main` branch | Falls back to current branch or `"HEAD"` |
| CLI error handling | Missing repo or `atlas.html` | Exit code `1` with Rich error Panel |

## 6. Resilience & Failure Mode Scenarios

- **Detached HEAD or non-`main` default branch**: Handled gracefully via fallback target resolution.
- **Missing `atlas.html` on `serve` / `open`**: Prints actionable Rich error Panel and exits `1`.
- **Invalid target repository**: Catches `GitHistoryError` and exits `1` without raw traceback clutter.

## 7. Regression Anchors

Not applicable. Wave 6 introduces the `presentation` CLI Composition Root and CI/Pages workflows for the first time.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Rich CLI status summaries and `AtlasStats` output.
- **Security**: Least-privilege GitHub Actions permissions, `uv sync --locked`, `pip-audit`, PyPI OIDC trusted publishing, and loopback-only `127.0.0.1` default preview server per [ADR-0007](../adr/ADR-0007-cli-composition-root-and-ci-pages-automation.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 6.
