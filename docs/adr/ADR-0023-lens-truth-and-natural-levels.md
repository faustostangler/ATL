---
id: ADR-0023
title: "Lens Truthfulness, Zero-CC Hotspot Guard, Evidence Provenance, and Natural Lens Levels"
status: Accepted
date: 2027-01-02
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language commits[] with additive ref_evidences, config_map scope/settings_classes, and analysis_scope on persistence_map, errors_map, and concurrency_map
  cross_context: true  # atlas_synthesis emits deterministic evidence records, analyzed denominators, definition stubs, and natural-level metadata; publishing renders honest lens semantics and Inspector provenance
  sre: true            # pure stdlib static analysis with bounded excerpts, explicit legacy rebuild notices, and zero runtime/network calls
  tmac: true           # ref_evidences excerpts rendered via pure-DOM textContent (zero innerHTML); config_map secret redaction invariants preserved for settings_classes[]
  formal: false        # deterministic classification rules, mass guards, and additive JSON contracts without distributed consensus protocols
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection from ASTs, docstrings, Git commits, and declared rule files
supersedes: []
related:
  - ADR-0002
  - ADR-0005
  - ADR-0011
  - ADR-0012
  - ADR-0013
  - ADR-0014
  - ADR-0015
  - ADR-0017
  - ADR-0019
  - ADR-0021
  - ADR-0022
pre_yadr_minutes: []
---

# ADR-0023: Lens Truthfulness, Zero-CC Hotspot Guard, Evidence Provenance, and Natural Lens Levels

## Context

Following Wave 26 ([ADR-0022](./ADR-0022-config-content-chrome-and-permanent-inspector.md)), structural chrome separation and the permanent Project Home Inspector are in place. However, auditing the analytical lenses across Cockpit zoom levels revealed eight truthfulness defects where visual styling or labels implied more certainty than the collected static evidence supported:

1. **Architecture Base Lens Ambiguity**: Documentation and UI copy could imply layer inference from module names or imports, while Architecture is actually the structural base lens whose zones come solely from explicit rules.
2. **Diff Lens Unbased Snapshot Coloring**: In Snapshot mode, the Diff lens did not consistently declare whether it compared against `parent[0] <sha>` or a root commit lacking any comparison base, risking colored nodes without a valid baseline.
3. **Zero-CC Hotspot Critical Classification Bug**: Computing or bucketing hotspot severity without a minimum complexity and mass guard allowed files with `max_cc == 0`, low LOC (`loc < 10`), or stubs to be classified as `"Critical"`. The lens label also conflated Hotspots with Dormancy (which belongs in Analytics).
4. **Quality Lens Theatrical Positives**: Quality indicators lacked a single explicit rule declaration, omitted exact denominators, failed to mark stubs and generated files as `"N/A (Stub / Generated)"`, and emitted `"Cohesion 100%"` or `"Stable Healthy"` on empty or insufficient-mass contexts (`< 2 populated modules`).
5. **Hidden ADR / SPEC Reference Provenance**: Reference links lacked deterministic per-entity `ref_evidences` inside the Inspector, turning the `REF` dropdown into the primary discovery surface and giving no rebuild notice when document bodies were absent from legacy caches.
6. **Effects & Purity State Opacity**: Effects views needed visible `EFFECTS_TABLE_VERSION` attribution, all five honest purity states, analyzed denominators, and per-entity evidence directly inside the Inspector.
7. **Invisible Zero-Field Settings Stubs**: `config_map` did not report how many modules or classes were analyzed, which markers were searched, or zero-field `Settings` class stubs (`is_stub: true`, `config_role: "definition_stub"`).
8. **False Z0 Saturation in Fine-Grained Lenses**: Persistence, Errors, and Concurrency have natural granularities finer than a bounded context (Z0). Painting whole Z0 territories solid implied uniform context-wide behavior instead of disclosing aggregated counts, analyzed denominators, and the lens's natural level.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will enforce **lens truthfulness** across every analytical lens in `atlas_synthesis` and `publishing`: treat **Architecture** strictly as the structural base lens with declared-only zones; declare exact **Diff** baselines in Snapshot mode; guard **Hotspots** against zero-CC and low-mass false `"Critical"` labels; declare explicit **Quality** rules, denominators, and insufficient-mass refusals; emit deterministic **`ref_evidences`** shown directly in the Inspector; display **`EFFECTS_TABLE_VERSION`**, five honest purity states, and analyzed denominators; extend **`config_map`** with scope metadata and zero-field **`settings_classes[]`** stubs; and attach **`analysis_scope`** metadata to `persistence_map`, `errors_map`, and `concurrency_map` so Z0 renders aggregated counts with analyzed denominators and **Natural Lens Levels**."

### 1. Architecture Base Lens

- **Architecture** is the structural base lens defining territories, declared layers, and dependencies. All other lenses recolor the same underlying entities without altering structural topology.
- Remove every UI string, legend entry, tooltip, or comment claiming that layer or zone membership is inferred from file names, directory names, or import graphs.
- Zone membership originates strictly from declared `ZonePolicy`, `.atl-rules.json`, or `[tool.importlinter]` declarations. Any path or module without a matching declaration is labeled `"Undeclared"`.

### 2. Diff Lens (Snapshot Mode)

- In Snapshot mode, explicitly declare the comparison baseline inside the lens header, legend, and Inspector:
  - When `parent[0]` exists: display `parent[0] <short_sha>` as the default comparison base.
  - When no parent exists (root commit): display `"No comparison base (root commit)"` and render zero diff-colored nodes (neutral base styling only).

### 3. Hotspots Lens & Zero-CC Guard

- Compute numeric hotspot score deterministically as `score = churn * max_cc`.
- Apply an explicit **Insufficient Mass Guard** before severity classification: when `max_cc == 0` OR `loc < 10` OR `is_stub == true`, classify the entity strictly as `"zero_cc_or_low_mass"`. Such entities are NEVER classified as `"Critical"`.
- Disclose numeric `score`, `churn`, `max_cc`, and the active minimum-mass guard (`max_cc > 0`, `loc >= 10`, `!is_stub`) in both the Inspector and the Universal Legend.
- Rename the lens display label to **`"Hotspots"`**. Operational dormancy analysis remains inside the **Analytics** view with explicit age, last-touch, threshold, and category metadata.

### 4. Quality Lens

- Declare the exact Quality rule visibly in the legend and Inspector:
  - Default static rule: `mapped tests > 0 AND docstring coverage >= 80%`.
  - When a Coverage Artifact is present: cite the coverage artifact rule together with its `source` and `measured_at` date.
- Surface exact denominators (`mapped_tests`, `documented_symbols / total_symbols`, `populated / total files`) beside every Quality percentage or badge.
- Classify stubs and generated files explicitly as `"N/A (Stub / Generated)"`.
- Enforce the **Insufficient Mass Guard** on context-level metrics: refuse to render `"Cohesion 100%"` or `"Stable Healthy"` on empty contexts or contexts with `< 2 populated modules`, displaying an honest insufficient-mass label instead.

### 5. ADR / SPEC Lens & Inspector Provenance

- Emit deterministic `ref_evidences[]` entries linking architectural references (`ADR-NNNN`, `SPEC-NNNN`) to code and commit entities. Each record contains:
  - `entity_kind`
  - `entity_id`
  - `source_kind`: closed domain `"commit_message" | "docstring" | "document_index"`
  - `commit_sha`
  - `file`
  - `line`
  - `excerpt`
- Render matching `ref_evidences` directly inside the Inspector for the selected entity or reference, demoting the `REF` selector to a secondary filter rather than the sole discovery mechanism.
- When an ADR or SPEC document body is unavailable (legacy cache or missing payload body), display an explicit rebuild notice instead of a blank panel.

### 6. Effects & Purity Lens

- Display `EFFECTS_TABLE_VERSION` visibly wherever purity or effect states appear (legend, lens guide, and Inspector).
- Enforce the five honest purity states:
  1. `Declared Pure`
  2. `No Known Effect Collected`
  3. `Has Known Effects`
  4. `Unknown Dynamic`
  5. `Conflict`
- Display **Analyzed Denominators** (analyzed functions/modules over total) and render per-entity effect evidence directly inside the Inspector.

### 7. Configuration Lens & Analyzer

- Extend `commit["config_map"]` with:
  - `analyzed_modules` (`int`)
  - `analyzed_classes` (`int`)
  - `markers_searched` (`list[str]`)
  - `settings_classes` (`list[dict]`): deterministic inventory of discovered configuration/Settings classes, explicitly including zero-field Settings stubs marked with `is_stub: true` and `config_role: "definition_stub"`.
- Zero-field Settings classes remain visible in both the Configuration lens and the Inspector so placeholder configuration definitions are never silently omitted. Existing secret-redaction guarantees continue to apply strictly to every `config_map` record.

### 8. Persistence, Errors, and Concurrency Natural Levels

- Attach a uniform `analysis_scope` object to `commit["persistence_map"]`, `commit["errors_map"]`, and `commit["concurrency_map"]`:
  - `natural_level` (`"Z1"` | `"Z2"` | `"Z3"`, matching the finest accurate structural unit)
  - `analyzed_modules`
  - `total_modules`
  - `analyzed_classes`
  - `analyzed_functions`
  - `markers_searched[]`
- When viewing Persistence, Errors, or Concurrency at Z0 (context level), render aggregated counts alongside the **Analyzed Denominator** and **Natural Lens Level** indicator rather than painting entire context territories solid as if every module shared the same trait.

## Alternatives Considered

### Alternative A: Keep Name-Based Layer Fallbacks With a Warning Badge
- **Pros:** Produces populated layer labels on repositories lacking `.atl-rules.json`.
- **Cons:** Violates Deterministic Collection and blurs declared architecture with speculative heuristics.
- **Why rejected:** Unmatched modules must explicitly show `"Undeclared"`.

### Alternative B: Assign Low Numeric Floor Scores to Zero-CC Files in Hotspots
- **Pros:** Keeps every file on a single continuous severity ramp.
- **Cons:** Allows high-churn empty `__init__.py` or stub modules to trigger false `"Critical"` warnings.
- **Why rejected:** An explicit `"zero_cc_or_low_mass"` classification with `max_cc == 0 || loc < 10 || is_stub` eliminates false critical alarms structurally.

### Alternative C: Omit Zero-Field Settings Stubs From `config_map`
- **Pros:** Keeps `config_map.entries` strictly tied to concrete fields.
- **Cons:** Leaves empty or placeholder `Settings` classes invisible to auditors inspecting configuration coverage.
- **Why rejected:** Emitting `settings_classes[]` with `is_stub: true` and `config_role: "definition_stub"` surfaces definitions honestly without fabricating fields.

## Consequences

### Positive
- Every lens discloses its baseline, rule, denominator, version, and natural granularity directly in the UI.
- Zero-CC, low-LOC, and stub files can never trigger misleading `"Critical"` hotspot labels.
- Empty or single-module contexts stop displaying theatrical `"Cohesion 100%"` or `"Stable Healthy"` badges.
- ADR/SPEC provenance and Effects evidence become directly inspectable per entity.
- Zero-field Settings stubs and Z0 lens aggregation become honest and auditable.

### Negative
- Existing tests asserting legacy `"Hotspots & Dormancy"` lens labels, old hotspot buckets for zero-CC files, or absent `analysis_scope` / `settings_classes` / `ref_evidences` keys require updates in Wave 27.

### Neutral
- All new payload keys (`ref_evidences`, `analysis_scope`, `config_map.settings_classes`, `config_map.analyzed_*`, `config_map.markers_searched`) are additive; legacy caches degrade gracefully with explicit unavailable or rebuild notices.

---

## Domain Model & Data Classification

- **`commit["ref_evidences"]`**: Additive list of deterministic reference provenance records linking `entity_kind` and `entity_id` to `source_kind` (`"commit_message" | "docstring" | "document_index"`), `commit_sha`, `file`, `line`, and bounded `excerpt`.
- **`commit["config_map"]` additions**: `analyzed_modules`, `analyzed_classes`, `markers_searched[]`, and `settings_classes[]` (including `is_stub: true`, `config_role: "definition_stub"`).
- **`analysis_scope`**: Uniform additive object attached to `persistence_map`, `errors_map`, and `concurrency_map` specifying `natural_level`, `analyzed_modules`, `total_modules`, `analyzed_classes`, `analyzed_functions`, and `markers_searched[]`.
- **Derived Data Classification**: Purely static AST, docstring, Git commit metadata, and declared configuration rules; zero runtime telemetry or secret values.

## Resilience, SRE & Capacity

- **Legacy Cache Compatibility**: Missing `analysis_scope`, `settings_classes`, `ref_evidences`, or ADR/SPEC document bodies render explicit unavailable or rebuild notices without throwing exceptions.
- **Zero-Division & Empty-Mass Safety**: All percentage, cohesion, hotspot, and Z0 aggregation paths guard against `0` denominators and `< 2` populated modules.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via untrusted commit message or docstring excerpts in `ref_evidences` | Render every `excerpt`, `file`, and `entity_id` via pure-DOM `textContent` and `createElement`; zero `innerHTML`. |
| Secret leakage inside `config_map.settings_classes[]` | Record only logical class/field metadata, file/line, and stub/role markers; never collect runtime env values or literal secret defaults. |
| False security/quality assurance from inferred labels | Remove name/import layer inference, refuse `"Cohesion 100%"` / `"Stable Healthy"` on insufficient mass, and block `"Critical"` hotspots on zero-CC/low-mass/stub files. |

## Compliance Gate

- [x] Architecture defined strictly as structural base lens with declared-only zones (`"Undeclared"` fallback)
- [x] Diff lens Snapshot mode explicitly declares `parent[0] <sha>` or `"No comparison base (root commit)"` without coloring unbased nodes
- [x] Hotspots formula `score = churn * max_cc`, `"zero_cc_or_low_mass"` guard, numeric disclosures, and `"Hotspots"` label specified
- [x] Quality rule, denominators, `"N/A (Stub / Generated)"`, and `< 2 populated modules` refusal specified
- [x] Deterministic `ref_evidences` schema, Inspector rendering, `REF` secondary filter, and rebuild notice specified
- [x] `EFFECTS_TABLE_VERSION`, 5 honest purity states, analyzed denominators, and entity evidence specified
- [x] `config_map` scope fields and zero-field `settings_classes[]` stubs (`is_stub: true`, `config_role: "definition_stub"`) specified
- [x] `analysis_scope` for Persistence, Errors, and Concurrency plus Z0 aggregation behavior specified
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0023](../specs/SPEC-0023-lens-truth-and-natural-levels.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md), [ADR-0015](./ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md), [ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md), [ADR-0019](./ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md), [ADR-0021](./ADR-0021-horizontal-git-graph-timeline-and-diff-toggle.md), [ADR-0022](./ADR-0022-config-content-chrome-and-permanent-inspector.md)
- Related Specs: [SPEC-0023](../specs/SPEC-0023-lens-truth-and-natural-levels.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
