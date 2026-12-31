---
id: ADR-0006
title: "Offline Cockpit Bundling and Dossier Exporters"
status: Accepted
date: 2026-12-31
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: false          # consumes existing schema v1.1 dict and atl.contracts without new stores
  cross_context: false # confined to publishing with zero imports from sibling bounded contexts
  sre: true            # bundles offline vendor assets, writes output directories, and serves HTTP
  tmac: true           # XSS script-tag escaping, loopback-only HTTP bind, and vendor license notices
  formal: false        # deterministic pure HTML/Mermaid/Markdown rendering without state machines
  llm: false           # no LLM or agent runtime interactions in publishing
supersedes: []
related:
  - ADR-0001
  - ADR-0002
  - ADR-0005
pre_yadr_minutes: []
---

# ADR-0006: Offline Cockpit Bundling and Dossier Exporters

## Context

The `publishing` bounded context turns `schema_version: "1.1"` Atlas payloads and `RepoSnapshot` records into two navigable outputs: a self-contained offline 5-Axis interactive Cockpit (`atlas.html`) and structured Mermaid/Markdown dossier documentation (`README.md`, `STRATEGIC_OVERVIEW.md`, `LATEST_ATLAS.md`, `history/INDEX.md`, and dated commit dossiers).

Relying on external CDN `<script>` tags breaks offline inspection, air-gapped environments, and reproducible archival. Injecting unescaped JSON or JavaScript into inline `<script>` elements creates script-breakout XSS risk, and binding a local preview server to `0.0.0.0` exposes repository internals on local networks. Canonical terms live in [CONTEXT.md](../../src/atl/publishing/CONTEXT.md).

## Decision

> "We will bundle all four minified vendor JS libraries (`cytoscape`, `elkjs`, `cytoscape-elk`, `d3`) inside `atl.publishing.infrastructure.web_assets/vendor/` with `THIRD_PARTY_NOTICES.md`, inline CSS/vendor JS/app JS/escaped JSON into a single offline `atlas.html` using strict XSS escaping, provide pure repo-agnostic Mermaid and Markdown dossier renderers driven by `ZonePolicy`, and bind the optional local preview HTTP server strictly to `127.0.0.1` by default."

- `domain/errors.py`: `PublishingError`, `AssetNotFoundError`, `InvalidPayloadError`, `HookInstallError`.
- `domain/html_escaping.py`: `escape_json_for_script`, `escape_js_for_inline_script`, `assemble_atlas_document`.
- `domain/mermaid_builders.py`: repo-agnostic Mermaid builders using `ZonePolicy` and `atl.contracts`.
- `domain/markdown_renderer.py`: pure dossier string renderers parameterized by `repo_name` and `src_root`.
- `application/ports.py`: `AssetLoaderPort`, `OutputWriterPort`, `StateCachePort`.
- `application/use_cases.py`: `PublishCockpitUseCase`, `PublishDossiersUseCase`.
- `infrastructure/`: `PackageAssetLoader`, `FilesystemWriter`, `JsonStateCache`, `install_post_commit_hook`, `create_atlas_server`, `serve_atlas_directory`.

## Alternatives Considered

### Alternative A: CDN-Hosted Visualization Libraries
- **Pros:** Smaller generated `atlas.html` file size.
- **Cons:** Fails offline, leaks external requests, breaks when upstream CDN URLs change or disappear.
- **Why rejected:** Violates self-contained offline archival guarantees.

### Alternative B: Direct Template File Reads Inside Domain Logic
- **Pros:** Fewer protocol classes.
- **Cons:** Couples pure rendering and escaping logic to filesystem/package layout and blocks fast `InMemoryAssetLoader` testing.
- **Why rejected:** Breaks Hexagonal boundaries and Shared Port Contract verification.

## Consequences

### Positive
- Produces a single offline `atlas.html` with zero external CDN dependencies.
- Prevents `</script>`, `<!--`, and Unicode line-separator breakouts inside inline `<script>` blocks.
- Keeps preview serving strictly loopback-only (`127.0.0.1`) and documents third-party JS licenses in `THIRD_PARTY_NOTICES.md`.

### Negative
- Increases Python package wheel size due to four bundled minified JavaScript libraries.

### Neutral
- Post-commit hook installation (`install_post_commit_hook`) remains opt-in and idempotent via `# ATL_CODE_ATLAS_HOOK`.

---

## Resilience, SRE & Capacity

- **Offline Packaging**: `PackageAssetLoader` loads templates, CSS, app JS, and concatenated vendor JS bundles (`cytoscape.min.js`, `elk.bundled.js`, `cytoscape-elk.js`, `d3.min.js`) via `importlib.resources.files` so wheel installs work without source checkout assumptions.
- **Incremental State Caching**: `JsonStateCache` persists `.atlas_state.json` content hashes to skip unchanged dossier rewrites.
- **Safe Output Directory Handling**: `FilesystemWriter` creates missing parent directories cleanly before writing UTF-8 text.
- **SLO Bucket**: `NO_SLO` (local CLI static publishing and loopback preview utility).

## Security, Privacy & Threat Modeling (TMaC)

- **Trust Boundary**: Payload JSON strings, repository names, brand marks, commit subjects, and source code snippets originate from analyzed repositories and are embedded inside `atlas.html`.
- **XSS / Script-Tag Breakout (`STRIDE`: Tampering / Spoofing)**:
  - `escape_json_for_script` neutralizes `</`, `<!--`, `\u2028`, and `\u2029`.
  - `escape_js_for_inline_script` neutralizes case-insensitive `</script` sequences inside bundled JS.
  - Title and `brand_mark` placeholders are escaped with `html.escape(..., quote=True)`.
- **Network Exposure (`STRIDE`: Information Disclosure)**: `create_atlas_server` and `serve_atlas_directory` bind strictly to loopback `127.0.0.1` by default.
- **Supply Chain & Licensing**: `THIRD_PARTY_NOTICES.md` records exact package versions and licenses for `cytoscape`, `elkjs`, `cytoscape-elk`, and `d3`.
- **Hook Safety**: `install_post_commit_hook` uses an idempotent `# ATL_CODE_ATLAS_HOOK` marker and explicit executable mode bits without overwriting unrelated user hooks.

## Compliance Gate

- [x] Single atomic decision verified via Orthogonality Cut Rule (`publishing` escaping, Mermaid/Markdown renderers, bundled assets, ports, and preview server form one cohesive bounded context)
- [x] All `gates.*` booleans explicitly declared; only `sre` and `tmac` Annex sections emitted with zero `N/A` boilerplate
- [x] Hexagonal layers and `import-linter` independence preserved (zero imports from `git_history`, `code_analysis`, or `atlas_synthesis`)
- [x] Executable SDD, `Hypothesis`, Shared Port Contract, and `mutmut` verification path clear for Phase 2 (`SPEC-0006`)

## References

- Related ADRs: [ADR-0001](./ADR-0001-root-modular-monolith-and-repository-foundation.md), [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md)
- Related Specs: [SPEC-0006](../specs/SPEC-0006-offline-cockpit-bundling-and-dossier-exporters.md)
- Bounded Context Glossary: [CONTEXT.md](../../src/atl/publishing/CONTEXT.md)
- TCB Debt Ledger: [tcb_debt.md](../specs/tcb_debt.md)
