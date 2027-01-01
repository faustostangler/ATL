# SPEC-0019: Persistence Maps (N3), Event Flows (N4), Error Propagation (N10), and Concurrency Maps (N11)

**Linked ADR:** [ADR-0019](../adr/ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md)
**Status:** Approved
**Date:** 2027-01-01
**Bounded Context:** `code_analysis`, `atlas_synthesis`, `publishing` (via `atl.contracts` Published Language)

## 1. Overview & Objectives

This specification defines the executable acceptance contract for **Wave 23** of ATL (Code Atlas), implementing [ADR-0019](../adr/ADR-0019-persistence-events-error-propagation-and-concurrency-maps.md):

- **`N3` (`commit["persistence_map"]`)**: Deterministic static map of persistence stores (`stores`), dynamic/unresolved store operations (`unresolved_dynamic`), cross-snapshot schema field diffs (`schema_diffs`), summary counts (`summary`), mandatory zero-user-data `security_notice`, explicit store asymmetry (`balanced`, `write_only`, `read_only`, `schema_mismatch`), factual reporting of caches lacking declared invalidation, and per-module `persistence_role`.
- **`N4` (`commit["events_map"]`)**: Deterministic static map of event channels (`events` with `producers`, `handlers`, `dto_name`, `orphan_state` carrying an external-repo caveat, and `delivery_guarantee` defaulting to `"undeclared"` when absent), `unresolved_dynamic`, `summary`, and `delivery_notice`.
- **`N10` (`commit["errors_map"]`)**: Deterministic static error propagation map (`by_function` with `ast_raises`, `docstring_raises`, `catches` carrying `behavior` and factual `factual_summary`, and `called_declared_raises`), `exception_hierarchy`, `broad_catches`, `unresolved_external`, `summary`, `caveat`, and per-module `error_summary`.
- **`N11` (`commit["concurrency_map"]`)**: Deterministic static concurrency map (`by_module` with `has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, and `shared_states` carrying `readers`, `writers`, and `nearby_sync`), `summary`, mandatory race-freedom `caveat`, and per-module `concurrency_summary`.

### Exit Criteria
1. Per-requirement evidence table linking `N3`, `N4`, `N10`, and `N11` JSON contracts and honesty invariants to implementation diff and passing tests.
2. Passing unit, property, contract, and UI/DOM verification tests covering every schema field, sentinel, and rollup.
3. Real Chrome verification confirming Wave 23 views render cleanly with zero `innerHTML` and all notices/caveats visible.
4. Explicit `"not tested"` declaration listing any deferred or unverified surfaces.

## 2. Domain Invariants, Error Algebra & Vacuity Check

- **Persistence Map (`N3`)**:
  - `commit["persistence_map"]` contains exact top-level keys: `stores`, `unresolved_dynamic`, `schema_diffs`, `summary`, `security_notice`.
  - Zero user data, live databases, or local cache contents are ever read during extraction.
  - Every store specifies `asymmetry` strictly in `{"balanced", "write_only", "read_only", "schema_mismatch"}`.
  - Any cache store lacking a declared invalidation mechanism sets `cache_invalidation_declared = false` with a factual non-speculative `cache_invalidation_note`.
  - `schema_diffs` records `added_fields`, `removed_fields`, and `changed_fields` across snapshots.
  - Every analyzed module carries `persistence_role`.
- **Events Map (`N4`)**:
  - `commit["events_map"]` contains exact top-level keys: `events`, `unresolved_dynamic`, `summary`, `delivery_notice`.
  - Each event carries `channel`, `producers`, `handlers`, `dto_name`, `orphan_state` (`"paired"`, `"producer_only"`, or `"handler_only"`), `orphan_caveat`, and `delivery_guarantee`.
  - When no delivery guarantee is explicitly declared, `delivery_guarantee` equals `"undeclared"`.
  - Every `producer_only` or `handler_only` event carries an explicit caveat noting counterparts may exist in external repositories.
- **Errors Map (`N10`)**:
  - `commit["errors_map"]` contains exact top-level keys: `by_function`, `exception_hierarchy`, `broad_catches`, `unresolved_external`, `summary`, `caveat`.
  - Each `by_function` entry exposes `ast_raises`, `docstring_raises`, `catches` (each with `behavior` and factual `factual_summary`), and `called_declared_raises`.
  - `broad_catches` enumerates bare `except:` and `except Exception` / `except BaseException` handlers.
  - `exception_hierarchy` maps base exception names to discovered subclass names.
  - `unresolved_external` lists called external symbols whose exception surface cannot be determined statically.
  - Every analyzed module carries `error_summary`.
- **Concurrency Map (`N11`)**:
  - `commit["concurrency_map"]` contains exact top-level keys: `by_module`, `summary`, `caveat`.
  - Each `by_module` entry exposes `has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, and `shared_states` (each with `readers`, `writers`, `nearby_sync`).
  - `caveat` explicitly states that lock presence or marker absence never proves race-freedom.
  - Every analyzed module carries `concurrency_summary`.
- **Error Algebra**:
  - Dynamic store names, dynamic event channel names, and unresolvable external callees emit explicit entries in `unresolved_dynamic` or `unresolved_external` rather than failing synthesis or fabricating certainty.
  - Unparseable Python source files emit typed parse diagnostics without producing fabricated empty-safe maps.
  - Legacy snapshots missing Wave 23 keys degrade gracefully in UI views with explicit unavailable notices.
- **Property Invariants**:
  - **Determinism**: Running synthesis twice on the same snapshot yields byte-identical `persistence_map`, `events_map`, `errors_map`, and `concurrency_map` JSON payloads.
  - **Zero User Data Read (`N3`)**: Extraction operates strictly on tracked source ASTs and schema declarations; zero database/file-data reads occur.
  - **Asymmetry Exhaustiveness (`N3`)**: Every store's `asymmetry` belongs to `{"balanced", "write_only", "read_only", "schema_mismatch"}`.
  - **Delivery Honesty (`N4`)**: Whenever no delivery guarantee is declared, `delivery_guarantee == "undeclared"`.
  - **Orphan Caveat Presence (`N4`)**: Whenever `orphan_state in {"producer_only", "handler_only"}`, `orphan_caveat` is non-empty and mentions external repositories.
  - **Factual Catch Summary (`N10`)**: Every catch record's `factual_summary` describes only observed AST handler actions without speculative claims.
  - **Race-Freedom Caveat (`N11`)**: `concurrency_map["caveat"]` is always present and states that neither lock presence nor marker absence proves race-freedom.
- **Vacuity Check (Mandatory)**:
  - [x] Preconditions are satisfiable across repositories containing ORM/file/cache stores, schema changes, event emit/subscribe handlers, exception classes and handlers, and async/thread/process/lock/shared-state modules.
  - [x] Every postcondition fails on a defective implementation (missing top-level key, missing `security_notice`, missing `delivery_guarantee = "undeclared"`, missing external-repo caveat on orphan events, missing `factual_summary` on catches, missing `broad_catches`, missing `nearby_sync`, missing race-freedom caveat, missing per-module rollups).
  - [x] Zero dead or unreachable acceptance IDs across `N3`, `N4`, `N10`, and `N11`.

## 3. Verification Strategy

- **Unit & Contract Tests (`code_analysis`, `atlas_synthesis`)**:
  - Assert exact top-level and nested JSON shapes for `commit["persistence_map"]`, `commit["events_map"]`, `commit["errors_map"]`, and `commit["concurrency_map"]`.
  - Assert per-module rollups: `persistence_role`, `error_summary`, and `concurrency_summary`.
  - Test `balanced`, `write_only`, `read_only`, and `schema_mismatch` store states, caches without declared invalidation, dynamic store access (`unresolved_dynamic`), and cross-snapshot `schema_diffs`.
  - Test paired, `producer_only`, and `handler_only` events, DTO extraction, `delivery_guarantee == "undeclared"`, external-repo caveat, and `unresolved_dynamic`.
  - Test `ast_raises`, `docstring_raises`, catch behaviors and `factual_summary`, `called_declared_raises` propagation, `exception_hierarchy`, `broad_catches`, and `unresolved_external`.
  - Test `has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, `shared_states` with `readers`/`writers`/`nearby_sync`, and the race-freedom caveat.
- **Determinism Test**:
  - Serialize Wave 23 payloads twice from identical snapshots and assert exact equality.
- **UI / DOM Verification (`publishing`)**:
  - Verify rendered views display all Wave 23 notices/caveats (`security_notice`, `delivery_notice`, `errors_map.caveat`, `concurrency_map.caveat`) with zero `innerHTML`.

## 4. Executable Acceptance Criteria Matrix

| ID | Requirement Summary | Verification Target |
| :--- | :--- | :--- |
| `N3` | `commit["persistence_map"]` with `stores`, `unresolved_dynamic`, `schema_diffs`, `summary`, `security_notice` (zero user data read); explicit `balanced`/`write_only`/`read_only`/`schema_mismatch`; factual cache-without-invalidation notice; per-module `persistence_role` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N4` | `commit["events_map"]` with `events` (`producers`, `handlers`, `dto_name`, `orphan_state` with external-repo caveat, `delivery_guarantee = "undeclared"` when absent), `unresolved_dynamic`, `summary`, `delivery_notice` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N10` | `commit["errors_map"]` with `by_function` (`ast_raises`, `docstring_raises`, `catches` with `behavior` and `factual_summary`, `called_declared_raises`), `exception_hierarchy`, `broad_catches`, `unresolved_external`, `summary`, `caveat`; per-module `error_summary` | `code_analysis` + `atlas_synthesis` + `publishing` |
| `N11` | `commit["concurrency_map"]` with `by_module` (`has_async`, `has_threads`, `has_processes`, `has_locks`, `has_shared_mutable_state`, `markers`, `shared_states` with `readers`/`writers`/`nearby_sync`), `summary`, race-freedom `caveat`; per-module `concurrency_summary` | `code_analysis` + `atlas_synthesis` + `publishing` |

### Detailed Core Scenarios (Given-When-Then)

#### `N3`: Write-Only Cache Without Declared Invalidation
- **Given**: A module writes entries to a cache store `session_cache` with zero static read calls and zero declared invalidation calls or TTL.
- **When**: `N3` synthesis runs.
- **Then**: `session_cache` appears in `persistence_map["stores"]` with `asymmetry = "write_only"`, `cache_invalidation_declared = false`, a factual `cache_invalidation_note`, and non-empty `security_notice`; module carries `persistence_role = "writer"`.

#### `N4`: Producer-Only Event with Undeclared Delivery
- **Given**: A module emits `"order.created"` using `OrderCreatedEvent` with no handler inside the repository and no declared delivery guarantee.
- **When**: `N4` synthesis runs.
- **Then**: `events_map["events"]` includes `"order.created"` with `dto_name = "OrderCreatedEvent"`, `orphan_state = "producer_only"`, an `orphan_caveat` referencing external repositories, and `delivery_guarantee = "undeclared"`.

#### `N10`: Broad Catch and Callee Raise Propagation
- **Given**: Function `load_user` calls internal helper `fetch_row` (which raises `NotFoundError` in AST) and wraps the call in `except Exception: return None`.
- **When**: `N10` synthesis runs.
- **Then**: `errors_map["by_function"]["...load_user"]` lists `fetch_row` under `called_declared_raises` with `NotFoundError`, records the catch in `catches` with `is_broad = true`, `behavior = "return_fallback"`, and a factual `factual_summary`, and mirrors the handler in `errors_map["broad_catches"]`.

#### `N11`: Shared Mutable State With Nearby Lock
- **Given**: Module `worker.py` defines module-level `_CACHE = {}`, spawns a `threading.Thread`, acquires `threading.Lock()`, reads `_CACHE` in `get_item`, and writes `_CACHE` in `set_item`.
- **When**: `N11` synthesis runs.
- **Then**: `concurrency_map["by_module"]["worker"]` sets `has_threads = true`, `has_locks = true`, `has_shared_mutable_state = true`, populates `shared_states` for `_CACHE` with `readers`, `writers`, and `nearby_sync`, and `concurrency_map["caveat"]` states lock presence never proves race-freedom.

## 5. Boundary & Clamp Table

| Surface / Parameter | Boundary / Domain | Expected Invariant |
| :--- | :--- | :--- |
| `persistence_map.stores[].asymmetry` | `balanced`, `write_only`, `read_only`, `schema_mismatch` | Exact closed set; zero unspecified values |
| `persistence_map.security_notice` | Always non-empty | Explicitly states zero user data read |
| `events_map.events[].delivery_guarantee` | Absent declaration | Exact string `"undeclared"` |
| `events_map.events[].orphan_state` | `paired`, `producer_only`, `handler_only` | Non-paired states always carry external-repo caveat |
| `errors_map.by_function[].catches[].behavior` | `reraise`, `wrap`, `swallow`, `log`, `return_fallback`, `translate`, `other` | Exact closed set paired with factual `factual_summary` |
| `errors_map.broad_catches` | Bare `except:`, `Exception`, `BaseException` | Every broad catch indexed with `file:line` |
| `concurrency_map.caveat` | Always non-empty | States lock presence and marker absence never prove race-freedom |
| Unparseable / dynamic targets | Non-literal store/channel or external callee | Recorded in `unresolved_dynamic` or `unresolved_external` |

## 6. Resilience & Failure Mode Scenarios

- **Dynamic Store or Channel Names**: Recorded in `unresolved_dynamic` with `file:line` and expression text instead of silently dropped.
- **Cyclic Exception Inheritance or Call Graphs**: Visited-set traversal guarantees termination without infinite recursion.
- **Legacy Snapshot Without Wave 23 Maps**: UI renders honest unavailable notices without runtime exceptions or fabricated zeros.
- **Zero-Finding Repository**: Maps emit valid empty collections (`[]` / `{}`) alongside zeroed `summary` counts and preserved notices/caveats.

## 7. Regression Anchors

- Wave 22 `N5` (`public_surface`, `COMPAT_RULES_VERSION = "1.0.0"`) and `N6` (`external_deps`, `"License missing"`, `"No vulnerability assessment"`) remain intact.
- Wave 21 `N1` (`Effects & Purity`) and `N2` (`Configuration` & secret redaction) remain intact.
- Wave 20 `#tab-investigate` sub-modes remain intact.

## 8. Observability, Security & TCB Debt Ledger

- **Telemetry**: Zero external runtime telemetry; all extraction, synthesis, and rendering execute offline over tracked snapshot artifacts.
- **Security (TMaC)**: Zero user data read from databases/caches/files, explicit `"undeclared"` delivery state, external-repo orphan caveats, factual error handler summaries, mandatory concurrency race-freedom caveat, and zero `innerHTML`.
- **TCB Debt Ledger ([tcb_debt.md](./tcb_debt.md))**: None in Wave 23.
