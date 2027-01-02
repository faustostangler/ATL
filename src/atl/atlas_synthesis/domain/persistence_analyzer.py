"""Deterministic AST-based Persistence & State Map analyzer (`N3`).

Responsibility:
    Extract static persistence store declarations, module-level filename constants,
    file/directory/SQLite/cache read and write sites, asymmetry classifications,
    cache invalidation declarations, unresolved dynamic targets, and cross-snapshot
    schema field diffs strictly from repository source ASTs. Zero persisted user
    data, live databases, or local cache files are ever read.

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `re`, `typing`).

Public exports:
    `SECURITY_NOTICE`, `STORE_KINDS`, `ASYMMETRY_STATES`, `PERSISTENCE_ROLES`,
    `analyze_commit_persistence`, `diff_persistence_maps`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

SECURITY_NOTICE: str = (
    "Structural storage metadata only; zero persisted user data is read or displayed."
)

STORE_KINDS: tuple[str, ...] = (
    "file",
    "directory",
    "table",
    "collection",
    "cache",
    "artifact",
)

ASYMMETRY_STATES: tuple[str, ...] = (
    "balanced",
    "write_only",
    "read_only",
    "declared_only",
    "schema_mismatch",
)

PERSISTENCE_ROLES: tuple[str, ...] = (
    "writer",
    "reader",
    "read_write",
    "none",
)

PERSISTENCE_NATURAL_LEVEL: str = "Z1/Z3 (stores & read/write modules)"

PERSISTENCE_MARKERS_SEARCHED: tuple[str, ...] = (
    "open",
    "Path.read_text/write_text",
    "Path.mkdir",
    "json.load/dump",
    "sqlite execute",
    "cache",
    "collection CRUD",
)

_KNOWN_FILENAME_CONSTANTS: dict[str, str] = {
    "_METADATA_FILE": "project.json",
    "_PAYLOAD_FILE": "atlas_data.json",
    "_STATE_FILE": ".atlas_state.json",
    "_OFFLINE_HTML_FILE": "atlas.html",
    "_REGISTRY_FILE": "registry.json",
    "_WORKSPACE_INDEX_FILE": "workspace_index.json",
}

_EXT_FORMAT_MAP: dict[str, str] = {
    ".json": "json",
    ".html": "html",
    ".htm": "html",
    ".db": "sqlite",
    ".sqlite": "sqlite",
    ".sqlite3": "sqlite",
    ".csv": "csv",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".parquet": "parquet",
    ".pkl": "pickle",
    ".pickle": "pickle",
    ".txt": "text",
    ".md": "text",
    ".log": "text",
}

_ARTIFACT_NAMES: frozenset[str] = frozenset({"atlas.html", "report.html", "bundle.js"})
_CACHE_INVALIDATION_METHODS: frozenset[str] = frozenset(
    {"clear", "invalidate", "evict", "pop", "delete", "expire"}
)
_CACHE_INVALIDATION_HINTS: tuple[str, ...] = (
    "ttl",
    "ttlcache",
    "expiringdict",
    "lru_cache",
    "maxsize",
    "expire",
    "invalidate",
    "evict",
)
_WRITE_MODES: frozenset[str] = frozenset({"w", "a", "x", "wb", "ab", "xb", "wt", "at", "xt"})
_COLLECTION_WRITE_METHODS: frozenset[str] = frozenset(
    {"insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many"}
)
_COLLECTION_READ_METHODS: frozenset[str] = frozenset({"find_one", "find", "count_documents"})
_SQL_CREATE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"'\[]?([A-Za-z_][A-Za-z0-9_]*)[`\"'\]]?\s*\(([^)]*)\)",
    re.IGNORECASE | re.DOTALL,
)
_SQL_WRITE_RE = re.compile(
    r"(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|UPDATE|DELETE\s+FROM)\s+[`\"'\[]?([A-Za-z_][A-Za-z0-9_]*)[`\"'\]]?",
    re.IGNORECASE,
)
_SQL_READ_RE = re.compile(
    r"SELECT\b.+?\bFROM\s+[`\"'\[]?([A-Za-z_][A-Za-z0-9_]*)[`\"'\]]?",
    re.IGNORECASE | re.DOTALL,
)
_SCHEMA_CLASS_BASES: frozenset[str] = frozenset({"BaseModel", "TypedDict", "NamedTuple"})
_SCHEMA_VERSION_RE = re.compile(r"^\d+(?:\.\d+)*$")
_DYNAMIC_REASON = "Dynamic storage target cannot be resolved statically"
_CACHE_NO_INV_NOTE = (
    "No TTL, clear, invalidate, evict, or delete call bound to this cache was detected "
    "in static AST."
)
_CACHE_HAS_INV_NOTE = "Invalidation or TTL declaration detected in static AST."


_MUTABLE_MAPPING_CONSTRUCTORS: frozenset[str] = frozenset({"dict", "OrderedDict", "defaultdict"})
_EXPLICIT_CACHE_CONSTRUCTORS: frozenset[str] = frozenset(
    {"TTLCache", "LRUCache", "LFUCache", "Cache"}
)
_CACHE_DECORATORS: frozenset[str] = frozenset({"lru_cache", "cache"})


@dataclass(frozen=True, slots=True)
class _CacheCandidate:
    """Static metadata for one mutable cache variable or decorated function."""

    invalidation_declared: bool
    explicit_declared: bool


@dataclass(slots=True)
class _StoreAccumulator:
    """Mutable accumulator for one discovered persistence store."""

    store_id: str
    name: str
    kind: str
    path_pattern: str
    format_name: str
    schema_name: str = ""
    schema_version: str = ""
    writers: list[dict[str, Any]] = field(default_factory=list)
    readers: list[dict[str, Any]] = field(default_factory=list)
    schema_fields: set[str] = field(default_factory=set)
    writer_schemas: set[str] = field(default_factory=set)
    reader_schemas: set[str] = field(default_factory=set)
    invalidation_declared: bool = False
    explicit_declared: bool = False


def _dotted_name(node: ast.AST) -> str | None:
    """Return dotted attribute chain for `Name`/`Attribute` nodes."""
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


def _infer_format(name: str, kind: str) -> str:
    """Infer logical storage format from filename suffix or store kind."""
    if kind == "table":
        return "sqlite"
    if kind == "cache":
        return "memory"
    if kind == "directory":
        return "directory"
    lowered = name.lower()
    for ext, fmt in _EXT_FORMAT_MAP.items():
        if lowered.endswith(ext):
            return fmt
    return "unknown"


def _infer_kind(name: str, default_kind: str) -> str:
    """Infer canonical store kind from target name and operation hint."""
    lowered = name.lower()
    if default_kind in ("table", "collection", "cache", "directory"):
        return default_kind
    if "cache" in lowered:
        return "cache"
    base = lowered.rsplit("/", 1)[-1]
    if base in _ARTIFACT_NAMES or base.endswith((".html", ".htm")):
        return "artifact"
    return default_kind


def _extract_module_constants(tree: ast.Module) -> dict[str, str]:
    """Collect module-level string constants including known ATL filename constants."""
    constants = dict(_KNOWN_FILENAME_CONSTANTS)
    for stmt in tree.body:
        target_name: str | None = None
        value_node: ast.AST | None = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            if isinstance(stmt.targets[0], ast.Name):
                target_name = stmt.targets[0].id
                value_node = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target_name = stmt.target.id
            value_node = stmt.value
        if target_name is None or value_node is None:
            continue
        if isinstance(value_node, ast.Constant) and isinstance(value_node.value, str):
            constants[target_name] = value_node.value
        elif (
            isinstance(value_node, ast.Call)
            and _dotted_name(value_node.func) in ("Path", "pathlib.Path")
            and value_node.args
            and isinstance(value_node.args[0], ast.Constant)
            and isinstance(value_node.args[0].value, str)
        ):
            constants[target_name] = value_node.args[0].value
    return constants


def _extract_schema_classes(tree: ast.Module) -> dict[str, list[str]]:
    """Extract field lists for dataclass, BaseModel, TypedDict, or NamedTuple classes."""
    schemas: dict[str, list[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        has_dataclass = any(
            (_dotted_name(dec.func if isinstance(dec, ast.Call) else dec) or "").endswith(
                "dataclass"
            )
            for dec in node.decorator_list
        )
        base_names = {(_dotted_name(base) or "").rsplit(".", 1)[-1] for base in node.bases}
        if not (has_dataclass or (base_names & _SCHEMA_CLASS_BASES)):
            continue
        fields: list[str] = []
        for item in node.body:
            if (
                isinstance(item, ast.AnnAssign)
                and isinstance(item.target, ast.Name)
                and not item.target.id.startswith("_")
            ):
                fields.append(item.target.id)
        if fields:
            schemas[node.name] = fields
    return schemas


def _resolve_target_string(node: ast.AST, constants: Mapping[str, str]) -> str | None:
    """Resolve a path/file target expression to a static filename or relative path."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        right = _resolve_target_string(node.right, constants)
        if right is not None:
            return right
    if isinstance(node, ast.Call):
        fn_name = _dotted_name(node.func) or ""
        if fn_name in ("Path", "pathlib.Path", "str") and node.args:
            return _resolve_target_string(node.args[0], constants)
        if fn_name in ("os.path.join", "join") and node.args:
            return _resolve_target_string(node.args[-1], constants)
    return None


def _extract_dict_schema_info(node: ast.AST) -> tuple[list[str], str]:
    """Extract literal dictionary keys and optional `schema_version` from an expression."""
    fields: list[str] = []
    version = ""
    dict_node: ast.Dict | None = None
    if isinstance(node, ast.Dict):
        dict_node = node
    elif isinstance(node, ast.Call) and node.args:
        fn_name = _dotted_name(node.func) or ""
        if fn_name in ("json.dumps", "dumps", "json.dump", "dump") and isinstance(
            node.args[0], ast.Dict
        ):
            dict_node = node.args[0]
    if dict_node is None:
        return fields, version
    for key_node, val_node in zip(dict_node.keys, dict_node.values, strict=False):
        if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
            fields.append(key_node.value)
            if (
                key_node.value == "schema_version"
                and isinstance(val_node, ast.Constant)
                and isinstance(val_node.value, str)
                and _SCHEMA_VERSION_RE.match(val_node.value)
            ):
                version = val_node.value
    return fields, version


def _extract_schema_ref_from_args(
    args: Sequence[ast.AST],
    schemas: Mapping[str, list[str]],
) -> tuple[str, list[str], str]:
    """Find referenced schema class, dict keys, or schema version in call arguments."""
    for arg in args:
        if isinstance(arg, ast.Name) and arg.id in schemas:
            return arg.id, list(schemas[arg.id]), ""
        if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id in schemas:
            return arg.func.id, list(schemas[arg.func.id]), ""
        if isinstance(arg, ast.Tuple):
            for elt in arg.elts:
                if isinstance(elt, ast.Name) and elt.id in schemas:
                    return elt.id, list(schemas[elt.id]), ""
        dict_fields, version = _extract_dict_schema_info(arg)
        if dict_fields or version:
            return "", dict_fields, version
    return "", [], ""


def _parse_create_table_fields(columns_clause: str) -> list[str]:
    """Extract column names from a SQLite CREATE TABLE column definition list."""
    fields: list[str] = []
    for raw_col in columns_clause.split(","):
        token = raw_col.strip().split(" ", 1)[0].strip("`\"'[]")
        if not token:
            continue
        if token.upper() in ("PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"):
            continue
        fields.append(token)
    return fields


def _open_mode_is_write(call: ast.Call) -> bool:
    """Return True when an `open(...)` call specifies a write/append/update mode."""
    mode_node: ast.AST | None = None
    if len(call.args) >= 2:
        mode_node = call.args[1]
    for kw in call.keywords:
        if kw.arg == "mode":
            mode_node = kw.value
            break
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        mode = mode_node.value.lower()
        return "+" in mode or mode in _WRITE_MODES
    return False


def _classify_cache_constructor(value_node: ast.AST | None) -> tuple[bool, bool]:
    """Return ``(is_mutable_candidate, is_explicit_cache)`` for an assignment value."""
    if value_node is None:
        return False, False
    if isinstance(value_node, ast.Dict):
        return True, False
    if isinstance(value_node, ast.Call):
        short_name = (_dotted_name(value_node.func) or "").rsplit(".", 1)[-1]
        if short_name in _EXPLICIT_CACHE_CONSTRUCTORS:
            return True, True
        if short_name in _MUTABLE_MAPPING_CONSTRUCTORS:
            return True, False
    return False, False


def _detect_cache_vars(tree: ast.Module) -> dict[str, _CacheCandidate]:
    """Discover mutable cache variables and cache-decorated functions.

    Rejects bare immutable constants (strings, numbers, booleans, None, tuples,
    lists/sets of constants, ``frozenset(...)``, ``set(...)``) even when their
    names contain ``CACHE``. Accepts only mutable mapping/cache constructors
    (``{}``, ``dict()``, ``OrderedDict()``, ``defaultdict()``, ``TTLCache()``,
    ``LRUCache()``, ``LFUCache()``, ``Cache()``) and functions decorated with
    ``@lru_cache`` or ``@cache``.
    """
    caches: dict[str, _CacheCandidate] = {}
    for node in ast.walk(tree):
        # Detect functions decorated with `@lru_cache` or `@cache`.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            has_cache_dec = False
            has_inv = False
            for dec in node.decorator_list:
                dec_target = dec.func if isinstance(dec, ast.Call) else dec
                short_name = (_dotted_name(dec_target) or "").rsplit(".", 1)[-1]
                if short_name not in _CACHE_DECORATORS:
                    continue
                has_cache_dec = True
                if short_name == "lru_cache":
                    unbounded = False
                    if isinstance(dec, ast.Call):
                        for kw in dec.keywords:
                            if (
                                kw.arg == "maxsize"
                                and isinstance(kw.value, ast.Constant)
                                and kw.value.value is None
                            ):
                                unbounded = True
                    if not unbounded:
                        has_inv = True
            if has_cache_dec:
                prev = caches.get(node.name)
                prev_inv = prev.invalidation_declared if prev else False
                caches[node.name] = _CacheCandidate(
                    invalidation_declared=prev_inv or has_inv,
                    explicit_declared=True,
                )
            continue

        # Detect assignments binding a mutable mapping or explicit cache constructor.
        target_name: str | None = None
        value_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name):
                target_name = node.targets[0].id
                value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        if target_name is None:
            continue
        is_mutable, is_explicit = _classify_cache_constructor(value_node)
        if not is_mutable:
            continue
        if not is_explicit and "cache" not in target_name.lower():
            continue
        prev = caches.get(target_name)
        has_inv = prev.invalidation_declared if prev else False
        if value_node is not None:
            val_text = _safe_unparse(value_node).lower()
            if any(hint in val_text for hint in _CACHE_INVALIDATION_HINTS):
                has_inv = True
        caches[target_name] = _CacheCandidate(
            invalidation_declared=has_inv,
            explicit_declared=(prev.explicit_declared if prev else False) or is_explicit,
        )
    return caches


def _get_or_create_store(
    stores: dict[str, _StoreAccumulator],
    *,
    name: str,
    default_kind: str,
) -> _StoreAccumulator:
    """Fetch or register a deterministic store accumulator keyed by kind and name."""
    norm_name = name.strip()
    kind = _infer_kind(norm_name, default_kind)
    store_id = f"store:{kind}:{norm_name.lower()}"
    existing = stores.get(store_id)
    if existing is None:
        existing = _StoreAccumulator(
            store_id=store_id,
            name=norm_name,
            kind=kind,
            path_pattern=norm_name,
            format_name=_infer_format(norm_name, kind),
        )
        stores[store_id] = existing
    return existing


def _record_site(
    acc: _StoreAccumulator,
    *,
    op: str,
    module_name: str,
    repo_path: str,
    lineno: int,
    api: str,
    schema_name: str = "",
    schema_fields: Sequence[str] = (),
    schema_version: str = "",
) -> None:
    """Append a writer or reader evidence record to a store accumulator."""
    site = {
        "module": module_name,
        "path": repo_path,
        "lineno": lineno,
        "api": api,
        "schema_name": schema_name,
    }
    if op == "write":
        acc.writers.append(site)
        if schema_name:
            acc.writer_schemas.add(schema_name)
    else:
        acc.readers.append(site)
        if schema_name:
            acc.reader_schemas.add(schema_name)
    if schema_name and not acc.schema_name:
        acc.schema_name = schema_name
    if schema_version and not acc.schema_version:
        acc.schema_version = schema_version
    acc.schema_fields.update(schema_fields)


def _scan_module_persistence(
    *,
    module_name: str,
    repo_path: str,
    source: str,
    stores: dict[str, _StoreAccumulator],
    unresolved_dynamic: list[dict[str, Any]],
) -> tuple[bool, bool, bool, int, int]:
    """Scan one Python module AST for persistence sites and analysis denominators."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False, False, False, 0, 0

    class_count = sum(1 for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
    function_count = sum(
        1 for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )

    constants = _extract_module_constants(tree)
    schemas = _extract_schema_classes(tree)
    cache_vars = _detect_cache_vars(tree)
    has_write = False
    has_read = False

    def _ensure_cache_store(cache_name: str) -> _StoreAccumulator:
        store = _get_or_create_store(stores, name=cache_name, default_kind="cache")
        candidate = cache_vars.get(cache_name)
        if candidate is not None:
            if candidate.invalidation_declared:
                store.invalidation_declared = True
            if candidate.explicit_declared:
                store.explicit_declared = True
        return store

    # Pre-register only explicit cache constructors and cache-decorated functions.
    for cache_name, candidate in cache_vars.items():
        if candidate.explicit_declared:
            _ensure_cache_store(cache_name)

    # Collect `with open(...) as fh:` bindings scoped to each With block's body.
    file_handle_by_call_id: dict[int, tuple[str, bool]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.With):
            block_handles: dict[str, tuple[str, bool]] = {}
            for item in node.items:
                if not isinstance(item.optional_vars, ast.Name):
                    continue
                if not isinstance(item.context_expr, ast.Call):
                    continue
                ctx_name = _dotted_name(item.context_expr.func) or ""
                if ctx_name in ("open", "builtins.open") and item.context_expr.args:
                    resolved = _resolve_target_string(item.context_expr.args[0], constants)
                    is_write = _open_mode_is_write(item.context_expr)
                    if resolved is not None:
                        block_handles[item.optional_vars.id] = (resolved, is_write)
                        store = _get_or_create_store(stores, name=resolved, default_kind="file")
                        _record_site(
                            store,
                            op="write" if is_write else "read",
                            module_name=module_name,
                            repo_path=repo_path,
                            lineno=item.context_expr.lineno,
                            api="open",
                        )
                        if is_write:
                            has_write = True
                        else:
                            has_read = True
                    else:
                        unresolved_dynamic.append(
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": item.context_expr.lineno,
                                "api": "open",
                                "expression": _safe_unparse(item.context_expr.args[0]),
                                "reason": _DYNAMIC_REASON,
                            }
                        )
            if block_handles:
                for body_stmt in node.body:
                    for sub in ast.walk(body_stmt):
                        if not isinstance(sub, ast.Call) or not sub.args:
                            continue
                        sub_dotted = _dotted_name(sub.func) or ""
                        if sub_dotted in ("json.dump", "json.load"):
                            fh_arg = (
                                sub.args[1]
                                if sub_dotted == "json.dump" and len(sub.args) >= 2
                                else sub.args[0]
                            )
                            if isinstance(fh_arg, ast.Name) and fh_arg.id in block_handles:
                                file_handle_by_call_id[id(sub)] = block_handles[fh_arg.id]

    # Scan assignments for cache writes (`cache[key] = value`).
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if (
                    isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id in cache_vars
                ):
                    store = _ensure_cache_store(tgt.value.id)
                    _record_site(
                        store,
                        op="write",
                        module_name=module_name,
                        repo_path=repo_path,
                        lineno=node.lineno,
                        api="cache_set",
                    )
                    has_write = True

    # Scan subscript reads inside expressions (`cache[key]`).
    assign_target_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                assign_target_ids.add(id(tgt))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Subscript)
            and id(node) not in assign_target_ids
            and isinstance(node.value, ast.Name)
            and node.value.id in cache_vars
            and isinstance(node.ctx, ast.Load)
        ):
            store = _ensure_cache_store(node.value.id)
            _record_site(
                store,
                op="read",
                module_name=module_name,
                repo_path=repo_path,
                lineno=node.lineno,
                api="cache_get",
            )
            has_read = True

    # Scan `return ..., SchemaClass` tuples for reader schema attribution.
    reader_return_schema: tuple[str, list[str]] | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and node.value is not None:
            s_name, s_fields, _ = _extract_schema_ref_from_args([node.value], schemas)
            if s_name:
                reader_return_schema = (s_name, s_fields)

    # Scan call sites for Path/file/JSON/SQLite/collection/cache operations.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        dotted = _dotted_name(func) or ""
        lineno = node.lineno

        # Handle Path-like `.write_text`, `.write_bytes`, `.read_text`, `.read_bytes`, `.mkdir`.
        if isinstance(func, ast.Attribute) and func.attr in (
            "write_text",
            "write_bytes",
            "read_text",
            "read_bytes",
            "mkdir",
        ):
            resolved = _resolve_target_string(func.value, constants)
            if resolved is None:
                unresolved_dynamic.append(
                    {
                        "module": module_name,
                        "path": repo_path,
                        "lineno": lineno,
                        "api": func.attr,
                        "expression": _safe_unparse(func.value),
                        "reason": _DYNAMIC_REASON,
                    }
                )
                continue
            default_kind = "directory" if func.attr == "mkdir" else "file"
            op = "read" if func.attr in ("read_text", "read_bytes") else "write"
            s_name, s_fields, s_ver = _extract_schema_ref_from_args(node.args, schemas)
            if op == "read" and not s_name and reader_return_schema is not None:
                s_name, s_fields = reader_return_schema
            store = _get_or_create_store(stores, name=resolved, default_kind=default_kind)
            _record_site(
                store,
                op=op,
                module_name=module_name,
                repo_path=repo_path,
                lineno=lineno,
                api=func.attr,
                schema_name=s_name,
                schema_fields=s_fields,
                schema_version=s_ver,
            )
            if op == "write":
                has_write = True
            else:
                has_read = True
            continue

        # Handle `json.dump(obj, fh)` and `json.load(fh)`.
        if dotted in ("json.dump", "json.load") and node.args:
            fh_arg = node.args[1] if dotted == "json.dump" and len(node.args) >= 2 else node.args[0]
            if id(node) in file_handle_by_call_id:
                target_name, _is_w = file_handle_by_call_id[id(node)]
                op = "write" if dotted == "json.dump" else "read"
                s_name, s_fields, s_ver = _extract_schema_ref_from_args(node.args, schemas)
                store = _get_or_create_store(stores, name=target_name, default_kind="file")
                _record_site(
                    store,
                    op=op,
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api=dotted,
                    schema_name=s_name,
                    schema_fields=s_fields,
                    schema_version=s_ver,
                )
                if op == "write":
                    has_write = True
                else:
                    has_read = True
            else:
                unresolved_dynamic.append(
                    {
                        "module": module_name,
                        "path": repo_path,
                        "lineno": lineno,
                        "api": dotted,
                        "expression": _safe_unparse(fh_arg),
                        "reason": _DYNAMIC_REASON,
                    }
                )
            continue

        # Handle SQLite `execute` / `executemany`.
        if isinstance(func, ast.Attribute) and func.attr in ("execute", "executemany"):
            if not node.args:
                continue
            sql_text = _resolve_target_string(node.args[0], constants)
            if sql_text is None:
                unresolved_dynamic.append(
                    {
                        "module": module_name,
                        "path": repo_path,
                        "lineno": lineno,
                        "api": func.attr,
                        "expression": _safe_unparse(node.args[0]),
                        "reason": _DYNAMIC_REASON,
                    }
                )
                continue
            create_match = _SQL_CREATE_RE.search(sql_text)
            if create_match is not None:
                table_name = create_match.group(1)
                cols = _parse_create_table_fields(create_match.group(2))
                store = _get_or_create_store(stores, name=table_name, default_kind="table")
                _record_site(
                    store,
                    op="write",
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api=func.attr,
                    schema_fields=cols,
                )
                has_write = True
                continue
            write_match = _SQL_WRITE_RE.search(sql_text)
            if write_match is not None:
                table_name = write_match.group(1)
                store = _get_or_create_store(stores, name=table_name, default_kind="table")
                _record_site(
                    store,
                    op="write",
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api=func.attr,
                )
                has_write = True
                continue
            read_match = _SQL_READ_RE.search(sql_text)
            if read_match is not None:
                table_name = read_match.group(1)
                store = _get_or_create_store(stores, name=table_name, default_kind="table")
                _record_site(
                    store,
                    op="read",
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api=func.attr,
                )
                has_read = True
                continue

        # Handle cache methods (`get`, `set`, `put`, and invalidation methods).
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in cache_vars
        ):
            store = _ensure_cache_store(func.value.id)
            if func.attr in _CACHE_INVALIDATION_METHODS:
                store.invalidation_declared = True
            elif func.attr in ("set", "put"):
                _record_site(
                    store,
                    op="write",
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api=f"cache.{func.attr}",
                )
                has_write = True
            elif func.attr == "get":
                _record_site(
                    store,
                    op="read",
                    module_name=module_name,
                    repo_path=repo_path,
                    lineno=lineno,
                    api="cache.get",
                )
                has_read = True
            continue

        # Handle collection methods (`insert_one`, `find_one`, etc.).
        if isinstance(func, ast.Attribute) and func.attr in (
            _COLLECTION_WRITE_METHODS | _COLLECTION_READ_METHODS
        ):
            target = _dotted_name(func.value)
            if target is None:
                continue
            op = "write" if func.attr in _COLLECTION_WRITE_METHODS else "read"
            store = _get_or_create_store(stores, name=target, default_kind="collection")
            _record_site(
                store,
                op=op,
                module_name=module_name,
                repo_path=repo_path,
                lineno=lineno,
                api=func.attr,
            )
            if op == "write":
                has_write = True
            else:
                has_read = True

    return True, has_write, has_read, class_count, function_count


def _compute_asymmetry(acc: _StoreAccumulator) -> str:
    """Classify store read/write/schema symmetry."""
    if acc.writer_schemas and acc.reader_schemas and acc.writer_schemas != acc.reader_schemas:
        return "schema_mismatch"
    if acc.writers and acc.readers:
        return "balanced"
    if acc.writers:
        return "write_only"
    if acc.readers:
        return "read_only"
    return "declared_only"


def analyze_commit_persistence(
    module_inputs: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Analyze persistence stores and per-module roles for one repository snapshot.

    Args:
        module_inputs: Sequence of mappings with keys ``module_name``,
            ``repo_path``, and ``source`` (``str | None``).

    Returns:
        Dictionary containing ``persistence_map`` (matching the Wave 23 JSON
        contract) and ``module_roles`` mapping each module name to one of
        ``"writer"``, ``"reader"``, ``"read_write"``, or ``"none"``.
    """
    stores: dict[str, _StoreAccumulator] = {}
    unresolved_dynamic: list[dict[str, Any]] = []
    module_roles: dict[str, str] = {}
    analyzed_modules = 0
    analyzed_classes = 0
    analyzed_functions = 0

    # Scan each module AST independently without opening any persisted data files.
    for mod in sorted(module_inputs, key=lambda item: str(item.get("module_name", ""))):
        mod_name = str(mod.get("module_name", ""))
        repo_path = str(mod.get("repo_path", ""))
        source = mod.get("source")
        if not isinstance(source, str) or not source.strip():
            module_roles[mod_name] = "none"
            continue
        parsed_ok, has_write, has_read, mod_classes, mod_functions = _scan_module_persistence(
            module_name=mod_name,
            repo_path=repo_path,
            source=source,
            stores=stores,
            unresolved_dynamic=unresolved_dynamic,
        )
        if parsed_ok:
            analyzed_modules += 1
            analyzed_classes += mod_classes
            analyzed_functions += mod_functions
        if has_write and has_read:
            module_roles[mod_name] = "read_write"
        elif has_write:
            module_roles[mod_name] = "writer"
        elif has_read:
            module_roles[mod_name] = "reader"
        else:
            module_roles[mod_name] = "none"

    stores_payload: list[dict[str, Any]] = []
    balanced_count = 0
    write_only_count = 0
    read_only_count = 0
    declared_only_count = 0
    schema_mismatch_count = 0
    cache_without_invalidation_count = 0

    for acc in sorted(stores.values(), key=lambda s: (s.name, s.store_id)):
        # Enforce Store Evidence Threshold: skip entries with no R/W sites or explicit cache.
        if not acc.writers and not acc.readers and not acc.explicit_declared:
            continue
        asymmetry = _compute_asymmetry(acc)
        if asymmetry == "balanced":
            balanced_count += 1
        elif asymmetry == "write_only":
            write_only_count += 1
        elif asymmetry == "read_only":
            read_only_count += 1
        elif asymmetry == "declared_only":
            declared_only_count += 1
        elif asymmetry == "schema_mismatch":
            schema_mismatch_count += 1

        cache_inv: bool | None = None
        cache_note = ""
        if acc.kind == "cache":
            cache_inv = acc.invalidation_declared
            if acc.invalidation_declared:
                cache_note = _CACHE_HAS_INV_NOTE
            else:
                cache_note = _CACHE_NO_INV_NOTE
                cache_without_invalidation_count += 1

        stores_payload.append(
            {
                "id": acc.store_id,
                "name": acc.name,
                "kind": acc.kind,
                "path_pattern": acc.path_pattern,
                "format": acc.format_name,
                "schema_name": acc.schema_name,
                "schema_version": acc.schema_version,
                "writers": sorted(
                    acc.writers,
                    key=lambda s: (
                        str(s["module"]),
                        str(s["path"]),
                        int(s["lineno"]),
                        str(s["api"]),
                    ),
                ),
                "readers": sorted(
                    acc.readers,
                    key=lambda s: (
                        str(s["module"]),
                        str(s["path"]),
                        int(s["lineno"]),
                        str(s["api"]),
                    ),
                ),
                "asymmetry": asymmetry,
                "cache_invalidation_declared": cache_inv,
                "cache_note": cache_note,
                "schema_fields": sorted(acc.schema_fields),
            }
        )

    unresolved_sorted = sorted(
        unresolved_dynamic,
        key=lambda u: (
            str(u["module"]),
            str(u["path"]),
            int(u["lineno"]),
            str(u["api"]),
            str(u["expression"]),
        ),
    )

    persistence_map: dict[str, Any] = {
        "stores": stores_payload,
        "unresolved_dynamic": unresolved_sorted,
        "schema_diffs": [],
        "analysis_scope": {
            "natural_level": PERSISTENCE_NATURAL_LEVEL,
            "analyzed_modules": analyzed_modules,
            "total_modules": len(module_inputs),
            "analyzed_classes": analyzed_classes,
            "analyzed_functions": analyzed_functions,
            "markers_searched": list(PERSISTENCE_MARKERS_SEARCHED),
        },
        "summary": {
            "total_stores": len(stores_payload),
            "balanced_count": balanced_count,
            "write_only_count": write_only_count,
            "read_only_count": read_only_count,
            "declared_only_count": declared_only_count,
            "schema_mismatch_count": schema_mismatch_count,
            "cache_without_invalidation_count": cache_without_invalidation_count,
            "unresolved_dynamic_count": len(unresolved_sorted),
        },
        "security_notice": SECURITY_NOTICE,
    }
    return {
        "persistence_map": persistence_map,
        "module_roles": module_roles,
    }


def diff_persistence_maps(
    parent_map: Mapping[str, Any] | None,
    current_map: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Compute per-store schema field diffs between parent and current snapshots.

    Args:
        parent_map: Previous commit's ``persistence_map`` payload, or ``None``.
        current_map: Current commit's ``persistence_map`` payload.

    Returns:
        Sorted list of schema diff records containing ``store_id``,
        ``store_name``, ``added_fields``, ``removed_fields``, and
        ``changed_fields``.
    """
    if parent_map is None:
        return []

    parent_by_id: dict[str, Mapping[str, Any]] = {
        str(s["id"]): s for s in parent_map.get("stores", ())
    }
    diffs: list[dict[str, Any]] = []

    for cur in sorted(
        current_map.get("stores", ()),
        key=lambda s: (str(s.get("name", "")), str(s.get("id", ""))),
    ):
        store_id = str(cur["id"])
        prev = parent_by_id.get(store_id)
        if prev is None:
            continue
        prev_fields = set(str(f) for f in prev.get("schema_fields", ()))
        cur_fields = set(str(f) for f in cur.get("schema_fields", ()))
        added = sorted(cur_fields - prev_fields)
        removed = sorted(prev_fields - cur_fields)
        changed: list[str] = []
        if str(prev.get("schema_version", "")) != str(cur.get("schema_version", "")):
            changed.append("schema_version")
        if added or removed or changed:
            diffs.append(
                {
                    "store_id": store_id,
                    "store_name": str(cur["name"]),
                    "added_fields": added,
                    "removed_fields": removed,
                    "changed_fields": changed,
                }
            )

    return diffs


__all__: list[str] = [
    "ASYMMETRY_STATES",
    "PERSISTENCE_MARKERS_SEARCHED",
    "PERSISTENCE_NATURAL_LEVEL",
    "PERSISTENCE_ROLES",
    "SECURITY_NOTICE",
    "STORE_KINDS",
    "analyze_commit_persistence",
    "diff_persistence_maps",
]
