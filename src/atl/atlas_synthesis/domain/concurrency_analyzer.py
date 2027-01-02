"""Deterministic AST-based Concurrency & Shared Mutable State analyzer (`N11`).

Responsibility:
    Detect static concurrency markers (`async def`, `await`, task spawns,
    threads, processes, locks, queues) and module-level or class-level mutable
    state paired with readers, writers, and nearby synchronization primitives
    strictly from repository Python source ASTs.

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `typing`).

Public exports:
    `CONCURRENCY_CAVEAT`, `MARKER_KINDS`, `analyze_commit_concurrency`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

CONCURRENCY_CAVEAT: str = (
    "Presence of locks or absence of markers does not prove race-freedom; "
    "real execution order requires runtime artifacts."
)

MARKER_KINDS: tuple[str, ...] = (
    "async_def",
    "await",
    "task_spawn",
    "thread",
    "process",
    "lock",
    "queue",
    "global_mutable",
    "class_mutable",
)

CONCURRENCY_NATURAL_LEVEL: str = "Z1/Z3 (functions, locks, threads & shared state)"

CONCURRENCY_MARKERS_SEARCHED: tuple[str, ...] = MARKER_KINDS

_TASK_SPAWN_APIS: frozenset[str] = frozenset(
    {
        "asyncio.create_task",
        "asyncio.gather",
        "asyncio.TaskGroup",
        "asyncio.ensure_future",
        "asyncio.wait",
        "asyncio.wait_for",
        "asyncio.run",
        "anyio.create_task_group",
    }
)
_THREAD_APIS: frozenset[str] = frozenset(
    {
        "threading.Thread",
        "threading.Timer",
        "concurrent.futures.ThreadPoolExecutor",
        "asyncio.to_thread",
    }
)
_PROCESS_APIS: frozenset[str] = frozenset(
    {
        "multiprocessing.Process",
        "multiprocessing.Pool",
        "concurrent.futures.ProcessPoolExecutor",
    }
)
_LOCK_APIS: frozenset[str] = frozenset(
    {
        "threading.Lock",
        "threading.RLock",
        "threading.Event",
        "threading.Semaphore",
        "threading.BoundedSemaphore",
        "threading.Condition",
        "threading.Barrier",
        "asyncio.Lock",
        "asyncio.Event",
        "asyncio.Semaphore",
        "asyncio.Condition",
        "multiprocessing.Lock",
        "multiprocessing.RLock",
        "multiprocessing.Semaphore",
        "multiprocessing.Event",
        "multiprocessing.Condition",
    }
)
_QUEUE_APIS: frozenset[str] = frozenset(
    {
        "queue.Queue",
        "queue.LifoQueue",
        "queue.PriorityQueue",
        "queue.SimpleQueue",
        "asyncio.Queue",
        "multiprocessing.Queue",
        "multiprocessing.SimpleQueue",
    }
)
_MUTABLE_CONSTRUCTORS: frozenset[str] = frozenset(
    {
        "list",
        "dict",
        "set",
        "bytearray",
        "deque",
        "defaultdict",
        "Counter",
        "OrderedDict",
        "collections.deque",
        "collections.defaultdict",
        "collections.Counter",
        "collections.OrderedDict",
    }
)
_MUTATING_METHODS: frozenset[str] = frozenset(
    {
        "append",
        "extend",
        "insert",
        "pop",
        "remove",
        "clear",
        "update",
        "setdefault",
        "add",
        "discard",
        "popitem",
        "sort",
        "reverse",
    }
)
_SKIP_GLOBAL_NAMES: frozenset[str] = frozenset({"__all__", "__slots__"})


@dataclass(slots=True)
class _SharedState:
    """Tracked module-global or class-level mutable state container."""

    name: str
    attr_name: str
    class_name: str | None
    scope: str
    path: str
    lineno: int
    readers: list[dict[str, Any]] = field(default_factory=list)
    writers: list[dict[str, Any]] = field(default_factory=list)


def _dotted_name(node: ast.AST) -> str | None:
    """Return dotted attribute chain for `Name` or `Attribute` AST nodes."""
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _safe_unparse(node: ast.AST) -> str:
    """Return bounded source text for an AST expression node."""
    try:
        text = ast.unparse(node)
    except Exception:
        return "<expr>"
    return text if len(text) <= 120 else text[:117] + "..."


def _collect_import_aliases(tree: ast.Module) -> dict[str, str]:
    """Build local-alias to canonical dotted-name mapping from imports."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name
                aliases[local] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                local = alias.asname or alias.name
                aliases[local] = f"{node.module}.{alias.name}"
    return aliases


def _canonical_api(raw_name: str, aliases: Mapping[str, str]) -> str:
    """Resolve a dotted call expression using collected import aliases."""
    if raw_name in aliases:
        return aliases[raw_name]
    parts = raw_name.split(".")
    if parts[0] in aliases:
        return ".".join([aliases[parts[0]], *parts[1:]])
    return raw_name


def _is_mutable_expr(node: ast.AST | None, aliases: Mapping[str, str]) -> bool:
    """Return True when an initializer expression creates a mutable container."""
    if node is None:
        return False
    if isinstance(node, (ast.List, ast.Dict, ast.Set)):
        return True
    if isinstance(node, ast.Call):
        raw = _dotted_name(node.func)
        if raw is not None:
            resolved = _canonical_api(raw, aliases)
            if resolved in _MUTABLE_CONSTRUCTORS or raw in _MUTABLE_CONSTRUCTORS:
                return True
    return False


def _extract_assign_target_name(stmt: ast.stmt) -> str | None:
    """Return simple variable name from single-target `Assign` or `AnnAssign`."""
    if (
        isinstance(stmt, ast.Assign)
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], ast.Name)
    ):
        return stmt.targets[0].id
    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
        return stmt.target.id
    return None


def _extract_assign_value(stmt: ast.stmt) -> ast.AST | None:
    """Return value expression from `Assign` or `AnnAssign` statements."""
    if isinstance(stmt, ast.Assign):
        return stmt.value
    if isinstance(stmt, ast.AnnAssign):
        return stmt.value
    return None


def _is_class_attr_match(
    node: ast.Attribute,
    state: _SharedState,
    enclosing_class: str | None,
) -> bool:
    """Return True when an attribute node references the tracked class attribute."""
    if node.attr != state.attr_name:
        return False
    if isinstance(node.value, ast.Name):
        if node.value.id == state.class_name:
            return True
        if enclosing_class == state.class_name and node.value.id in ("self", "cls"):
            return True
    return False


def _record_accesses_in_function(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    fn_qname: str,
    enclosing_class: str | None,
    states: Sequence[_SharedState],
) -> None:
    """Populate reader and writer references for shared states inside one function."""
    if not states:
        return

    global_states = {s.attr_name: s for s in states if s.scope == "module_global"}
    class_states = [s for s in states if s.scope == "class_attr"]

    # Collect declared `global` names so plain reassignment is treated as a write.
    declared_globals: set[str] = set()
    for node in ast.walk(fn_node):
        if isinstance(node, ast.Global):
            declared_globals.update(node.names)

    writer_node_ids: set[int] = set()

    def _add_unique(bucket: list[dict[str, Any]], lineno: int) -> None:
        entry = {"fn": fn_qname, "lineno": lineno}
        if entry not in bucket:
            bucket.append(entry)

    def _mark_target_write(target: ast.AST, lineno: int) -> None:
        if isinstance(target, ast.Subscript):
            base = target.value
            if isinstance(base, ast.Name) and base.id in global_states:
                _add_unique(global_states[base.id].writers, lineno)
                writer_node_ids.add(id(base))
            elif isinstance(base, ast.Attribute):
                for cs in class_states:
                    if _is_class_attr_match(base, cs, enclosing_class):
                        _add_unique(cs.writers, lineno)
                        writer_node_ids.add(id(base))
        elif isinstance(target, ast.Name):
            if target.id in global_states and target.id in declared_globals:
                _add_unique(global_states[target.id].writers, lineno)
                writer_node_ids.add(id(target))
        elif isinstance(target, ast.Attribute):
            for cs in class_states:
                if _is_class_attr_match(target, cs, enclosing_class):
                    _add_unique(cs.writers, lineno)
                    writer_node_ids.add(id(target))

    def _visit(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return

        if isinstance(node, ast.Assign):
            for target in node.targets:
                _mark_target_write(target, node.lineno)
        elif isinstance(node, ast.AugAssign):
            _mark_target_write(node.target, node.lineno)
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                _mark_target_write(target, node.lineno)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _MUTATING_METHODS
        ):
            receiver = node.func.value
            if isinstance(receiver, ast.Name) and receiver.id in global_states:
                _add_unique(global_states[receiver.id].writers, node.lineno)
                writer_node_ids.add(id(receiver))
            elif isinstance(receiver, ast.Attribute):
                for cs in class_states:
                    if _is_class_attr_match(receiver, cs, enclosing_class):
                        _add_unique(cs.writers, node.lineno)
                        writer_node_ids.add(id(receiver))

        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and id(node) not in writer_node_ids
            and node.id in global_states
        ):
            _add_unique(global_states[node.id].readers, node.lineno)
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Load)
            and id(node) not in writer_node_ids
        ):
            for cs in class_states:
                if _is_class_attr_match(node, cs, enclosing_class):
                    _add_unique(cs.readers, node.lineno)

        for child in ast.iter_child_nodes(node):
            _visit(child)

    for stmt in fn_node.body:
        _visit(stmt)


def _analyze_module(
    mod_name: str,
    repo_path: str,
    source: str,
) -> tuple[bool, int, int, dict[str, Any] | None]:
    """Analyze a single Python module and return parse stats plus active concurrency record."""
    try:
        tree = ast.parse(source, filename=repo_path)
    except SyntaxError:
        return False, 0, 0, None

    class_count = sum(1 for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
    function_count = sum(
        1 for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )

    aliases = _collect_import_aliases(tree)
    markers: list[dict[str, Any]] = []
    shared_states: list[_SharedState] = []
    sync_apis: set[str] = set()
    has_async = False
    has_threads = False
    has_processes = False
    has_locks = False

    # First pass: collect module-level and class-level mutable container declarations.
    for stmt in tree.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            name = _extract_assign_target_name(stmt)
            value = _extract_assign_value(stmt)
            if name and name not in _SKIP_GLOBAL_NAMES and _is_mutable_expr(value, aliases):
                shared_states.append(
                    _SharedState(
                        name=name,
                        attr_name=name,
                        class_name=None,
                        scope="module_global",
                        path=repo_path,
                        lineno=stmt.lineno,
                    )
                )
                markers.append(
                    {
                        "kind": "global_mutable",
                        "api": name,
                        "symbol": name,
                        "lineno": stmt.lineno,
                        "expression": _safe_unparse(stmt),
                    }
                )
        elif isinstance(stmt, ast.ClassDef):
            for c_stmt in stmt.body:
                if isinstance(c_stmt, (ast.Assign, ast.AnnAssign)):
                    attr = _extract_assign_target_name(c_stmt)
                    value = _extract_assign_value(c_stmt)
                    if attr and attr not in _SKIP_GLOBAL_NAMES and _is_mutable_expr(value, aliases):
                        fq = f"{stmt.name}.{attr}"
                        shared_states.append(
                            _SharedState(
                                name=fq,
                                attr_name=attr,
                                class_name=stmt.name,
                                scope="class_attr",
                                path=repo_path,
                                lineno=c_stmt.lineno,
                            )
                        )
                        markers.append(
                            {
                                "kind": "class_mutable",
                                "api": fq,
                                "symbol": fq,
                                "lineno": c_stmt.lineno,
                                "expression": _safe_unparse(c_stmt),
                            }
                        )

    # Second pass: scan concurrency markers and shared state accesses across scopes.
    def _scan_node(node: ast.AST, current_fn: str, current_class: str | None) -> None:
        nonlocal has_async, has_threads, has_processes, has_locks

        if isinstance(node, ast.ClassDef):
            for child in node.body:
                _scan_node(child, current_fn, node.name)
            return

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_qname = f"{current_class}.{node.name}" if current_class else node.name
            if isinstance(node, ast.AsyncFunctionDef):
                has_async = True
                markers.append(
                    {
                        "kind": "async_def",
                        "api": "async def",
                        "symbol": fn_qname,
                        "lineno": node.lineno,
                        "expression": f"async def {fn_qname}(...)",
                    }
                )
            _record_accesses_in_function(node, fn_qname, current_class, shared_states)
            for child in node.body:
                _scan_node(child, fn_qname, current_class)
            return

        if isinstance(node, ast.Await):
            has_async = True
            markers.append(
                {
                    "kind": "await",
                    "api": "await",
                    "symbol": current_fn,
                    "lineno": node.lineno,
                    "expression": _safe_unparse(node),
                }
            )
        elif isinstance(node, ast.Call):
            raw_callee = _dotted_name(node.func)
            if raw_callee is not None:
                api = _canonical_api(raw_callee, aliases)
                if api in _TASK_SPAWN_APIS:
                    has_async = True
                    markers.append(
                        {
                            "kind": "task_spawn",
                            "api": api,
                            "symbol": current_fn,
                            "lineno": node.lineno,
                            "expression": _safe_unparse(node),
                        }
                    )
                elif api in _THREAD_APIS:
                    has_threads = True
                    markers.append(
                        {
                            "kind": "thread",
                            "api": api,
                            "symbol": current_fn,
                            "lineno": node.lineno,
                            "expression": _safe_unparse(node),
                        }
                    )
                elif api in _PROCESS_APIS:
                    has_processes = True
                    markers.append(
                        {
                            "kind": "process",
                            "api": api,
                            "symbol": current_fn,
                            "lineno": node.lineno,
                            "expression": _safe_unparse(node),
                        }
                    )
                elif api in _LOCK_APIS:
                    has_locks = True
                    sync_apis.add(api)
                    markers.append(
                        {
                            "kind": "lock",
                            "api": api,
                            "symbol": current_fn,
                            "lineno": node.lineno,
                            "expression": _safe_unparse(node),
                        }
                    )
                elif api in _QUEUE_APIS:
                    markers.append(
                        {
                            "kind": "queue",
                            "api": api,
                            "symbol": current_fn,
                            "lineno": node.lineno,
                            "expression": _safe_unparse(node),
                        }
                    )

        for sub_node in ast.iter_child_nodes(node):
            _scan_node(sub_node, current_fn, current_class)

    for top_stmt in tree.body:
        _scan_node(top_stmt, "<module>", None)

    has_shared_mutable_state = bool(shared_states)
    if not (markers or shared_states):
        return True, class_count, function_count, None

    markers.sort(key=lambda item: (item["lineno"], item["kind"], item["api"], item["symbol"]))
    nearby_sync = sorted(sync_apis)
    serialized_states = [
        {
            "name": st.name,
            "scope": st.scope,
            "path": st.path,
            "lineno": st.lineno,
            "readers": sorted(st.readers, key=lambda r: (r["lineno"], r["fn"])),
            "writers": sorted(st.writers, key=lambda w: (w["lineno"], w["fn"])),
            "nearby_sync": nearby_sync,
        }
        for st in sorted(shared_states, key=lambda item: (item.lineno, item.name))
    ]

    return (
        True,
        class_count,
        function_count,
        {
            "module": mod_name,
            "path": repo_path,
            "has_async": has_async,
            "has_threads": has_threads,
            "has_processes": has_processes,
            "has_locks": has_locks,
            "has_shared_mutable_state": has_shared_mutable_state,
            "markers": markers,
            "shared_states": serialized_states,
        },
    )


def analyze_commit_concurrency(modules: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Analyze Python modules for concurrency markers and shared mutable state (`N11`).

    Args:
        modules: Sequence of module mappings containing `module_name`,
            `repo_path`, and optional `source` text.

    Returns:
        Dictionary with keys `concurrency_map` and `module_summaries` conforming
        to the Wave 23b shared contract.
    """
    sorted_modules = sorted(modules, key=lambda m: str(m.get("module_name", "")))
    by_module: dict[str, dict[str, Any]] = {}
    module_summaries: dict[str, dict[str, Any]] = {}

    async_modules = 0
    thread_modules = 0
    process_modules = 0
    lock_modules = 0
    shared_mutable_modules = 0
    total_markers = 0
    total_shared_states = 0
    analyzed_modules = 0
    analyzed_classes = 0
    analyzed_functions = 0

    for mod in sorted_modules:
        mod_name = str(mod.get("module_name", ""))
        repo_path = str(mod.get("repo_path", ""))
        source = mod.get("source")
        if isinstance(source, str) and source:
            parsed_ok, mod_classes, mod_functions, entry = _analyze_module(
                mod_name, repo_path, source
            )
            if parsed_ok:
                analyzed_modules += 1
                analyzed_classes += mod_classes
                analyzed_functions += mod_functions
        else:
            entry = None
        if entry is None:
            module_summaries[mod_name] = {
                "has_async": False,
                "has_threads": False,
                "has_processes": False,
                "has_locks": False,
                "has_shared_mutable_state": False,
                "marker_count": 0,
                "shared_state_count": 0,
            }
            continue

        mod_id = f"mod:{mod_name}"
        by_module[mod_id] = entry
        marker_count = len(entry["markers"])
        shared_state_count = len(entry["shared_states"])
        module_summaries[mod_name] = {
            "has_async": entry["has_async"],
            "has_threads": entry["has_threads"],
            "has_processes": entry["has_processes"],
            "has_locks": entry["has_locks"],
            "has_shared_mutable_state": entry["has_shared_mutable_state"],
            "marker_count": marker_count,
            "shared_state_count": shared_state_count,
        }

        if entry["has_async"]:
            async_modules += 1
        if entry["has_threads"]:
            thread_modules += 1
        if entry["has_processes"]:
            process_modules += 1
        if entry["has_locks"]:
            lock_modules += 1
        if entry["has_shared_mutable_state"]:
            shared_mutable_modules += 1
        total_markers += marker_count
        total_shared_states += shared_state_count

    return {
        "concurrency_map": {
            "by_module": by_module,
            "analysis_scope": {
                "natural_level": CONCURRENCY_NATURAL_LEVEL,
                "analyzed_modules": analyzed_modules,
                "total_modules": len(sorted_modules),
                "analyzed_classes": analyzed_classes,
                "analyzed_functions": analyzed_functions,
                "markers_searched": list(CONCURRENCY_MARKERS_SEARCHED),
            },
            "summary": {
                "async_modules": async_modules,
                "thread_modules": thread_modules,
                "process_modules": process_modules,
                "lock_modules": lock_modules,
                "shared_mutable_modules": shared_mutable_modules,
                "total_markers": total_markers,
                "total_shared_states": total_shared_states,
            },
            "caveat": CONCURRENCY_CAVEAT,
        },
        "module_summaries": module_summaries,
    }


__all__: list[str] = [
    "CONCURRENCY_CAVEAT",
    "CONCURRENCY_MARKERS_SEARCHED",
    "CONCURRENCY_NATURAL_LEVEL",
    "MARKER_KINDS",
    "analyze_commit_concurrency",
]
