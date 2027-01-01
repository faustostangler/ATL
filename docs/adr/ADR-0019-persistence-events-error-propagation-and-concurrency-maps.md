---
id: ADR-0019
title: "Persistence Maps (N3), Event Flows (N4), Error Propagation (N10), and Concurrency Maps (N11)"
status: Accepted
date: 2027-01-01
decision_makers:
  - "Fausto Stangler"
  - "Principal Architect Agent"
context: "code_analysis, atlas_synthesis, publishing"
subdomain_tier: core-custom
kiss_tier: full-hexagonal
gates:
  ddia: true           # extends Published Language commit snapshots with deterministic persistence_map, events_map, errors_map, and concurrency_map payloads preserving backward compatibility
  cross_context: true  # code_analysis extracts static AST persistence/event/error/concurrency evidence via atl.contracts; atlas_synthesis aggregates cross-module stores, orphan states, schema diffs, exception hierarchies, broad catches, and shared mutable states; publishing renders lenses and inspector summaries
  sre: true            # single-pass static AST extraction and bounded graph synthesis over tracked repository snapshots; zero runtime database/broker connections and zero dynamic code execution
  tmac: true           # hard data-privacy and honesty invariants: zero user data read from databases/caches/files, explicit delivery_guarantee="undeclared", factual exception behavior summaries, explicit concurrency race-freedom caveat, zero innerHTML
  formal: false        # deterministic static AST pattern extraction and snapshot aggregation without distributed consensus or runtime protocol verification
  llm: false           # zero LLM inference; strictly enforces Deterministic Collection Principle from repository ASTs, structured docstrings, and explicit declarations
supersedes: []
related:
  - ADR-0002
  - ADR-0004
  - ADR-0005
  - ADR-0006
  - ADR-0011
  - ADR-0013
  - ADR-0016
  - ADR-0017
  - ADR-0018
pre_yadr_minutes: []
---

# ADR-0019: Persistence Maps (N3), Event Flows (N4), Error Propagation (N10), and Concurrency Maps (N11)

## Context

After Wave 21 ([ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md)) mapped Side Effects (`N1`) and Configuration/Secret References (`N2`), and Wave 22 ([ADR-0018](./ADR-0018-public-surface-compatibility-and-external-dependencies-sbom.md)) mapped Public Surface (`N5`) and External Dependencies/SBOM (`N6`), four core operational architecture surfaces remained invisible inside ATL:

1. **No Persistence & State Map (`N3`)**: Architects could see `db` or `write` effect tags, yet lacked a store-level view connecting readers, writers, schemas, cache invalidation declarations, and snapshot-to-snapshot schema field diffs. Reading live databases or user files to obtain this would violate ATL's static offline invariant.
2. **No Event & Messaging Flow Map (`N4`)**: Repositories publishing or subscribing to events/channels lacked a static map uniting producers, handlers, DTO names, orphan states, and delivery guarantees without assuming external brokers are absent or inferring guarantees that code never declares.
3. **No Error Propagation Map (`N10`)**: Maintainers could not trace declared versus AST-raised exceptions, catch behaviors (`reraised`, `wrapped`, `swallowed`, `logged`, `translated`, etc.), broad exception captures, exception hierarchies, or raises declared by called internal functions.
4. **No Concurrency & Shared Mutable State Map (`N11`)**: Reviewers lacked an explicit static inventory of `async`, threads, processes, locks, and module/class-level shared mutable states paired with readers, writers, and nearby synchronization primitives. Any static report must also state clearly that lock presence or marker absence never proves race-freedom.

Canonical definitions live in [GLOSSARY.md](../GLOSSARY.md).

## Decision

> "We will add four deterministic, AST-derived snapshot maps under each commit payload: **`commit["persistence_map"]` (`N3`)**, **`commit["events_map"]` (`N4`)**, **`commit["errors_map"]` (`N10`)**, and **`commit["concurrency_map"]` (`N11`)**, plus per-module rollup summaries (`persistence_role`, `error_summary`, `concurrency_summary`), enforcing **Deterministic Collection** with zero user data read, explicit absence/undeclared states, factual non-speculative descriptions, and zero `innerHTML` rendering."

### 1. Persistence Map (`N3`: `commit["persistence_map"]`)

- **Static Extraction Only (Zero User Data Read)**:
  - Discover persistence stores (databases, tables, ORM models, JSON/file stores, key-value stores, caches) strictly from tracked ASTs and static declarations. Never open, query, or read live databases, local cache files, or user data payloads.
  - Always attach an explicit `security_notice` stating that zero user data is read.
- **Exact JSON Contract**:
  ```json
  {
    "stores": [
      {
        "id": "<deterministic_store_id>",
        "name": "<store_or_table_or_cache_name>",
        "kind": "<database|table|file|cache|kv|other>",
        "readers": [{"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 12}],
        "writers": [{"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 24}],
        "asymmetry": "balanced | write_only | read_only | schema_mismatch",
        "schema_fields": ["<field_name>"],
        "cache_invalidation_declared": true,
        "cache_invalidation_note": "<factual string when cache lacks declared invalidation, else null>",
        "schema_ref": "<path:line or null>"
      }
    ],
    "unresolved_dynamic": [
      {"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 30, "expression": "<expr>"}
    ],
    "schema_diffs": [
      {
        "store_id": "<deterministic_store_id>",
        "store_name": "<name>",
        "base_commit": "<sha>",
        "head_commit": "<sha>",
        "added_fields": ["<field>"],
        "removed_fields": ["<field>"],
        "changed_fields": [{"field": "<field>", "before": "<repr>", "after": "<repr>"}]
      }
    ],
    "summary": {
      "total_stores": 0,
      "balanced_count": 0,
      "write_only_count": 0,
      "read_only_count": 0,
      "schema_mismatch_count": 0,
      "caches_without_invalidation": 0,
      "unresolved_dynamic_count": 0,
      "schema_diff_count": 0
    },
    "security_notice": "Static AST and schema metadata only. Zero user data or live database records are read."
  }
  ```
- **Per-Module Rollup**:
  - Attach `module["persistence_role"]` summarizing the module's static role (`"none"`, `"reader"`, `"writer"`, `"read_write"`, or `"schema"`).
- **Factual Cache Invalidation Reporting**:
  - Any cache store lacking an explicit invalidation declaration (TTL, clear/invalidate/evict/delete call bound to the store) reports `cache_invalidation_declared: false` with a factual note (never speculating about runtime bugs).

### 2. Events Map (`N4`: `commit["events_map"]`)

- **Static Producer/Handler Extraction**:
  - Extract event channels, producers, handlers, and DTO class names strictly from tracked ASTs (emit/publish/dispatch/subscribe/on decorators and handler registrations). Dynamic channel names or callbacks are emitted in `unresolved_dynamic` without guessing.
- **Exact JSON Contract**:
  ```json
  {
    "events": [
      {
        "channel": "<event_channel_name>",
        "producers": [{"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 10}],
        "handlers": [{"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 22}],
        "dto_name": "<DtoClassName or null>",
        "orphan_state": "paired | producer_only | handler_only",
        "orphan_caveat": "<caveat noting producers or handlers may live in external repositories>",
        "delivery_guarantee": "undeclared"
      }
    ],
    "unresolved_dynamic": [
      {"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 40, "expression": "<expr>"}
    ],
    "summary": {
      "total_events": 0,
      "paired_count": 0,
      "producer_only_count": 0,
      "handler_only_count": 0,
      "undeclared_delivery_count": 0,
      "unresolved_dynamic_count": 0
    },
    "delivery_notice": "Delivery guarantees are reported as \"undeclared\" unless explicitly declared in repository code or configuration. Producer-only or handler-only events may connect to external repositories."
  }
  ```
- **Honest Absence Semantics**:
  - `delivery_guarantee` defaults strictly to `"undeclared"` whenever no explicit guarantee (`at_least_once`, `at_most_once`, `exactly_once`, etc.) is declared.
  - `producer_only` and `handler_only` orphan states always carry an explicit external-repo caveat so static absence inside one repository is never presented as a confirmed broken flow.

### 3. Errors Map (`N10`: `commit["errors_map"]`)

- **Static Error Propagation Extraction**:
  - For each analyzed function/method, collect:
    - `ast_raises`: explicit `raise` statements inside the function body with exception type and `file:line`.
    - `docstring_raises`: exceptions declared in structured docstrings (`Raises:` / `:raises:`).
    - `catches`: `except` handlers with exception type(s), `line`, canonical `behavior` (`"reraise"`, `"wrap"`, `"swallow"`, `"log"`, `"return_fallback"`, `"translate"`, `"other"`), and a factual `factual_summary` describing only observed AST actions.
    - `called_declared_raises`: exceptions declared (`ast_raises` or `docstring_raises`) by statically resolved internal callees.
  - Build `exception_hierarchy` from class inheritance (`base -> subclasses`), collect `broad_catches` (bare `except:` and `except Exception` / `except BaseException`), and list `unresolved_external` callees whose raised exceptions cannot be determined statically.
- **Exact JSON Contract**:
  ```json
  {
    "by_function": {
      "<qualname>": {
        "module": "<mod>",
        "file": "<path>",
        "line": 15,
        "ast_raises": [{"type": "<ExcName>", "line": 18, "is_bare_reraise": false}],
        "docstring_raises": ["<ExcName>"],
        "catches": [
          {
            "types": ["<ExcName>"],
            "line": 22,
            "is_broad": false,
            "behavior": "<reraise|wrap|swallow|log|return_fallback|translate|other>",
            "factual_summary": "<factual AST-derived description of handler actions>"
          }
        ],
        "called_declared_raises": [
          {"callee": "<callee_qualname>", "types": ["<ExcName>"], "line": 19}
        ]
      }
    },
    "exception_hierarchy": {
      "<BaseExceptionName>": ["<SubclassName>"]
    },
    "broad_catches": [
      {"module": "<mod>", "function": "<fn>", "file": "<path>", "line": 22, "types": ["Exception"], "behavior": "<behavior>"}
    ],
    "unresolved_external": [
      {"module": "<mod>", "function": "<fn>", "callee": "<external_call>", "file": "<path>", "line": 19}
    ],
    "summary": {
      "functions_with_raises": 0,
      "functions_with_catches": 0,
      "broad_catch_count": 0,
      "exception_classes": 0,
      "unresolved_external_count": 0
    },
    "caveat": "Static analysis observes only explicit raises, structured docstrings, and resolvable internal calls. External libraries and dynamic dispatch may raise additional undeclared exceptions."
  }
  ```
- **Per-Module Rollup**:
  - Attach `module["error_summary"]` containing `{raise_count, catch_count, broad_catch_count, docstring_raise_count}` for rapid table and inspector display.

### 4. Concurrency Map (`N11`: `commit["concurrency_map"]`)

- **Static Concurrency Marker & Shared State Extraction**:
  - Per module, detect `async def`/`await`/asyncio markers (`has_async`), threading primitives (`has_threads`), multiprocessing/process pool primitives (`has_processes`), synchronization/lock primitives (`has_locks`), and module-level or class-level mutable container/variable state (`has_shared_mutable_state`).
  - Record each marker with `kind`, `symbol`, and `line`.
  - Record each `shared_states` entry with `name`, `scope` (`"module"` or `"class"`), `file`, `line`, `readers`, `writers`, and `nearby_sync` primitives detected in the enclosing module or scope.
- **Exact JSON Contract**:
  ```json
  {
    "by_module": {
      "<module_name>": {
        "has_async": false,
        "has_threads": false,
        "has_processes": false,
        "has_locks": false,
        "has_shared_mutable_state": false,
        "markers": [
          {"kind": "<async|thread|process|lock>", "symbol": "<name>", "line": 12}
        ],
        "shared_states": [
          {
            "name": "<state_name>",
            "scope": "module | class",
            "file": "<path>",
            "line": 5,
            "readers": [{"function": "<fn>", "line": 20}],
            "writers": [{"function": "<fn>", "line": 30}],
            "nearby_sync": ["<lock_or_sync_symbol>"]
          }
        ]
      }
    },
    "summary": {
      "total_modules": 0,
      "async_modules": 0,
      "thread_modules": 0,
      "process_modules": 0,
      "lock_modules": 0,
      "shared_mutable_state_modules": 0,
      "total_shared_states": 0
    },
    "caveat": "Static concurrency markers are observational only. The presence of locks does not guarantee race-freedom, and the absence of markers never proves code is race-free."
  }
  ```
- **Per-Module Rollup**:
  - Attach `module["concurrency_summary"]` containing `{has_async, has_threads, has_processes, has_locks, has_shared_mutable_state, shared_state_count}`.

### 5. Cross-Context Contract Flow

- `code_analysis` extracts raw persistence operations/schemas, event publish/subscribe calls, raise/catch/exception-class nodes, and concurrency markers/shared states strictly from snapshot ASTs via `atl.contracts`.
- `atlas_synthesis` synthesizes `commit["persistence_map"]`, `commit["events_map"]`, `commit["errors_map"]`, `commit["concurrency_map"]`, snapshot `schema_diffs`, and per-module `persistence_role`, `error_summary`, and `concurrency_summary`.
- `publishing` renders corresponding lenses, summaries, notices, and caveats using pure safe DOM construction (zero `innerHTML`).

## Alternatives Considered

### Alternative A: Inspect Live Databases or Local State Files for Persistence Schemas
- **Pros:** Sees runtime migrations not expressed in Python models.
- **Cons:** Risks reading user data, breaks offline reproducibility, and violates repository-only trust boundaries.
- **Why rejected:** Violates zero-user-data and Deterministic Collection invariants.

### Alternative B: Label `producer_only` or `handler_only` Events as Confirmed Defects
- **Pros:** Simpler binary health indicator.
- **Cons:** False positives in microservice or poly-repo architectures where the counterpart lives in another repository.
- **Why rejected:** Report explicit `orphan_state` paired with the external-repo caveat.

### Alternative C: Claim Code Is "Thread-Safe" or "Race-Free" When Locks Exist or Markers Are Absent
- **Pros:** Concise safety badge.
- **Cons:** Static AST detection cannot verify lock acquisition ordering, aliasing, or third-party concurrency.
- **Why rejected:** Always include the mandatory race-freedom caveat in `concurrency_map["caveat"]` and UI surfaces.

## Consequences

### Positive
- Complete static visibility into persistence stores/asymmetries/schema diffs, event channels/orphans/delivery declarations, error propagation/broad catches/hierarchies, and concurrency markers/shared mutable states.
- Consistent honesty invariants prevent overclaiming runtime safety, race-freedom, or cross-repo completeness.
- Deterministic JSON schemas enable clean cross-wave integration with Query, Comparator, Inspector, and Blueprint lenses.

### Negative
- Dynamic SQL strings, computed event channel names, external library exceptions, and runtime aliasing remain outside static resolution and appear explicitly under `unresolved_dynamic` or `unresolved_external`.

### Neutral
- Legacy snapshots without Wave 23 keys degrade gracefully in UI views with explicit unavailable notices.

---

## Domain Model & Data Classification

- **`N3` (`commit["persistence_map"]`)**: `stores`, `unresolved_dynamic`, `schema_diffs`, `summary`, `security_notice`; per-module `persistence_role`.
- **`N4` (`commit["events_map"]`)**: `events` (`channel`, `producers`, `handlers`, `dto_name`, `orphan_state`, `orphan_caveat`, `delivery_guarantee`), `unresolved_dynamic`, `summary`, `delivery_notice`.
- **`N10` (`commit["errors_map"]`)**: `by_function` (`ast_raises`, `docstring_raises`, `catches`, `called_declared_raises`), `exception_hierarchy`, `broad_catches`, `unresolved_external`, `summary`, `caveat`; per-module `error_summary`.
- **`N11` (`commit["concurrency_map"]`)**: `by_module` (`has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, `shared_states`), `summary`, `caveat`; per-module `concurrency_summary`.
- **Derived Data Classification**: Pure static derived metadata from git-tracked source ASTs and structured docstrings; zero live data, zero user records, zero runtime execution.

## Resilience, SRE & Capacity

- **Deterministic Single-Pass Extraction**: `O(AST nodes + symbols)` per snapshot with bounded graph traversal for exception hierarchies and internal callee raise propagation (cycle-safe visited sets).
- **Backward Compatibility**: Older cached Atlas payloads lacking `persistence_map`, `events_map`, `errors_map`, or `concurrency_map` render explicit unavailable notices without throwing errors.
- **SLO Bucket**: `NO_SLO` (local developer tooling and offline/loopback Cockpit synthesis).

## Threat Modeling & Security (TMaC)

| Threat | Mitigation / Hard Invariant |
| :--- | :--- |
| Reading live user data from databases, caches, or local files | Static AST analysis only; `security_notice` explicitly declares zero user data read. |
| False security/reliability assurance on concurrency | Mandatory `caveat` stating lock presence or marker absence never proves race-freedom. |
| False defect claims on cross-repo events or undeclared delivery | `delivery_guarantee` defaults to `"undeclared"`; orphan states include external-repo caveat. |
| XSS from repository names, channel strings, exception messages, or AST expressions | Zero `innerHTML`; all rendering uses `createElement` / `createTextNode` / `textContent`. |

## Compliance Gate

- [x] `N3` (`persistence_map`) contract specifies `stores`, `unresolved_dynamic`, `schema_diffs`, `summary`, `security_notice`, asymmetry states, cache invalidation factuality, and per-module `persistence_role`
- [x] `N4` (`events_map`) contract specifies `events`, `producers`, `handlers`, `dto_name`, `orphan_state` with external-repo caveat, `delivery_guarantee = "undeclared"` when absent, `unresolved_dynamic`, `summary`, `delivery_notice`
- [x] `N10` (`errors_map`) contract specifies `by_function`, `ast_raises`, `docstring_raises`, `catches` with `behavior` and `factual_summary`, `called_declared_raises`, `exception_hierarchy`, `broad_catches`, `unresolved_external`, `summary`, `caveat`, and per-module `error_summary`
- [x] `N11` (`concurrency_map`) contract specifies `by_module`, `has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, `shared_states` with `readers`/`writers`/`nearby_sync`, `summary`, race-freedom `caveat`, and per-module `concurrency_summary`
- [x] All `gates.*` booleans declared; `ddia`, `cross_context`, `sre`, and `tmac` Annex sections completed
- [x] Aligned with [SPEC-0019](../specs/SPEC-0019-persistence-events-error-propagation-and-concurrency-maps.md) and [GLOSSARY.md](../GLOSSARY.md)

## References

- Related ADRs: [ADR-0002](./ADR-0002-shared-kernel-and-published-language-contracts.md), [ADR-0004](./ADR-0004-language-extractor-port-and-python-ast-engine.md), [ADR-0005](./ADR-0005-temporal-atlas-schema-v1-1-and-branch-isolation.md), [ADR-0006](./ADR-0006-offline-cockpit-bundling-and-dossier-exporters.md), [ADR-0011](./ADR-0011-data-truth-metrics-semantics-and-ui-state-coherence.md), [ADR-0013](./ADR-0013-deterministic-context-docs-vertical-traceability-and-deep-views.md), [ADR-0016](./ADR-0016-deterministic-query-comparator-notebook-path-finder-and-cut-simulation.md), [ADR-0017](./ADR-0017-side-effects-purity-and-configuration-secret-references-maps.md), [ADR-0018](./ADR-0018-public-surface-compatibility-and-external-dependencies-sbom.md)
- Related Specs: [SPEC-0019](../specs/SPEC-0019-persistence-events-error-propagation-and-concurrency-maps.md)
- Glossary: [GLOSSARY.md](../GLOSSARY.md)
