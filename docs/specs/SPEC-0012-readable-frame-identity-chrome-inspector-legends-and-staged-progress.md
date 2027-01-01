# SPEC-0012: Readable Frame, Identity Chrome, Dense Inspector, Universal Legends, and Staged Synthesis Progress

**Linked ADR:** [ADR-0012](../adr/ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** publishing / presentation (orchestrator & workspace service)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 16** of ATL (Code Atlas), implementing [ADR-0012](../adr/ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md) across two sequential checkpoints:

- **Checkpoint 16a (Staged Progress, Identity & Two-Row Chrome)**: `ATLAS-A12`, `ATLAS-A13`, `ATLAS-B01`, `ATLAS-B02`, `ATLAS-B03`.
- **Checkpoint 16b (Dense Resizable Inspector, Universal Legends & Glossary)**: `ATLAS-B04`, `ATLAS-B05`, `ATLAS-B06`, `ATLAS-B07`, `ATLAS-B08`.

### Per-Checkpoint Exit Criteria (Mandatory for 16a and 16b)
1. Per-backlog-ID evidence table linking each completed ID to code diff and test output.
2. Passing automated unit, contract, HTTP server, security, and UI/DOM verification tests.
3. Real Chrome verification with screenshots at `1280 x 800` covering all affected chrome, progress, Inspector, Legend, and Glossary states.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Identity & Self-View (`ATLAS-B01`)**:
  - Persistent identity strip separates Tool (`Code Atlas`), Target (`Viewing: <repo_name>` with `Self-view` badge and tooltip when `repo_name` or `root_pkg` matches ATL itself), Detected Languages (dynamically derived from extracted file extensions, never inventing `"ATL"` as a language), active branch, short commit SHA with human date, and snapshot cache status.
  - Root package node in Self-View displays `atl (root pkg)` so it never collides with `Code Atlas`.
- **Two-Row Chrome, Unified Exports Menu & Collapsible Timeline (`ATLAS-B02`, `ATLAS-B03`)**:
  - Four prior topbar rows consolidate into two compact rows so the main visualization stage begins visible without vertical scroll at `1280 x 800`:
    - Row 1 (Identity & Target): identity strip, project controls (`Projects`, selector, `+ Repo`, status + snapshot age), branch selector, unified `Exports` popover (`Export HTML`, `Export SVG`, `Export PNG (2x)` declaring active projection, lens, scope, and commit), `Rebuild`, and `Timeline` toggle.
    - Row 2 (Reading & Navigation): 5 projection tabs (`Blueprint Graph`, `Treemap`, `DSM Matrix`, `Forest-to-Leaf Tree`, `Analytics & Lineage`), Lens selector (+ Ref/Read Doc), Assets/Generated toggle, `Search Ctrl+K`, `Glossary`, and `Inspector` toggle.
  - Collapsible Temporal Strip directly under Row 2 provides `←`, `▶`, `→`, commit slider with tick/wave/date markers and active commit date/wave indicator, `Snapshot` / `Diff A ↔ B`, clickable ADR pills, and commit delta.
- **Dense, Resizable Inspector (`ATLAS-B04`, `ATLAS-B05`)**:
  - Split handle on Inspector left border persists width in `localStorage`, clamped strictly to `280px..56vw`.
  - Drag end, collapse, and expand trigger `cyInstance.resize()` followed by `fit()`.
  - Context Inspector shows zone/role, populated vs stub file counts with denominator explanation, clickable module list, incoming (`dependents`) and outgoing (`dependencies`) context edges with counts, mapped tests count, doc coverage avg, clickable linked ADRs, and churn.
  - Module Inspector shows repo path, detected language, LOC, CC (`sum` and `max`), churn, doc coverage, clickable imports/importers, clickable symbols list (classes/functions), mapped tests, and last touching commit.
  - Symbol/Leaf Inspector shows signature, docstring sections, `path:line` with safe copy-path button (`navigator.clipboard` + fallback) and validated editor link, separated **Callers** (snapshot call edges) and **Callees** (`Project` vs `External/Builtin`), and source snippet preview.
  - Empty state teaches the next click specifically for the active projection.
- **Universal Legend, Explicit Units & Glossary (`ATLAS-B06`, `ATLAS-B07`, `ATLAS-B08`)**:
  - One reusable Universal Legend strip renders across Blueprint Graph, Treemap, DSM Matrix, Hotspots, Quality, Diff, and ADR/SPEC lenses showing categorical swatches, continuous scale min/max/unit, dashed/stub/diagonal meaning, and explicit lens question.
  - Metric displays include explicit units and denominator tooltips (`populated / total files` explaining stubs); badges (`CON`, `MOD`, `CLS`, `FN`, `MTH`) carry descriptive tooltips.
  - Accessible Glossary `<dialog>` defines `Projection`, `Lens`, `Scope`, `Z-level (Z0–Z3)`, `Blast Radius`, `Stub`, `Churn`, `CC (Cyclomatic Complexity)`, `Fan-in / Fan-out`, and `Self-view`.
- **Staged Synthesis Progress & Cancellation (`ATLAS-A12`, `ATLAS-A13`)**:
  - `AtlasOrchestrator.synthesize_payload(...)` accepts optional `progress_callback` and `cancel_event: threading.Event | None` and raises `SynthesisCancelledError` when cancelled.
  - Stages execute in order: `discover`, `git_history`, `extract_ast`, `build_edges`, `synthesize`, `done` with `(current, total, elapsed_ms)` counters.
  - `WorkspaceProjectService.get_project_status(slug)` and `WorkspaceServicePort` expose `"progress": {"stage", "label", "current", "total", "percent", "elapsed_s", "cancelled"}`.
  - `POST /api/projects/<slug>/cancel` calls `cancel_project_refresh(slug)` after validating `<slug>` with `validate_project_slug`.
  - Cancellation never corrupts previously cached artifacts in `~/.cache/atl/projects/<slug>/`.
  - Cold-load / `Rebuild` UI renders a non-blocking top progress banner + skeleton shell with stage name, `current / total`, native `<progress>` bar, elapsed time, and `Cancel` button (never a stuck indeterminate `0%` screen).
- **Security Invariants (`tmac`)**:
  - Editor links validate scheme allowlist, reject `..`, `\x00`, control chars, and `line < 1`.
  - Zero `innerHTML` across all new Inspector, Legend, Glossary, Exports menu, and progress banner DOM builders.
  - `POST /api/projects/<slug>/cancel` rejects invalid slugs via `validate_project_slug`.
- **Error Algebra**:
  - New `SynthesisCancelledError` for cooperative cancellation; existing `PublishingError` / HTTP `400` handling for invalid project slugs.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across self-view ATL repos, external polyglot repos, cached re-entries, cold builds, and mid-run cancellations.
  - [x] Every postcondition fails on a defective implementation (missing `Self-view` badge, fake `"ATL"` language, stage pushed below `1280 x 800` fold, missing Exports context metadata, unclamped Inspector width, unresized canvas after drag/collapse, missing `Project` vs `External/Builtin` callee split, unsafe `javascript:` editor link or `innerHTML`, missing legend scale/unit/question, missing Glossary terms, stuck `0%` progress screen, corrupted cache on cancel, or unvalidated cancel slug).
  - [x] Zero dead or unreachable acceptance IDs across `ATLAS-A12`, `ATLAS-A13`, `ATLAS-B01`..`ATLAS-B08`.

## 3. Classical TDD & Verification Strategy Classification

- **Unit & Orchestrator Tests (`presentation` / `composition`)**:
  - `AtlasOrchestrator.synthesize_payload(...)` invokes `progress_callback` across `discover`, `git_history`, `extract_ast`, `build_edges`, `synthesize`, `done` with monotonic `elapsed_ms` and bounded `current <= total` counters.
  - Setting `cancel_event` mid-stage raises `SynthesisCancelledError` cleanly without writing partial output.
  - Default calls omitting `progress_callback` and `cancel_event` preserve existing behavior.
- **Service & HTTP Contract Tests (`publishing` / `presentation`)**:
  - `WorkspaceProjectService.get_project_status(slug)` returns `"progress"` dict containing exact keys `stage`, `label`, `current`, `total`, `percent`, `elapsed_s`, `cancelled`.
  - `POST /api/projects/<slug>/cancel` signals active `threading.Event`, preserves prior cached payload intact, returns idempotent response when idle, and returns `400` on invalid slugs (`../etc`, uppercase, spaces).
- **UI / DOM & Security Tests (`publishing`)**:
  - Identity strip renders `Code Atlas`, `Viewing: <repo_name>`, `Self-view` badge when targeting ATL, dynamic detected languages (zero fake `"ATL"` language), and `atl (root pkg)` root label.
  - Two-row chrome keeps main stage visible at `1280 x 800` without vertical scroll; unified `Exports` popover declares active projection, lens, scope, and commit.
  - Inspector split handle clamps width to `280px..56vw`, persists in `localStorage`, and triggers `cyInstance.resize()` + `fit()`.
  - Inspector Callers/Callees split, copy-path fallback, validated editor URI rejection tests, and zero `innerHTML` static/DOM check.
  - Universal Legend renders across all 7 target views/lenses with swatches, scale min/max/unit, dashed/stub/diagonal meanings, and lens question.
  - Glossary `<dialog>` opens/closes via keyboard and contains all 10 required terms.
- **Real Chrome Verification**:
  - Capture `1280 x 800` screenshots of: two-row chrome + identity + collapsible timeline, Exports popover, Context/Module/Symbol Inspectors, Universal Legend across Blueprint/Treemap/DSM, Glossary `<dialog>`, and active staged progress banner with `Cancel`.

## 4. Executable Acceptance Criteria (ATDD / Given-When-Then) & Checkpoint Matrix

| ID | Checkpoint | Requirement Summary | Verification Target |
| :--- | :--- | :--- | :--- |
| `ATLAS-A12` | 16a | `AtlasOrchestrator.synthesize_payload` accepts `progress_callback` and `cancel_event`, emits named stages (`discover`, `git_history`, `extract_ast`, `build_edges`, `synthesize`, `done`) with `(current, total, elapsed_ms)`, and raises `SynthesisCancelledError` cooperatively without corrupting cache | `presentation` + `atlas_synthesis` |
| `ATLAS-A13` | 16a | `get_project_status(slug)` exposes `progress` object (`stage`, `label`, `current`, `total`, `percent`, `elapsed_s`, `cancelled`); `POST /api/projects/<slug>/cancel` validates slug and cancels active refresh; non-blocking progress banner + skeleton shell renders live counters, `<progress>`, elapsed time, and `Cancel` button | `publishing` HTTP + UI |
| `ATLAS-B01` | 16a | Persistent identity strip distinguishes Tool (`Code Atlas`), Target (`Viewing: <repo_name>` + `Self-view` badge/tooltip on ATL), dynamic detected languages (no fake `"ATL"` language), branch, short SHA + human date, snapshot cache status, and `atl (root pkg)` label | `publishing` UI |
| `ATLAS-B02` | 16a | Four rows consolidated into two compact rows (Row 1: Identity & Target + unified `Exports` popover declaring projection/lens/scope/commit; Row 2: Reading & Navigation) so main stage starts visible without vertical scroll at `1280 x 800` | `publishing` layout (`1280 x 800`) |
| `ATLAS-B03` | 16a | Collapsible single-strip Temporal Strip under Row 2 with `←`, `▶`, `→`, commit slider with tick/wave/date markers + active date/wave indicator, `Snapshot` / `Diff A ↔ B`, clickable ADR pills, and commit delta | `publishing` UI |
| `ATLAS-B04` | 16b | Resizable Inspector left-border split handle (`localStorage`-persisted, clamped `280px..56vw`), triggering `cyInstance.resize()` + `fit()` on drag end and collapse/expand; instructive per-projection empty state | `publishing` UI |
| `ATLAS-B05` | 16b | Dense Context, Module, and Symbol/Leaf Inspectors (including populated vs stub counts, clickable edges/imports/importers/symbols/ADRs, safe copy-path with fallback, validated editor URI link, separated Callers and `Project` vs `External/Builtin` Callees, source snippet preview) | `publishing` UI + security |
| `ATLAS-B06` | 16b | Reusable Universal Legend strip rendered across Blueprint Graph, Treemap, DSM Matrix, Hotspots, Quality, Diff, and ADR/SPEC lenses | `publishing` UI |
| `ATLAS-B07` | 16b | Legend displays categorical swatches, continuous scale min/max/unit, dashed/stub/diagonal meaning, and explicit lens question | `publishing` UI |
| `ATLAS-B08` | 16b | Explicit units and denominator tooltips (`populated / total files`), badge tooltips (`CON`, `MOD`, `CLS`, `FN`, `MTH`), and accessible Glossary `<dialog>` defining all 10 canonical terms | `publishing` UI + a11y |

### Detailed Core Scenarios (Given-When-Then)

#### `ATLAS-A12` & `ATLAS-A13`: Staged Synthesis Progress & Clean Cancellation
- **Given**: A valid project slug with a previously cached `atlas_data.json` payload starts a cold load or `Rebuild`.
- **When**: Client polls `GET /api/projects/<slug>/status` during synthesis and then sends `POST /api/projects/<slug>/cancel`.
- **Then**: Status returns `"progress"` with named stage (`discover`..`done`), `label`, `current`, `total`, `percent` (`0..100`), `elapsed_s`, and `cancelled`; after cancel, `SynthesisCancelledError` aborts synthesis cooperatively, `cancelled` flips to `true`, previously cached artifacts remain intact and readable, and invalid slugs receive HTTP `400`.

#### `ATLAS-B01`: Self-View Identity Separation
- **Given**: Active repository is ATL itself (`repo_name` / `root_pkg` matches ATL) with extracted `.py` and `.js` files.
- **When**: Cockpit renders Row 1 and the graph root package node.
- **Then**: Identity strip displays `Code Atlas`, `Viewing: ATL`, `Self-view` badge with tooltip, and `Python · JS` (never `"ATL"` as a language); root package node reads `atl (root pkg)`.

#### `ATLAS-B04` & `ATLAS-B05`: Inspector Resize Clamp & Safe Symbol Links
- **Given**: User drags the Inspector left handle past `100px` and then past `80vw`, and selects a symbol with callers, project callees, and builtin callees.
- **When**: Drag ends and Inspector renders the symbol view.
- **Then**: Width clamps to `280px` on the lower bound and `56vw` on the upper bound, persists to `localStorage`, triggers `cyInstance.resize()` and `fit()`, separates Callers from `Project` and `External/Builtin` Callees, provides safe copy-path with fallback, and rejects unsafe editor URI schemes/traversal paths.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| Inspector width | `dragged_width < 280px` or `> 56vw` | Clamped strictly within `[280px, 56vw]` and persisted to `localStorage` |
| Progress `percent` | `total == 0` or `current > total` | Safe division; bounded within `[0, 100]` |
| `POST /api/projects/<slug>/cancel` | Invalid slug (`../x`, empty, uppercase) | Rejected with HTTP `400` via `validate_project_slug` |
| Editor URI link | Non-allowlisted scheme, `..`, `\x00`, `line < 1` | Link omitted or neutralized; zero shell execution |
| Chrome height at `1280 x 800` | Row 1 + Row 2 rendered | Main visualization stage begins visible above the fold |
| Populated vs stub denominator | `total_files > 0` | Displays `populated / total files` with explicit stub explanation |

## 6. Resilience & Failure Mode Scenarios

- **Cancel When No Refresh Is Running**: `POST /api/projects/<slug>/cancel` for a valid idle slug returns safe idempotent response without raising unhandled errors.
- **Clipboard API Unavailable**: Copy-path button falls back cleanly (for example temporary `<textarea>` + `execCommand("copy")` or selectable feedback) without uncaught promise rejection.
- **Empty Selection After Tab Switch or Filter**: Inspector renders projection-specific instructive empty state guiding the next click.
- **Malformed `localStorage` Width Value**: Non-numeric or out-of-range stored Inspector width falls back cleanly to default clamped width.

## 7. Regression Anchors

- `AtlasOrchestrator.synthesize_payload(...)` remains backward-compatible when `progress_callback` and `cancel_event` are omitted.
- Wave 15 sanitized ADR/SPEC reader, snapshot age badge, disclosed asset toggle, and 3-scope symbol counts remain intact inside the consolidated two-row chrome and dense Inspector.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry added; progress counters stay local to the loopback Workspace Server.
- **Security**: Zero `innerHTML` in all new DOM builders, validated editor URI allowlist/path/line checks, and `validate_project_slug` enforcement on `POST /api/projects/<slug>/cancel`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 16.
