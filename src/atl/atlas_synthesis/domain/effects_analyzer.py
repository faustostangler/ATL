"""Deterministic AST-based Side Effects & Purity analyzer (`N1`).

Responsibility:
    Classify Python module and callable side effects using the versioned
    auditable API table (`EFFECTS_TABLE_VERSION = "1.0.0"`), detect dynamic
    unresolved calls (`unknown_dynamic`), recognize explicit purity and effect
    declarations, compute shortest boundary call paths to effectful callables,
    and aggregate commit/context summaries with explicit denominators.

Key dependencies:
    Standard library only (`ast`, `collections`, `dataclasses`, `re`, `typing`).

Public exports:
    `EFFECTS_TABLE_VERSION`, `EFFECT_CATEGORIES`, `PURITY_STATES`,
    `EFFECTS_API_TABLE`, `analyze_module_effects`,
    `compute_effect_boundary_paths`, `summarize_commit_effects`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import re
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

EFFECTS_TABLE_VERSION: str = "1.0.0"

EFFECT_CATEGORIES: tuple[str, ...] = (
    "read",
    "write",
    "network",
    "process",
    "time",
    "random",
    "env",
    "ui",
    "db",
    "queue",
)

PURITY_STATES: tuple[str, ...] = (
    "declared_pure",
    "no_known_effect_collected",
    "has_known_effects",
    "unknown_dynamic_effect",
    "declared_pure_conflict",
)

EFFECTS_API_TABLE: dict[str, tuple[str, str]] = {
    # Filesystem & stream reads
    "open": ("read", "filesystem_read"),
    "Path.read_text": ("read", "filesystem_read"),
    "Path.read_bytes": ("read", "filesystem_read"),
    "read": ("read", "stream_read"),
    # Filesystem & stream writes
    "Path.write_text": ("write", "filesystem_write"),
    "Path.write_bytes": ("write", "filesystem_write"),
    "mkdir": ("write", "filesystem_write"),
    "unlink": ("write", "filesystem_write"),
    "os.replace": ("write", "filesystem_write"),
    "os.remove": ("write", "filesystem_write"),
    "shutil.*": ("write", "filesystem_write"),
    "tempfile.*": ("write", "filesystem_write"),
    # Process execution
    "subprocess.run": ("process", "subprocess"),
    "subprocess.Popen": ("process", "subprocess"),
    "os.system": ("process", "shell_exec"),
    # Network & HTTP
    "urllib.request.urlopen": ("network", "http_request"),
    "http.client.*": ("network", "http_client"),
    "socket.*": ("network", "socket"),
    "requests.*": ("network", "http_request"),
    "httpx.*": ("network", "http_request"),
    "ThreadingHTTPServer": ("network", "http_server"),
    "HTTPServer": ("network", "http_server"),
    # Clock & sleep
    "datetime.now": ("time", "wall_clock"),
    "datetime.utcnow": ("time", "wall_clock"),
    "time.time": ("time", "wall_clock"),
    "time.monotonic": ("time", "monotonic_clock"),
    "time.sleep": ("time", "sleep"),
    # Randomness & entropy
    "random.*": ("random", "prng"),
    "secrets.*": ("random", "csprng"),
    "uuid.uuid4": ("random", "uuid_random"),
    # Environment variables
    "os.getenv": ("env", "env_read"),
    "os.environ.get": ("env", "env_read"),
    "os.environ": ("env", "env_access"),
    # User interface & console I/O
    "print": ("ui", "stdout"),
    "input": ("ui", "stdin"),
    "console.print": ("ui", "console_output"),
    "webbrowser.open": ("ui", "browser_open"),
    # Database & cache drivers
    "sqlite3.connect": ("db", "sqlite"),
    "psycopg.*": ("db", "postgres"),
    "redis.*": ("db", "redis"),
    # Message brokers & task queues
    "celery.*": ("queue", "celery"),
    "pika.*": ("queue", "amqp"),
}

_WILDCARD_PREFIXES: tuple[tuple[str, str, str], ...] = tuple(
    (pattern[:-1], category, label)
    for pattern, (category, label) in EFFECTS_API_TABLE.items()
    if pattern.endswith(".*")
)

_EXACT_PATTERNS: dict[str, tuple[str, str]] = {
    pattern: entry for pattern, entry in EFFECTS_API_TABLE.items() if not pattern.endswith(".*")
}

_DYNAMIC_CALL_NAMES: frozenset[str] = frozenset(
    {"eval", "exec", "importlib.import_module", "__import__"}
)

_NETWORK_SERVER_REFS: frozenset[str] = frozenset({"ThreadingHTTPServer", "HTTPServer"})

_PURITY_DOC_RE = re.compile(r"^\s*Purity:\s*pure\b", re.IGNORECASE | re.MULTILINE)
_EFFECTS_NONE_RE = re.compile(r"^\s*Effects:\s*none\b", re.IGNORECASE | re.MULTILINE)
_EFFECTS_LIST_RE = re.compile(r"^\s*Effects:\s*([a-zA-Z_,\s]+)$", re.IGNORECASE | re.MULTILINE)
_WRITE_MODE_CHARS: frozenset[str] = frozenset({"w", "a", "x", "+"})
_VALID_CATEGORIES_SET: frozenset[str] = frozenset(EFFECT_CATEGORIES)


@dataclass(slots=True)
class _ScopeRecord:
    """Mutable accumulator for effect evidence within one module or callable."""

    declared_pure: bool = False
    effects: list[dict[str, Any]] = field(default_factory=list)
    unknown_calls: list[dict[str, Any]] = field(default_factory=list)
    _seen_effects: set[tuple[str, int, str, str]] = field(default_factory=set)
    _seen_unknown: set[tuple[str, int, str]] = field(default_factory=set)

    def add_effect(self, repo_path: str, line: int, api: str, category: str) -> None:
        """Append a deduplicated effect evidence entry."""
        key = (repo_path, line, api, category)
        if key in self._seen_effects:
            return
        self._seen_effects.add(key)
        self.effects.append(
            {
                "file": repo_path,
                "line": line,
                "api": api,
                "category": category,
            }
        )

    def add_unknown(
        self,
        repo_path: str,
        line: int,
        api: str,
        expression: str,
    ) -> None:
        """Append a deduplicated dynamic unresolved call entry."""
        key = (repo_path, line, expression)
        if key in self._seen_unknown:
            return
        self._seen_unknown.add(key)
        self.unknown_calls.append(
            {
                "file": repo_path,
                "line": line,
                "api": api,
                "expression": expression,
                "resolution": "unknown_dynamic",
            }
        )

    def resolve_purity_state(self) -> str:
        """Resolve one of the five canonical purity states from collected evidence."""
        has_known = bool(self.effects)
        has_unknown = bool(self.unknown_calls)
        if self.declared_pure:
            return "declared_pure_conflict" if (has_known or has_unknown) else "declared_pure"
        if has_unknown and not has_known:
            return "unknown_dynamic_effect"
        if has_known:
            return "has_known_effects"
        return "no_known_effect_collected"


def _empty_category_counts() -> dict[str, int]:
    """Return zero-initialized counts for all 10 canonical effect categories."""
    return {cat: 0 for cat in EFFECT_CATEGORIES}


def _empty_purity_summary() -> dict[str, int]:
    """Return zero-initialized counts for all 5 canonical purity states."""
    return {state: 0 for state in PURITY_STATES}


def _dotted_name(node: ast.AST) -> str | None:
    """Extract a dotted identifier chain from `Name`/`Attribute` AST nodes."""
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _resolve_alias(name: str, aliases: dict[str, str]) -> str:
    """Resolve the leading identifier of a dotted name via active import aliases."""
    head, sep, tail = name.partition(".")
    mapped = aliases.get(head)
    if mapped is None:
        return name
    return f"{mapped}{sep}{tail}" if sep else mapped


def _collect_import_aliases(
    body: Sequence[ast.stmt],
    base_aliases: dict[str, str],
) -> dict[str, str]:
    """Extend `base_aliases` with `import` and `from ... import` bindings in `body`."""
    aliases = dict(base_aliases)
    for stmt in body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bound = alias.asname or alias.name.split(".", 1)[0]
                target = alias.name if alias.asname else bound
                aliases[bound] = target
        elif isinstance(stmt, ast.ImportFrom) and stmt.module:
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                aliases[bound] = f"{stmt.module}.{alias.name}"
    return aliases


def _match_api_pattern(resolved: str) -> tuple[str, str] | None:
    """Match a resolved call or attribute chain against `EFFECTS_API_TABLE`."""
    if resolved in _EXACT_PATTERNS:
        return resolved, _EXACT_PATTERNS[resolved][0]

    # Match wildcard module prefixes such as `requests.*` or `shutil.*`.
    for prefix, category, _label in _WILDCARD_PREFIXES:
        if resolved.startswith(prefix):
            return resolved, category

    # Normalize duplicated module/class prefixes such as `datetime.datetime.now`.
    parts = resolved.split(".")
    if len(parts) >= 2:
        tail_two = ".".join(parts[-2:])
        if tail_two in _EXACT_PATTERNS:
            return tail_two, _EXACT_PATTERNS[tail_two][0]
        tail_three = ".".join(parts[-3:]) if len(parts) >= 3 else ""
        if tail_three in _EXACT_PATTERNS:
            return tail_three, _EXACT_PATTERNS[tail_three][0]

    tail = parts[-1]
    if tail in _EXACT_PATTERNS and (len(parts) == 1 or tail in {"read", "mkdir", "unlink"}):
        return tail, _EXACT_PATTERNS[tail][0]

    # Match receiver-agnostic Path methods (e.g., `p.read_text`, `path.write_bytes`).
    path_key = f"Path.{tail}"
    if path_key in _EXACT_PATTERNS:
        return path_key, _EXACT_PATTERNS[path_key][0]

    return None


def _is_write_open_call(node: ast.Call) -> bool:
    """Return True when an `open(...)` call specifies a write/append/update mode."""
    mode_node: ast.expr | None = None
    if len(node.args) >= 2:
        mode_node = node.args[1]
    else:
        for kw in node.keywords:
            if kw.arg == "mode":
                mode_node = kw.value
                break
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        return any(ch in _WRITE_MODE_CHARS for ch in mode_node.value)
    return False


def _has_pure_decorator(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> bool:
    """Return True when a callable carries a `@pure` decorator."""
    for dec in node.decorator_list:
        if isinstance(dec, ast.Name) and dec.id == "pure":
            return True
        if isinstance(dec, ast.Attribute) and dec.attr == "pure":
            return True
    return False


def _parse_docstring_declarations(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    repo_path: str,
    scope: _ScopeRecord,
) -> None:
    """Parse `Purity: pure` and `Effects: ...` declarations from a callable docstring."""
    doc = ast.get_docstring(node, clean=False)
    if not doc:
        return
    if _PURITY_DOC_RE.search(doc) or _EFFECTS_NONE_RE.search(doc):
        scope.declared_pure = True
        return
    for match in _EFFECTS_LIST_RE.finditer(doc):
        raw_tokens = re.split(r"[,\s]+", match.group(1).strip().lower())
        for token in raw_tokens:
            if token in _VALID_CATEGORIES_SET:
                scope.add_effect(repo_path, node.lineno, "docstring:Effects", token)


def _scan_expression_or_stmt(
    node: ast.AST,
    repo_path: str,
    aliases: dict[str, str],
    scope: _ScopeRecord,
    *,
    skip_environ_parent: bool = False,
) -> None:
    """Recursively scan AST nodes within a single scope without crossing def boundaries."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return

    if isinstance(node, ast.Call):
        func_node = node.func

        # Detect dynamic indirect call `getattr(...)()`.
        if isinstance(func_node, ast.Call):
            inner_raw = _dotted_name(func_node.func)
            inner_resolved = _resolve_alias(inner_raw, aliases) if inner_raw else ""
            if inner_resolved == "getattr" or inner_raw == "getattr":
                expr = ast.unparse(node) if hasattr(ast, "unparse") else "getattr(...)()"
                scope.add_unknown(repo_path, node.lineno, "getattr(...)()", expr)

        raw_name = _dotted_name(func_node)
        if raw_name is not None:
            resolved = _resolve_alias(raw_name, aliases)
            if resolved in _DYNAMIC_CALL_NAMES or raw_name in _DYNAMIC_CALL_NAMES:
                expr = ast.unparse(node) if hasattr(ast, "unparse") else raw_name
                scope.add_unknown(repo_path, node.lineno, resolved, expr)
            elif resolved == "open" or raw_name == "open":
                category = "write" if _is_write_open_call(node) else "read"
                scope.add_effect(repo_path, node.lineno, "open", category)
            elif resolved == "os.environ.get" or raw_name == "os.environ.get":
                scope.add_effect(repo_path, node.lineno, "os.environ.get", "env")
                skip_environ_parent = True
            else:
                matched = _match_api_pattern(resolved)
                if matched is None and raw_name != resolved:
                    matched = _match_api_pattern(raw_name)
                if matched is not None:
                    api_label, category = matched
                    scope.add_effect(repo_path, node.lineno, api_label, category)

        # Recurse into call arguments and chained receiver expressions.
        for child in ast.iter_child_nodes(node):
            if child is func_node and skip_environ_parent:
                continue
            _scan_expression_or_stmt(child, repo_path, aliases, scope)
        return

    if isinstance(node, ast.Attribute):
        raw_name = _dotted_name(node)
        if raw_name is not None:
            resolved = _resolve_alias(raw_name, aliases)
            if resolved == "os.environ" and not skip_environ_parent:
                scope.add_effect(repo_path, node.lineno, "os.environ", "env")
                return
        for child in ast.iter_child_nodes(node):
            _scan_expression_or_stmt(child, repo_path, aliases, scope)
        return

    if isinstance(node, ast.Name):
        resolved = _resolve_alias(node.id, aliases)
        tail = resolved.split(".")[-1]
        if tail in _NETWORK_SERVER_REFS:
            scope.add_effect(repo_path, node.lineno, tail, "network")
        elif resolved == "os.environ" and not skip_environ_parent:
            scope.add_effect(repo_path, node.lineno, "os.environ", "env")
        return

    for child in ast.iter_child_nodes(node):
        _scan_expression_or_stmt(child, repo_path, aliases, scope)


def _walk_scope_body(
    stmts: Sequence[ast.stmt],
    repo_path: str,
    prefix: str,
    base_aliases: dict[str, str],
    module_scope: _ScopeRecord,
    functions_out: dict[str, _ScopeRecord],
    *,
    is_top_level: bool = False,
) -> None:
    """Walk statements, recording module-level effects and callable scopes."""
    aliases = _collect_import_aliases(stmts, base_aliases)
    for stmt in stmts:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
            fn_scope = _ScopeRecord(declared_pure=_has_pure_decorator(stmt))
            _parse_docstring_declarations(stmt, repo_path, fn_scope)
            fn_aliases = _collect_import_aliases(stmt.body, aliases)
            for inner in stmt.body:
                if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    _walk_scope_body(
                        [inner],
                        repo_path,
                        qname,
                        fn_aliases,
                        module_scope,
                        functions_out,
                    )
                else:
                    _scan_expression_or_stmt(inner, repo_path, fn_aliases, fn_scope)
            functions_out[qname] = fn_scope
        elif isinstance(stmt, ast.ClassDef):
            cls_qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
            cls_aliases = _collect_import_aliases(stmt.body, aliases)
            _walk_scope_body(
                stmt.body,
                repo_path,
                cls_qname,
                cls_aliases,
                module_scope,
                functions_out,
                is_top_level=False,
            )
        elif is_top_level:
            _scan_expression_or_stmt(stmt, repo_path, aliases, module_scope)


def analyze_module_effects(
    source: str | None,
    repo_path: str,
    module_name: str,
) -> dict[str, Any]:
    """Analyze side effects and purity states for a Python module snapshot.

    Args:
        source: Raw Python source text, or `None` when unavailable.
        repo_path: Repository-relative POSIX path used in evidence records.
        module_name: Dotted module name (reserved for provenance consistency).

    Returns:
        Deterministic dictionary containing `table_version`, `analyzed`,
        `by_function`, `module_effects`, `category_counts`, and `purity_summary`.
        When `source` is missing or unparseable, `analyzed` is `False` with an
        explicit `error` diagnostic.
    """
    _ = module_name
    if source is None:
        return {
            "table_version": EFFECTS_TABLE_VERSION,
            "analyzed": False,
            "error": "source_unavailable",
            "by_function": {},
            "module_effects": [],
            "category_counts": _empty_category_counts(),
            "purity_summary": _empty_purity_summary(),
        }

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {
            "table_version": EFFECTS_TABLE_VERSION,
            "analyzed": False,
            "error": "syntax_error",
            "by_function": {},
            "module_effects": [],
            "category_counts": _empty_category_counts(),
            "purity_summary": _empty_purity_summary(),
        }

    module_scope = _ScopeRecord()
    functions_raw: dict[str, _ScopeRecord] = {}

    # Walk the AST once, isolating callable scopes and collecting import aliases.
    _walk_scope_body(
        tree.body,
        repo_path,
        "",
        {},
        module_scope,
        functions_raw,
        is_top_level=True,
    )

    category_counts = _empty_category_counts()
    purity_summary = _empty_purity_summary()

    # Sort module-level evidences deterministically and accumulate category totals.
    sorted_mod_effects = sorted(
        module_scope.effects,
        key=lambda ev: (ev["file"], ev["line"], ev["api"], ev["category"]),
    )
    for ev in sorted_mod_effects:
        category_counts[ev["category"]] += 1

    # Serialize per-function purity states and accumulate category/purity summaries.
    by_function: dict[str, dict[str, Any]] = {}
    for qname in sorted(functions_raw.keys()):
        scope = functions_raw[qname]
        sorted_effects = sorted(
            scope.effects,
            key=lambda ev: (ev["file"], ev["line"], ev["api"], ev["category"]),
        )
        sorted_unknown = sorted(
            scope.unknown_calls,
            key=lambda ev: (ev["file"], ev["line"], ev["api"], ev["expression"]),
        )
        state = scope.resolve_purity_state()
        purity_summary[state] += 1
        for ev in sorted_effects:
            category_counts[ev["category"]] += 1
        by_function[qname] = {
            "purity_state": state,
            "declared_pure": scope.declared_pure,
            "effects": sorted_effects,
            "unknown_calls": sorted_unknown,
        }

    return {
        "table_version": EFFECTS_TABLE_VERSION,
        "analyzed": True,
        "by_function": by_function,
        "module_effects": sorted_mod_effects,
        "category_counts": category_counts,
        "purity_summary": purity_summary,
    }


def compute_effect_boundary_paths(
    call_edges: Sequence[dict[str, Any]],
    func_effects_map: dict[str, list[dict[str, Any]]],
    max_depth: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Compute shortest call paths from callables to effectful boundary callables.

    Args:
        call_edges: Directed edge records containing `source` and `target` IDs.
        func_effects_map: Mapping from callable ID to its known effect evidences.
        max_depth: Maximum hop count to traverse per source callable.

    Returns:
        Mapping from source callable ID to deterministically sorted boundary path
        entries `{target, path, depth, categories, evidences}`.
    """
    adj_sets: dict[str, set[str]] = {}
    for edge in call_edges:
        src = str(edge.get("source", ""))
        dst = str(edge.get("target", ""))
        if not src or not dst or src == dst:
            continue
        adj_sets.setdefault(src, set()).add(dst)

    adj: dict[str, list[str]] = {node: sorted(nbrs) for node, nbrs in adj_sets.items()}
    effectful_targets = {fn_id: evs for fn_id, evs in func_effects_map.items() if evs}

    # Run bounded BFS from each callable with outgoing edges.
    result: dict[str, list[dict[str, Any]]] = {}
    for start in sorted(adj.keys()):
        queue: deque[list[str]] = deque([[start]])
        visited: set[str] = {start}
        found_paths: list[dict[str, Any]] = []

        while queue:
            path = queue.popleft()
            depth = len(path) - 1
            if depth >= max_depth:
                continue
            current = path[-1]
            for nxt in adj.get(current, ()):
                if nxt in visited:
                    continue
                visited.add(nxt)
                next_path = [*path, nxt]
                if nxt in effectful_targets:
                    evs = effectful_targets[nxt]
                    categories = sorted({str(ev["category"]) for ev in evs})
                    found_paths.append(
                        {
                            "target": nxt,
                            "path": next_path,
                            "depth": len(next_path) - 1,
                            "categories": categories,
                            "evidences": list(evs),
                        }
                    )
                if len(next_path) - 1 < max_depth:
                    queue.append(next_path)

        if found_paths:
            found_paths.sort(key=lambda item: (item["depth"], item["target"], item["path"]))
            result[start] = found_paths

    return result


def summarize_commit_effects(
    modules_payload: Sequence[dict[str, Any]],
    edges_payload: dict[str, Any],
) -> dict[str, Any]:
    """Aggregate repo-level and per-context effect summaries with explicit denominators.

    Args:
        modules_payload: Serialized module dictionaries containing `effects`,
            `functions`, and `classes`.
        edges_payload: Serialized edges payload (retained for signature stability).

    Returns:
        Deterministic summary dictionary including `table_version`, repo-level
        `by_category`, `purity_counts`, explicit module/function denominators,
        per-context breakdowns, and cross-context boundary paths.
    """
    _ = edges_payload
    total_modules = len(modules_payload)
    analyzed_modules = 0
    total_functions = 0
    analyzed_functions = 0
    by_category = _empty_category_counts()
    purity_counts = _empty_purity_summary()
    by_context: dict[str, dict[str, Any]] = {}
    fn_context_map: dict[str, str] = {}

    # Build callable-to-context index before collecting cross-context boundary paths.
    for mod in modules_payload:
        ctx_name = str(mod.get("context", ""))
        for fn in mod.get("functions", ()):
            fn_id = str(fn.get("id", ""))
            if fn_id:
                fn_context_map[fn_id] = ctx_name
        for cls in mod.get("classes", ()):
            for method in cls.get("methods", ()):
                fn_id = str(method.get("id", ""))
                if fn_id:
                    fn_context_map[fn_id] = ctx_name

    boundary_paths_count = 0
    cross_context_boundary_paths: list[dict[str, Any]] = []

    for mod in sorted(modules_payload, key=lambda item: str(item.get("module_name", ""))):
        ctx_name = str(mod.get("context", ""))
        ctx_acc = by_context.setdefault(
            ctx_name,
            {
                "table_version": EFFECTS_TABLE_VERSION,
                "total_modules": 0,
                "analyzed_modules": 0,
                "total_functions": 0,
                "analyzed_functions": 0,
                "category_counts": _empty_category_counts(),
                "purity_counts": _empty_purity_summary(),
            },
        )
        ctx_acc["total_modules"] += 1

        mod_effects = mod.get("effects")
        is_analyzed = isinstance(mod_effects, dict) and bool(mod_effects.get("analyzed"))
        if is_analyzed and isinstance(mod_effects, dict):
            analyzed_modules += 1
            ctx_acc["analyzed_modules"] += 1
            mod_cats = mod_effects.get("category_counts", {})
            for cat in EFFECT_CATEGORIES:
                count = int(mod_cats.get(cat, 0))
                by_category[cat] += count
                ctx_acc["category_counts"][cat] += count

        callables: list[dict[str, Any]] = list(mod.get("functions", ()))
        for cls in mod.get("classes", ()):
            callables.extend(cls.get("methods", ()))

        for fn in callables:
            total_functions += 1
            ctx_acc["total_functions"] += 1
            if is_analyzed:
                analyzed_functions += 1
                ctx_acc["analyzed_functions"] += 1
                state = str(fn.get("purity_state", "no_known_effect_collected"))
                if state in purity_counts:
                    purity_counts[state] += 1
                    ctx_acc["purity_counts"][state] += 1

            fn_id = str(fn.get("id", ""))
            for bpath in fn.get("boundary_paths", ()):
                boundary_paths_count += 1
                target_id = str(bpath.get("target", ""))
                target_ctx = fn_context_map.get(target_id, "")
                if target_ctx and target_ctx != ctx_name:
                    cross_context_boundary_paths.append(
                        {
                            "source": fn_id,
                            "source_context": ctx_name,
                            "target": target_id,
                            "target_context": target_ctx,
                            "path": list(bpath.get("path", ())),
                            "depth": int(bpath.get("depth", 0)),
                            "categories": list(bpath.get("categories", ())),
                        }
                    )

    cross_context_boundary_paths.sort(
        key=lambda item: (
            item["source_context"],
            item["target_context"],
            item["depth"],
            item["source"],
            item["target"],
        )
    )

    return {
        "table_version": EFFECTS_TABLE_VERSION,
        "total_modules": total_modules,
        "analyzed_modules": analyzed_modules,
        "total_functions": total_functions,
        "analyzed_functions": analyzed_functions,
        "by_category": by_category,
        "purity_counts": purity_counts,
        "by_context": dict(sorted(by_context.items())),
        "boundary_paths_count": boundary_paths_count,
        "cross_context_boundary_paths": cross_context_boundary_paths,
    }


__all__: list[str] = [
    "EFFECTS_API_TABLE",
    "EFFECTS_TABLE_VERSION",
    "EFFECT_CATEGORIES",
    "PURITY_STATES",
    "analyze_module_effects",
    "compute_effect_boundary_paths",
    "summarize_commit_effects",
]
