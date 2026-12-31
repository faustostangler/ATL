# SPEC-0006: Offline Cockpit Bundling and Dossier Exporters

**Linked ADR:** [ADR-0006](../adr/ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** publishing

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 5 of ATL (Code Atlas), implementing the `publishing` bounded context decided in [ADR-0006](../adr/ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md):

1. Domain errors in `src/atl/publishing/domain/errors.py`.
2. XSS-safe HTML/JSON/JS escaping and single-file Cockpit assembly in `src/atl/publishing/domain/html_escaping.py`.
3. Repo-agnostic Mermaid diagram builders driven by `ZonePolicy` in `src/atl/publishing/domain/mermaid_builders.py`.
4. Pure Markdown dossier renderers in `src/atl/publishing/domain/markdown_renderer.py`.
5. `AssetLoaderPort`, `OutputWriterPort`, and `StateCachePort` protocols in `src/atl/publishing/application/ports.py`.
6. `PublishCockpitUseCase` and `PublishDossiersUseCase` in `src/atl/publishing/application/use_cases.py`.
7. Infrastructure adapters (`PackageAssetLoader`, `FilesystemWriter`, `JsonStateCache`, `install_post_commit_hook`, `create_atlas_server`, `serve_atlas_directory`) plus bundled vendor JS assets and `THIRD_PARTY_NOTICES.md`.
8. Shared Port Contract suite (`tests/contracts/test_asset_loader_port.py`).

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Error Algebra (`src/atl/publishing/domain/errors.py`)**:
  - `PublishingError(Exception)`: base exception for `publishing`.
  - `AssetNotFoundError(PublishingError)`: required web asset or vendor bundle is missing.
  - `InvalidPayloadError(PublishingError)`: payload missing required structure or non-serializable.
  - `HookInstallError(PublishingError)`: target directory lacks a valid `.git/hooks` location or cannot be written.
- **HTML Escaping & Assembly (`src/atl/publishing/domain/html_escaping.py`)**:
  - `escape_json_for_script(raw_json: str) -> str`: neutralizes `</`, `<!--`, `\u2028`, and `\u2029`.
  - `escape_js_for_inline_script(raw_js: str) -> str`: neutralizes case-insensitive `</script`.
  - `assemble_atlas_document(payload: dict[str, Any], template: str, css: str, vendor_js: str, js: str) -> str`: replaces `__ATLAS_TITLE__`, `__ATLAS_BRAND__`, `/*__ATLAS_CSS__*/`, `/*__ATLAS_VENDOR_JS__*/`, `/*__ATLAS_JS__*/`, and `__ATLAS_DATA_JSON__`; derives title `f"{repo_name} | ATL 5-Axis Code Atlas"` and `brand_mark` escaped via `html.escape(..., quote=True)`.
- **Mermaid Builders (`src/atl/publishing/domain/mermaid_builders.py`)**:
  - Repo-agnostic pure functions using `ZonePolicy` and Wave 1/3 `atl.contracts` fields (`ModuleSnapshot.module`, `.path`, `.re_exports`, `RepoSnapshot.modules`, `ClassInfo.compositions`, `FunctionInfo.calls`/`.raises`).
  - Exports: `safe_id`, `safe_flow_label`, `safe_class_member`, `build_strategic_contexts_diagram`, `build_dependency_graph`, `build_class_diagram`, `build_behavior_call_graph`, `build_commit_diff_diagram`, `build_evolution_timeline`, `build_growth_chart`.
- **Markdown Renderers (`src/atl/publishing/domain/markdown_renderer.py`)**:
  - Pure string renderers parameterized by `repo_name` and `src_root` (zero hardcoded repository names).
  - Exports: `render_commit_dossier`, `render_history_index`, `render_latest_atlas`, `render_strategic_overview`, `render_master_readme`.
- **Application Ports (`src/atl/publishing/application/ports.py`)**:
  - `AssetLoaderPort(Protocol)`: `load_template() -> str`, `load_css() -> str`, `load_js() -> str`, `load_vendor_js() -> str`.
  - `OutputWriterPort(Protocol)`: `write_text(path: Path, content: str) -> Path`, `clean_dir(path: Path) -> None`.
  - `StateCachePort(Protocol)`: `load(out_dir: Path) -> dict[str, str]`, `save(out_dir: Path, hashes: dict[str, str], head_sha: str) -> None`.
- **Application Use Cases (`src/atl/publishing/application/use_cases.py`)**:
  - `PublishCockpitUseCase(asset_loader: AssetLoaderPort, writer: OutputWriterPort)` with `execute(payload: dict[str, Any], out_path: Path) -> Path`.
  - `PublishDossiersUseCase(writer: OutputWriterPort)` with `execute(...) -> dict[str, Path]` writing master `README.md`, `STRATEGIC_OVERVIEW.md`, `LATEST_ATLAS.md`, `history/INDEX.md`, and dated commit dossiers.
- **Infrastructure (`src/atl/publishing/infrastructure/`)**:
  - `assets.py`: `PackageAssetLoader` loading `atlas_template.html`, `atlas.css`, `atlas.js`, and concatenated vendor JS bundles (`cytoscape.min.js`, `elk.bundled.js`, `cytoscape-elk.js`, `d3.min.js`) via `importlib.resources.files("atl.publishing.infrastructure.web_assets")`, escaping closing `</script`.
  - `filesystem.py`: `FilesystemWriter` (`write_text`, `clean_dir`) and `JsonStateCache` (`load`, `save` `.atlas_state.json`).
  - `git_hook.py`: `install_post_commit_hook(repo_root: Path, command: str = "atl sync") -> Path` (idempotent `# ATL_CODE_ATLAS_HOOK` marker, sets executable bits).
  - `http_server.py`: `create_atlas_server(out_dir: Path, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer` and `serve_atlas_directory(out_dir: Path, host: str = "127.0.0.1", port: int = 8765) -> None`.
  - `THIRD_PARTY_NOTICES.md` at repository root documenting versions and licenses for all four bundled JS libraries.
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+, bundled vendor files, valid payload dict).
  - [x] Every postcondition can fail on a buggy implementation (unescaped `</script>` or `<!--`, missing placeholder substitution, wrong vendor load order, `0.0.0.0` default bind, missing `THIRD_PARTY_NOTICES.md`, hardcoded repo name).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/publishing/` tests `html_escaping`, `mermaid_builders`, and `markdown_renderer` with zero mocks.
- **State-Based Unit**: Tests `PublishCockpitUseCase` and `PublishDossiersUseCase` with in-memory ports.
- **Property-Based (`Hypothesis`)**: Verifies `escape_json_for_script` and `escape_js_for_inline_script` neutralize dangerous sequences across arbitrary Unicode strings.
- **Shared Port Contract Suite**: `tests/contracts/test_asset_loader_port.py` runs identical assertions against both `InMemoryAssetLoader` and `PackageAssetLoader`, plus integration checks for `FilesystemWriter`, `JsonStateCache`, `install_post_commit_hook`, and loopback `create_atlas_server(out_dir, port=0)`.
- **Mutation Testing (`mutmut`)**: Zero real surviving mutants on `publishing/domain/html_escaping.py` and `publishing/application/*`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: `escape_json_for_script` and `escape_js_for_inline_script` block breakouts
- **Given**: Strings containing `</script>`, `</SCRIPT>`, `<!--`, `\u2028`, and `\u2029`.
- **When**: The escaping functions run.
- **Then**: Output contains zero literal `</`, `<!--`, `\u2028`, `\u2029`, or case-insensitive `</script` sequences.

### Scenario 2: `assemble_atlas_document` renders offline self-contained HTML
- **Given**: A `schema_version: "1.1"` payload containing `repo_name = "Acme"` and `brand_mark = "AC"`, plus template, CSS, vendor JS, and app JS.
- **When**: `assemble_atlas_document(...)` executes.
- **Then**: All six placeholders are replaced, `<title>` contains `"Acme | ATL 5-Axis Code Atlas"`, `__ATLAS_BRAND__` becomes `"AC"`, and HTML-special characters in `repo_name` or `brand_mark` are escaped with `html.escape(..., quote=True)`.

### Scenario 3: Mermaid builders and Markdown renderers stay repo-agnostic
- **Given**: A `RepoSnapshot` for an arbitrary `repo_name = "Acme"` and `ZonePolicy`.
- **When**: Mermaid builders and Markdown renderers execute.
- **Then**: Output produces valid Mermaid syntax and complete Markdown dossiers referencing `"Acme"` with zero hardcoded legacy repository names.

### Scenario 4: Shared Port Contract passes on `InMemoryAssetLoader` and `PackageAssetLoader`
- **Given**: Both loaders implementing `AssetLoaderPort`.
- **When**: `tests/contracts/test_asset_loader_port.py` runs.
- **Then**: Both return non-empty template, CSS, JS, and vendor JS bundles containing all placeholders and zero closing `</script` breakouts inside `load_vendor_js()`.

### Scenario 5: `install_post_commit_hook` is idempotent and executable
- **Given**: A temporary git repository with `.git/hooks`.
- **When**: `install_post_commit_hook(repo_root, "atl sync")` runs twice.
- **Then**: The hook file contains `# ATL_CODE_ATLAS_HOOK` exactly once and carries executable permission bits.

### Scenario 6: `create_atlas_server` binds to `127.0.0.1` and serves `/` and `/atlas.html`
- **Given**: An output directory containing `atlas.html`.
- **When**: `create_atlas_server(out_dir, port=0)` starts and receives HTTP GET requests for `/` and `/atlas.html`.
- **Then**: Both requests return HTTP `200` with `atlas.html` content, and the default host parameter is `"127.0.0.1"`.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `escape_json_for_script(s)` | Any Unicode string | Contains zero `</`, `<!--`, `\u2028`, `\u2029` |
| `escape_js_for_inline_script(s)` | Any Unicode string | Contains zero case-insensitive `</script` |
| `assemble_atlas_document` | HTML chars in `repo_name` / `brand_mark` | Escaped with `html.escape(..., quote=True)` |
| `safe_id(s)` | Any label string | Contains only Mermaid-safe identifier characters |

## 6. Resilience & Failure Mode Scenarios

- **Missing vendor asset**: `PackageAssetLoader` raises `AssetNotFoundError`.
- **Missing `.git/hooks` directory**: `install_post_commit_hook` raises `HookInstallError`.
- **Corrupt `.atlas_state.json`**: `JsonStateCache.load` returns `{}` cleanly rather than crashing publishing.

## 7. Regression Anchors

Not applicable. Wave 5 introduces the `publishing` bounded context for the first time.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero runtime telemetry emitted inside `publishing` in Wave 5.
- **Security**: Strict inline script escaping, loopback-only default preview server (`127.0.0.1`), and bundled vendor licensing recorded in `THIRD_PARTY_NOTICES.md` per [ADR-0006](../adr/ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 5.
