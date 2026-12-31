# publishing

Bundles offline interactive 5-Axis Cockpit HTML artifacts and renders repo-agnostic Mermaid diagrams and Markdown dossiers from synthesized Atlas payloads.

## Language

**Cockpit**:
The self-contained single-file HTML artifact (`atlas.html`) inlining CSS, four vendor JS libraries, application JS, and escaped `schema_version: "1.1"` JSON with zero external CDN requests.
_Avoid_: Dashboard page, landing HTML

**Dossier**:
A generated Markdown reference document (`README.md`, `STRATEGIC_OVERVIEW.md`, `LATEST_ATLAS.md`, `history/INDEX.md`, or dated commit dossier) documenting repository architecture and history.
_Avoid_: Report dump, wiki export

**AssetLoaderPort**:
The application-layer `Protocol` supplying HTML templates, stylesheets, application JS, and concatenated vendor JS bundles.
_Avoid_: File loader helper

**OutputWriterPort**:
The application-layer `Protocol` abstracting text writes and directory cleanup for static publishing outputs.
_Avoid_: Disk util

**StateCachePort**:
The application-layer `Protocol` persisting incremental `.atlas_state.json` content hashes to avoid redundant writes.
_Avoid_: Temp cache dict

**project_store (domain)**:
The pure functional module (`atl.publishing.domain.project_store`) owning deterministic Project Slug construction, slug validation (`^[a-z0-9][a-z0-9_-]{0,63}$`), Branch Tips Fingerprint computation, and cache freshness checks.
_Avoid_: Cache helper utils

**ProjectCacheStorePort**:
The application-layer `Protocol` abstracting cached `ProjectMetadata`, synthesized Atlas JSON payloads, and exported offline `atlas.html` storage under `~/.cache/atl/projects/<slug>/`.
_Avoid_: Disk cache manager

**WorkspaceServicePort**:
The application-layer `Protocol` decoupling the loopback Workspace Server HTTP layer from sibling bounded contexts so `presentation` wires orchestration cleanly.
_Avoid_: Cross-context importer

**Server Shell**:
The lightweight HTML document rendered by `RenderServerShellUseCase` and `assemble_server_shell_document` linking `/assets/*` bundles while leaving static offline `assemble_atlas_document` untouched.
_Avoid_: Inline template

## Example Dialogue

**Dev:** "Can the Cockpit load `cytoscape` and `d3` from a CDN to keep `atlas.html` small?"
**Domain Expert:** "No. Bundle all four minified vendor JS libraries inside `web_assets/vendor/` with `THIRD_PARTY_NOTICES.md` so `atlas.html` works completely offline."
