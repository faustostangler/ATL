# SPEC-0022: Config vs Content Chrome Separation, Viewer vs Project Header, Lens-Left Axis Bar, and Permanent Project Home Inspector

**Linked ADR:** [ADR-0022](../adr/ADR-0022-config-content-chrome-and-permanent-inspector.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 26** of ATL (Code Atlas), implementing [ADR-0022](../adr/ADR-0022-config-content-chrome-and-permanent-inspector.md):

- **Config vs Content Separation (Item 2)**: Collapsible `#config-strip` (`#btn-toggle-config-strip` + 1-line `#config-collapsed-summary`) organized into five question-named groups (`Object`, `Time`, `Question`, `Scale`, `Status`), cleanly separated from `#content-stage` opening with `#content-view-header` (e.g., `atl · commit 57c2ce2 · Blueprint Z0 · Architecture Lens`).
- **Viewer != Project Header (Item 3)**: Fixed viewer identity `#btn-viewer-identity` (`ATL` / `Code Atlas`, never replaced by project name); ordered project identity (`Project: <name>`, `Commit: <short_sha> · N of M` in `#header-commit-pill` **BEFORE** `Branch: #b1 <name> · +X vs main`); plain-language `#reading-status-btn` (`Ready`, `Updating history N of M`, `Partial`, `Stale`, `Failed`, ETA) with `#cache-status-popover`; owner-grouped menus (`Project actions`, `Tools`, `Export`, `Atlas`) and `#static-mode-dialog` in offline static mode.
- **Main Menu, Lens on Left, Tools in Top Bar, Permanent Inspector (Item 4)**: Prominent main projection tabs; remove `#btn-nav-back`, `#btn-nav-fwd`, `#btn-close-inspector`, `#btn-toggle-inspector`; keep `#inspector-resizer`; place `Lens` + `#btn-lens-guide` / `#lens-guide-popover` on the LEFT of `.axis-bar`; move `Search`, `Views`, `Glossary`, `Help`, `Export` into top-bar menus; default Permanent Inspector to **Project Home** rendering commit-scoped `README.md`, `CONTEXT-MAP.md`, `docs/GLOSSARY.md`, recent ADRs/SPECs, quick denominators, and suggested next clicks.

### Exit Criteria
1. Backend synthesis tests confirm exact `commit["project_docs"]` schema for `readme`, `context_map`, and `glossary`, 12,000-char cap, `truncated` / `total_chars` accounting, provenance `path` + `commit_sha`, and explicit `"absent"` state.
2. Frontend/DOM verification tests confirm removal of `#btn-nav-back`, `#btn-nav-fwd`, `#btn-close-inspector`, and `#btn-toggle-inspector`, presence of all Wave 26 DOM IDs, strict header ordering (`Commit` before `Branch`), and zero `innerHTML`.
3. Interaction checks verify `#config-strip` collapse/expand & `#config-collapsed-summary`, `#cache-status-popover`, `#static-mode-dialog` in offline static mode, `#lens-guide-popover` on the LEFT of `.axis-bar`, top-bar menu grouping, `#inspector-resizer`, and Project Home rendering with sanitized pure-DOM Markdown.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Exact JSON Payload Contract: `commit["project_docs"]`

Each commit object in `payload.commits[]` adds an optional-for-legacy, emitted-by-default `project_docs` dictionary with exactly three keys: `readme`, `context_map`, and `glossary`.

```json
{
  "project_docs": {
    "readme": {
      "status": "present",
      "path": "README.md",
      "commit_sha": "57c2ce2",
      "title": "ATL (Code Atlas)",
      "body": "# ATL (Code Atlas)\n\n...",
      "truncated": false,
      "total_chars": 4120
    },
    "context_map": {
      "status": "present",
      "path": "CONTEXT-MAP.md",
      "commit_sha": "57c2ce2",
      "title": "Context Map",
      "body": "# Context Map\n\n...",
      "truncated": false,
      "total_chars": 1840
    },
    "glossary": {
      "status": "present",
      "path": "docs/GLOSSARY.md",
      "commit_sha": "57c2ce2",
      "title": "ATL Glossary",
      "body": "# ATL Glossary\n\n...",
      "truncated": true,
      "total_chars": 19432
    }
  }
}
```

### 2.1 Document Record Schema

| Field | Type | Contract |
| :--- | :--- | :--- |
| `status` | `str` | Closed enum: `"present"` or `"absent"` (legacy missing `project_docs` object treated by UI as rebuild-needed absent state). |
| `path` | `str \| null` | Exact repository-relative POSIX path read at the commit (e.g., `"README.md"`, `"CONTEXT-MAP.md"`, `"docs/GLOSSARY.md"`); `null` when `status == "absent"`. |
| `commit_sha` | `str` | Short commit SHA matching the owning commit snapshot (provenance `path @ sha`). |
| `title` | `str \| null` | First Markdown H1 heading text or canonical fallback label; `null` when `status == "absent"`. |
| `body` | `str` | UTF-8 Markdown source capped at **12,000 characters** (`len(body) <= 12000`); `""` when `status == "absent"`. |
| `truncated` | `bool` | `true` iff `total_chars > 12000`; `false` otherwise. |
| `total_chars` | `int` | Exact character length of the original document prior to truncation (`0` when `status == "absent"`). |

### 2.2 Lookup Order & Truncation Rule

| Key | Candidate Lookup Order | Cap |
| :--- | :--- | :--- |
| `readme` | `README.md`, `readme.md`, `README.rst` | `12000` chars |
| `context_map` | `CONTEXT-MAP.md`, `docs/CONTEXT-MAP.md` | `12000` chars |
| `glossary` | `docs/GLOSSARY.md`, `GLOSSARY.md` | `12000` chars |

When `total_chars > 12000`, `body` is sliced deterministically to `text[:12000]`, `truncated` is set to `true`, and `total_chars` retains the full pre-slice length.

## 3. UI DOM Contract

### 3.1 Removed Legacy Elements

The following elements MUST be absent from the rendered Cockpit DOM:
- `#btn-nav-back`
- `#btn-nav-fwd`
- `#btn-close-inspector`
- `#btn-toggle-inspector`

### 3.2 Required Wave 26 Elements

| Selector | Element / Role | Mandatory Behavior & Attributes |
| :--- | :--- | :--- |
| `#btn-viewer-identity` | `button` / brand anchor | Fixed viewer identity rendering `ATL` / `Code Atlas`; NEVER replaced by the inspected project name. |
| `#header-commit-pill` | `span` / `button` | Displays `Commit: <short_sha> · N of M`; MUST appear in DOM/visual order **BEFORE** Branch metadata (`Branch: #b1 <name> · +X vs main`). |
| `#reading-status-btn` | `button` | Plain-language status indicator (`Ready`, `Updating history N of M`, `Partial`, `Stale`, `Failed`, with ETA when available). Opens `#cache-status-popover`. |
| `#cache-status-popover` | `div` (`role="dialog"` / popover) | Shows `built_at`, `cache_sha` vs `active_sha`, age, size, last check, and rebuild trigger. |
| `#static-mode-dialog` | `div` / `dialog` (`role="dialog"`) | Shown in offline static `atlas.html` when user triggers a live server-only action; explains how to run Workspace Server. |
| `#config-strip` | `section` / `div` | Collapsible configuration band housing five question-named groups: `Object`, `Time`, `Question`, `Scale`, `Status`. |
| `#btn-toggle-config-strip` | `button` (`aria-expanded`) | Collapses/expands `#config-strip`, switching `aria-expanded` between `"true"` and `"false"`. |
| `#config-collapsed-summary` | `div` | Visible when `#config-strip` is collapsed; renders a 1-line summary of active Object, Time, Question, and Scale context. |
| `#content-stage` | `main` / `section` | Primary reading surface visually separated from `#config-strip`. |
| `#content-view-header` | `header` / `div` | First header inside `#content-stage`, announcing active view (e.g., `atl · commit 57c2ce2 · Blueprint Z0 · Architecture Lens`). |
| `#btn-lens-guide` | `button` | Placed alongside `Lens` on the **LEFT** side of `.axis-bar`; toggles `#lens-guide-popover`. |
| `#lens-guide-popover` | `div` (`role="dialog"` / popover) | Explains the question answered and visual encoding of the active lens. |
| `#inspector-resizer` | `div` (`role="separator"`) | Retained draggable resizer for the Permanent Inspector width; syncs canvas size on resize. |

### 3.3 Owner-Grouped Top-Bar Menus

Top-bar actions are organized into four explicit menu groups:
1. **`Project actions`** — project switching, rebuild, remove-from-list, refresh.
2. **`Tools`** — `Search`, `Views` (Saved Views), `Glossary`, Query / Comparator / Path Finder / Cut Simulation / Notebook links.
3. **`Export`** — Markdown / JSON / HTML dossier / CSV / Evidence Pack exports.
4. **`Atlas`** — `Help`, keyboard shortcuts, viewer info, and Workspace/self-view links.

`Search`, `Views`, `Glossary`, `Help`, and `Export` MUST live in top-bar menus rather than cluttering `.axis-bar`.

### 3.4 Permanent Inspector & Project Home Contract

- The Inspector stays permanently visible (no close or collapse button).
- When no specific entity, edge, or ADR/SPEC is selected, the Inspector defaults to **Project Home**, rendering:
  1. **`README.md` preview**: Sanitized pure-DOM Markdown (`createElement`, `textContent`, strict `http:`/`https:`/relative link allowlist, zero `innerHTML`) paired with explicit **Document Provenance** (`path @ sha`). When `status === "absent"`, displays explicit absent notice; when `project_docs` is missing from a legacy cache, displays explicit rebuild-needed notice. When `truncated === true`, displays exact `total_chars` disclosure.
  2. **`CONTEXT-MAP.md` & `docs/GLOSSARY.md`**: Provenance-stamped summaries/links (`path @ sha`) or explicit absent state.
  3. **Recent ADRs & SPECs**: Clickable links opening directly inside the in-Inspector document reader.
  4. **Quick Denominators**: Explicit ratios (e.g., populated/total files, snapshot symbols, mapped tests, dependency cycles).
  5. **Suggested Next Clicks**: Deterministic action links guiding exploration across projections and lenses.

## 4. Domain Invariants & Vacuity Check

- **Viewer/Project Separation Invariant**: `#btn-viewer-identity` text always denotes `ATL` / `Code Atlas` regardless of target repository name (including Self-View).
- **Header Order Invariant**: `Project` precedes `Commit` (`#header-commit-pill`), and `Commit` precedes `Branch` in DOM and visual reading order.
- **Document Cap Invariant**: Every `project_docs` entry satisfies `len(body) <= 12000`, `truncated == (total_chars > 12000)`, and `total_chars >= len(body)`.
- **Zero `innerHTML` Invariant**: Project Home Markdown rendering uses strictly pure DOM APIs and `textContent`; unsafe link schemes (`javascript:`, `data:`) are stripped/neutralized.
- **Permanent Inspector Invariant**: Inspector container remains mounted with `#inspector-resizer`, while `#btn-close-inspector` and `#btn-toggle-inspector` do not exist.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable with repos containing all docs, missing docs, oversized (>12000 char) docs, legacy caches without `project_docs`, and static offline HTML bundles.
  - [x] Every postcondition fails on a defective implementation (missing `project_docs` key, uncapped `body`, `Branch` before `Commit`, replaced viewer logo, remaining `#btn-nav-back`/`#btn-close-inspector`, right-aligned `Lens`, or `innerHTML` Markdown).
  - [x] Zero dead or unreachable acceptance IDs across backend and frontend contracts.

## 5. Acceptance Criteria Matrix

| ID | Criterion | Verification Target |
| :--- | :--- | :--- |
| `T26-1` | `commit["project_docs"]` emits `readme`, `context_map`, `glossary` with `status`, `path`, `commit_sha`, `title`, `body`, `truncated`, `total_chars` and hard cap `12000` | `atlas_synthesis` unit & contract tests |
| `T26-2` | Missing docs emit `status: "absent"`, `path: null`, `body: ""`, `truncated: false`, `total_chars: 0`; oversized docs set `truncated: true` and preserve exact `total_chars` | `atlas_synthesis` unit & contract tests |
| `T26-3` | `#config-strip` contains 5 question-named groups (`Object`, `Time`, `Question`, `Scale`, `Status`), toggles via `#btn-toggle-config-strip`, and shows 1-line `#config-collapsed-summary` when collapsed | `publishing` DOM & interaction tests |
| `T26-4` | `#content-stage` is separated from `#config-strip` and opens with `#content-view-header` (e.g., `atl · commit 57c2ce2 · Blueprint Z0 · Architecture Lens`) | `publishing` DOM tests & browser check |
| `T26-5` | `#btn-viewer-identity` stays fixed (`ATL` / `Code Atlas`), and header orders `Project` -> `#header-commit-pill` (`Commit`) -> `Branch` | `publishing` DOM tests & browser check |
| `T26-6` | `#reading-status-btn` displays plain-language status (`Ready`, `Updating history N of M`, `Partial`, `Stale`, `Failed`, ETA) and opens `#cache-status-popover` with `built_at`, `cache_sha` vs `active_sha`, age, size, last check, and rebuild trigger | `publishing` DOM & interaction tests |
| `T26-7` | Top-bar actions are grouped into `Project actions`, `Tools`, `Export`, and `Atlas`; offline static mode opens `#static-mode-dialog` for server-only actions | `publishing` DOM & interaction tests |
| `T26-8` | `#btn-nav-back`, `#btn-nav-fwd`, `#btn-close-inspector`, and `#btn-toggle-inspector` are removed; `#inspector-resizer` remains; `Lens` + `#btn-lens-guide` / `#lens-guide-popover` sit on LEFT of `.axis-bar`; `Search`/`Views`/`Glossary`/`Help`/`Export` live in top-bar menus | `publishing` template/DOM/CSS tests |
| `T26-9` | Permanent Inspector defaults to **Project Home** rendering sanitized pure-DOM Markdown `README.md` with `path @ sha` provenance (or explicit absent/rebuild state), `CONTEXT-MAP.md`, `docs/GLOSSARY.md`, recent ADRs/SPECs, quick denominators, and suggested next clicks | `publishing` DOM & security tests |

### Detailed Core Scenarios (Given-When-Then)

#### `T26-1` / `T26-2`: Truncation & Absence Accounting
- **Given**: A commit snapshot has a 19,432-character `docs/GLOSSARY.md` and no `CONTEXT-MAP.md`.
- **When**: `atlas_synthesis` constructs `commit["project_docs"]`.
- **Then**: `glossary.truncated` is `true`, `len(glossary.body) == 12000`, `glossary.total_chars == 19432`; `context_map.status` is `"absent"`, `context_map.path` is `null`, `context_map.body` is `""`, `context_map.total_chars == 0`.

#### `T26-3` / `T26-4`: Collapsible Configuration Strip
- **Given**: `#config-strip` is expanded (`#btn-toggle-config-strip` has `aria-expanded="true"`).
- **When**: User activates `#btn-toggle-config-strip`.
- **Then**: `aria-expanded` becomes `"false"`, `#config-strip` collapses, `#config-collapsed-summary` displays a 1-line summary, and `#content-view-header` remains visible at the top of `#content-stage`.

#### `T26-9`: Project Home Sanitization & Legacy Fallback
- **Given**: A `README.md` containing a `<script>` tag and a `javascript:` link, rendered inside Project Home.
- **When**: Project Home builds the Inspector DOM.
- **Then**: Zero `<script>` elements or executable `javascript:` URLs exist, text renders safely via `textContent`, and provenance displays `README.md @ <short_sha>`.

## 6. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `project_docs.<key>.status` | Closed set | `"present"` or `"absent"` |
| `project_docs.<key>.body` | `0 .. 12000` chars | Hard-sliced at `12000` |
| `project_docs.<key>.total_chars` | `>= len(body)` | Exact original char count |
| `#btn-toggle-config-strip` | `aria-expanded` | `"true"` or `"false"` |
| Header identity sequence | DOM order | `Project` < `#header-commit-pill` < `Branch` |
| `#reading-status-btn` labels | Closed set | `Ready`, `Updating history N of M`, `Partial`, `Stale`, `Failed` |

## 7. Resilience & Failure Mode Scenarios

- **Legacy Cached Payload (No `project_docs`)**: Project Home renders an explicit message stating project documentation is unavailable in this cached build and offers a rebuild trigger (or `#static-mode-dialog` offline).
- **Missing `README.md` / `CONTEXT-MAP.md` / `docs/GLOSSARY.md`**: Each missing document renders an explicit `"absent"` state with no fabricated summary.
- **Offline Static Mode Server Action**: Clicking rebuild or live project switching opens `#static-mode-dialog` cleanly with zero failed `fetch` errors.

## 8. Regression Anchors

- Horizontal Git-graph SVG timeline (`#timeline-graph-svg`), `#btn-diff-toggle`, `#diff-card-a`/`#diff-card-b`, and `#commit-hash-popover` from Wave 25 remain intact inside the `Time` group / header flows.
- Existing Blueprint, Treemap, DSM, Hotspots, Quality, Analytics, and ADR/SPEC reader behaviors remain functional.

## 9. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; offline/loopback execution only.
- **Security (TMaC)**: Sanitized pure-DOM Markdown parser with zero `innerHTML`, strict `http:`/`https:`/relative URL allowlist, and explicit `12000`-char payload cap.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 26.
