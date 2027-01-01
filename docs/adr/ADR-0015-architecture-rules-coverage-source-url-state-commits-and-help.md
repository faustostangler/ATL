---
id: ADR-0015
title: "Intended vs Actual Architecture Rules, Coverage Artifacts & Quality States, Source Preview & Navigation History, URL Hash State & Saved Views, Commits List, and Help Dialog"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends synthesized snapshot payloads with backward-compatible rule_evaluation, coverage, and module source_preview records plus versioned URL hash schema v=1
  cross_context: false # existing bounded context boundaries hold; contracts carries Published Language DTO extensions consumed by git_history, code_analysis, atlas_synthesis, publishing, and presentation
  sre: true            # deterministic O(E*R) rule matching, bounded 80-line source_preview payload, client-side navigation history stack cap, and O(C) commit filtering
  tmac: true           # pure safe DOM rendering (zero innerHTML) for source previews, commit lists, help dialog, rule violations, and accessible tables; allowlisted configurable Editor URI template in localStorage with zero shell execution; strict URL hash parameter parsing and sanitization
  formal: false        # deterministic single-process rule evaluation, artifact parsing, client-side state serialization, and DOM rendering without distributed consensus
  llm: false           # zero LLM inference; strictly enforces the Deterministic Collection Principle across rule files, coverage XML/JSON/LCOV artifacts, source headers, Git commits, and URL state
supersedes: []
related:
  - ADR-0006
  - ADR-0008
  - ADR-0010
  - ADR-0011
  - ADR-0012
  - ADR-0013
  - ADR-0014
pre_yadr_minutes: []
---

# ADR-0015: Intended vs Actual Architecture Rules, Coverage Artifacts & Quality States, Source Preview & Navigation History, URL Hash State & Saved Views, Commits List, and Help Dialog

## Context

After Wave 18 ([ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md)) delivered merge-aware recency and operational dormancy (`B2`), Blueprint dual-channel node sizing (`A5`), deeper Forest traceability (`ATLAS-C07`/`ATLAS-C08`), Evolution/Hotspots/Lineage views (`ATLAS-C09`..`ATLAS-C11`), Lens honesty, grouped keyboard-nav Search, Project Repertoire rename/remove, Add Repo onboarding, self-contained exports, and playback ergonomics (`ATLAS-C12`..`ATLAS-C17`), six high-value architectural governance, verification, navigation, and accessibility gaps remained:

1. **No Intended vs Actual Architecture Rule Evaluation (`A2` / `ATLAS-D01`)**: ATL rendered actual dependency edges extracted from ASTs without comparing them against declared architectural contracts (`.atl-rules.json` or `pyproject.toml` Import Linter rules). Undeclared edges risked appearing visually equivalent to compliant edges.
2. **No Structured Test Coverage Artifacts or 5-State Quality Model (`P2-05` / `ATLAS-D05`)**: Quality views lacked deterministic ingestion of standard coverage artifacts (`coverage.xml`, `coverage.json`, `lcov.info`) with provenance (`source`, `measured_at`), and lacked an explicit 5-state classification distinguishing complete modules from missing tests, missing docs, missing both, or non-applicable artifacts.
3. **Incomplete Source Preview, Editor Template Customization & Navigation History (`P2-02` / `ATLAS-D02`)**: Module views lacked a bounded header `source_preview` (first 80 lines), users could not customize their allowlisted Editor URI template persistently in `localStorage`, and rapid cross-view exploration lacked Back/Forward navigation history (`Alt+Left` / `Alt+Right`).
4. **No Shareable Full URL Hash State or Saved Views (`P2-03` / `ATLAS-D03`)**: Cockpit state (projection, lens, Z-level, scope, branch, commit SHA, selection, size metric, attention filter, flags) could not be serialized into a shareable `#v=1&...` URL hash or bookmarked as reusable `localStorage` Saved Views with honest disclosure when restored targets are missing.
5. **No Dedicated Searchable Commits List with Diff Files (`P2-04` / `ATLAS-D04`)**: While Timeline and Evolution exposed snapshots, users lacked a searchable, filterable commit list detailing date, author, message, wave/ADR tags, symbol delta stats, and expandable changed files.
6. **Missing Help Dialog, Shortcut Guide & Accessible Data Tables (`P2-06` / `ATLAS-D06`)**: New and keyboard-first users lacked a native `<dialog>` Help overlay (`?` button or `?` key) consolidating shortcuts and Editor URI settings, and screen-reader/tabular inspection lacked accessible `<details>` data tables accompanying charts and DSM matrices.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add deterministic Intended vs Actual architecture rule evaluation (`A2`/`ATLAS-D01`), structured coverage artifact parsing and 5-state Quality classification (`P2-05`/`ATLAS-D05`), bounded 80-line module source previews with configurable allowlisted Editor URI templates and Back/Forward navigation history (`P2-02`/`ATLAS-D02`), versioned `#v=1&...` URL hash state with disclosure banners and Saved Views (`P2-03`/`ATLAS-D03`), a searchable Commits list with expandable diff files (`P2-04`/`ATLAS-D04`), and a native `<dialog>` Help overlay with accessible `<details>` tables (`P2-06`/`ATLAS-D06`) across Wave 19."

### 1. Intended vs Actual Architecture Rules (`A2` / `ATLAS-D01`)

- Deterministically parse two versioned configuration sources using Python stdlib only (`json` and `tomllib`):
  1. **`.atl-rules.json`**: declarative rules supporting `allowed`, `forbidden`, `expected`, `layers`, and `independence` entries with version metadata, rule name, source/target matchers, and optional rationale.
  2. **`pyproject.toml` (`[[tool.importlinter.contracts]]`)**: parsed via stdlib `tomllib` supporting `forbidden`, `independence`, and `layers` contract types.
- Evaluate actual dependency edges (and declared expected edges) into an exact **5-state classification**:
  - `allowed`: actual edge matches an explicit `allowed` rule or permitted `layers` direction.
  - `forbidden`: actual edge violates a `forbidden`, `independence`, or inverted `layers` rule, carrying rule name, rule source file, and concrete `file:line` `ImportEvidence` records.
  - `expected_present`: declared `expected` dependency exists in actual AST edges.
  - `expected_missing`: declared `expected` dependency has no matching actual AST edge (ghost/missing expected dependency).
  - `undeclared`: actual edge matches zero rules; ALWAYS labeled **`"No rule declared"`** and NEVER displayed or styled as compliant or allowed.
- When neither `.atl-rules.json` nor `[[tool.importlinter.contracts]]` is present (or parsing fails), expose an honest unavailable or parse-error status without inferring architectural intent from module names.

### 2. Test Coverage Artifacts & 5-State Quality Model (`P2-05` / `ATLAS-D05`)

- Deterministically parse structured coverage artifacts when present in the repository or snapshot context:
  - **`coverage.xml`** (Cobertura XML via stdlib `xml.etree.ElementTree`, disabling DTD/entity expansion hazards via safe parsing checks).
  - **`coverage.json`** (coverage.py JSON format).
  - **`lcov.info`** (LCOV line coverage records).
- Attach explicit provenance metadata to every parsed coverage payload: `source` (repository-relative artifact path), `measured_at` (artifact timestamp or ISO string when available), and line/percent coverage mapped to repository-relative POSIX paths.
- Preserve an **honest unavailable state** when no coverage artifact exists or parsing fails (never coercing absent coverage to `0%`).
- Classify every module into an exact **5-state Quality classification**:
  - `complete`: satisfies both test presence/coverage criteria and documentation criteria.
  - `missing_tests`: documented but lacking mapped tests/coverage.
  - `missing_docs`: tested/covered but lacking required docstring/documentation.
  - `missing_both`: lacking both test and documentation criteria.
  - `not_applicable`: generated, vendor, empty/stub, or explicitly excluded module.

### 3. Module Source Preview, Configurable Editor URI & Navigation History (`P2-02` / `ATLAS-D02`)

- Populate a bounded module header **`source_preview`** containing the first **80 lines** of each analyzed module (with exact line numbers, truncation indicator when the file exceeds 80 lines, and UTF-8 safe decoding).
- Support a **configurable Editor URI template** stored in `localStorage` (e.g., `vscode://file/{abs_path}:{line}`, `cursor://file/{abs_path}:{line}`, `zed://file/{abs_path}:{line}`, `pycharm://open?file={abs_path}&line={line}`, `idea://open?file={abs_path}&line={line}`, `subl://open?url=file://{abs_path}&line={line}`).
  - Enforce the strict scheme allowlist (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`), placeholder validation, and zero shell execution.
  - Reject unallowlisted schemes or malformed templates with explicit UI validation feedback and fall back safely to the default allowlisted template.
- Maintain a bounded **Back/Forward navigation history** stack inside the Cockpit (`Alt+Left` for Back, `Alt+Right` for Forward, plus visible Back/Forward controls) recording view/lens/Z-level/scope/selection transitions without duplicating identical consecutive entries or breaking focus inside editable inputs.

### 4. Full URL Hash State & Saved Views (`P2-03` / `ATLAS-D03`)

- Serialize shareable Cockpit state into a deterministic versioned URL hash fragment starting with **`#v=1&...`** encoding:
  - `projection` (active view/panel)
  - `lens`
  - `z` (Z-level)
  - `scope` (selected context/module scope)
  - `branch`
  - `commit` (short or full commit SHA)
  - `selection` (locked/selected entity ID(s))
  - `size` (Blueprint dual-channel size metric)
  - `attention` (active attention/category filter)
  - `flags` (e.g., exclude generated, cycles only, rule filter flags)
- Validate and sanitize every decoded parameter strictly before applying state.
- When any target item referenced by the hash (branch, commit SHA, scope, selection, lens, or size metric) cannot be restored against the loaded repository snapshot, render an explicit **non-blocking disclosure banner** naming the missing item(s) and falling back cleanly to a valid view without crashing.
- Provide a **`localStorage` Saved Views** menu allowing users to save the current state with a plain-text label, apply saved views, delete saved views, and copy the shareable `#v=1&...` link.

### 5. Searchable Commits List, Diff Files & Authorship (`P2-04` / `ATLAS-D04`)

- Add a dedicated **Commits** view displaying a searchable, filterable list of repository commits for the active branch/snapshot scope.
- Each commit entry displays:
  - human-readable date and short SHA
  - author name
  - commit message
  - extracted wave/ADR tags (e.g., `ADR-0014`, `SPEC-0014`, `wave-18`)
  - symbol delta summary counts (added/modified/removed/renamed)
  - expandable list of changed files with change status
- Clicking a commit selects that snapshot on the Timeline without breaking active URL state or navigation history.

### 6. Help Dialog (`?`), Shortcuts & Accessible Data Tables (`P2-06` / `ATLAS-D06`)

- Provide a native HTML **`<dialog>` Help overlay** opened via a visible **`?`** header button or pressing the **`?`** key (ignored when focus is inside text inputs, textareas, or selects).
- Include inside the Help dialog:
  - keyboard shortcuts guide (navigation, Search, Timeline, Back/Forward, Help, Esc)
  - Editor URI template configuration UI bound to the allowlisted `localStorage` validator
- Provide accessible **`<details>` tabular summaries** accompanying non-tabular visual surfaces (charts such as Evolution/Hotspots and the DSM matrix) so keyboard and screen-reader users can inspect exact underlying numbers without relying on canvas or SVG rendering.

## Alternatives Considered

### Alternative A: Treat Undeclared Edges as Compliant / Allowed
- **Pros:** Produces greener rule reports immediately on legacy repos without `.atl-rules.json`.
- **Cons:** Masks architectural blind spots and falsely implies approval where no rule exists.
- **Why rejected:** Violates Deterministic Collection and honest state modeling. Undeclared edges must carry `undeclared` (`"No rule declared"`).

### Alternative B: Parse Coverage Only via Third-Party Packages (`coverage`, `lxml`)
- **Pros:** Convenience helpers for some schemas.
- **Cons:** Adds runtime dependencies and complicates offline/minimal installs.
- **Why rejected:** Stdlib `xml.etree.ElementTree`, `json`, and plain-text LCOV line parsing handle all three formats deterministically with zero added dependencies.

### Alternative C: Embed Full Source Files Instead of Bounded 80-Line Header Previews
- **Pros:** Allows scrolling entire modules offline inside the HTML bundle.
- **Cons:** Inflates synthesized Atlas JSON and offline HTML payloads massively on large repositories.
- **Why rejected:** First 80 lines capture module docstrings, imports, constants, and primary entry declarations while keeping payload growth bounded.

### Alternative D: Store Cockpit Shareable State Only in `localStorage`
- **Pros:** Avoids URL hash encoding logic.
- **Cons:** Prevents sharing exact architectural views across teammates via links.
- **Why rejected:** Combining `#v=1&...` URL hash serialization with `localStorage` Saved Views delivers both shareability and personal bookmarks.

## Consequences

### Positive
- Teams can audit intended vs actual architecture continuously using existing `.atl-rules.json` or `pyproject.toml` Import Linter contracts, with explicit `undeclared` visibility.
- Quality metrics incorporate real coverage artifacts (`coverage.xml`, `coverage.json`, `lcov.info`) with provenance and honest unavailable fallbacks.
- Module exploration feels cohesive with 80-line source previews, customizable Editor URIs, Back/Forward history, shareable `#v=1&...` links, and Saved Views.
- Commits inspection gives direct visibility into authorship, wave/ADR tags, symbol delta stats, and changed files.
- Keyboard-first and assistive-tech users gain a native `<dialog>` Help overlay and accessible `<details>` tabular summaries for charts and DSM.

### Negative
- Carrying 80-line `source_preview` strings per module increases snapshot JSON size modestly compared to Wave 18, mitigated by the strict 80-line cap and UTF-8 safe truncation.
- URL hash decoding must handle partial or stale links gracefully across evolving commits and branches.

### Neutral
- All new payload fields (`rule_evaluation`, `coverage`, `source_preview`) default safely when absent, preserving backward compatibility with Wave 18 snapshots.

---

## Domain Model & Data Classification

- **Architecture Rule Evaluation (`atl.code_analysis`, `atl.atlas_synthesis`)**:
  - Sources: `.atl-rules.json` (`allowed`, `forbidden`, `expected`, `layers`, `independence`), `pyproject.toml` (`[[tool.importlinter.contracts]]` with `forbidden`, `independence`, `layers` via `tomllib`).
  - Edge states: `allowed | forbidden | expected_present | expected_missing | undeclared`.
  - Violation detail: rule name, rule source, concrete `file:line` `ImportEvidence` records.
- **Coverage & Quality (`atl.code_analysis`, `atl.atlas_synthesis`)**:
  - Artifact formats: `coverage.xml`, `coverage.json`, `lcov.info`.
  - Provenance: `source`, `measured_at`.
  - Quality states: `complete | missing_tests | missing_docs | missing_both | not_applicable`.
- **Source Preview (`atl.code_analysis`, `atl.contracts`)**:
  - Bounded first 80 lines per module with truncation flag and line numbers.
- **Client State (`atl.publishing`)**:
  - URL Hash Schema: `#v=1&...` encoding `projection`, `lens`, `z`, `scope`, `branch`, `commit`, `selection`, `size`, `attention`, `flags`.
  - `localStorage` keys: validated Editor URI template and Saved Views collection.
  - Navigation History: bounded in-memory Back/Forward stack (`Alt+Left` / `Alt+Right`).
- **Derived Data Classification**: All rule evaluations, coverage mappings, quality states, source previews, commit lists, and URL/Saved View payloads are deterministically derived or local client preferences.

## Resilience, SRE & Capacity

- **Rule Evaluation Complexity**: Deterministic `O(E * R)` over edges `E` and declared rules `R`, fast for typical repository sizes.
- **Source Preview Payload Bound**: Strictly capped at 80 lines per module to prevent runaway snapshot/HTML growth.
- **Navigation History Bound**: Capped ring/stack prevents unbounded browser memory growth during long sessions.
- **Partial Hash Restoration**: Stale/missing targets in `#v=1&...` produce a non-blocking disclosure banner rather than throwing exceptions or blanking the Cockpit.
- **Missing/Corrupt Artifacts**: Absent or malformed `.atl-rules.json`, `pyproject.toml` contracts, `coverage.xml`, `coverage.json`, or `lcov.info` degrade cleanly to honest unavailable or parse-error statuses.
- **SLO Bucket**: `NO_SLO` (local loopback developer tooling and offline HTML synthesis).

## Threat Modeling & Security

- **Zero `innerHTML`**: Source previews, rule violation details, coverage states, commit lists, Saved Views menus, disclosure banners, Help dialog content, and `<details>` accessible tables strictly use `document.createElement`, `document.createTextNode`, and `textContent`.
- **Allowlisted Editor URI Template**: Only allowlisted schemes (`vscode://`, `vscode-insiders://`, `cursor://`, `zed://`, `idea://`, `pycharm://`, `subl://`) are accepted; `javascript:`, `data:`, `file:`, and unknown schemes are rejected. Zero shell execution.
- **Safe Coverage XML Parsing**: Parse `coverage.xml` safely without resolving external entities or remote DTDs; enforce bounded input sizes.
- **URL Hash & `localStorage` Sanitization**: Treat all `#v=1&...` parameters and `localStorage` entries as untrusted input, validating types, enums, and lengths before applying state.
- **Read-Only Rule & Coverage Ingestion**: Parsing `.atl-rules.json`, `pyproject.toml`, and coverage artifacts uses pure read-only stdlib parsers with zero dynamic code execution (`eval`/`exec`).

## Compliance Gate

- [x] `A2` / `ATLAS-D01` deterministic `.atl-rules.json` + `pyproject.toml` (`[[tool.importlinter.contracts]]` via `tomllib`) parsing and 5-state edge classification (`allowed`, `forbidden`, `expected_present`, `expected_missing`, `undeclared`) specified
- [x] `P2-05` / `ATLAS-D05` deterministic `coverage.xml`, `coverage.json`, `lcov.info` parsing with `source`/`measured_at`, honest unavailable state, and 5-state Quality classification (`complete`, `missing_tests`, `missing_docs`, `missing_both`, `not_applicable`) specified
- [x] `P2-02` / `ATLAS-D02` bounded 80-line `source_preview`, allowlisted configurable Editor URI template (`localStorage`, zero shell), and Back/Forward navigation history (`Alt+Left`/`Alt+Right`) specified
- [x] `P2-03` / `ATLAS-D03` shareable `#v=1&...` URL hash encoding full state, non-blocking disclosure banner on missing restore targets, and `localStorage` Saved Views menu with copyable link specified
- [x] `P2-04` / `ATLAS-D04` searchable/filterable Commits list with date, author, message, wave/ADR tags, symbol delta stats, and expandable changed files specified
- [x] `P2-06` / `ATLAS-D06` native `<dialog>` Help (`?` button / `?` key), keyboard shortcuts guide, Editor URI settings, and accessible `<details>` tabular summaries for charts and DSM specified
- [x] All `gates.*` booleans declared; `ddia`, `sre`, and `tmac` Annex sections completed with zero `N/A` boilerplate
- [x] Aligned with [SPEC-0015](../specs/SPEC-0015-architecture-rules-coverage-source-url-state-commits-and-help.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0008](./ADR-0008-workspace-server-and-project-selector.md), [ADR-0010](./ADR-0010-multilanguage-tree-sitter-extractors.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0014](./ADR-0014-forest-analytics-hotspots-dormancy-repertoire-and-exports.md)
- Related Specs: [SPEC-0015](../specs/SPEC-0015-architecture-rules-coverage-source-url-state-commits-and-help.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
