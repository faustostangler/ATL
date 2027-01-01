# ATL (Code Atlas)

[![CI](https://github.com/faustostangler/ATL/actions/workflows/ci.yml/badge.svg)](https://github.com/faustostangler/ATL/actions/workflows/ci.yml)
[![Pages](https://github.com/faustostangler/ATL/actions/workflows/pages.yml/badge.svg)](https://faustostangler.github.io/ATL/)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Mypy Strict](https://img.shields.io/badge/mypy-strict-blue.svg)](https://mypy-lang.org/)

Self-contained static intelligence cockpit for polyglot repositories (Python, TypeScript, JavaScript, Go, and Rust). ATL reads Git history, parses Python via standard library `ast` and TS/JS/Go/Rust via targeted `tree-sitter` binary wheels, synthesizes an evolutionary Atlas schema (`schema_version = "1.1"`), and emits an offline interactive HTML cockpit plus Markdown dossiers with zero external CDN dependencies.

**Live Demo:** [https://faustostangler.github.io/ATL/](https://faustostangler.github.io/ATL/) (built by ATL analyzing itself across `main` and every wave branch).

## Quickstart

Run directly without installing into your project environment (zero prior `atl rebuild` required):

```bash
uvx --from git+https://github.com/faustostangler/ATL atl serve
```

Launch the live Workspace Server, scan a workspace directory for repositories, and open the browser automatically:

```bash
atl open --workspace ~/Projects --data-dir ~/.cache/atl
```

Configure defaults with `ATL_DATA_DIR` (defaults to `~/.cache/atl`), `ATL_WORKSPACE_DIR`, `ATL_REMOTE_MAX_COMMITS` (defaults to `100`; `0` = unlimited), and optional `ATL_GITHUB_TOKEN` (increases GitHub REST API quota when falling back from blocked bare clones). When serving in Workspace Server mode, ATL serves a lightweight shell at `/`, exposes packaged assets at `/assets/*`, checks remote repositories via zero-clone `git ls-remote --heads`, analyzes cache misses in a self-cleaning ephemeral bare clone (with automatic GitHub API fallback for GitHub URLs), caches only derived JSON payloads under `<data_dir>/projects/<slug>/` with zero persistent clones, and activates the Chrome Project Selector (`#project-controls`) with live switching, `+ Path`, `Rebuild`, and `Export HTML`. Static `file://` exports and GitHub Pages keep `#project-controls` hidden automatically.

To serve a pre-generated static directory instead:

```bash
atl serve --out-dir _site
```

Install as a persistent CLI tool:

```bash
uv tool install git+https://github.com/faustostangler/ATL
```

Or install with `pip`:

```bash
pip install git+https://github.com/faustostangler/ATL
```

Generate a complete multi-branch Atlas and Markdown dossiers for any Git repository:

```bash
atl rebuild --all-branches --target main --markdown
```

## Five-Axis Cockpit Tour

1. **Architecture (Axis A):** Inspect bounded contexts, internal layers, module coupling, and dependency edges rendered with bundled Cytoscape.js and ELK layout engines.
2. **Branches and History (Axis B):** Explore multi-branch Git topology, `--no-ff` merge commits, and wave progression over time using bundled D3.js timelines.
3. **Code and Symbols (Axis C):** Drill into extracted modules, classes, functions, imports, and structural metrics parsed directly from Git revisions.
4. **Decisions and Specifications (Axis D):** Trace `ADR-XXXX` and `SPEC-XXXX` references linked from commit messages and repository documentation.
5. **Evolution and Diffs (Axis E):** Compare snapshots across commits or branches to inspect added, removed, and modified modules and lineage shifts.

All web assets (`atlas_template.html`, `atlas.css`, `atlas.js`, `cytoscape.min.js`, `cytoscape-elk.js`, `d3.min.js`, `elk.bundled.js`) are bundled inside the Python wheel and inlined into a single standalone `atlas.html`.

## CLI Reference

Both `atl` and `code-atlas` invoke the same entry point (`atl.presentation.cli.app:main`).

| Command | Purpose |
| :--- | :--- |
| `atl sync` | Incrementally synchronize Atlas artifacts with repository state and cache |
| `atl rebuild` | Force a full multi-branch or single-target rebuild of `atlas_data.json`, `atlas.html`, and optional Markdown dossiers |
| `atl diff` | Compare two Git revisions and emit a focused diff bundle |
| `atl serve` | Start the loopback Workspace Server (`127.0.0.1`), or serve static `--out-dir` when provided |
| `atl open` | Bind the loopback server and open the Cockpit in the default system browser |
| `atl watch` | Watch repository HEAD changes and re-run synchronization automatically |
| `atl install-hook` | Install a Git `post-commit` hook to keep Atlas artifacts updated after commits |
| `atl info` | Inspect detected repository layout (`repo_name`, `brand_mark`, `src_root`, `root_pkg`, `tests_root`) |

## Architecture

ATL is a modular monolith following Hexagonal Architecture and Tactical Domain-Driven Design across four independent bounded contexts, enforced automatically by `import-linter`.

```mermaid
flowchart TB
    CLI["atl.presentation<br/>(Composition Root + Typer/Rich CLI)"]
    CFG["atl.config<br/>(AtlasSettings, prefix ATL_)"]
    GH["atl.git_history<br/>(domain / application / infrastructure)"]
    CA["atl.code_analysis<br/>(domain / application / infrastructure)"]
    AS["atl.atlas_synthesis<br/>(domain / application / infrastructure)"]
    PB["atl.publishing<br/>(domain / application / infrastructure)"]
    CT["atl.contracts<br/>(Published Language)"]
    SK["atl.shared_kernel<br/>(Pure Primitives)"]

    CLI --> CFG
    CLI --> GH
    CLI --> CA
    CLI --> AS
    CLI --> PB

    GH --> CT
    CA --> CT
    AS --> CT
    PB --> CT

    GH --> SK
    CA --> SK
    AS --> SK
    PB --> SK
    CT --> SK
```

See [CONTEXT-MAP.md](CONTEXT-MAP.md) and [docs/adr/](docs/adr/) for governing architectural decisions and specifications.

## Supported Languages

| Language | Extensions | Engine | Manifest Detection |
| :--- | :--- | :--- | :--- |
| Python | `.py` | stdlib `ast` + `tokenize` | `pyproject.toml` |
| TypeScript / JavaScript | `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs` | `tree-sitter-typescript` / `tree-sitter-javascript` | `package.json` |
| Go | `.go` | `tree-sitter-go` | `go.mod` |
| Rust | `.rs` | `tree-sitter-rust` | `Cargo.toml` |

## Roadmap (V2)

- Incremental cross-revision AST caching for large monorepos.
- Optional SARIF / CI quality-gate exporters for architectural drift thresholds.

## Development & Verification

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run lint-imports
uv run pytest --cov=atl --cov-report=term-missing
uv run pip-audit
uv build
```

## License

MIT License. Copyright (c) 2026 Fausto Stangler. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
