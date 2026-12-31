# SPEC-0008: Workspace Server and Live Project Selector

**Linked ADR:** [ADR-0008](../adr/ADR-0008-workspace-server-and-project-selector.md)
**Status:** Approved
**Date:** 2026-12-31
**Bounded Context:** publishing / presentation

## 1. Overview & Objectives

This specification defines the executable acceptance contract for Wave 8 of ATL (Code Atlas), implementing the loopback **Workspace Server**, `~/.cache/atl/projects/<slug>/` **Project Cache Store**, additive **Server Shell** rendering, and opt-in `#project-controls` Project Selector decided in [ADR-0008](../adr/ADR-0008-workspace-server-and-project-selector.md):

1. Configuration fields `data_dir` and `workspace_dir` in `src/atl/config.py`.
2. Frozen slotted DTO `ProjectMetadata` in `src/atl/contracts/atlas_types.py`.
3. Domain errors `InvalidSlugError` and `ProjectStoreError` in `src/atl/publishing/domain/errors.py`.
4. Pure cache-identity and freshness logic in `src/atl/publishing/domain/project_store.py`.
5. Additive `assemble_server_shell_document` in `src/atl/publishing/domain/html_escaping.py` (leaving `assemble_atlas_document` untouched).
6. Ports `ProjectCacheStorePort` and `WorkspaceServicePort` in `src/atl/publishing/application/ports.py`.
7. Use case `RenderServerShellUseCase` in `src/atl/publishing/application/use_cases.py`.
8. Infrastructure adapters: `SERVABLE_ASSET_TYPES` + `PackageAssetLoader.read_named_asset`, `FilesystemProjectCacheStore`, and `create_workspace_server` / `serve_workspace`.
9. Composition Root additions in `atl.presentation`: `discover_git_repositories`, `WorkspaceProjectService`, `AtlasOrchestrator.synthesize_payload` + `run_workspace_serve`, and updated `atl serve` / `atl open`.
10. Frontend Chrome Project Selector (`#project-controls`) hidden by default on `file://` and GitHub Pages and auto-enabled when `GET /api/projects` succeeds.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Configuration (`src/atl/config.py`)**:
  - `AtlasSettings.data_dir: Path = Path.home() / ".cache" / "atl"` (env var `ATL_DATA_DIR`).
  - `AtlasSettings.workspace_dir: Path | None = None` (env var `ATL_WORKSPACE_DIR`).
- **Published Language DTO (`src/atl/contracts/atlas_types.py`)**:
  - `ProjectMetadata` (`@dataclass(frozen=True, slots=True)`):
    - `slug: str`
    - `repo_path: str`
    - `repo_name: str`
    - `brand_mark: str`
    - `branch_tips_fingerprint: str`
    - `updated_at: str`
    - `status: Literal["cached", "not_built"] = "cached"`
    - `has_offline_html: bool = False`
- **Error Algebra (`src/atl/publishing/domain/errors.py`)**:
  - `InvalidSlugError(PublishingError)`: raised when a project slug fails `^[a-z0-9][a-z0-9_-]{0,63}$`.
  - `ProjectStoreError(PublishingError)`: raised on cache store read/write corruption or path-traversal attempts.
- **Pure Project Store Domain (`src/atl/publishing/domain/project_store.py`)**:
  - `build_project_slug(repo_path: Path | str, repo_name: str) -> str`: deterministic lowercase slug matching `^[a-z0-9][a-z0-9_-]{0,63}$` that disambiguates distinct paths sharing the same `repo_name`.
  - `validate_project_slug(slug: str) -> str`: validates `^[a-z0-9][a-z0-9_-]{0,63}$`; raises `InvalidSlugError` otherwise.
  - `compute_branch_tips_fingerprint(branch_tips: Mapping[str, str], *, all_branches: bool = True, include_worktree: bool = False, worktree_marker: str = "") -> str`: order-independent deterministic digest over branch tip refs and synthesis flags.
  - `is_cache_fresh(cached_fingerprint: str | None, current_fingerprint: str, *, force_rebuild: bool = False) -> bool`: returns `False` when `force_rebuild=True` or `cached_fingerprint` is missing/different; `True` iff fingerprints match and `not force_rebuild`.
- **Additive Server Shell Assembly (`src/atl/publishing/domain/html_escaping.py`)**:
  - `assemble_server_shell_document(template: str, *, title: str, brand_mark: str, initial_payload: dict[str, Any] | None, default_repo: str) -> str`
  - Links `/assets/atlas.css`, the four `/assets/vendor/*.js` scripts in dependency order, and `/assets/atlas.js`.
  - Escapes `title`, `brand_mark`, and `default_repo` with `html.escape(..., quote=True)` and serializes `initial_payload` through `escape_json_for_script`.
  - Keeps `assemble_atlas_document` completely untouched for static offline export and GitHub Pages.
- **Application Ports (`src/atl/publishing/application/ports.py`)**:
  - `ProjectCacheStorePort(Protocol)`: lists cached `ProjectMetadata`, loads/saves metadata and Atlas JSON payloads by validated slug, and persists exported offline `atlas.html` inside the project cache directory.
  - `WorkspaceServicePort(Protocol)`: exposes `list_projects()`, `load_project(repo_path, *, force_rebuild=False)`, and `export_project(slug)` to the HTTP server without importing sibling bounded contexts into `publishing`.
- **Application Use Case (`src/atl/publishing/application/use_cases.py`)**:
  - `RenderServerShellUseCase(asset_loader: AssetLoaderPort)` with `execute(*, title: str, brand_mark: str, initial_payload: dict[str, Any] | None = None, default_repo: str = "") -> str`.
- **Infrastructure (`src/atl/publishing/infrastructure/`)**:
  - `assets.py`: `SERVABLE_ASSET_TYPES: dict[str, str]` allowlist mapping relative asset names to MIME types (`text/css; charset=utf-8`, `application/javascript; charset=utf-8`), plus `PackageAssetLoader.read_named_asset(name: str) -> tuple[bytes, str]` rejecting unknown names with `AssetNotFoundError`.
  - `project_store.py`: `FilesystemProjectCacheStore(data_dir: Path)` storing projects under `<data_dir>/projects/<slug>/` with slug validation and `resolved_path.is_relative_to(root_dir)` path-traversal guard raising `ProjectStoreError`.
  - `http_server.py`: `create_workspace_server(workspace_service, asset_loader, *, host="127.0.0.1", port=8765, default_repo="") -> ThreadingHTTPServer` and `serve_workspace(...) -> None`:
    - Default host strictly `"127.0.0.1"`.
    - Sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on all responses.
    - Caps `POST` request body size at `65_536` bytes (64 KB), returning HTTP `413` when exceeded.
    - Routes:
      - `GET /` → renders `Server Shell` HTML (`200 text/html; charset=utf-8`).
      - `GET /assets/<file>` → serves allowlisted packaged asset (`200`) or `404`.
      - `GET /api/projects` → returns JSON list of discovered/cached `ProjectMetadata` entries (`200 application/json`).
      - `POST /api/projects/load` → accepts JSON payload (`repo_path`, optional `force_rebuild`), synthesizes or loads cached Atlas payload, returns payload and metadata (`200 application/json`).
      - `POST /api/projects/<slug>/export` → writes self-contained offline `atlas.html` via `assemble_atlas_document` and returns export metadata (`200 application/json`).
- **Presentation (`src/atl/presentation/`)**:
  - `discover_git_repositories(workspace_dir: Path) -> list[Path]`: locates valid git repositories beneath `workspace_dir`.
  - `WorkspaceProjectService`: implements `WorkspaceServicePort` by wiring `AtlasOrchestrator`, `FilesystemProjectCacheStore`, and `discover_git_repositories`.
  - `AtlasOrchestrator.synthesize_payload(...)` and `AtlasOrchestrator.run_workspace_serve(...)`.
  - `atl serve` and `atl open`: start Workspace Server mode with zero prior `atl rebuild`, accepting `--repo`, `--workspace`, `--data-dir`, and optional `--out-dir` (which preserves static `serve_atlas_directory` mode).
- **Frontend Chrome Project Selector (`web_assets/`)**:
  - `#project-controls` element hidden by default so offline `file://` exports and GitHub Pages show no dead server controls.
  - On startup, probes `GET /api/projects`; when reachable (`200 OK`), reveals `#project-controls` and populates the repository selector.
  - Supports live switching via `POST /api/projects/load`, opening a `+ Path` modal dialog for arbitrary local repository paths, triggering `Rebuild` (`force_rebuild: true`), and triggering `Export HTML` (`POST /api/projects/<slug>/export`).
- **Vacuity Check (Mandatory)**:
  - [x] Every precondition is satisfiable (standard Python 3.12+, writable cache directory, valid local git repositories).
  - [x] Every postcondition can fail on a buggy implementation (bad slug accepted, `../` traversal escapes cache dir, missing security header, POST > 64 KB accepted, `assemble_atlas_document` altered, `#project-controls` visible on `file://`, `0.0.0.0` default bind).
  - [x] Zero dead or unreachable rules across scenarios.

## 3. Classical TDD & Verification Strategy Classification

- **Output-Based Unit (Functional Core)**: `tests/unit/publishing/test_project_store.py` tests `build_project_slug`, `validate_project_slug`, `compute_branch_tips_fingerprint`, `is_cache_fresh`, and `assemble_server_shell_document` with zero mocks.
- **State-Based Unit**: Tests `RenderServerShellUseCase`, `WorkspaceProjectService`, `discover_git_repositories`, and CLI option handling (`--repo`, `--workspace`, `--data-dir`, `--out-dir`).
- **Property-Based (`Hypothesis`)**: Verifies `build_project_slug` always matches `^[a-z0-9][a-z0-9_-]{0,63}$`, `compute_branch_tips_fingerprint` is order-independent over `branch_tips` dict insertion order, and `validate_project_slug` rejects traversal tokens.
- **Shared Port Contract / Integration**: Verifies `FilesystemProjectCacheStore` path-traversal rejection, `PackageAssetLoader.read_named_asset` allowlist enforcement, and HTTP route integration against `create_workspace_server(..., port=0)`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then)

### Scenario 1: Pure slug and fingerprint invariants hold
- **Given**: Two repositories with the same `repo_name = "demo"` at distinct paths, plus a `branch_tips` mapping with different key insertion orders.
- **When**: `build_project_slug` and `compute_branch_tips_fingerprint` execute.
- **Then**: The two slugs differ and both satisfy `^[a-z0-9][a-z0-9_-]{0,63}$`, and both fingerprints are identical.

### Scenario 2: Invalid slugs and cache path traversal are rejected
- **Given**: Slugs `"../escape"`, `"UPPER"`, `"a/b"`, empty string `""`, or length `65`.
- **When**: `validate_project_slug` or `FilesystemProjectCacheStore` operations execute.
- **Then**: `InvalidSlugError` or `ProjectStoreError` is raised and zero files are read or written outside `<data_dir>/projects/`.

### Scenario 3: `assemble_server_shell_document` preserves static export untouched
- **Given**: A valid template, title, `brand_mark`, `default_repo`, and optional `initial_payload`.
- **When**: `assemble_server_shell_document` runs.
- **Then**: Output links `/assets/atlas.css`, all four `/assets/vendor/*.js`, and `/assets/atlas.js`, escapes HTML and inline JSON safely, and `assemble_atlas_document` continues emitting single-file offline HTML unchanged.

### Scenario 4: Workspace Server enforces headers, loopback default, and 64 KB cap
- **Given**: `create_workspace_server` bound to `port=0` on default host.
- **When**: Clients call `GET /`, `GET /assets/atlas.css`, `GET /assets/secret.py`, `GET /api/projects`, `POST /api/projects/load`, `POST /api/projects/<slug>/export`, and a `POST` exceeding `65_536` bytes.
- **Then**: Default host is `"127.0.0.1"`, all responses include `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`, `/assets/secret.py` returns `404`, oversized `POST` returns `413`, and valid API routes return `200`.

### Scenario 5: Zero-prior-rebuild `atl serve` and `atl open` with `--out-dir` fallback
- **Given**: A temporary git repository with no pre-generated `atlas.html`.
- **When**: `atl serve --repo <repo>` runs in Workspace Server mode, and separately `atl serve --out-dir <dir>` runs in static mode.
- **Then**: Workspace mode starts immediately without prior `atl rebuild`, while `--out-dir` preserves existing static directory serving.

### Scenario 6: `#project-controls` auto-enables only under Workspace Server
- **Given**: Rendered HTML opened from `file://` or GitHub Pages versus served by Workspace Server.
- **When**: The Cockpit initializes in the browser.
- **Then**: `#project-controls` remains hidden when `GET /api/projects` is unavailable and becomes visible with live switching, `+ Path` modal, `Rebuild`, and `Export HTML` when `GET /api/projects` succeeds.

## 5. Property Invariants (`Hypothesis`) & Boundary Table

| Input / Property | Domain / Boundary | Expected Invariant or Error |
| :--- | :--- | :--- |
| `validate_project_slug(slug)` | Does not match `^[a-z0-9][a-z0-9_-]{0,63}$` | Raises `InvalidSlugError` |
| `build_project_slug(path, name)` | Any valid path + name | Matches `^[a-z0-9][a-z0-9_-]{0,63}$` and distinguishes different paths |
| `compute_branch_tips_fingerprint(tips)` | Permuted mapping insertion order | Identical fingerprint output |
| `is_cache_fresh(a, b, force_rebuild=True)` | Even when `a == b` | Returns `False` |
| `POST` body size | `> 65_536` bytes | Rejected with HTTP `413` |

## 6. Resilience & Failure Mode Scenarios

- **Corrupt cache metadata or JSON**: `FilesystemProjectCacheStore` raises `ProjectStoreError` or treats entry as uncached (`not_built`) cleanly without crashing server startup.
- **Unknown asset filename**: `PackageAssetLoader.read_named_asset` raises `AssetNotFoundError` and HTTP handler responds `404`.
- **Oversized POST payload**: HTTP handler stops reading beyond 64 KB and responds `413`.
- **Stale cache entry**: `is_cache_fresh` returns `False`, triggering fresh synthesis on `POST /api/projects/load`.

## 7. Regression Anchors

Not applicable. Wave 8 adds the Workspace Server and Project Selector without modifying `assemble_atlas_document` or offline export behavior.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Standard HTTP request status handling and structured JSON error payloads in Workspace Server responses.
- **Security**: Loopback-only `127.0.0.1` default, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, 64 KB POST cap, strict slug regex, `is_relative_to` path-traversal guard, and allowlisted `SERVABLE_ASSET_TYPES` per [ADR-0008](../adr/ADR-0008-workspace-server-and-project-selector.md).
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 8.
