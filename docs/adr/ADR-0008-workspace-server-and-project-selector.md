---
id: ADR-0008
title: "Workspace Server and Live Project Selector"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # introduces rebuildable ~/.cache/atl/projects/<slug>/ cache store and ProjectMetadata DTO
  cross_context: false # publishing remains isolated via WorkspaceServicePort; presentation stays thin Composition Root
  sre: true            # adds loopback Workspace Server, incremental fingerprint cache, and zero-prior-rebuild serve
  tmac: true           # path-traversal guards, strict 127.0.0.1 bind, security headers, and 64 KB POST cap
  formal: false        # deterministic cache freshness check and synchronous HTTP request handling without consensus or locks
  llm: false           # no LLM or agent runtime interactions in workspace server or project selector
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0006
  - ADR-0007
pre_yadr_minutes: []
---

# ADR-0008: Workspace Server and Live Project Selector

## Context

ATL currently requires running `atl rebuild` to emit a single static `atlas.html` before `atl serve` or `atl open` can preview a repository. Switching between repositories requires repeating rebuild commands and writing output folders into each target repository or managing separate manual directories.

Static offline export (`atlas.html`) and GitHub Pages deployment must remain completely untouched and self-contained. At the same time, local interactive usage needs a loopback **Workspace Server** that serves a lightweight **Server Shell**, discovers local git repositories, caches derived Atlas payloads inside a **Project Cache Store** keyed by **Project Slug** and **Branch Tips Fingerprint**, and supports live repository switching from the Cockpit chrome. Canonical terms live in [GLOSSARY.md](../GLOSSARY.md) and [CONTEXT.md](../../src/atl/publishing/CONTEXT.md).

## Decision

> "We will add a loopback-only Workspace Server and `~/.cache/atl/projects/<slug>/` Project Cache Store using pure `project_store` domain functions, additive `Server Shell` assembly, `ProjectCacheStorePort` and `WorkspaceServicePort` boundaries inside `publishing`, thin orchestration in `presentation`, and an opt-in `#project-controls` selector hidden by default in offline `file://` and GitHub Pages builds."

- `AtlasSettings` (`src/atl/config.py`): add `data_dir` (`ATL_DATA_DIR`, default `~/.cache/atl`) and `workspace_dir` (`ATL_WORKSPACE_DIR`, default `None`).
- `ProjectMetadata` (`src/atl/contracts/atlas_types.py`): frozen slotted DTO recording project slug, repository identity, fingerprint, update timestamp, cache status, and offline HTML flag.
- `publishing`: add `InvalidSlugError` / `ProjectStoreError`, pure `domain/project_store.py`, additive `assemble_server_shell_document`, `ProjectCacheStorePort`, `WorkspaceServicePort`, `RenderServerShellUseCase`, `PackageAssetLoader.read_named_asset`, `FilesystemProjectCacheStore`, and `create_workspace_server` / `serve_workspace`.
- `presentation`: add `discover_git_repositories`, `WorkspaceProjectService`, `AtlasOrchestrator.synthesize_payload` / `run_workspace_serve`, and update `atl serve` / `atl open` to launch Workspace Server mode without prior `atl rebuild` (keeping `--out-dir` static mode intact).
- Frontend Cockpit: hide `#project-controls` by default on `file://` and GitHub Pages; reveal automatically when `GET /api/projects` succeeds.

## Alternatives Considered

### Alternative A: Reuse `assemble_atlas_document` by Rewriting a Single `atlas.html` on Every Switch
- **Pros:** Reuses existing HTML assembly without new asset routes.
- **Cons:** Re-embeds megabytes of vendor JS on every repository switch, loses multi-project cache reuse, and blocks clean API-driven loading.
- **Why rejected:** Slower interactive switching and couples live server responses to static single-file bundling.

### Alternative B: Let `publishing` Import `git_history`, `code_analysis`, and `atlas_synthesis` Directly
- **Pros:** Fewer protocol adapters in `presentation`.
- **Cons:** Violates `ADR-0001` Hexagonal modular monolith isolation enforced by `import-linter`.
- **Why rejected:** `WorkspaceServicePort` keeps `publishing` 100% independent of sibling bounded contexts while `presentation` remains the sole Composition Root.

## Consequences

### Positive
- Enables zero-prior-rebuild `atl serve` and `atl open` with instant cached switching across repositories.
- Keeps static offline `atlas.html` export and GitHub Pages deployment unchanged and fully self-contained.
- Isolates derived cache artifacts inside `~/.cache/atl/projects/<slug>/` without polluting analyzed repositories.

### Negative
- Introduces a lightweight local JSON API surface and cache directory lifecycle requiring path-traversal and payload-size enforcement.

### Neutral
- Passing `--out-dir` to `atl serve` or `atl open` continues to serve a pre-built static directory via `serve_atlas_directory`.

---

## Domain Model & Data Classification

- **Published Language DTO (`src/atl/contracts/atlas_types.py`)**: `ProjectMetadata` (frozen slotted dataclass) with fields `slug`, `repo_path`, `repo_name`, `brand_mark`, `branch_tips_fingerprint`, `updated_at`, `status: Literal["cached", "not_built"] = "cached"`, and `has_offline_html: bool = False`.
- **Pure Domain Module (`src/atl/publishing/domain/project_store.py`)**:
  - `build_project_slug(repo_path, repo_name) -> str`: deterministic slug derived from repository name and path identity.
  - `validate_project_slug(slug) -> str`: enforces `^[a-z0-9][a-z0-9_-]{0,63}$`, raising `InvalidSlugError` on violation.
  - `compute_branch_tips_fingerprint(branch_tips, *, all_branches=True, include_worktree=False, worktree_marker="") -> str`: deterministic digest over branch tip refs and synthesis flags.
  - `is_cache_fresh(cached_fingerprint, current_fingerprint, *, force_rebuild=False) -> bool`: pure cache freshness predicate.
- **Error Algebra (`src/atl/publishing/domain/errors.py`)**: extends `PublishingError` with `InvalidSlugError` and `ProjectStoreError`.
- **System of Record vs. Derived Data (DDIA)**: Target git repositories are the authoritative System of Record. All files under `~/.cache/atl/projects/<slug>/` (`metadata.json`, `atlas_data.json`, optional exported `atlas.html`) are deterministic rebuildable Derived Data that can be purged or regenerated at any time via `force_rebuild=True`.

## Resilience, SRE & Capacity

- **Zero-Prior-Rebuild Startup**: `atl serve` and `atl open` start immediately with the lightweight `Server Shell` and serve cached payloads when `is_cache_fresh` returns `True`, synthesizing on demand only when stale or missing.
- **Static Asset Delivery**: `SERVABLE_ASSET_TYPES` and `PackageAssetLoader.read_named_asset` serve `/assets/atlas.css`, the four `/assets/vendor/*.js` bundles, and `/assets/atlas.js` from packaged `importlib.resources` without disk checkout assumptions.
- **Additive Server Shell**: `assemble_server_shell_document` references `/assets/*` while leaving `assemble_atlas_document` untouched for offline export and GitHub Pages.
- **API Surface**: `GET /`, `GET /assets/<file>`, `GET /api/projects`, `POST /api/projects/load`, `POST /api/projects/<slug>/export`.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling).

## Security, Privacy & Threat Modeling (TMaC)

- **Trust Boundary**: Local browser requests, repository path inputs sent to `POST /api/projects/load`, `<slug>` route parameters, and asset filenames sent to `GET /assets/<file>`.
- **Network Exposure (`STRIDE`: Information Disclosure)**: `create_workspace_server` and `serve_workspace` bind strictly to loopback `127.0.0.1` by default.
- **Path Traversal (`STRIDE`: Tampering / Information Disclosure)**:
  - `FilesystemProjectCacheStore` validates every slug via `validate_project_slug` and verifies resolved cache paths satisfy `path.is_relative_to(root_dir)`.
  - `PackageAssetLoader.read_named_asset` restricts served files strictly to allowlisted entries in `SERVABLE_ASSET_TYPES`.
- **HTTP Hardening & Abuse Control**:
  - Responses include `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.
  - `POST` request bodies are capped at 64 KB to bound memory consumption.
- **XSS Prevention**: `assemble_server_shell_document` reuses strict `html.escape(..., quote=True)` and `escape_json_for_script` escaping for title, `brand_mark`, `default_repo`, and `initial_payload`.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (Workspace Server, Project Cache Store, additive Server Shell, and `#project-controls` selector form one cohesive live multi-project feature)
- [x] All `gates.*` booleans explicitly declared; only `ddia`, `sre`, and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (`publishing` communicates with sibling contexts solely through `WorkspaceServicePort` wired in `presentation`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0008`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0007](./ADR-0007-cli-composition-root-and-ci-pages-automation.md)
- Related Specs: [SPEC-0008](../specs/SPEC-0008-workspace-server-and-project-selector.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/publishing/CONTEXT.md)
- C4 Architecture: [c4-context-and-containers.md](../architecture/c4-context-and-containers.md)
