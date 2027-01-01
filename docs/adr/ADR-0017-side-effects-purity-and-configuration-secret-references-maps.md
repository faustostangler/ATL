---
id: ADR-0017
title: "Side Effects & Purity Map (N1) and Configuration & Secret References Map (N2)"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "code_analysis, atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language snapshot payloads with deterministic, versioned side-effect and configuration-reference structures preserving full backward compatibility
  cross_context: true  # code_analysis emits AST-derived effect and config/secret reference facts via atl.contracts; atlas_synthesis aggregates per-context counts and boundary call paths; publishing renders lenses and Investigate sub-modes
  sre: true            # deterministic single-pass AST analysis bounded to tracked repository source and versioned config files (e.g., pyproject.toml); zero runtime host environment probing or network I/O
  tmac: true           # hard N2 secret non-collection threat model: never reads .env/unversioned local files, never reads host os.environ, redacts secret-named literal defaults to "[REDACTED_SECRET_DEFAULT]", zero secret values/excerpts/reversible hashes collected, cached, or exported; zero innerHTML
  formal: false        # deterministic static AST classification and table lookup over single-process snapshots without distributed consensus or concurrent state protocols
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle using auditable versioned API table and AST evidence
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0013
  - ADR-0016
pre_yadr_minutes: []
---

# ADR-0017: Side Effects & Purity Map (N1) and Configuration & Secret References Map (N2)

## Context

After Wave 20 ([ADR-0016](./ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md)) delivered the Investigate Workbench (`#tab-investigate`) with `Query & Table` (`N7`), `Compare` (`N8`), `Path Finder` (`A6`), `What-If Cut` (`A7`), and `Notebook` (`N13`), two static-boundary transparency maps remained absent from ATL:

1. **No Side Effects & Purity Map (`N1`)**: Architects could inspect structural imports and call relationships, yet could not distinguish which modules and functions call known I/O, filesystem, network, process, clock, randomness, environment, UI, database, or queue APIs, where side-effecting calls cross bounded context boundaries, or whether functions explicitly declared pure conflict with collected effect evidence. Labeling an absence of observed calls as simply `"Pure"` would also overclaim static guarantees in a dynamic language such as Python.
2. **No Configuration & Secret References Map (`N2`)**: Engineers could not trace where Settings classes/dataclasses (`env_prefix`, fields, types, defaults vs required, doc gaps), literal environment reads, dynamic environment lookups (`unresolved_dynamic`), and versioned config files (`pyproject.toml`) are defined and consumed across bounded contexts. Simultaneously, any configuration scanner carries an acute security risk of accidentally collecting, caching, or exporting live credentials or `.env` contents if strict non-collection invariants are not enforced at the extraction boundary.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add deterministic **Side Effects & Purity Mapping (`N1`)** governed by the versioned auditable table `EFFECTS_TABLE_VERSION = "1.0.0"` and **Configuration & Secret References Mapping (`N2`)** governed by strict secret non-collection invariants, surfacing both through dedicated Cockpit lenses (`Effects & Purity` and `Configuration`) and Investigate sub-modes (`Effects` and `Config`)."

### 1. Side Effects & Purity Map (`N1`)

- **Versioned Auditable Classification Table**: Maintain a single deterministic, versioned API classification table (`EFFECTS_TABLE_VERSION = "1.0.0"`) mapping exact qualified/receiver API patterns across 10 canonical effect categories:
  - `read` (filesystem / stream reads)
  - `write` (filesystem / stream writes)
  - `network` (HTTP, sockets, urllib, remote calls)
  - `process` (subprocess, os exec/system, signals)
  - `time` (wall-clock, monotonic clocks, sleep)
  - `random` (PRNG / cryptographic randomness)
  - `env` (environment variable access)
  - `ui` (stdout/stderr printing, interactive prompts, browser/DOM APIs)
  - `db` (SQL/database drivers, ORM sessions, transactional cursors)
  - `queue` (message brokers, task queues, pub/sub)
- Surface the active table version visibly in the Cockpit UI (`v1.0.0`), tooltips, legends, and exported payloads so every classification remains auditable and reproducible.
- **Explicit Purity States (4+ Distinct States, Honest Semantics)**:
  - `declared_pure`: Explicitly marked pure via repository declaration/annotation with zero conflicting effect evidence collected.
  - `no_known_effect_collected`: Zero API calls matched the versioned effect table and zero unresolved dynamic calls were observed. **NEVER labeled simply `"Pure"`** because static AST lookup cannot prove absence of indirect, dynamic, or C-extension side effects.
  - `has_known_effects`: One or more calls matched classified APIs in the versioned table.
  - `unknown_dynamic_effect`: Contains dynamic call patterns (such as `getattr`, `exec`, `eval`, `__import__`, or unresolved dynamic dispatch) whose effect surface cannot be statically bounded.
  - `declared_pure_conflict`: Explicitly declared pure while also containing collected known effect evidence or unresolved dynamic effect calls.
- **Aggregation, Evidence & Boundary Call Paths**:
  - Compute per-context category counts always paired with explicit denominators: `analyzed_modules` and `analyzed_functions`.
  - Record per-function evidence items containing `{file, line, api, category}` (rendered as `file:line`).
  - Trace and expose boundary call paths where side-effecting calls cross bounded context or module boundaries.
- **Cockpit Presentation**:
  - Add the **`Effects & Purity`** lens covering Z0..Z3 and Treemap with redundant non-color visual encoding (**icon + label + pattern**) alongside color so state distinctions remain legible without relying solely on hue.
  - Add the **`Effects`** sub-mode inside `#panel-investigate`.
  - Display the active classification table version (`v1.0.0`) clearly in the lens legend and sub-mode header.

### 2. Configuration & Secret References Map (`N2`)

- **Deterministic Configuration Extraction**:
  - Extract **Settings classes and dataclasses** capturing class name, `env_prefix` (when declared), field list, field type annotations, default-vs-required status, definition `file:line`, and explicit documentation gaps (undeclared field docstrings/descriptions).
  - Extract **literal environment reads** (e.g., `os.environ["KEY"]`, `os.getenv("KEY")`, `os.environ.get("KEY")`).
  - Extract **dynamic environment lookups** flagged explicitly as `unresolved_dynamic` with the raw AST expression representation and exact `file:line` (never guessed or resolved against host state).
  - Extract **versioned configuration file references** (starting with tracked `pyproject.toml`) strictly from git-tracked repository content.
- **Consumer Attribution**:
  - Classify every reference participant using exact canonical consumer roles:
    - `definition`: declares the setting, field, or config schema key.
    - `reader`: reads a non-secret configuration key or setting value.
    - `secret_reader`: references a secret-named configuration key or field (logical name and location only).
    - `receiver`: accepts configuration/settings object or value via parameter/injection without direct env lookup.
    - `none`: declared configuration item with zero collected consumers in the analyzed snapshot.
- **Hard Security Invariant (TMaC — Secret Non-Collection Threat Model)**:
  - Secret references record **ONLY** logical name, definition `file:line`, and consumer attribution (`file:line`, symbol, role).
  - **NEVER** read `.env` files or any unversioned local configuration files.
  - **NEVER** read host `os.environ` at extraction, synthesis, or serving time.
  - **Redact literal defaults** on any secret-named field (matching secret/password/token/key/credential/api_key/private_key naming rules) unconditionally to the exact sentinel `"[REDACTED_SECRET_DEFAULT]"`.
  - **Zero secret values, raw excerpts, or reversible hashes** are ever collected, stored in `Project Cache Store`, emitted in Atlas JSON payloads, cached in `localStorage`, or exported in Markdown/JSON/CSV artifacts.
- **Cockpit Presentation**:
  - Add the **`Configuration`** lens showing configuration coverage, unresolved dynamic lookups, consumer attribution, and secret reference boundaries.
  - Add the **`Config`** sub-mode inside `#panel-investigate` with searchable settings, env reads, dynamic lookups, versioned config files, and secret reference inventory.

### 3. Cross-Context Contract Flow

- `code_analysis` parses ASTs strictly from tracked snapshot sources to emit immutable effect evidence, dynamic call markers, settings definitions, literal/dynamic env lookups, and redacted secret references via `atl.contracts`.
- `atlas_synthesis` aggregates per-context effect category counts with explicit denominators (`analyzed_modules`, `analyzed_functions`), computes boundary call paths, links configuration consumers (`definition`, `reader`, `secret_reader`, `receiver`, `none`), and attaches `effects_table_version: "1.0.0"`.
- `publishing` renders the `Effects & Purity` and `Configuration` lenses (Z0..Z3 + Treemap with non-color icon+label+pattern encoding) and the `Effects` and `Config` sub-modes inside `#panel-investigate` using pure safe DOM construction (zero `innerHTML`).

## Alternatives Considered

### Alternative A: Label Unmatched Functions Simply as `"Pure"`
- **Pros:** Shorter badge text.
- **Cons:** False precision; static AST table lookup cannot detect side effects hidden behind C extensions, third-party wrappers, monkey-patching, or dynamic attribute access.
- **Why rejected:** Violates Deterministic Collection honesty. `no_known_effect_collected` states exact observed evidence without overclaiming runtime purity.

### Alternative B: Parse Local `.env` Files or Inspect Host `os.environ` to Resolve Defaults
- **Pros:** Reveals actual runtime values for local developers.
- **Cons:** Exposes live secrets into cache stores, Atlas JSON payloads, browser `localStorage`, and exported HTML/Markdown dossiers.
- **Why rejected:** Unacceptable security risk violating the N2 Hard Security Invariant (TMaC).

### Alternative C: Store Masked Partial Prefixes or SHA-256 Hashes of Secret Defaults
- **Pros:** Allows comparing whether two secret defaults match.
- **Cons:** Low-entropy secrets and API prefixes remain vulnerable to dictionary/brute-force reversal and leak secret length or structure.
- **Why rejected:** Only the literal sentinel `"[REDACTED_SECRET_DEFAULT]"` is permitted. Zero secret values, excerpts, or reversible hashes may enter ATL artifacts.

### Alternative D: Unversioned Hardcoded Effect Checks Scattered Across Extractors
- **Pros:** Fewer contract fields initially.
- **Cons:** Impossible to audit why a function changed purity status across ATL releases or to display exact provenance in UI legends.
- **Why rejected:** A single versioned table (`EFFECTS_TABLE_VERSION = "1.0.0"`) guarantees auditability and deterministic regression testing.

## Consequences

### Positive
- Architects gain auditable visibility into side-effect boundaries, purity declarations/conflicts, dynamic escapes, and explicit analysis denominators.
- Engineers trace Settings classes, env lookups, dynamic lookups, versioned config files, and consumer roles (`definition`, `reader`, `secret_reader`, `receiver`, `none`) without leaving the Cockpit.
- Strict TMaC non-collection and redaction invariants eliminate secret leakage across extraction, caching, UI rendering, and exports.
- Non-color encoding (icon + label + pattern) preserves accessibility across `Effects & Purity` Z0..Z3 and Treemap views.

### Negative
- Versioned static tables inevitably under-classify unlisted third-party libraries until table versions advance; `no_known_effect_collected` mitigates misinterpretation honestly.
- Redacting secret-named literal defaults obscures dummy test placeholders intentionally to guarantee fail-closed safety.

### Neutral
- Repositories without Settings classes or classified effect calls render honest empty/zero-collected states with explicit denominators rather than synthetic rows.

---

## Domain Model & Data Classification

- **`N1` Side Effects & Purity Structures**:
  - `EFFECTS_TABLE_VERSION = "1.0.0"`
  - Categories: `read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`.
  - Purity states: `declared_pure`, `no_known_effect_collected`, `has_known_effects`, `unknown_dynamic_effect`, `declared_pure_conflict`.
  - Per-context summary: `{category_counts, analyzed_modules, analyzed_functions, table_version}`.
  - Per-function evidence: `{file, line, api, category}`.
  - Boundary call path: ordered hops showing cross-boundary propagation to classified effect evidence.
- **`N2` Configuration & Secret Reference Structures**:
  - Settings record: `{class_name, env_prefix, file, line, fields: [{name, type, has_default, default_value_or_redacted, required, doc_status}]}`.
  - Env lookup record: `{key, kind: "literal" | "unresolved_dynamic", expression, file, line, is_secret}`.
  - Versioned config file reference: `{path, key, file, line}` (tracked files only, e.g., `pyproject.toml`).
  - Consumer attribution record: `{target, symbol, file, line, role: "definition" | "reader" | "secret_reader" | "receiver" | "none"}`.
  - Secret default redaction sentinel: `"[REDACTED_SECRET_DEFAULT]"`.
- **Derived Data Classification**: Pure static derived metadata over git-tracked files; zero secret values or runtime environment data.

## Resilience, SRE & Capacity

- **Deterministic Single-Pass Analysis**: `O(AST nodes)` extraction per tracked module with zero network calls and zero host filesystem reads outside tracked repository blobs.
- **Backward Compatibility**: Payloads without Wave 21 `effects` or `config` blocks degrade cleanly in UI lenses with honest unavailable states.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit synthesis).

## Threat Modeling & Security (TMaC — N2 Secret Non-Collection)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| Reading local `.env` or unversioned secret files | Extraction strictly limited to tracked git snapshot blobs; `.env` and unversioned local files are explicitly excluded and never opened. |
| Leaking host environment credentials | Zero reads of host `os.environ` during extraction, synthesis, caching, or HTTP serving. |
| Embedding hardcoded defaults on secret fields | Any field whose name matches secret patterns redacts literal default unconditionally to `"[REDACTED_SECRET_DEFAULT]"`. |
| Leakage via cache, JSON, `localStorage`, or exports | Zero secret values, excerpts, partial prefixes, or reversible hashes ever enter `atl.contracts`, `Project Cache Store`, Atlas JSON, `localStorage`, or CSV/MD/JSON exports. |
| XSS in Cockpit rendering | Zero `innerHTML`; all effect tables, boundary paths, config records, AST expressions, and secret reference rows render strictly via `createElement` / `createTextNode` / `textContent`. |

## Compliance Gate

- [x] `N1` versioned API table `EFFECTS_TABLE_VERSION = "1.0.0"` covering `read`, `write`, `network`, `process`, `time`, `random`, `env`, `ui`, `db`, `queue`
- [x] `N1` states `declared_pure`, `no_known_effect_collected` (NEVER labeled simply `"Pure"`), `has_known_effects`, `unknown_dynamic_effect`, `declared_pure_conflict`
- [x] `N1` per-context counts with explicit denominators (`analyzed_modules`, `analyzed_functions`), per-function evidences (`file:line`, `api`, `category`), boundary call paths
- [x] `N1` `Effects & Purity` lens (Z0..Z3 + Treemap) with non-color icon+label+pattern encoding, Investigate sub-mode `Effects`, visible table version `v1.0.0`
- [x] `N2` Settings classes/dataclasses (`env_prefix`, fields, types, defaults vs required, doc gaps), literal env reads, `unresolved_dynamic` env lookups with AST expression and `file:line`, versioned config files (`pyproject.toml`)
- [x] `N2` consumer attribution (`definition`, `reader`, `secret_reader`, `receiver`, `none`)
- [x] `N2` Hard Security Invariant (TMaC): logical name, definition `file:line`, and consumers only; never read `.env`/unversioned local files or host `os.environ`; redact secret defaults to `"[REDACTED_SECRET_DEFAULT]"`; zero secret values/excerpts/reversible hashes collected, cached, or exported
- [x] `N2` `Configuration` lens + Investigate sub-mode `Config`
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0017](../specs/SPEC-0017-side-effects-purity-and-configuration-secret-references-maps.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0016](./ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md)
- Related Specs: [SPEC-0017](../specs/SPEC-0017-side-effects-purity-and-configuration-secret-references-maps.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
