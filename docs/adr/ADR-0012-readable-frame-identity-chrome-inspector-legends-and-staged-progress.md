---
id: ADR-0012
title: "Readable Frame, Identity Chrome, Dense Inspector, Universal Legends, and Staged Synthesis Progress"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: supporting-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends WorkspaceProjectService status schema with staged progress fields and cancellable synthesis state
  cross_context: false # existing bounded context boundaries hold; presentation orchestrator coordinates progress callbacks and cancel events
  sre: true            # guarantees non-blocking cold-load progress visibility, clean cancellation without cache corruption, and 1280x800 viewport budget
  tmac: true           # validated editor URI schemes/paths, zero innerHTML DOM builders, and strict slug validation on POST /api/projects/<slug>/cancel
  formal: false        # deterministic single-process threading.Event cancellation and local UI state without distributed consensus
  llm: false           # zero LLM or agent runtime interactions in identity chrome, inspector rendering, legends, or synthesis progress
supersedes: []
related:
  - ADR-0006
  - ADR-0008
  - ADR-0009
  - ADR-0010
  - ADR-0011
pre_yadr_minutes: []
---

# ADR-0012: Readable Frame, Identity Chrome, Dense Inspector, Universal Legends, and Staged Synthesis Progress

## Context

After Wave 15 ([ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)) established canonical metrics, merge-aware churn, sanitized ADR/SPEC reading, and view-scoped UI state coherence, live visual and interaction audits of the Cockpit identified five usability and operational gaps remaining before deep view work in Waves 17 through 19:

1. **Identity Ambiguity**: When inspecting ATL itself, the tool brand name, root package name (`atl`), active target repository, and detected source languages lacked an explicit separation, inviting misreadings such as conflating the tool with the target or misinterpreting `atl` as a programming language.
2. **Vertical Chrome Pressure**: Four stacked topbar rows consumed excessive height at `1280 x 800`, pushing the main visualization stage below the fold and duplicating export actions across separate top-level controls.
3. **Sparse Fixed-Width Inspector**: The right-hand Inspector lacked drag-resizing, dropped density across Context, Module, and Symbol/Leaf scopes, lacked caller/callee separation between project and external/builtin calls, lacked safe copy-path and validated editor links, and rendered generic blank states rather than instructive per-projection guidance.
4. **Missing Scales, Legends, and Term Definitions**: Color ramps, dashed/stub/diagonal visual encodings, denominator semantics (`populated / total files`), and abbreviated badges (`CON`, `MOD`, `CLS`, `FN`, `MTH`) were not explained uniformly across projections and lenses, nor backed by an accessible in-app Glossary dialog.
5. **Opaque Cold-Load Synthesis**: Long cold loads and `Rebuild` actions presented an indeterminate `0%` screen with no stage label, item counters, elapsed clock, or safe cancellation endpoint, making slow scans indistinguishable from stalled processes.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md) and context glossaries.

## Decision

> "We will consolidate the Cockpit chrome into a two-row layout with explicit tool/target/language identity and Self-View disambiguation, ship a dense resizable Inspector with safe copy/editor links, add reusable Universal Legends with explicit units and an accessible Glossary dialog, and expose staged synthesis progress with clean cancellation across Wave 16 (Checkpoints 16a and 16b)."

### 1. Identity & Self-View (`ATLAS-B01`)

- Render a persistent identity strip inside Row 1 that clearly separates:
  - **Tool**: `Code Atlas`.
  - **Target**: `Viewing: <repo_name>`, displaying an explicit `Self-view` badge with explanatory tooltip whenever `repo_name` or `root_pkg` matches ATL itself.
  - **Detected Languages**: dynamically derived from extracted file extensions in the active snapshot (for example `Python · JS`), never inventing a synthetic `"ATL"` language label.
  - **Active Branch**, **short commit SHA** paired with a human-readable date, and **snapshot cache status** (preserving the Wave 15 Snapshot Age Badge).
- When viewing ATL in Self-View, the root package node renders the disambiguated label `atl (root pkg)` so it never collides with the tool identity.

### 2. Two-Row Chrome, Unified Exports Menu & Collapsible Timeline (`ATLAS-B02`, `ATLAS-B03`)

- Consolidate the four previous topbar rows into two compact rows so the main visualization stage begins inside the initial viewport without vertical scroll at `1280 x 800`:
  - **Row 1 (Identity & Target)**: Identity badge/strip (`Code Atlas`, target, `Self-view`, detected languages), Project controls (`Projects`, selector, `+ Repo`, status and snapshot age), Branch selector, single unified `Exports` popover menu (`Export HTML`, `Export SVG`, `Export PNG (2x)`, declaring active projection, lens, scope, and commit), `Rebuild`, and Timeline toggle (`Timeline`).
  - **Row 2 (Reading & Navigation)**: five Projection tabs (`Blueprint Graph`, `Treemap`, `DSM Matrix`, `Forest-to-Leaf Tree`, `Analytics & Lineage`), Lens selector (plus Ref/Read Doc trigger), Assets/Generated toggle, `Search Ctrl+K`, `Glossary`, and `Inspector` toggle.
- Place a collapsible single-line **Temporal Strip** directly beneath Row 2 containing `←`, `▶`, `→`, a commit slider with tick/wave/date markers and active commit date/wave indicator, `Snapshot` / `Diff A ↔ B` toggle, clickable ADR pills, and the commit delta summary.

### 3. Dense, Resizable Inspector (`ATLAS-B04`, `ATLAS-B05`)

- Add a draggable split handle along the Inspector left border:
  - Width persists in `localStorage` and clamps strictly to `280px..56vw`.
  - Completing a drag, collapsing, or expanding triggers `cyInstance.resize()` followed by `fit()`.
- Render scope-specific dense Inspector panels using pure safe DOM construction:
  - **Context Inspector**: zone/role, populated vs stub file counts with explicit denominator explanation, clickable module list, incoming (`dependents`) and outgoing (`dependencies`) context edges with counts, mapped tests count, average doc coverage, linked ADRs (clickable to open the sanitized ADR/SPEC reader), and churn.
  - **Module Inspector**: repo path, detected language, LOC, CC (`sum` and `max`), churn, doc coverage, clickable imports and importers lists, clickable symbols list (classes/functions), mapped tests, and last touching commit.
  - **Symbol/Leaf Inspector**: signature, docstring sections, `path:line` with safe copy-path button (`navigator.clipboard` with safe DOM fallback) and validated editor link (rejecting unsafe paths and schemes per `tmac`), separated **Callers** (computed across snapshot call edges) and **Callees** (grouped into `Project` vs `External/Builtin`), and source snippet preview.
- Provide an instructive empty state tailored to the active projection teaching the next click when nothing is selected.

### 4. Universal Legend & Scale Component + Glossary & Units (`ATLAS-B06`, `ATLAS-B07`, `ATLAS-B08`)

- Introduce a reusable **Universal Legend** strip rendered across Blueprint Graph, Treemap, DSM Matrix, Hotspots, Quality, Diff, and ADR/SPEC lenses displaying:
  - categorical color/shape swatches,
  - continuous scale min, max, and explicit unit,
  - dashed border, stub, and diagonal cell meanings,
  - the explicit analytical question answered by the active lens.
- Attach explicit units and denominator tooltips wherever metrics appear (for example `populated / total files` explaining stubs) and descriptive tooltips to compact badges (`CON`, `MOD`, `CLS`, `FN`, `MTH`).
- Provide a concise, keyboard-accessible **Glossary `<dialog>`** defining `Projection`, `Lens`, `Scope`, `Z-level (Z0–Z3)`, `Blast Radius`, `Stub`, `Churn`, `CC (Cyclomatic Complexity)`, `Fan-in / Fan-out`, and `Self-view`.

### 5. Staged Synthesis Progress & Cancellation (`ATLAS-A12`, `ATLAS-A13` remaining)

- Extend `AtlasOrchestrator.synthesize_payload(...)` in `src/atl/presentation/composition.py` with optional `progress_callback` and `cancel_event: threading.Event | None`, raising a typed `SynthesisCancelledError` when cancellation is signaled.
- Emit progress across six named stages (`discover`, `git_history`, `extract_ast`, `build_edges`, `synthesize`, `done`) with `(current, total, elapsed_ms)` counters.
- Extend `WorkspaceProjectService` (`src/atl/presentation/workspace_service.py`), `WorkspaceServicePort` (`src/atl/publishing/application/ports.py`), and `http_server.py` (`src/atl/publishing/infrastructure/http_server.py`):
  - `get_project_status(slug)` includes `"progress": {"stage", "label", "current", "total", "percent", "elapsed_s", "cancelled"}`.
  - Add `POST /api/projects/<slug>/cancel` invoking `cancel_project_refresh(slug)` to set the active `threading.Event` and abort cleanly without corrupting cached artifacts.
- Render a non-blocking top progress banner paired with a skeleton shell during cold loads and `Rebuild` actions showing live stage label, `current / total` counters, native `<progress>` bar, elapsed seconds, and a working `Cancel` button. Indeterminate `0%` stalls are disallowed once synthesis begins.

### Wave Scope and Checkpoints

This ADR governs **Wave 16** across two checkpoints:
- **Checkpoint 16a**: Staged Synthesis Progress & Cancellation (`ATLAS-A12`, `ATLAS-A13`) + Identity & Self-View + Two-Row Chrome, Unified Exports Menu & Collapsible Timeline (`ATLAS-B01`, `ATLAS-B02`, `ATLAS-B03`).
- **Checkpoint 16b**: Dense Resizable Inspector (`ATLAS-B04`, `ATLAS-B05`) + Universal Legends & Scales (`ATLAS-B06`, `ATLAS-B07`) + Denominators, Units & Glossary (`ATLAS-B08`).

## Alternatives Considered

### Alternative A: Keep Four Stacked Topbar Rows and Hide Secondary Controls in Drawers
- **Pros:** Minimal CSS restructuring.
- **Cons:** Continues wasting vertical viewport space at `1280 x 800` or obscures primary navigation (Project, Branch, Projection, Lens) behind extra clicks.
- **Why rejected:** Two explicit semantic rows (Identity & Target vs Reading & Navigation) preserve immediate discoverability while freeing the main stage above the fold.

### Alternative B: Dedicated Legend Implementation Per Projection
- **Pros:** Each view can hardcode custom markup.
- **Cons:** Causes drift in swatch naming, units, scale bounds, and lens question phrasing across Blueprint, Treemap, DSM, and lenses.
- **Why rejected:** One reusable Universal Legend component consuming structured scale descriptors guarantees visual and semantic consistency across all views.

### Alternative C: Indeterminate Spinner Without Cancellation Endpoint
- **Pros:** Avoids adding `cancel_event` plumbing across `AtlasOrchestrator` and `http_server.py`.
- **Cons:** Leaves users unable to tell whether a large repository scan is advancing or hung, and unable to abort a mistaken cold load cleanly.
- **Why rejected:** Named synthesis stages with counters, elapsed time, and cooperative `threading.Event` cancellation make long scans observable and recoverable without risking cache corruption.

### Alternative D: Terminate Worker Threads Forcefully on Cancel
- **Pros:** Immediate thread exit.
- **Cons:** Can leave partial cache files or corrupted in-memory state.
- **Why rejected:** Cooperative `cancel_event` checks between synthesis stages and loop iterations raise `SynthesisCancelledError` cleanly and discard uncommitted results before touching cached artifacts.

## Consequences

### Positive
- Users immediately distinguish `Code Atlas` (tool) from the viewed target repository, `Self-view` status, root package `atl (root pkg)`, and real detected source languages.
- Main visualization stage starts cleanly within `1280 x 800` with consolidated `Exports` metadata declaring active projection, lens, scope, and commit.
- Resizable, dense Inspector surfaces context, module, and symbol relationships with safe copy-path and validated editor links.
- Universal Legends, explicit denominators, badge tooltips, and Glossary `<dialog>` reduce interpretive ambiguity across all views.
- Cold loads and `Rebuild` actions report live stage progress and support safe cancellation without corrupting cached payloads.

### Negative
- Two-row chrome and collapsible timeline tighten horizontal spacing, requiring careful truncation and tooltip preservation at `1280px` width.
- Cooperative progress callbacks add lightweight bookkeeping inside synthesis stages.

### Neutral
- Existing callers invoking `AtlasOrchestrator.synthesize_payload(...)` without `progress_callback` or `cancel_event` remain fully backward-compatible.

---

## Domain Model & Data Classification

- **Progress Snapshot DTO / Status Payload**:
  - `get_project_status(slug)` adds `"progress": {"stage": str, "label": str, "current": int, "total": int, "percent": int, "elapsed_s": float, "cancelled": bool}`.
  - Stage enum/sequence: `discover`, `git_history`, `extract_ast`, `build_edges`, `synthesize`, `done`.
- **Cancellation Exception**:
  - `SynthesisCancelledError` raised cooperatively when `cancel_event.is_set()` is observed inside `AtlasOrchestrator.synthesize_payload(...)`.
- **Derived Data Classification**: Progress counters, active cancellation events, legend descriptors, Inspector width in `localStorage`, and Glossary definitions are ephemeral or rebuildable client/runtime state. No new persistent System of Record is introduced.

## Resilience, SRE & Capacity

- **Atomic Cache Protection on Cancel**: Aborted runs raising `SynthesisCancelledError` never overwrite existing cached `atlas_data.json` or metadata entries in the Project Cache Store.
- **Viewport Budget**: Two-row chrome ensures the main stage begins visible without vertical scrolling at `1280 x 800`.
- **Non-Blocking Progress Polling**: Progress banner and skeleton shell keep the UI responsive while polling `/api/projects/<slug>/status`; completed or cancelled states clear the active banner cleanly.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and offline HTML synthesis).

## Threat Modeling & Security

- **Validated Editor URI Links**: Symbol/Leaf Inspector editor links reuse the Wave 15 scheme allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) and strict repo-relative POSIX path/line validation, rejecting traversal (`..`), NUL bytes, control characters, and non-positive lines. Zero shell execution.
- **Zero `innerHTML`**: All new Inspector panels, Universal Legend strips, unified Exports menu items, progress banner elements, and Glossary `<dialog>` content use pure safe DOM construction (`document.createElement`, `document.createTextNode`, `textContent`).
- **Bounded Cancel Endpoint**: `POST /api/projects/<slug>/cancel` strictly validates `<slug>` through `validate_project_slug` before looking up or signaling any active `threading.Event`, returning deterministic `400` on invalid slugs and safe idempotent JSON responses when no active job exists for a valid slug.

## Compliance Gate

- [x] Identity & Self-View rules, two-row chrome budget (`1280 x 800`), unified `Exports` menu, and collapsible timeline specified
- [x] Dense resizable Inspector (`280px..56vw`, `localStorage`, `cyInstance.resize()` + `fit()`), separated Callers/Callees, safe copy-path, and validated editor links specified
- [x] Universal Legend component, explicit denominators, badge tooltips, and accessible Glossary `<dialog>` specified
- [x] Staged progress (`discover`..`done`), `SynthesisCancelledError`, `get_project_status` progress schema, and `POST /api/projects/<slug>/cancel` specified
- [x] All `gates.*` booleans declared; `ddia`, `sre`, and `tmac` Annex sections completed with zero `N/A` boilerplate
- [x] Checkpoints 16a and 16b aligned with [SPEC-0012](../specs/SPEC-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md)

## References

- Related ADRs: [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md), [ADR-0009](./ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md), [ADR-0010](./ADR-0010-multilanguage-tree-sitter-extractors.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)
- Related Specs: [SPEC-0012](../specs/SPEC-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
