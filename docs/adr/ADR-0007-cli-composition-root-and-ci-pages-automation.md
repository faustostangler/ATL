---
id: ADR-0007
title: "CLI Composition Root and CI/Pages Automation"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "presentation"
subdomain_tier: core-custom
kiss_tier: modular-monolith
gates:
  ddia: false          # orchestrates existing bounded contexts without introducing new stores
  cross_context: false # thin Composition Root explicitly permitted by ADR-0001 import-linter rules
  sre: true            # wheel packaging smoke test, CI/Pages/Release automation, and branch fallback
  tmac: true           # least-privilege GitHub Actions, pip-audit, PyPI OIDC, and loopback server bind
  formal: false        # linear CLI pipeline orchestration without distributed consensus or locks
  llm: false           # no LLM or agent runtime interactions in presentation or CI
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0003
  - ADR-0004
  - ADR-0005
  - ADR-0006
pre_yadr_minutes: []
---

# ADR-0007: CLI Composition Root and CI/Pages Automation

## Context

Waves 0 through 5 delivered four strictly independent Hexagonal bounded contexts (`git_history`, `code_analysis`, `atlas_synthesis`, `publishing`), pure `shared_kernel` and `contracts`, and bundled offline vendor JS assets. ATL now needs a thin `presentation` Composition Root wiring all four contexts into the `atl` / `code-atlas` Typer/Rich CLI, plus automated CI verification, live GitHub Pages deployment, and tag-driven releases.

Hardcoding repository layout assumptions breaks ATL on external projects, and granting broad GitHub Actions permissions or publishing wheels without a smoke test risks broken packaged assets and supply-chain drift.

## Decision

> "We will implement `atl.presentation.composition` (`RepoLayout`, `detect_repo_layout`, `AtlasOrchestrator`) and the 8-command Typer/Rich CLI (`sync`, `rebuild`, `diff`, `serve`, `open`, `watch`, `install-hook`, `info`) in `atl.presentation.cli.app`, paired with least-privilege GitHub Actions workflows for CI (with `pip-audit` and isolated wheel smoke test), multi-branch GitHub Pages deployment, and OIDC-based PyPI releases."

- `detect_repo_layout(repo_root)` discovers repo metadata via stdlib `tomllib` (`[project].name`, `[tool.hatch.build.targets.wheel].packages`, optional `[tool.atl]`) with directory-scan fallback.
- `AtlasOrchestrator` wires `SubprocessGitAdapter`, `PythonAstExtractor`, `SynthesizeAtlasUseCase`, `JsonAtlasWriter`, `PublishCockpitUseCase`, and `PublishDossiersUseCase` using structural port compatibility.
- Default `--target` falls back cleanly to the current branch or `"HEAD"` when a target repo lacks a local `"main"` branch.
- Workflows: `.github/workflows/ci.yml`, `.github/workflows/pages.yml`, `.github/workflows/release.yml`, and root `README.md`.

## Alternatives Considered

### Alternative A: Direct Cross-Context Pipeline Inside `atlas_synthesis`
- **Pros:** Removes the need for `AtlasOrchestrator`.
- **Cons:** Violates `import-linter` independence across the four bounded contexts defined in `ADR-0001`.
- **Why rejected:** Breaks core Hexagonal modular monolith isolation.

### Alternative B: Long-Lived PyPI API Token in Release Secrets
- **Pros:** Familiar secret setup.
- **Cons:** Requires manual secret rotation and expands blast radius if leaked.
- **Why rejected:** OIDC trusted publishing (`id-token: write`, `environment: pypi`) eliminates stored long-lived credentials.

## Consequences

### Positive
- Completes the end-to-end ATL pipeline behind one thin Composition Root with zero cross-context imports.
- Verifies packaged wheel contents and CLI execution in an isolated virtual environment on every CI run.
- Publishes a self-hosted multi-branch 5-Axis Cockpit automatically to GitHub Pages on pushes to `main`.

### Negative
- Increases CI duration slightly due to `uv build` and isolated wheel smoke testing.

### Neutral
- Both `atl` and `code-atlas` console scripts route to `atl.presentation.cli.app:main`.

---

## Resilience, SRE & Capacity

- **Branch Fallback**: When `--target` defaults to `"main"` and no local `"main"` branch exists (for example, detached HEAD or `"master"`), `AtlasOrchestrator` falls back to the current checked-out branch or `"HEAD"`.
- **Isolated Wheel Smoke Test**: CI inspects `dist/atl-*.whl` via `zipfile` confirming `atlas_template.html`, `atlas.css`, `atlas.js`, and all four `vendor/*.js` files are packaged, installs the wheel in `/tmp/wheel-smoke`, and executes `atl info` and `atl rebuild`.
- **Multi-Branch Pages Materialization**: `pages.yml` fetches full history (`fetch-depth: 0`) and materializes remote `origin/*` branches locally so Axis B exposes all wave branches.
- **Graceful CLI Errors**: Domain, git, and missing-artifact failures render a Rich error Panel and exit with status code `1`.

## Security, Privacy & Threat Modeling (TMaC)

- **Least-Privilege GitHub Actions**:
  - `ci.yml`: `permissions: { contents: read }`.
  - `pages.yml`: `permissions: { contents: read, pages: write, id-token: write }`.
  - `release.yml`: `contents: write` strictly on the GitHub Release job, `id-token: write` strictly on the PyPI OIDC publish job (`environment: pypi`).
- **Supply Chain Auditing**: `ci.yml` executes `uv sync --locked` and `uv run pip-audit`.
- **Loopback Default**: `atl serve` and `atl open` bind strictly to `127.0.0.1` by default per `ADR-0006`.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`presentation` Composition Root, 8-command CLI, and CI/Pages/Release automation form the final delivery boundary)
- [x] All `gates.*` booleans explicitly declared; only `sre` and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` rules respected (`presentation` is the sole layer importing all four bounded contexts)
- [x] Executable SDD and end-to-end verification path clear for Phase 2 (`SPEC-0007`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md)
- Related Specs: [SPEC-0007](../specs/SPEC-0007-cli-composition-root-and-ci-pages-automation.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
