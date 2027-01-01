---
id: ADR-0011
title: "Data Truth, Metrics Semantics, and UI State Coherence"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends CumulativeState SHA-set merge union, FileChange.previous_path, ModuleSnapshot.is_generated, and payload documents schema
  cross_context: false # existing bounded context ports suffice; contracts gains backward-compatible fields only
  sre: true            # bounds payload document size, prevents double counting on merges, and guarantees accessible non-overflowing UI
  tmac: true           # ADR/SPEC markdown DOM sanitization, editor URI scheme/path validation, and non-destructive Repertoire removal
  formal: false        # deterministic DAG set union and local client state transitions without distributed consensus or locks
  llm: false           # zero LLM or agent runtime interactions in metrics calculation, synthesis, or cockpit rendering
supersedes: []
related:
  - ADR-0002
  - ADR-0003
  - ADR-0005
  - ADR-0006
  - ADR-0008
  - ADR-0009
  - ADR-0010
pre_yadr_minutes: []
---

# ADR-0011: Data Truth, Metrics Semantics, and UI State Coherence

## Context

End-to-end inspection of synthesized Atlas payloads on real multi-branch and polyglot repositories exposed semantic, security, and state coherence gaps across `git_history`, `code_analysis`, `atlas_synthesis`, and `publishing`:

1. Multi-parent merge commits lacked exact ancestor-union semantics in `CumulativeState` and rename carry-forward in `FileChange`, causing branch churn on `main` to drop or risk double counting shared ancestors, and zero-stacked charts to render when `max_churn == 0` (1-commit repos or GitHub API fallbacks lacking per-commit file diffs).
2. Generated, vendor, and web asset modules (including core product JS bundles such as `atlas.js` at `3,121 LOC` alongside third-party/vendor assets like `vendor/`, `dist/`, `build/`, `.min.js`) inflated default LOC totals, Treemap sizing, and Hotspots without disclosing what was hidden. Top-level JavaScript IIFE wrappers (`(() => { ... })()` and `(function() { ... })()`) hid inner declarations from `TypeScriptJsExtractor`, producing fake `CC 0` modules.
3. Three distinct symbol counts were conflated across UI surfaces (snapshot callables/types vs active branch lineage with a silent 500-row cap vs all-branches lineage), and Diff controls lacked a single Base A to Target B picker pair with an explicit identical-snapshot notice and reconciled change drawer.
4. ADR and SPEC identifiers appeared as pills in search and commit summaries without a sanitized, offline-capable in-Inspector reader backed by embedded document records.
5. Cached workspace re-entry did not surface snapshot age and commit SHA immediately, and Cockpit UI state exhibited raw Unix epoch dates, `.axis-bar` tab clipping/overflow at `1024px+`, stale Blast Radius highlights across zoom/scope changes, unresized Cytoscape canvases after Inspector collapse, low-contrast active controls, missing `:focus-visible` outlines, and undersized interactive targets.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md) and context glossaries.

## Decision

> "We will establish canonical, single-source-of-truth semantics for all-reachable-ancestor merge-aware churn with rename carry-forward, LOC and disclosed asset/generated exclusion, McCabe CC, three-scope symbol reconciliation, Base-to-Target diff comparison, sanitized embedded ADR/SPEC document records, cached snapshot age visibility, and view-scoped UI state coherence across Wave 15 (Checkpoints 15a, 15b, and 15c)."

### Canonical Metrics and Synthesis Semantics

1. **Churn Traversal Rule (`ATLAS-P0-01`)**:
   - Canonical definition: **all reachable ancestor commits** up to the selected commit snapshot (NOT a first-parent-only spine). Each distinct commit touching an entity counts exactly once.
   - `SubprocessGitAdapter._list_commit_changed_files(sha, is_merge)` executes:
     - Non-merge commits (0 or 1 parent): `git diff-tree --no-commit-id --name-status -r --root -M <sha>`, recording `previous_path` on renames (`R*`).
     - Merge commits (2+ parents): `git diff-tree --no-commit-id --name-status -r -M --cc <sha>`. Clean merges emit empty `changed_files` (never double-counting already-counted branch commits); conflict-resolution merges emit only files modified directly by the merge commit itself.
   - `FileChange` adds backward-compatible `previous_path: str | None = None` for git renames (`R*`).
   - `CumulativeState` tracks per-entity sets of distinct touching commit SHAs (`mod_touch_shas: dict[str, set[str]]`, `ctx_touch_shas: dict[str, set[str]]`, `cls_touch_shas: dict[tuple[str, str], set[str]]`) while preserving read-compatible `mod_churn`, `ctx_churn`, and `cls_churn` integer dicts (`len(shas)`).
   - On merge commits with parents `(p0, p1, ..., pk)`, `CumulativeState.merge_from(parent_states)` computes exact set union across all parents (`mod_touch_shas`, `ctx_touch_shas`, `cls_touch_shas`, `mod_refs`, `ctx_refs`, `path_to_context`).
   - On file rename (`change.previous_path` present), `mod_touch_shas[old_path]` and `mod_refs[old_path]` carry forward to `repo_path` before adding `commit.sha`.
   - When `max_churn == 0` (for example, a 1-commit repository or GitHub API fallback lacking per-commit file diffs), the UI displays an explicit unavailable state with reason and action rather than a zero-stacked chart.
2. **LOC and Disclosed Asset/Generated Exclusion (`ATLAS-P0-08`)**:
   - Physical non-empty/source lines are counted per module.
   - Modules matching asset, generated, or vendor classification (`web_assets/`, `vendor/`, `dist/`, `build/`, `.min.js`, and equivalent markers) are tagged `is_generated: bool = False` (and optional `asset_kind`) in `ModuleSnapshot` and serialized in `atlas_data.json`.
   - Because bundles such as `atlas.js` (`3,121 LOC`) are core product code rather than throwaway generated noise, toggling exclusion off hides them from default totals/Treemap/Hotspots AND always discloses the exact hidden count and LOC right next to the toggle (e.g. `"Exclude assets/generated (1 file · 3,121 LOC hidden)"` -> `"Include assets/generated"`).
   - `TypeScriptJsExtractor` unwraps top-level JavaScript IIFE wrappers (`(() => { ... })()` and `(function() { ... })()`) so inner declarations contribute real functions and McCabe CC instead of fake `CC 0`.
3. **Cyclomatic Complexity Semantics**:
   - McCabe cyclomatic complexity equals `1 + branches` per callable.
   - Module `complexity_sum` equals the sum of all functions and methods; `complexity_max` equals their maximum.
   - `None` / `N/A` is emitted strictly when a module contains zero callables.
   - One canonical calculation feeds labels, tooltips, ARIA titles, Inspector details, and exports.
4. **Three-Scope Symbol Count Reconciliation (`ATLAS-A15`)**:
   - Three distinct scopes are explicitly labeled and reconciled across the UI and payload:
     1. **Snapshot callables/types** (e.g. `370` in audited ATL data): `classes + methods + functions + type_aliases` in the currently selected commit snapshot. Header displays `<N> snapshot sym`.
     2. **Active branch lineage** (e.g. `~606`, specifically `602 active / 4 removed` on `main`, previously obscured as `496` when capped at 500 rows): unique tracked entities including `class`, `method`, `function`, `field`, and `constant` along active branch history. Silent 500-row cap discrepancies are eliminated by displaying exact counts (`<active> active · <removed> removed · <shown>/<total> shown` when paginated/capped).
     3. **All-branches lineage** (e.g. `628` in audited ATL data): unique tracked entities across all repository branches combined (`Object.keys(lineageMap).length`).
5. **Diff Semantics (`ATLAS-P0-02`)**:
   - Diff mode uses a single Base A to Target B commit/branch picker pair with a swap button (`⇄`), comparing symbol and module snapshots between Base and Target.
   - Zero-delta comparisons display `"Identical snapshots (Base and Target have the same tree)"`.
   - A clickable side or drawer change list enumerates changes and reconciles 1:1 with the header badge count.
6. **ADR/SPEC Reader (`ATLAS-P0-03`)**:
   - `atlas_data.json` includes `documents: dict[str, {id, path, title, status, date, body}]` populated during synthesis via `source_lookup` at the latest commit and refreshed per commit when present.
   - Clicking any ADR or SPEC in Search, commit summary pills, or Lens opens a dedicated, sanitized reader drawer or panel inside the Inspector displaying rendered content, linked modules, contexts, and commits, plus a Back button restoring the previous projection, lens, and selection.
7. **Cached Snapshot Age Badge (Checkpoint 15a)**:
   - Alongside project status, the UI displays `"Cached <YYYY-MM-DD HH:MM> · <short_sha>"` so cached re-entry always declares snapshot age and commit SHA immediately.
8. **UI State Coherence, Navigation Overflow, Accessibility, and Human Dates (`ATLAS-P0-04`, `ATLAS-P0-05`, `ATLAS-P0-07`, `ATLAS-P1-02` partial)**:
   - Human-readable dates formatted from `iso_date` (never raw Unix epoch `file_ts`).
   - `.axis-bar` never clips or horizontally overflows tabs at `1024px+`; lens controls wrap cleanly onto a dedicated contextual row.
   - Per-view and per-zoom viewport memory (`zoomByView`).
   - Blast Radius bound to `(entityId, zoomLevel)`, cleared or explicitly updated on zoom or scope change.
   - Inspector collapse triggers `cyInstance.resize()` followed by `fit()`.
   - Selection preserved across tabs if the entity exists, else displays a contextual notice.
   - High-contrast active Blast Radius button (`>= 4.5:1`), visible `:focus-visible` outlines, and `>= 24x24px` interactive targets.

### Confirmed Lead Architect Product Decisions

1. **Canonical Data Truth First**: Prioritize exact, non-fabricated metrics over visual density.
2. **Explicit Empty, Identical, and Hidden States**: Always disclose unavailable churn, identical snapshots, missing entities, cached snapshot age, and hidden asset/generated counts.
3. **English UI Language**: All cockpit labels, tooltips, empty states, ARIA titles, and documentation remain strictly in English.
4. **Preserve Technical Domain Vocabulary with Glossary**: Keep `projection`, `lens`, `scope`, and `Z-level` as canonical navigation terms backed by glossary definitions.
5. **Repository-Declared Architecture Rules**: Read boundary rules from `[tool.importlinter]` or `.atl-rules.json` in the target repository rather than hardcoding ATL-specific layers.
6. **Configurable Editor URI Template**: Support a configurable, validated editor URI template (default `vscode://file/{path}:{line}`) for jump-to-source links.

### Wave Scope and Downstream Roadmap Alignment

This ADR governs **Wave 15** across three checkpoints: **15a** (Semantics, Churn, Human Dates & Cached Snapshot Age Badge), **15b** (Sanitized ADR/SPEC Reader & Unified Diff), and **15c** (View State Coherence, IIFE CC Unwrapping, Asset Toggle Disclosure & 3-Scope Symbol Reconciliation). Downstream waves remain cleanly decoupled:

- **Wave 16**: Identity, Chrome, Inspector refinement, Legends, and Progress feedback.
- **Wave 17**: Blueprint, Blast Radius list, Treemap, and DSM with cycle analysis.
- **Wave 18**: Forest, Analytics, Lenses, Search, Repertoire + Add Repo validation, Exports with visible PNG legend and identity, and Rebuild + Play.
- **Wave 19**: Architecture rules, P2-05 coverage, Source/Editor links, URL hash state vs `localStorage` saved views, Commits view, and Help `?`.

## Alternatives Considered

### Alternative A: First-Parent-Only Churn Spine or Summed Parent `mod_churn` Dicts
- **Pros:** Simpler traversal using integer dicts only.
- **Cons:** First-parent-only hides feature branch commits; summing parent `mod_churn` dicts double counts every commit reachable from both `parent[0]` and `parent[1]` after the merge base.
- **Why rejected:** SHA-set union via `CumulativeState.merge_from(parent_states)` combined with `--cc` on merges counts every reachable ancestor commit touching an entity exactly once.

### Alternative B: Delete Generated and Asset Files Before Snapshot Creation
- **Pros:** Smaller `atlas_data.json` payload with zero toggle UI.
- **Cons:** Hides core product web assets such as `atlas.js` (`3,121 LOC`) and prevents opt-in auditing.
- **Why rejected:** Tagging `is_generated` / `asset_kind` and displaying exact hidden count/LOC beside the toggle preserves transparency and complete snapshot fidelity.

### Alternative C: Render ADR/SPEC Markdown via `innerHTML` or Live HTTP Fetch
- **Pros:** Less DOM builder code or smaller JSON payload.
- **Cons:** `innerHTML` creates XSS exposure from untrusted repositories; live HTTP breaks offline `atlas.html` bundles and ephemeral bare clones (`ADR-0009`).
- **Why rejected:** Embedded `documents` rendered via pure safe DOM node construction (`createTextNode` + strict link allowlist) stays both offline-safe and XSS-resistant.

### Alternative D: Hardcode ATL Layer Rules and `vscode://` Links
- **Pros:** Zero configuration parsing.
- **Cons:** Fails on non-Hexagonal polyglot repositories and non-VS Code editors.
- **Why rejected:** Reading `[tool.importlinter]` / `.atl-rules.json` and validating configurable editor URI templates keeps ATL portable and safe.

## Consequences

### Positive
- Merge-heavy repositories and file renames preserve continuous, exact churn across all reachable ancestors with zero double counting.
- All three symbol counts (snapshot, active branch lineage, all-branches lineage) reconcile transparently without silent row-cap discrepancies.
- Users inspect core web assets, JavaScript IIFE complexity, diffs, cached snapshot age, and ADR/SPEC documents safely offline.
- Responsive `1024px+` layout, keyboard focus, contrast, and view-scoped viewport/selection coherence eliminate stale UI state.

### Negative
- Tracking per-entity `set[str]` commit SHAs in `CumulativeState` increases synthesis-time memory relative to bare integer counters.
- Embedding `documents` text increases `atlas_data.json` size proportionally to ADR/SPEC markdown volume.

### Neutral
- Existing consumers reading `FileChange.previous_path` (default `None`), `ModuleSnapshot.is_generated` (default `False`), or integer `mod_churn` / `ctx_churn` / `cls_churn` remain backward-compatible.

---

## Domain Model & Data Classification

- **Published Language Additions (Backward-Compatible)**:
  - `FileChange.previous_path: str | None = None` in `atl.contracts.git_types`.
  - `ModuleSnapshot.is_generated: bool = False` (plus optional `asset_kind`) in `atl.contracts.ast_types`.
  - Payload `documents`: `dict[str, dict[str, str]]` keyed by document ID with `{id, path, title, status, date, body}`.
- **Merge-Aware `CumulativeState` Invariant**:
  - Stores `mod_touch_shas: dict[str, set[str]]`, `ctx_touch_shas: dict[str, set[str]]`, `cls_touch_shas: dict[tuple[str, str], set[str]]` alongside derived read-compatible integer dicts `mod_churn`, `ctx_churn`, `cls_churn` (`len(shas)`).
  - `CumulativeState.merge_from(parent_states)` computes exact set union across all parents (`mod_touch_shas`, `ctx_touch_shas`, `cls_touch_shas`, `mod_refs`, `ctx_refs`, `path_to_context`).
  - Sibling branches remain strictly isolated: mutating a child state never mutates any parent state.
- **Derived Data Classification**: All churn sets, `is_generated` flags, complexity rollups, diff lists, and embedded ADR/SPEC `documents` records remain deterministic, rebuildable derived data. No new persistent System of Record is introduced.

## Resilience, SRE & Capacity

- **Graceful Unavailable States**: `max_churn == 0` payloads degrade explicitly to an informational unavailable state explaining cause and next action.
- **Payload Size Bounding**: `documents` ingestion covers only recognized ADR/SPEC markdown files via `source_lookup`.
- **Responsive Viewport & Accessibility Baseline**: `.axis-bar` avoids horizontal clipping and overflow at `>= 1024px`. Active Blast Radius contrast meets `>= 4.5:1`, `:focus-visible` outlines remain visible, and interactive targets measure `>= 24x24px`.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and offline HTML synthesis).

## Threat Modeling & Security

- **ADR/SPEC Markdown Sanitization**: Reader rendering uses pure safe DOM construction (`document.createTextNode`, explicit element creation) with zero `innerHTML` and zero raw HTML passthrough. Hyperlink `href` values allow only `http:`, `https:`, and relative paths, rejecting `javascript:`, `data:`, and other executable schemes.
- **Editor URI Validation**: Editor URI templates validate the scheme against an explicit allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) or safe custom URI, sanitize repository-relative POSIX paths (rejecting `..`, `\x00`, and control characters), and require positive integer line numbers (`>= 1`). No shell commands are executed.
- **Repertoire Remove Semantics**: Removing a project from Project Repertoire deletes only its registry and cache entry. UI copy explicitly states: `"Remove from Atlas list (repository files on disk are never deleted)"`.

## Compliance Gate

- [x] All-reachable-ancestor churn traversal, `--cc` merge handling, `previous_path` rename carry-forward, and `CumulativeState.merge_from` SHA-set union specified
- [x] All three symbol counts (snapshot, active branch lineage, all-branches lineage) reconciled with silent 500-row cap discrepancy eliminated
- [x] All `gates.*` booleans explicitly declared; `ddia`, `sre`, and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Snapshot age badge (`Cached <YYYY-MM-DD HH:MM> · <short_sha>`) and disclosed excluded asset/generated count+LOC specified
- [x] Checkpoints 15a/15b/15c and downstream Waves 16 to 19 aligned with [SPEC-0011](../specs/SPEC-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md), [ADR-0009](./ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md), [ADR-0010](./ADR-0010-multilanguage-tree-sitter-extractors.md)
- Related Specs: [SPEC-0011](../specs/SPEC-0011-data-truth-metrics-semantics-and-ui-state-coherence.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
