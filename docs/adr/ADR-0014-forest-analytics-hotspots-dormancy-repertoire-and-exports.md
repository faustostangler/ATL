---
id: ADR-0014
title: "Forest Traceability, Hotspots & Operational Dormancy, Dual-Channel Node Sizing, Repertoire Management, and Self-Contained Exports"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends merge-aware CumulativeState and synthesized snapshot payloads with backward-compatible recency, dormancy, and recent_churn fields
  cross_context: false # existing bounded context boundaries hold; contracts carries Published Language DTO extensions consumed by git_history, atlas_synthesis, publishing, and presentation
  sre: true            # deterministic O(N) dormancy classification, bounded client-side pagination on Lineage Ledger, and explicit 204 No Content favicon handling
  tmac: true           # pure safe DOM rendering (zero innerHTML) for <mark> highlights, source preview, export header/footer, and repertoire rename; validated editor URI links; non-destructive project removal
  formal: false        # deterministic single-process temporal aggregation, quadrant categorization, and client-side canvas/SVG export without distributed consensus
  llm: false           # zero LLM inference; strictly enforces the Deterministic Collection Principle across Git timestamps, commit indices, AST metrics, and cache metadata
supersedes: []
related:
  - ADR-0006
  - ADR-0008
  - ADR-0009
  - ADR-0010
  - ADR-0011
  - ADR-0012
  - ADR-0013
pre_yadr_minutes: []
---

# ADR-0014: Forest Traceability, Hotspots & Operational Dormancy, Dual-Channel Node Sizing, Repertoire Management, and Self-Contained Exports

## Context

After Wave 17 ([ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)) delivered structured context docstrings (`B1`), line-exact `ImportEvidence` (`A4`), Tarjan SCC cycle detection (`A3`), always-visible Timeline (`B5`), functional Scope Breadcrumb (`B6`), widescreen Blueprint grouped by context (`B3`/`ATLAS-C02`), click-to-lock and union Blast Radius (`B7`), nested dual-encoded Treemap (`ATLAS-C04`), and inspectable cycle-aware grouped DSM (`ATLAS-C05`/`ATLAS-C06`), ATL's remaining analytical, navigation, repertoire, and export surfaces still showed key gaps:

1. **No Recency or Operational Dormancy Model (`B2`)**: Cumulative churn counts total historical touches without distinguishing active hotspots from long-untouched modules, stable foundations, risky dormant hubs, or newly created modules.
2. **Single-Channel Blueprint Node Sizing (`A5`)**: Blueprint Graph could not independently map node size to code/coupling/history metrics while preserving honest unavailable states when a metric is absent.
3. **Forest Search & Detail Gaps (`ATLAS-C07`, `ATLAS-C08`)**: Forest tree lacked safe `<mark>` match highlights, dual direct/visible counts, type filter chips, metric sort, separated Project vs External/Builtin calls, navigable callers, and inline source preview with validated editor links.
4. **Thin Analytics & Lineage Views (`ATLAS-C09`, `ATLAS-C10`, `ATLAS-C11`)**: Evolution lacked wave/ADR annotations, titled axes, and click-to-commit; Hotspots lacked a scatter/quadrant dormancy map with Blueprint jump overlay; Lineage Ledger lacked sortable columns, human dates alongside SHAs, result counts, status summary, pagination, and click-to-symbol navigation.
5. **Incomplete Lens, Search, Repertoire, Add Repo, Export & Playback Ergonomics (`ATLAS-C12`..`ATLAS-C17`)**: Lens controls needed explicit questions/legends/unavailable states; global Search needed grouping, counts, `<mark>` highlights, and full keyboard navigation; Project Repertoire lacked pinned active card, full-path duplicate disambiguation, last accessed, cache size, inline Rename, and non-destructive Remove; Add Repo lacked examples, live validation, and clone/cache/auth explanation; SVG/2x PNG exports omitted embedded Identity Header and Visual Legend Footer; Rebuild/Play lacked explicit labels, speed selector, and Return-to-latest control; and `GET /favicon.ico` produced noisy 404 logs.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will extend merge-aware history aggregation with deterministic recency and operational dormancy metrics (`B2`), add independent Dual-Channel Node Sizing to Blueprint (`A5`), deepen Forest (`ATLAS-C07`..`ATLAS-C08`) and Analytics/Lineage (`ATLAS-C09`..`ATLAS-C11`), complete Lens, Search, Project Repertoire, Add Repo, self-contained SVG/2x PNG Exports, and Rebuild/Playback ergonomics (`ATLAS-C12`..`ATLAS-C17`), and return `204 No Content` on `GET /favicon.ico` across Wave 18."

### 1. Merge-Aware Recency & Operational Dormancy (`B2`)

- Extend merge-aware `CumulativeState` and synthesized per-entity (module/context/class) history records with deterministic fields:
  - `first_seen_sha`, `first_seen_ts`, `first_seen_index`
  - `last_touch_sha`, `last_touch_ts`, `last_touch_index`
  - `touch_indices`, `touch_timestamps`
  - `age_commits`, `age_days`
  - `commits_since_last_touch`, `days_since_last_touch`
  - `recent_churn_20` (distinct touching commits inside the last 20 commits ending at the selected snapshot)
  - `recent_churn_30d` (distinct touching commits inside the last 30 days ending at the selected commit timestamp)
- Preserve exact merge-aware union semantics (`CumulativeState.merge_from`) across parent branches and carry forward `previous_path` renames without double counting.
- Classify modules deterministically into one of seven operational categories using visible, configurable rules and windows (never hidden magic numbers):
  - `declared_frozen`: explicitly declared frozen via repository metadata/config.
  - `hotspot_candidate`: high complexity/coupling combined with high recent churn.
  - `stable_foundation_candidate`: high fan-in (widely depended upon), low recent churn, mature age (`age_commits >= min_age_commits`), and low defect/complexity risk or stable history.
  - `risk_dormancy_candidate`: high complexity or high fan-in with prolonged inactivity (`commits_since_last_touch` / `days_since_last_touch` exceeding dormant threshold) and mature age.
  - `structural_orphan_candidate`: zero internal fan-in and dormant, ALWAYS displayed with explicit non-dead-code caveat (may be CLI entry point, plugin, test harness, reflection target, or public API).
  - `active_normal`: active non-hotspot module touched within the active window or below minimum dormancy age.
  - `dormant_other`: mature untouched module not matching specialized foundation, risk, or orphan rules.
- **New-Module Guard Invariant**: Modules with `ageCommits < minAgeCommits` are NEVER classified as dormant (`risk_dormancy_candidate`, `stable_foundation_candidate`, `structural_orphan_candidate`, or `dormant_other`).
- **Honest Unavailable State**: When churn or timestamp history is unavailable (e.g., shallow clone or missing metric payload), render an explicit unavailable state rather than coercing missing values to `0` or labeling modules dormant.

### 2. Blueprint Dual-Channel Node Sizing (`A5`)

- Add an independent size metric selector to Blueprint Graph supporting:
  - `uniform`, `loc`, `complexity_max`, `churn`, `recent_churn`, `symbols`, `fan_in`, `fan_out`, `doc_coverage`, `mapped_tests`.
- Pair the active size metric with an explicit legend showing active unit, `min`, and `max` values (separately from the active color Lens).
- When the selected metric is absent for a node, render the node with a dashed `.metric-unavailable` visual state and keep its value distinctly unavailable (never mapped to zero).

### 3. Forest Navigation & Entity Detail (`ATLAS-C07`, `ATLAS-C08`)

- Upgrade Forest tree filtering (`ATLAS-C07`) with:
  - Safe `<mark>` match highlights constructed via pure DOM APIs (`createElement`/`createTextNode`, zero `innerHTML`).
  - Dual direct/visible node counts per branch/filter.
  - Type filter chips (`context`, `module`, `class`, `function`, `method`, etc.).
  - Sort selector (`name`, `loc`, `cc`, `churn`).
- Upgrade Forest / Inspector Entity Detail (`ATLAS-C08`) with:
  - Separated **Project** calls vs **External/Builtin** calls.
  - Navigable **Callers** list linking directly to caller symbols.
  - Inline **Source Preview** with exact line context and validated editor URI link reusing the Wave 15/16 scheme allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) and strict path/line validation.

### 4. Analytics & Lineage Ledger (`ATLAS-C09`, `ATLAS-C10`, `ATLAS-C11`)

- **Evolution Chart (`ATLAS-C09`)**: Overlay deterministic wave/ADR annotations derived from commit refs/docs, display titled X and Y axes with units, and support click-to-commit navigation selecting that snapshot on the Timeline.
- **Hotspots & Dormancy View (`ATLAS-C10`)**: Render an interactive scatter/quadrant chart plotting churn/recent churn against complexity/recency, a ranked candidate list filterable by operational category with visible rules/windows and honest unavailable state, and a **Jump to Blueprint** overlay applying the filtered candidates directly onto the graph.
- **Lineage Ledger (`ATLAS-C11`)**: Render a sortable table showing human-readable dates alongside short SHAs, total result counts, `active` / `removed` / `renamed` summary counts, deterministic pagination, and click-to-symbol navigation.

### 5. Lens Honesty, Search Keyboard Nav, Project Repertoire, Add Repo, Self-Contained Exports & Playback (`ATLAS-C12`..`ATLAS-C17`)

- **Lenses (`ATLAS-C12`)**: Every Lens displays the explicit architectural question it answers, its Universal Legend, and honest unavailable states when backing data is missing.
- **Global Search (`ATLAS-C13`)**: Group results by entity type with per-group counts, safe `<mark>` highlights, and full keyboard navigation (`ArrowUp`, `ArrowDown`, `Home`, `End`, `Enter`, `Esc`).
- **Project Repertoire (`ATLAS-C14`)**: Pin the active project card, disambiguate duplicate repo names via full path, display last accessed timestamp, cache size on disk, and cache state explanation. Support inline **Rename** (`POST /api/projects/<slug>/rename`) and non-destructive **Remove from list** (`POST /api/projects/<slug>/remove`, never deleting user git repository files on disk).
- **Add Repo (`ATLAS-C15`)**: Provide concrete local/remote examples, live input validation feedback, and plain-language clone, cache, and auth explanation.
- **Self-Contained Exports (`ATLAS-C16`)**: Provide an export preview alongside SVG and 2x PNG exporters that embed **both** the visible **Identity Header** (tool, target repository, branch/commit, language, Self-view marker when applicable) **and** the **Visual Legend Footer** (active Lens, size metric, swatches/scales, unavailable indicators) directly inside the exported image bytes.
- **Rebuild & Playback (`ATLAS-C17`)**: Provide explicit **Rebuild** and **Play** labels (not icon-only ambiguity), a playback speed selector, and a **Return-to-latest** button.
- **Workspace Server Favicon**: Respond `204 No Content` on `GET /favicon.ico` to eliminate unnecessary 404 console errors.

## Alternatives Considered

### Alternative A: Classify Dormancy Using Only Total Churn or First-Parent Commits
- **Pros:** Fewer fields in `CumulativeState`.
- **Cons:** Conflates old active hubs with newly abandoned ones, double-counts or misses branch merges, and mislabels brand-new modules as dormant.
- **Why rejected:** Merge-aware `first_seen_*`, `last_touch_*`, `age_commits`, `recent_churn_20`, `recent_churn_30d`, and the `ageCommits < minAgeCommits` guard are required for truthful operational categorization.

### Alternative B: Map Missing Node Size Metrics to Zero in Blueprint
- **Pros:** Simpler numeric scaling logic.
- **Cons:** Visually disguises missing telemetry as tiny/insignificant modules, violating the Deterministic Collection Principle.
- **Why rejected:** Absent metrics must render distinctly with dashed `.metric-unavailable` styling.

### Alternative C: Export Raw Canvas/SVG Viewport Without Header or Legend
- **Pros:** Reuses `cy.png()` / `cy.svg()` directly without compositing.
- **Cons:** Shared screenshots lose target repository, commit SHA, active lens, and size metric meaning as soon as they leave the app.
- **Why rejected:** Embedding Identity Header and Visual Legend Footer inside both SVG and 2x PNG produces self-contained, auditable architectural artifacts.

### Alternative D: Delete Local Repository Directory on Project Remove
- **Pros:** Frees user disk space aggressively.
- **Cons:** Catastrophic data-loss risk for local repositories managed by the user.
- **Why rejected:** Repertoire Remove strictly deletes only Atlas registry/cache metadata and states explicitly that repository files on disk are never deleted.

## Consequences

### Positive
- Developers can immediately distinguish active hotspots, stable foundations, risky dormant hubs, declared-frozen code, and structural orphans (with explicit caveats) using transparent, configurable rules.
- Blueprint Graph encodes two independent dimensions cleanly (Lens color + size metric) without hiding missing metrics.
- Forest, Search, Evolution, Hotspots, and Lineage Ledger reach cohesive analytical and keyboard-navigation depth.
- Project Repertoire supports safe inline Rename and non-destructive Remove alongside clearer Add Repo onboarding.
- Exported SVG and 2x PNG artifacts are self-contained and audit-ready with embedded Identity Header and Visual Legend Footer.

### Negative
- Carrying `touch_indices` and `touch_timestamps` adds memory overhead during synthesis on very long histories, mitigated by integer/epoch compact storage and bounded windowing.
- Workspace server API adds two mutation endpoints (`rename`, `remove`) requiring strict slug/name validation and cache-lock safety.

### Neutral
- All new history and DTO fields carry backward-compatible defaults so existing callers and Wave 17 snapshots continue to load cleanly.

---

## Domain Model & Data Classification

- **Recency & Dormancy Fields (`atl.git_history`, `atl.atlas_synthesis`)**:
  - `first_seen_sha`, `first_seen_ts`, `first_seen_index`
  - `last_touch_sha`, `last_touch_ts`, `last_touch_index`
  - `touch_indices`, `touch_timestamps`
  - `age_commits`, `age_days`
  - `commits_since_last_touch`, `days_since_last_touch`
  - `recent_churn_20`, `recent_churn_30d`
- **Operational Categories**:
  - `declared_frozen | hotspot_candidate | stable_foundation_candidate | risk_dormancy_candidate | structural_orphan_candidate | active_normal | dormant_other`
- **Project Repertoire API (`atl.presentation`)**:
  - `POST /api/projects/<slug>/rename`: updates display name in registry metadata with validation and atomic write; preserves underlying repository path and cache slug.
  - `POST /api/projects/<slug>/remove`: deletes project registry entry and Atlas cache directory only; never touches user git repository files.
  - `GET /favicon.ico`: returns `204 No Content` with empty body.
- **Derived Data Classification**: All recency, dormancy, recent churn, quadrant rankings, lineage ledger views, and exported images are deterministically derived read-only artifacts rebuildable from repository source and Git history.

## Resilience, SRE & Capacity

- **Algorithmic Bounds**: Operational dormancy classification runs in `O(N)` over modules; `recent_churn_20` and `recent_churn_30d` evaluate bounded windows from sorted `touch_indices` / `touch_timestamps`.
- **Lineage Ledger Bounds**: Client-side pagination keeps DOM row count bounded regardless of total repository symbol lineage size.
- **Missing History Degradation**: Shallow clones or missing churn/timestamp payloads degrade cleanly to explicit unavailable states without crashing synthesis or rendering.
- **Favicon Noise Reduction**: Returning `204 No Content` on `GET /favicon.ico` keeps browser dev consoles and server access logs free of spurious 404 entries.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and offline HTML synthesis).

## Threat Modeling & Security

- **Zero `innerHTML`**: Forest `<mark>` highlights, global Search `<mark>` highlights, source previews, Lineage Ledger rows, Hotspots candidate cards, Project Repertoire cards, and export header/footer DOM builders strictly use `document.createElement`, `document.createTextNode`, and `textContent`.
- **Validated Editor URI Links**: Source previews and call sites reuse the Wave 15/16 allowlisted editor schemes and strict repo-relative POSIX path/line validation (zero shell execution).
- **Non-Destructive Repertoire Operations**: `POST /api/projects/<slug>/remove` validates `<slug>` strictly (`^[a-z0-9][a-z0-9_-]{0,63}$`), restricts filesystem cleanup exclusively to `~/.cache/atl/projects/<slug>/` and registry metadata, and never follows symlinks outside the Project Cache Store or deletes user repository files.
- **Rename Validation**: `POST /api/projects/<slug>/rename` rejects empty, oversized, or control-character display names and stores sanitized plain text.
- **Export Safety**: SVG export escapes all text nodes and embeds zero remote scripts or external image fetches.

## Compliance Gate

- [x] `B2` merge-aware recency fields, `recent_churn_20`, `recent_churn_30d`, 7 operational categories, non-dead-code orphan caveat, configurable visible rules/windows, honest unavailable state, and `ageCommits < minAgeCommits` new-module guard specified
- [x] `A5` Dual-Channel Node Sizing metrics (`uniform`, `loc`, `complexity_max`, `churn`, `recent_churn`, `symbols`, `fan_in`, `fan_out`, `doc_coverage`, `mapped_tests`), unit/min/max legend, and dashed `.metric-unavailable` state specified
- [x] `ATLAS-C07` & `ATLAS-C08` Forest `<mark>` safe highlights, dual counts, type chips, sort, separated Project vs External/Builtin calls, navigable callers, and source preview + validated editor link specified
- [x] `ATLAS-C09`, `ATLAS-C10`, `ATLAS-C11` Evolution annotations/axes/click-to-commit, Hotspots scatter/quadrant + ranked list + Jump to Blueprint, and sortable paginated Lineage Ledger with human dates + SHAs + summary + click-to-symbol specified
- [x] `ATLAS-C12`..`ATLAS-C17` Lens honesty, grouped keyboard-nav Search, Project Repertoire pinned/disambiguated/inline rename/non-destructive remove, Add Repo onboarding, SVG & 2x PNG exports with embedded Identity Header and Visual Legend Footer, explicit Rebuild/Play/speed/Return-to-latest, and `204 No Content` on `GET /favicon.ico` specified
- [x] All `gates.*` booleans declared; `ddia`, `sre`, and `tmac` Annex sections completed with zero `N/A` boilerplate
- [x] Aligned with [SPEC-0014](../specs/SPEC-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md), [ADR-0009](./ADR-0009-ephemeral-bare-clone-and-github-api-fallback.md), [ADR-0010](./ADR-0010-multilanguage-tree-sitter-extractors.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md)
- Related Specs: [SPEC-0014](../specs/SPEC-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
