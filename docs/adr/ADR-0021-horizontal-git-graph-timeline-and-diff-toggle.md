---
id: ADR-0021
title: "Horizontal Git-Graph SVG Timeline, Deterministic Branch Numbering, Single Diff Toggle, and Commit Ingestion State"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language branches[] and commits[] with additive branch_number, branch_code, tip_ts, and ingestion_state fields preserving full backward compatibility
  cross_context: true  # atlas_synthesis computes deterministic branch numbering and per-commit ingestion_state; publishing renders the horizontal Git-graph SVG timeline, minimal transport, single Diff toggle, and popovers
  sre: true            # pure stdlib SVG/DOM rendering with zero external graph libraries, bounded pan/zoom transforms, and deterministic playback gating for progressive ingestion readiness
  tmac: true           # pure safe DOM/SVG construction (createElementNS/createElement/textContent, zero innerHTML), honest ingestion wait states without fabricating unready snapshots
  formal: false        # deterministic topological lane assignment and sorting without distributed consensus or runtime protocol verification
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle from Git DAG topology and commit timestamps
supersedes: []
related:
  - ADR-0002
  - ADR-0003
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0012
  - ADR-0015
  - ADR-0016
  - ADR-0020
pre_yadr_minutes: []
---

# ADR-0021: Horizontal Git-Graph SVG Timeline, Deterministic Branch Numbering, Single Diff Toggle, and Commit Ingestion State

## Context

Through Wave 24 ([ADR-0020](./ADR-0020-ownership-duplication-delivery-runtime.md)), the Cockpit timeline strip (`#timeline-strip`) relied on a linear HTML range input (`<input type="range" id="time-slider">`) paired with a cluttered transport row (`←`, `▶`, speed, `Latest`, `→`, `Commits`) and a two-button segmented toggle (`#mode-snapshot`, `#mode-diff`) positioned adjacent to the track. Five structural usability and architectural limitations surfaced:

1. **Flat Linear Slider Hides DAG Topology**: A 1D range slider flattens parallel branches, fork points, and merge edges into an opaque integer index, forcing users to infer branch ancestry from badges alone.
2. **Unnumbered Branches Ambiguate Compact Cards**: Long branch names truncate poorly in compact timeline lanes and diff comparison cards (`A`/`B`), with no canonical short numeric code ordered by recency.
3. **Overlapping & Redundant Timeline Controls**: Placing `Snapshot` / `Diff A ↔ B` segmented buttons above/beside the track alongside `Latest` and `Commits` in the transport bar wastes horizontal space and duplicates navigation (`Commits` already lives in `Analytics & Lineage`).
4. **Disconnected Commit Metadata & Hover Inspection**: Users cannot hover or focus a commit node to read its full commit message, nor hover/focus the active commit hash (`#commit-sha`) to inspect parent SHA, snapshot symbols count, and tests count without leaving the timeline.
5. **No Playback Contract for Progressive Ingestion**: Wave 28 will introduce progressive/background commit ingestion. Without a per-commit `ingestion_state` field (`"ready"` | `"queued"` | `"partial"` | `"failed"`) and playback gating today, auto-play would step blindly into incomplete snapshots.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will replace the linear range slider (`<input type="range" id="time-slider">`) with a deterministic **horizontal Git-graph SVG timeline (`#timeline-graph-svg`)** inside a zoomable/pannable viewport (`#timeline-graph-viewport`), emit deterministic **1-based branch numbering (`branch_number`, `branch_code = "#bN"`, `tip_ts`)** and per-commit **`ingestion_state`** in the Atlas payload, consolidate mode switching into a **single `Diff` toggle (`#btn-diff-toggle`)** with compact commit-first A/B cards and labeled delta (`Delta A → B: +A added · ~M modified · -R removed`), and trim `#timeline-transport` to `←`, `→`, `▶`/`⏸`, and speed while keeping full keyboard/pointer navigation and hover/focus popovers."

### 1. Horizontal Git-Graph SVG Timeline (`#timeline-graph-svg`)

- Replace `<input type="range" id="time-slider">` and `.slider-track-wrap` with a semantic SVG graph rendered inside `#timeline-graph-viewport` using pure safe DOM/SVG APIs (`document.createElementNS`, zero `innerHTML`).
- Render commits left-to-right in chronological/topological order across deterministic horizontal branch lanes, drawing straight or smooth Bezier edges for first-parent links and merge/branch connectors.
- Visually distinguish commit nodes by `ingestion_state` (`ready`, `queued`, `partial`, `failed`) and highlight the active snapshot commit (and A/B endpoints when Diff mode is active).
- Keep the timeline track clean with **zero overlapping buttons or segmented controls** overlaid on top of the graph track.

### 2. Deterministic Branch Numbering (`#b1`, `#b2`, ...)

- In `atlas_synthesis` (`payload_builder.py`), enrich every entry in `payload.branches[]` with:
  - `tip_ts` (`int`): Unix timestamp (`file_ts`) of the branch's tip commit (`0` when unavailable).
  - `branch_number` (`int`): 1-based ordinal assigned deterministically by sorting branches on:
    1. `tip_ts` descending (newest tip commit first),
    2. `is_default` descending (`true` before `false`),
    3. `name` ascending (lexicographic tie-break).
  - `branch_code` (`str`): canonical short identifier formatted as `f"#b{branch_number}"` (e.g., `"#b1"`, `"#b2"`).
- Legacy payloads lacking these fields degrade cleanly in the UI by computing the identical deterministic sort order client-side.

### 3. Per-Commit `ingestion_state` Foundation (Wave 28 Readiness)

- Emit `ingestion_state` on every entry in `payload.commits[]` with closed string domain:
  - `"ready"`: complete snapshot synthesized and safe for inspection and playback.
  - `"queued"`: commit discovered in DAG, synthesis not yet started.
  - `"partial"`: synthesis in progress or metadata-only snapshot available.
  - `"failed"`: synthesis failed for this commit; error state surfaced explicitly.
- Synchronous complete synthesis (Waves 0–27) defaults every commit to `"ready"`.
- **Playback Gating**: Auto-play (`#btn-play-toggle`) advances strictly through `ingestion_state === "ready"` commits. If the next commit along the playback path is `"queued"` or `"partial"`, playback pauses automatically and renders an explicit wait-state notice (with ETA when provided) rather than displaying incomplete state or spinning silently.

### 4. Single `Diff` Toggle & Compact A/B Cards

- Remove the legacy `#mode-snapshot` and `#mode-diff` segmented buttons from above/beside the track.
- Introduce a single toggle button `#btn-diff-toggle`:
  - `aria-pressed="false"`: Snapshot mode (default); `#diff-pickers` hidden.
  - `aria-pressed="true"`: Diff mode; displays compact cards `#diff-card-a` and `#diff-card-b` formatted **commit-first, branch-numbered second** (e.g., `<short_sha> · #b1 (<branch_name>)`), swap control `#btn-diff-swap`, and explicit labeled delta pill `#diff-summary-badge` formatted as:
    `Delta A → B: +A added · ~M modified · -R removed`.

### 5. Minimal Transport Bar (`#timeline-transport`)

- Place a compact transport group immediately after the timeline graph containing only:
  - `#btn-prev-commit` (`←`) and `#btn-next-commit` (`→`) placed **adjacent** to each other,
  - `#btn-play-toggle` (`▶` / `⏸`),
  - `#play-speed-select` (`0.5x`, `1x`, `2x`).
- Remove `#btn-return-latest` (`Latest`) and `#btn-commits-list` (`Commits`) from `#timeline-transport`. Full commit history listing remains accessible inside the `Analytics & Lineage` projection tab.

### 6. Keyboard, Pointer, Zoom/Pan, and Hover/Focus Guarantees

- **Node Click**: Clicking any commit node moves the active snapshot to that commit (or selects A/B in Diff mode when applicable).
- **Endpoint Controls & Keys**: Dedicated endpoint buttons `#btn-timeline-first` and `#btn-timeline-last`, plus `Home` and `End` keys when timeline has focus, jump directly to the first and last commit on the active view.
- **Zoom & Pan**: Explicit `#btn-timeline-zoom-in` (`+`), `#btn-timeline-zoom-out` (`-`), and `#btn-timeline-zoom-reset` (`1:1`) buttons, pointer wheel zoom, and horizontal drag/scroll pan inside `#timeline-graph-viewport`.
- **Node Tooltip (`#timeline-node-tooltip`)**: Hover or keyboard focus on any graph node displays the commit's full commit message (plus SHA, timestamp, branch code, and ingestion state when not `"ready"`).
- **Active Commit Hash Popover (`#commit-hash-popover`)**: Hover or keyboard focus on `#commit-sha` displays parent SHA(s), snapshot symbols count, and tests count for the active commit.

## Alternatives Considered

### Alternative A: Keep `<input type="range" id="time-slider">` and Add Branch Markers Underneath
- **Pros:** Minimal DOM change and preserves native browser range styling.
- **Cons:** Still flattens parallel branches and merge topology into a 1D index, offers no zoom/pan or node-level hover messages, and cannot visually represent per-commit `ingestion_state`.
- **Why rejected:** Does not solve DAG readability or Wave 28 progressive ingestion visibility.

### Alternative B: Bundle a Third-Party Canvas/SVG Git-Graph Library
- **Pros:** Off-the-shelf layout helpers.
- **Cons:** Adds external supply-chain dependency, increases offline `atlas.html` bundle size, and complicates strict DOM/CSP/accessibility control.
- **Why rejected:** A deterministic pure stdlib SVG lane renderer fits ATL's zero-dependency offline architecture and keeps full keyboard/ARIA semantics.

### Alternative C: Keep `Latest` and `Commits` Buttons in the Transport Bar
- **Pros:** Preserves existing shortcut buttons.
- **Cons:** Duplicates `End` / `#btn-timeline-last` and the `Analytics & Lineage` tab while crowding the timeline strip.
- **Why rejected:** Minimal transport (`←`, `→`, `▶`/`⏸`, speed) paired with `#btn-timeline-first` / `#btn-timeline-last` eliminates redundancy and keeps focus on the graph.

## Consequences

### Positive
- Immediate visual comprehension of branches, forks, merges, and commit chronology directly in the top timeline strip.
- Compact, unambiguous `#bN` branch codes across lanes and Diff A/B cards.
- Cleaner chrome with zero overlapping controls on the track and a single accessible `#btn-diff-toggle`.
- Playback and node styling ready for Wave 28 progressive ingestion with zero breaking changes to synchronous payloads.

### Negative
- Existing tests and CSS selectors targeting `#time-slider`, `#mode-snapshot`, `#mode-diff`, `#btn-return-latest`, or `#btn-commits-list` in the transport bar must be updated to the Wave 25 DOM contract.

### Neutral
- Legacy cached payloads lacking `branch_number`, `branch_code`, `tip_ts`, or `ingestion_state` remain renderable via deterministic defaults (`ingestion_state = "ready"`, client-computed branch numbering).

---

## Domain Model & Data Classification

- **`payload.branches[]` additions**: `tip_ts: int`, `branch_number: int`, `branch_code: str` (`"#b1"`, `"#b2"`, ...).
- **`payload.commits[]` addition**: `ingestion_state: Literal["ready", "queued", "partial", "failed"]` (default `"ready"`).
- **Derived Data Classification**: Pure deterministic repository metadata derived from Git DAG topology and commit timestamps; zero personal data beyond existing commit metadata.

## Resilience, SRE & Capacity

- **Zero External Dependencies**: Pure stdlib Python enrichment and pure SVG/DOM JavaScript rendering.
- **Playback Resilience**: Auto-play halts deterministically when encountering `queued` or `partial` commits and discloses wait state + ETA when available; `failed` commits are skipped or visibly marked without crashing rendering.
- **Viewport Safety**: Zoom scale is clamped to safe finite bounds with `1:1` reset (`#btn-timeline-zoom-reset`) restoring canonical layout.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit UI).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| XSS via commit message or branch name inside SVG/tooltips | Pure `createElement` / `createElementNS` / `textContent` construction; zero `innerHTML`. |
| Unbounded zoom/pan values breaking layout | Clamp zoom scale and pan offsets to explicit finite bounds with `1:1` reset. |
| Misleading playback over unready snapshots (Wave 28) | Strict `ingestion_state === "ready"` gate; explicit wait state & ETA notice when blocked. |

## Compliance Gate

- [x] Replaces `<input type="range" id="time-slider">` with deterministic horizontal Git-graph SVG timeline (`#timeline-graph-svg`) inside `#timeline-graph-viewport`
- [x] Specifies deterministic 1-based `branch_number`, `branch_code = f"#b{branch_number}"`, and `tip_ts` ordered by `tip_ts` desc, `is_default` desc, `name` asc
- [x] Specifies per-commit `ingestion_state` (`"ready"` | `"queued"` | `"partial"` | `"failed"`, defaulting to `"ready"`) and Wave 28 playback gating
- [x] Removes `#mode-snapshot` / `#mode-diff` above track; specifies single `#btn-diff-toggle` with commit-first, branch-numbered-second A/B cards and `Delta A → B: +A added · ~M modified · -R removed`
- [x] Trims `#timeline-transport` to adjacent `#btn-prev-commit` / `#btn-next-commit`, `#btn-play-toggle`, `#play-speed-select`; removes `#btn-return-latest` and `#btn-commits-list` from transport
- [x] Guarantees node click, `#btn-timeline-first` / `#btn-timeline-last`, `Home` / `End` keys, zoom (`+`/`-`/`1:1`/wheel) + horizontal pan, `#timeline-node-tooltip`, and `#commit-hash-popover`
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0021](../specs/SPEC-0021-horizontal-git-graph-timeline-and-diff-toggle.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0003](./ADR-0003-git-dag-and-revision-port-architecture.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0012](./ADR-0012-readable-frame-identity-chrome-inspector-legends-and-staged-progress.md), [ADR-0015](./ADR-0015-architecture-rules-coverage-source-url-state-commits-and-help.md), [ADR-0016](./ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md), [ADR-0020](./ADR-0020-ownership-duplication-delivery-runtime.md)
- Related Specs: [SPEC-0021](../specs/SPEC-0021-horizontal-git-graph-timeline-and-diff-toggle.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
