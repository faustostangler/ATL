---
id: ADR-0022
title: "Config vs Content Chrome Separation, Viewer vs Project Header, Lens-Left Axis Bar, and Permanent Project Home Inspector"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language commits[] with additive commit["project_docs"] containing provenance-stamped README, CONTEXT-MAP, and Glossary snapshots capped at 12000 chars
  cross_context: true  # atlas_synthesis extracts deterministic commit-scoped project_docs via source_lookup; publishing renders separated config/content chrome, fixed viewer header, owner-grouped menus, lens-left axis bar, and permanent Project Home Inspector
  sre: true            # pure stdlib DOM/Markdown rendering with zero external dependencies, deterministic 12000-char payload cap, and explicit absent/stale/rebuild states
  tmac: true           # sanitized pure-DOM Markdown renderer (createElement/textContent, strict http/https/relative link allowlist, zero innerHTML) preventing XSS from untrusted repository README/docs
  formal: false        # deterministic layout hierarchy, menu ownership, and document extraction without distributed consensus or protocol verification
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle from commit-scoped repository documents and Git/AST metadata
supersedes: []
related:
  - ADR-0002
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0012
  - ADR-0013
  - ADR-0015
  - ADR-0021
pre_yadr_minutes: []
---

# ADR-0022: Config vs Content Chrome Separation, Viewer vs Project Header, Lens-Left Axis Bar, and Permanent Project Home Inspector

## Context

Through Wave 25 ([ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md)), the Cockpit shell introduced the horizontal Git-graph SVG timeline (`#timeline-graph-svg`) and `#bN` branch numbering, yet four structural chrome and information-architecture flaws remained across the top bar, toolbar strips, and Inspector:

1. **Configuration Controls Interleaved With Reading Content**: Controls that configure *what* is read (`Object`, `Time`, `Question`, `Scale`, `Status`) sat visually entangled with the active canvas view, with no collapsible configuration strip and no dedicated content header announcing the current frame (`atl · commit 57c2ce2 · Blueprint Z0 · Architecture Lens`).
2. **Viewer Identity Conflated With Target Project Identity**: The top-left header identity blurred the tool (`ATL` / `Code Atlas`) with the inspected repository, placed Branch ahead of Commit, exposed cryptic cache states without plain-language status or popover diagnostics, and scattered actions across flat ungrouped controls with no offline `#static-mode-dialog`.
3. **Buried Primary Views & Misplaced Lens/Tools**: Secondary tools (`Search`, `Views`, `Glossary`, `Help`, `Export`) crowded the projection axis strip alongside redundant `#btn-nav-back` / `#btn-nav-fwd` buttons, while the `Lens` selector lacked prominent left-aligned placement and inline guide (`#btn-lens-guide` / `#lens-guide-popover`).
4. **Collapsible & Empty Inspector Default**: Users could accidentally dismiss or collapse the Inspector (`#btn-close-inspector`, `#btn-toggle-inspector`), leaving blank space or losing provenance context on initial load. Opening the Cockpit offered no commit-scoped **Project Home** summarizing `README.md`, `CONTEXT-MAP.md`, `docs/GLOSSARY.md`, recent ADRs/SPECs, quick denominators, and suggested next clicks.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will separate the Cockpit cleanly into a **collapsible `#config-strip`** (five question-named groups: `Object`, `Time`, `Question`, `Scale`, `Status`, plus `#config-collapsed-summary`) above a dedicated **`#content-stage`** opening with **`#content-view-header`**; anchor a **fixed viewer identity (`#btn-viewer-identity`: `ATL` / `Code Atlas`)** distinct from ordered project identity (`Project`, `Commit` before `Branch`), plain-language reading status (`#reading-status-btn` + `#cache-status-popover`), and **owner-grouped menus** (`Project actions`, `Tools`, `Export`, `Atlas`) with `#static-mode-dialog`; elevate main projection tabs while removing `#btn-nav-back`/`#btn-nav-fwd`, placing **`Lens` + `#btn-lens-guide`/`#lens-guide-popover` on the LEFT of `.axis-bar`**, and moving `Search`/`Views`/`Glossary`/`Help`/`Export` to top-bar menus; and establish a **Permanent Inspector** (removing `#btn-close-inspector` and `#btn-toggle-inspector`, keeping `#inspector-resizer`) defaulting to **Project Home** backed by commit-scoped `commit["project_docs"]`."

### 1. Config vs Content Separation (Item 2)

- Group all framing and scope controls inside a single collapsible container `#config-strip` toggled by `#btn-toggle-config-strip` (`aria-expanded="true" | "false"`).
- Organize `#config-strip` into **five question-named groups**:
  1. **`Object`** — what repository, branch, or scope is inspected.
  2. **`Time`** — horizontal Git-graph SVG timeline (`#timeline-graph-viewport`), transport, and Diff toggle.
  3. **`Question`** — active projection/view and analytical lens framing.
  4. **`Scale`** — zoom/Z-level, size metric, and generated-asset filter.
  5. **`Status`** — ingestion readiness, cache freshness, and active denominators.
- When `#config-strip` is collapsed, render a compact 1-line summary bar `#config-collapsed-summary` preserving active project, commit, branch, projection, and lens context without obscuring the canvas.
- Strictly separate `#config-strip` from `#content-stage`, which MUST open with `#content-view-header` displaying the readable active view title, e.g.:
  `atl · commit 57c2ce2 · Blueprint Z0 · Architecture Lens`.

### 2. Viewer != Project Header (Item 3)

- **Fixed Viewer Logo (`#btn-viewer-identity`)**: Permanently renders `ATL` / `Code Atlas` and NEVER gets replaced by the inspected repository name (even in Self-View).
- **Ordered Project Identity**: Immediately distinct from `#btn-viewer-identity`, render project metadata in strict order:
  1. `Project: <name>`
  2. `Commit: <short_sha> · N of M` (`#header-commit-pill`, positioned **BEFORE** Branch)
  3. `Branch: #b1 <name> · +X vs main`
- **Plain-Language Reading Status & Cache Popover**:
  - `#reading-status-btn` surfaces concise plain-language status labels: `Ready`, `Updating history N of M`, `Partial`, `Stale`, or `Failed` (including ETA when progressive updates provide one).
  - Clicking or activating `#reading-status-btn` opens `#cache-status-popover` disclosing `built_at`, `cache_sha` vs `active_sha`, age, cache size, last check timestamp, and a rebuild trigger (or static-mode explanation offline).
- **Owner-Grouped Menus & Static Mode Dialog**:
  - Consolidate header controls into four owner-grouped top-bar menus: **`Project actions`**, **`Tools`**, **`Export`**, and **`Atlas`**.
  - In offline static bundles (`atlas.html`) where live server mutations are unavailable, server-backed actions (such as rebuild/switch project) remain discoverable and open `#static-mode-dialog` explaining how to launch the live Workspace Server rather than failing silently or hiding controls without explanation.

### 3. Main Menu, Lens on Left, Tools in Top Bar, Permanent Inspector (Item 4)

- **Prominent Main Projection Tabs**: Keep top-level projection tabs visually dominant as the primary navigation menu for `#content-stage`.
- **Remove Redundant History Buttons**: Remove `#btn-nav-back` and `#btn-nav-fwd` from the Cockpit chrome (browser history and direct projection/timeline controls remain intact).
- **Lens on the Left of `.axis-bar`**: Place the `Lens` selector together with `#btn-lens-guide` and `#lens-guide-popover` on the **LEFT** side of `.axis-bar`, giving immediate visibility to the question answered by the active lens.
- **Tools in Top-Bar Menus**: Move `Search`, `Views`, `Glossary`, `Help`, and `Export` out of the axis/canvas chrome and into the owner-grouped top-bar menus (`Tools`, `Export`, `Atlas`).
- **Permanent Inspector**:
  - Remove `#btn-close-inspector` and `#btn-toggle-inspector` so the Inspector remains permanently mounted alongside `#content-stage`.
  - Keep `#inspector-resizer` so users can drag-resize Inspector width cleanly (with `cyInstance.resize()` synchronization).
  - Default Inspector state (when no specific node/edge/ADR is selected) renders **Project Home**:
    - Commit-scoped `README.md` rendered via sanitized pure-DOM Markdown with **Document Provenance** (`path @ sha`) or explicit absent/rebuild state.
    - Links / previews for `CONTEXT-MAP.md` and `docs/GLOSSARY.md` with provenance (`path @ sha`).
    - Recent ADRs and SPECs list (opening directly inside the in-Inspector document reader).
    - Quick denominators (e.g., populated/total files, snapshot symbols, mapped tests, cycles).
    - Suggested next clicks guiding exploration across Blueprint, Treemap, Hotspots, and Diff.

### 4. Commit-Scoped `project_docs` Extraction

- In `atlas_synthesis`, populate `commit["project_docs"]` deterministically via `source_lookup` for each commit snapshot with three keyed document records:
  - `readme`: `README.md` (with deterministic fallback lookup such as `readme.md` when absent)
  - `context_map`: `CONTEXT-MAP.md` (or `docs/CONTEXT-MAP.md` fallback)
  - `glossary`: `docs/GLOSSARY.md` (or `GLOSSARY.md` fallback)
- Each entry records `{status, path, commit_sha, title, body, truncated, total_chars}` where `body` is capped at **12,000 characters** (`truncated: true` and exact `total_chars` disclosed when capped).
- Missing documents emit explicit `status: "absent"` (never guessed prose or empty strings disguised as present). Legacy cached payloads without `project_docs` trigger an explicit rebuild-needed state in Project Home.

## Alternatives Considered

### Alternative A: Keep Inspector Collapsible With a Re-Open Toggle
- **Pros:** Maximizes canvas width on very small screens.
- **Cons:** Allows users to hide provenance, legends, and Project Home context accidentally, requiring extra state syncing and toggle chrome.
- **Why rejected:** Keeping the Inspector permanently open with a draggable `#inspector-resizer` guarantees persistent context and cleaner chrome.

### Alternative B: Replace the Top-Left Logo With the Active Project Name
- **Pros:** Slightly shorter header bar.
- **Cons:** Confuses the viewer (`ATL` / `Code Atlas`) with the target repository (especially when inspecting ATL itself), breaking mental model separation.
- **Why rejected:** Fixed `#btn-viewer-identity` paired with explicit ordered `Project` / `Commit` / `Branch` metadata removes ambiguity permanently.

### Alternative C: Embed Full Uncapped Markdown Documents Inside Every Commit
- **Pros:** Zero truncation for very large READMEs or glossaries.
- **Cons:** Bloats offline `atlas.html` and JSON cache payloads across deep commit histories.
- **Why rejected:** A deterministic **12,000-character cap** with explicit `truncated` and `total_chars` preserves Project Home fidelity while keeping payload size bounded.

## Consequences

### Positive
- Clear visual and cognitive boundary between framing configuration (`#config-strip`) and active reading surface (`#content-stage` + `#content-view-header`).
- Unambiguous distinction between `ATL` (`Code Atlas`) and the inspected repository, with Commit shown before Branch and plain-language cache status diagnostics.
- First-load **Project Home Inspector** immediately grounds users in the active commit's real `README.md`, `CONTEXT-MAP.md`, `docs/GLOSSARY.md`, ADRs/SPECs, and denominators.
- Decluttered `.axis-bar` with `Lens` and `#btn-lens-guide` on the left and tools organized by owner in top-bar menus.

### Negative
- Existing tests or selectors expecting `#btn-nav-back`, `#btn-nav-fwd`, `#btn-close-inspector`, `#btn-toggle-inspector`, or right-aligned `Lens` controls must migrate to the Wave 26 DOM contract.

### Neutral
- Older cached payloads lacking `commit["project_docs"]` remain safely renderable; Project Home surfaces an explicit rebuild-suggested absent state rather than failing.

---

## Domain Model & Data Classification

- **`payload.commits[].project_docs`**: New additive dict with keys `readme`, `context_map`, `glossary`. Each value carries `{status, path, commit_sha, title, body, truncated, total_chars}` (`body` capped at `12000` chars).
- **Derived Data Classification**: Deterministic repository documentation extracted strictly from tracked git blobs at the target commit; zero personal data beyond repository-authored docs.

## Resilience, SRE & Capacity

- **Payload Bound**: `body` is hard-capped at `12000` characters per document entry with `truncated: bool` and `total_chars: int` preserving exact accounting.
- **Graceful Degradation**: Missing files emit `status: "absent"`; legacy payloads lacking `project_docs` render an explicit prompt to rebuild rather than blank cards or errors.
- **Static Mode Parity**: Offline `atlas.html` handles live-only actions via `#static-mode-dialog` with zero unhandled network errors.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via untrusted `README.md`, `CONTEXT-MAP.md`, or `GLOSSARY.md` | Sanitized pure-DOM Markdown renderer using only `createElement` / `textContent` and strict `http:`/`https:`/relative link allowlist; zero `innerHTML`. |
| Unbounded HTML/payload bloat from giant Markdown files | Hard `12000`-character truncation cap per document with explicit `truncated` and `total_chars` disclosure. |
| Misleading provenance across commits | Every `project_docs` record binds explicit `path` and `commit_sha` (`path @ sha`). |
| Silent failure of server actions in offline static mode | Route server-backed actions to `#static-mode-dialog` with explicit instructions. |

## Compliance Gate

- [x] Separates collapsible `#config-strip` (`#btn-toggle-config-strip`, `#config-collapsed-summary`, 5 groups: `Object`, `Time`, `Question`, `Scale`, `Status`) from `#content-stage` opening with `#content-view-header`
- [x] Keeps fixed viewer logo `#btn-viewer-identity` (`ATL` / `Code Atlas`), distinct ordered project identity (`Project`, `Commit` before `Branch`), `#reading-status-btn` + `#cache-status-popover`, owner-grouped menus (`Project actions`, `Tools`, `Export`, `Atlas`), and `#static-mode-dialog`
- [x] Removes `#btn-nav-back`, `#btn-nav-fwd`, `#btn-close-inspector`, and `#btn-toggle-inspector`; retains `#inspector-resizer`; places `Lens` + `#btn-lens-guide`/`#lens-guide-popover` on LEFT of `.axis-bar`; moves `Search`/`Views`/`Glossary`/`Help`/`Export` into top-bar menus
- [x] Establishes Permanent Inspector defaulting to **Project Home** backed by commit-scoped `commit["project_docs"]` (`readme`, `context_map`, `glossary`, capped at 12000 chars)
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0022](../specs/SPEC-0022-config-content-chrome-and-permanent-inspector.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0015](./ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md), [ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md)
- Related Specs: [SPEC-0022](../specs/SPEC-0022-config-content-chrome-and-permanent-inspector.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
