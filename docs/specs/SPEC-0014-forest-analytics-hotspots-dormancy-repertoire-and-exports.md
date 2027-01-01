# SPEC-0014: Forest Traceability, Hotspots & Operational Dormancy, Dual-Channel Node Sizing, Repertoire Management, and Self-Contained Exports

**Linked ADR:** [ADR-0014](../adr/ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** atlas_synthesis (with recency/dormancy in `git_history`, API mutations in `presentation`, rendering/exports in `publishing`, and Published Language in `contracts`)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 18** of ATL (Code Atlas), implementing [ADR-0014](../adr/ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md):

- **`B2`**: Merge-aware recency metrics, `recent_churn_20`, `recent_churn_30d`, and deterministic Operational Dormancy categories with visible configurable rules/windows.
- **`A5`**: Blueprint Dual-Channel Node Sizing with independent metric selector, unit/min/max legend, and dashed `.metric-unavailable` state.
- **`ATLAS-C07` & `ATLAS-C08`**: Forest safe `<mark>` highlights, dual direct/visible counts, type chips, sort, separated Project vs External/Builtin calls, navigable callers, and source preview with validated editor link.
- **`ATLAS-C09`, `ATLAS-C10`, `ATLAS-C11`**: Annotated Evolution chart with click-to-commit, Hotspots & Dormancy scatter/quadrant + ranked list + Jump to Blueprint, and sortable paginated Lineage Ledger with human dates alongside SHAs.
- **`ATLAS-C12`..`ATLAS-C17`**: Lens questions/legends/unavailable states, grouped keyboard-nav Search, Project Repertoire (pinned active, full-path disambiguation, last accessed, cache size/state, inline Rename, non-destructive Remove), Add Repo onboarding, SVG & 2x PNG exports embedding Identity Header + Visual Legend Footer, explicit Rebuild/Play/speed/Return-to-latest, and `204 No Content` on `GET /favicon.ico`.

### Exit Criteria
1. Per-requirement evidence table linking each completed ID to code diff and test output.
2. Passing unit, property, contract, API, security, and UI/DOM verification tests.
3. Real Chrome verification at `1280 x 800` covering Forest, Evolution, Hotspots & Dormancy, Lineage Ledger, Search keyboard nav, Project Repertoire, Add Repo, and Export preview.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Merge-Aware Recency & Operational Dormancy (`B2`)**:
  - Every tracked entity payload carries backward-compatible merge-aware fields: `first_seen_sha`, `first_seen_ts`, `first_seen_index`, `last_touch_sha`, `last_touch_ts`, `last_touch_index`, `touch_indices`, `touch_timestamps`, `age_commits`, `age_days`, `commits_since_last_touch`, `days_since_last_touch`, `recent_churn_20`, `recent_churn_30d`.
  - Operational category is deterministically assigned to one of: `declared_frozen`, `hotspot_candidate`, `stable_foundation_candidate`, `risk_dormancy_candidate`, `structural_orphan_candidate`, `active_normal`, `dormant_other`.
  - `structural_orphan_candidate` ALWAYS displays an explicit non-dead-code caveat (e.g., entry point, plugin, reflection, test target, or public API).
  - Rules and thresholds (`minAgeCommits`, dormancy commit/day window, hotspot thresholds) are visibly exposed and configurable in the UI.
  - **New-Module Guard**: If `ageCommits < minAgeCommits`, the module MUST NOT be classified as dormant (`risk_dormancy_candidate`, `stable_foundation_candidate`, `structural_orphan_candidate`, or `dormant_other`).
  - **Honest Unavailable State**: Missing churn or timestamp history renders an explicit unavailable state; missing values are never coerced to `0`.
- **Dual-Channel Node Sizing (`A5`)**:
  - Blueprint exposes an independent size metric selector: `uniform`, `loc`, `complexity_max`, `churn`, `recent_churn`, `symbols`, `fan_in`, `fan_out`, `doc_coverage`, `mapped_tests`.
  - Active size legend displays metric unit, `min`, and `max`.
  - Nodes lacking the active size metric render with dashed `.metric-unavailable` class/styling and never map absent values to zero.
- **Forest & Entity Detail (`ATLAS-C07`, `ATLAS-C08`)**:
  - Search highlights use pure DOM `<mark>` elements (zero `innerHTML`).
  - Forest displays dual direct/visible counts, type filter chips, and sort (`name`, `loc`, `cc`, `churn`).
  - Call graph detail separates **Project** calls from **External/Builtin** calls, provides navigable **Callers**, and renders **Source Preview** with validated editor URI links.
- **Analytics & Lineage (`ATLAS-C09`, `ATLAS-C10`, `ATLAS-C11`)**:
  - Evolution chart renders wave/ADR annotations, titled X/Y axes, and click-to-commit selection.
  - Hotspots & Dormancy view renders scatter/quadrant chart, ranked candidate list, and **Jump to Blueprint** overlay.
  - Lineage Ledger supports sorting, human-readable dates alongside short SHAs, total result count, `active`/`removed`/`renamed` summary counts, pagination, and click-to-symbol navigation.
- **Lenses, Search, Repertoire, Add Repo, Exports, Playback & Favicon (`ATLAS-C12`..`ATLAS-C17`)**:
  - Every Lens declares its question, legend, and unavailable state (`ATLAS-C12`).
  - Global Search groups matches by entity type with counts, safe `<mark>` highlights, and full keyboard nav: `ArrowUp`, `ArrowDown`, `Home`, `End`, `Enter`, `Esc` (`ATLAS-C13`).
  - Project Repertoire pins the active card, disambiguates duplicate names by full path, displays last accessed, cache size, and cache state explanation, and supports inline Rename (`POST /api/projects/<slug>/rename`) and non-destructive Remove (`POST /api/projects/<slug>/remove`) that never deletes user git repository files (`ATLAS-C14`).
  - Add Repo displays local/remote examples, live validation, and clone/cache/auth explanation (`ATLAS-C15`).
  - Export provides a preview plus SVG and 2x PNG download embedding both visible **Identity Header** and **Visual Legend Footer** inside the exported image (`ATLAS-C16`).
  - Toolbar/Timeline displays explicit **Rebuild** and **Play** labels, speed selector, and **Return-to-latest** button (`ATLAS-C17`).
  - `GET /favicon.ico` returns HTTP `204 No Content`.
- **Error Algebra**:
  - Invalid slug or nonexistent project on `POST /api/projects/<slug>/rename` or `POST /api/projects/<slug>/remove` returns structured `400`/`404` JSON error without touching disk outside Project Cache Store.
  - Empty, oversized, or control-character display names on `rename` return `400` JSON error.
  - Missing churn/timestamp data produces explicit `unavailable` status markers in UI payloads, never uncaught exceptions.
- **Property Invariants**:
  - **Idempotence & Determinism**: Re-running recency and dormancy classification on the same snapshot and rule config produces identical categories, counts, and rankings.
  - **Merge Monotonicity**: For any merge commit, `first_seen_index` is `<=` every parent's `first_seen_index`, `last_touch_index` is `>=` every parent's `last_touch_index`, and `touch_indices` equals the sorted set union across parents (plus the merge commit if it modified the entity).
  - **New-Module Non-Dormancy**: For all modules with `age_commits < min_age_commits`, `category not in {"risk_dormancy_candidate", "stable_foundation_candidate", "structural_orphan_candidate", "dormant_other"}`.
  - **Recent Churn Window Bounds**: `0 <= recent_churn_20 <= min(20, churn)` and `0 <= recent_churn_30d <= churn`.
  - **Non-Destructive Remove**: After `POST /api/projects/<slug>/remove`, the user's original git repository directory still exists intact on disk.
  - **Export Completeness**: Every exported SVG string contains both Identity Header text and Visual Legend Footer text; every exported 2x PNG has pixel dimensions `>=` base viewport scaled by `2x` including header and footer bands.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable on repositories with merges, renames, shallow/missing churn, newly added modules, duplicate repo folder names, empty searches, and large symbol lineages.
  - [x] Every postcondition fails on a defective implementation (new module marked dormant, missing metric mapped to `0`, `innerHTML` used for `<mark>`, external/builtin calls mixed with project calls, Lineage Ledger missing human dates/pagination, Search missing `Home`/`End`/`Esc`, Remove deleting user repo files, export omitting header or footer, `GET /favicon.ico` returning `404`).
  - [x] Zero dead or unreachable acceptance IDs across `B2`, `A5`, and `ATLAS-C07`..`ATLAS-C17`.

## 3. Verification Strategy

- **Unit & Property Tests (`git_history`, `atlas_synthesis`)**:
  - Merge-aware `first_seen_*`, `last_touch_*`, `touch_indices`, `touch_timestamps`, `age_commits`, `age_days`, `commits_since_last_touch`, `days_since_last_touch`, `recent_churn_20`, `recent_churn_30d` across root commits, linear commits, renames, and branch merges.
  - All 7 operational categories, configurable rule thresholds, `ageCommits < minAgeCommits` new-module guard, `structural_orphan_candidate` caveat presence, and honest unavailable state when churn is absent.
- **API & Security Tests (`presentation`)**:
  - `POST /api/projects/<slug>/rename` success, validation failure (`400`), and missing slug (`404`).
  - `POST /api/projects/<slug>/remove` removes registry/cache entry while preserving user git repo directory intact; rejects path traversal slugs.
  - `GET /favicon.ico` returns `204 No Content`.
- **UI / DOM & Export Tests (`publishing`)**:
  - Dual-channel node sizing selector, all 10 metric keys, unit/min/max legend, dashed `.metric-unavailable` class when absent.
  - Forest `<mark>` safe highlights (zero `innerHTML`), dual direct/visible counts, type filter chips, sort, separated Project vs External/Builtin calls, navigable callers, source preview + validated editor link.
  - Evolution annotations/axes/click-to-commit; Hotspots scatter/quadrant + ranked list + Jump to Blueprint; Lineage Ledger sort, human dates + SHAs, result count, active/removed/renamed summary, pagination, click-to-symbol.
  - Lens questions/legends/unavailable states; grouped Search keyboard navigation (`ArrowUp`/`ArrowDown`/`Home`/`End`/`Enter`/`Esc`); Repertoire pinned active card + full-path disambiguation + cache state/size/last accessed; Add Repo examples + live validation + clone/cache/auth explanation; Export preview + SVG & 2x PNG embedding Identity Header and Visual Legend Footer; explicit Rebuild/Play labels, speed selector, Return-to-latest button.
- **Real Chrome Verification**:
  - Verify rendered layouts and interactive flows at `1280 x 800` across Forest, Evolution, Hotspots & Dormancy, Lineage Ledger, Search overlay, Project Repertoire, Add Repo modal, and Export preview.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `B2` | Merge-aware recency fields, `recent_churn_20`, `recent_churn_30d`, 7 operational categories, visible configurable rules/windows, non-dead-code orphan caveat, honest unavailable state, `ageCommits < minAgeCommits` never dormant | `git_history` + `atlas_synthesis` + `publishing` |
| `A5` | Blueprint independent size metric selector (`uniform`, `loc`, `complexity_max`, `churn`, `recent_churn`, `symbols`, `fan_in`, `fan_out`, `doc_coverage`, `mapped_tests`), unit/min/max legend, dashed `.metric-unavailable` | `publishing` UI |
| `ATLAS-C07` | Forest safe `<mark>` highlights (pure DOM, zero `innerHTML`), dual direct/visible counts, type filter chips, sort (`name`/`loc`/`cc`/`churn`) | `publishing` UI |
| `ATLAS-C08` | Separated Project vs External/Builtin calls, navigable callers, source preview & validated editor link | `publishing` UI |
| `ATLAS-C09` | Evolution chart wave/ADR annotations, titled axes, click-to-commit | `publishing` UI |
| `ATLAS-C10` | Hotspots & Dormancy scatter/quadrant + ranked candidate list + Jump to Blueprint overlay | `publishing` UI |
| `ATLAS-C11` | Sortable Lineage Ledger with human dates alongside SHAs, result counts, active/removed/renamed summary, pagination, click-to-symbol navigation | `publishing` UI |
| `ATLAS-C12` | Explicit Lens questions, legends, and unavailable states | `publishing` UI |
| `ATLAS-C13` | Grouped Search with counts, safe `<mark>` highlights, full keyboard nav (`ArrowUp`/`ArrowDown`/`Home`/`End`/`Enter`/`Esc`) | `publishing` UI |
| `ATLAS-C14` | Project Repertoire pinned active card, full-path duplicate disambiguation, last accessed, cache size, cache state explanation, inline Rename (`POST /api/projects/<slug>/rename`) & non-destructive Remove (`POST /api/projects/<slug>/remove`) | `presentation` + `publishing` |
| `ATLAS-C15` | Add Repo examples, live validation, clone/cache/auth explanation | `publishing` UI |
| `ATLAS-C16` | Export preview + SVG & 2x PNG embedding visible Identity Header AND Visual Legend Footer directly inside exported image | `publishing` UI |
| `ATLAS-C17` | Explicit Rebuild & Play labels, speed selector, Return-to-latest button; `GET /favicon.ico` returns `204 No Content` | `presentation` + `publishing` |

### Detailed Core Scenarios (Given-When-Then)

#### `B2`: New Module Never Classified Dormant
- **Given**: Module `fresh.py` has `age_commits = 2`, `fan_in = 0`, `recent_churn_20 = 2`, and `min_age_commits = 10`.
- **When**: Operational dormancy classifier executes.
- **Then**: `fresh.py` is classified as `active_normal` (never `dormant_other`, `structural_orphan_candidate`, `stable_foundation_candidate`, or `risk_dormancy_candidate`).

#### `B2`: Unavailable Churn Renders Honestly
- **Given**: A snapshot generated without churn/history data.
- **When**: User opens Hotspots & Dormancy.
- **Then**: View displays explicit unavailable state explaining missing churn/timestamp history instead of rendering `0` churn or dormant candidates.

#### `A5`: Absent Node Size Metric
- **Given**: Blueprint size metric is set to `doc_coverage` and module `x` has no `doc_coverage` measurement.
- **When**: Blueprint renders.
- **Then**: Size legend displays unit/min/max over available modules, and node `x` carries dashed `.metric-unavailable` styling rather than size `0`.

#### `ATLAS-C14`: Non-Destructive Project Remove
- **Given**: Registered local project `demo` pointing to `/path/to/demo` with cache at `~/.cache/atl/projects/demo/`.
- **When**: Client sends `POST /api/projects/demo/remove`.
- **Then**: Registry entry and cache directory are deleted, response succeeds, and `/path/to/demo` remains completely untouched on disk.

#### `ATLAS-C16`: Self-Contained SVG & 2x PNG Export
- **Given**: Blueprint is open on ATL (`Self-view`) with Lens `Complexity` and Size `LOC`.
- **When**: User triggers SVG and 2x PNG exports.
- **Then**: Both exported files contain the embedded Identity Header (tool, repo, commit, language, Self-view) and Visual Legend Footer (Lens, size metric, swatches/scales).

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `age_commits < min_age_commits` | New module | Never classified as dormant |
| `recent_churn_20` | Repository with `< 20` commits | Count bounded to `[0, total_commits]` and `<= churn` |
| `recent_churn_30d` | Missing timestamps | Marked unavailable, never coerced to `0` |
| Node size metric absent | Any of the 10 size metrics | Dashed `.metric-unavailable` styling, excluded from min/max |
| `POST /api/projects/<slug>/rename` | Empty / control chars / oversized name | Rejected with `400` JSON error |
| `POST /api/projects/<slug>/remove` | Path traversal / invalid slug | Rejected with `400` JSON error; zero files outside cache touched |
| `GET /favicon.ico` | Browser favicon request | HTTP `204 No Content` |

## 6. Resilience & Failure Mode Scenarios

- **Shallow Git Clone**: Missing commit history/timestamps yield honest unavailable states in Hotspots & Dormancy and Evolution without crashing.
- **Large Symbol Lineage**: Pagination bounds DOM nodes in Lineage Ledger while preserving exact total and status counts.
- **Duplicate Project Folder Names**: Full path disambiguation differentiates entries cleanly in Project Repertoire.
- **Zero Search Results**: Displays explicit zero-match group summary and keeps `Esc` dismissal responsive.

## 7. Regression Anchors

- Wave 17 `B1` structured docstrings, `A4` `ImportEvidence`, `A3` Tarjan SCC cycles, `B5` always-visible Timeline, `B6` Scope Breadcrumb, `B7` click/union Blast Radius, `ATLAS-C04` Treemap, and `ATLAS-C05`/`ATLAS-C06` DSM remain intact.
- Existing editor URI allowlist validation continues to protect all `file:line` source preview links.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry added; all analytics and exports execute locally in-process/in-browser.
- **Security**: Zero `innerHTML` across Forest, Search, Lineage, Repertoire, and Exports; strict slug and display-name validation on API mutations; non-destructive Remove confined to Project Cache Store.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 18.
