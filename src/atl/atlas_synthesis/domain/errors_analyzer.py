"""Deterministic AST-based Error Propagation Map analyzer (`N10`).

Responsibility:
    Extract static exception hierarchies, AST `raise` statements, structured
    docstring `Raises:` declarations, `try`/`except` handler behaviors with
    factual non-speculative summaries, broad catches, declared raises from
    statically resolved internal callees, and unresolved dynamic raise
    expressions strictly from repository Python source ASTs.

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `re`,
    `typing`).

Public exports:
    `ERRORS_CAVEAT`, `CATCH_BEHAVIORS`, `analyze_commit_errors`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

ERRORS_CAVEAT: str = (
    "Static flow shows structural possibilities only; external library exceptions "
    "without declared contracts remain unknown."
)

CATCH_BEHAVIORS: tuple[str, ...] = (
    "reraise",
    "convert",
    "swallow_return",
    "swallow_pass",
    "handle",
)

ERRORS_NATURAL_LEVEL: str = "Z3 (functions, raises & handlers)"

ERRORS_MARKERS_SEARCHED: tuple[str, ...] = (
    "raise",
    "try/except",
    "docstring Raises:",
    "Exception hierarchy",
)

_BROAD_EXCEPTION_NAMES: frozenset[str] = frozenset({"Exception", "BaseException"})
_EXC_SUFFIXES: tuple[str, ...] = ("Error", "Exception", "Warning")
_DYNAMIC_RAISE_REASON = "Dynamic exception expression cannot be resolved statically."

_GOOGLE_RAISES_HEADER = re.compile(r"^(\s*)Raises:\s*$")
_GOOGLE_RAISE_ITEM = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_.]*)\s*(?:\([^)]*\))?\s*:\s*(.*)$")
_SPHINX_RAISE_ITEM = re.compile(r"^\s*:raises?\s+([A-Za-z_][A-Za-z0-9_.]*)\s*:\s*(.*)$")


@dataclass(slots=True)
class _FunctionRecord:
    """Collected static error-flow evidence for one function or method."""

    fn_id: str
    module: str
    path: str
    qname: str
    class_name: str | None
    lineno: int
    ast_raises: list[dict[str, Any]] = field(default_factory=list)
    docstring_raises: list[dict[str, str]] = field(default_factory=list)
    catches: list[dict[str, Any]] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _RawClass:
    """Raw class inheritance info captured during single-pass AST scan."""

    name: str
    bases: list[str]
    module: str
    path: str
    lineno: int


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


def _is_likely_exc_class_name(name: str) -> bool:
    """Return True when a dotted identifier resembles an exception class name."""
    tail = name.rsplit(".", 1)[-1]
    if not tail:
        return False
    return tail[0].isupper() or tail.endswith(_EXC_SUFFIXES)


def _extract_raise_type(
    node: ast.Raise,
    active_handler_vars: frozenset[str],
) -> tuple[str, bool]:
    """Extract `(exc_type, is_dynamic)` from an `ast.Raise` node."""

    # Treat bare `raise` statements as re-raises of the active exception.
    if node.exc is None:
        return ("reraise", False)

    exc = node.exc

    # Resolve instantiated exception calls like `ValueError("msg")` when static.
    if isinstance(exc, ast.Call):
        callee = _dotted_name(exc.func)
        if callee is not None and _is_likely_exc_class_name(callee):
            return (callee, False)
        return ("<dynamic>", True)

    # Resolve direct name raises including active `except ... as name` re-raises.
    if isinstance(exc, ast.Name):
        if exc.id in active_handler_vars:
            return (exc.id, False)
        if _is_likely_exc_class_name(exc.id):
            return (exc.id, False)
        return ("<dynamic>", True)

    # Resolve dotted attribute exception references like `errors.NotFoundError`.
    if isinstance(exc, ast.Attribute):
        dotted = _dotted_name(exc)
        if dotted is not None and _is_likely_exc_class_name(dotted):
            return (dotted, False)
        return ("<dynamic>", True)

    return ("<dynamic>", True)


def _parse_docstring_raises(docstring: str | None) -> list[dict[str, str]]:
    """Extract structured `Raises:` entries from Google or Sphinx docstrings."""
    if not docstring:
        return []

    results: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    lines = docstring.splitlines()
    in_google_section = False
    section_indent = 0

    for line in lines:
        sphinx_match = _SPHINX_RAISE_ITEM.match(line)
        if sphinx_match:
            exc_type = sphinx_match.group(1)
            desc = sphinx_match.group(2).strip()
            key = (exc_type, desc)
            if key not in seen:
                seen.add(key)
                results.append({"exc_type": exc_type, "description": desc})
            continue

        header_match = _GOOGLE_RAISES_HEADER.match(line)
        if header_match:
            in_google_section = True
            section_indent = len(header_match.group(1))
            continue

        if not in_google_section:
            continue

        stripped = line.strip()
        if not stripped:
            continue

        indent = len(line) - len(line.lstrip())
        if indent <= section_indent:
            in_google_section = False
            continue

        item_match = _GOOGLE_RAISE_ITEM.match(line)
        if item_match:
            exc_type = item_match.group(1)
            desc = item_match.group(2).strip()
            key = (exc_type, desc)
            if key not in seen:
                seen.add(key)
                results.append({"exc_type": exc_type, "description": desc})

    return results


def _extract_caught_types(handler: ast.ExceptHandler) -> tuple[list[str], bool]:
    """Extract caught exception type names and whether the handler is broad."""

    # Bare `except:` catches every exception including BaseException subclasses.
    if handler.type is None:
        return (["<bare>"], True)

    if isinstance(handler.type, ast.Tuple):
        types = [_dotted_name(elt) or _safe_unparse(elt) for elt in handler.type.elts]
    else:
        types = [_dotted_name(handler.type) or _safe_unparse(handler.type)]

    is_broad = any(t.rsplit(".", 1)[-1] in _BROAD_EXCEPTION_NAMES for t in types)
    return (types, is_broad)


def _iter_handler_direct_stmts(stmts: Sequence[ast.stmt]) -> list[ast.stmt]:
    """Flatten direct statements in an except body without entering nested defs."""
    collected: list[ast.stmt] = []
    stack = list(stmts)
    while stack:
        stmt = stack.pop(0)
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        collected.append(stmt)
        for child_field in ("body", "orelse", "finalbody"):
            sub = getattr(stmt, child_field, None)
            if isinstance(sub, list):
                stack.extend(s for s in sub if isinstance(s, ast.stmt))
        if isinstance(stmt, ast.Try):
            for nested_handler in stmt.handlers:
                stack.extend(nested_handler.body)
    return collected


def _classify_catch_behavior(
    handler: ast.ExceptHandler,
    exc_types: Sequence[str],
) -> tuple[str, str, str]:
    """Classify handler behavior into canonical category with factual summary."""
    types_str = ", ".join(exc_types)
    direct_stmts = _iter_handler_direct_stmts(handler.body)
    handler_var = handler.name

    # Prioritize explicit raise statements to distinguish reraise vs convert.
    for stmt in direct_stmts:
        if isinstance(stmt, ast.Raise):
            if stmt.exc is None:
                return ("reraise", "", f"Catches {types_str} and re-raises.")
            if isinstance(stmt.exc, ast.Name) and handler_var and stmt.exc.id == handler_var:
                return ("reraise", "", f"Catches {types_str} and re-raises {handler_var}.")
            exc_type, _is_dyn = _extract_raise_type(
                stmt,
                frozenset({handler_var}) if handler_var else frozenset(),
            )
            converted_to = exc_type if exc_type != "<dynamic>" else _safe_unparse(stmt.exc)
            return (
                "convert",
                converted_to,
                f"Catches {types_str} and raises {converted_to}.",
            )

    # Identify pass-only or ellipsis-only handlers without re-raising.
    if handler.body and all(
        isinstance(s, ast.Pass)
        or (
            isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Constant)
            and s.value.value is Ellipsis
        )
        for s in handler.body
    ):
        return (
            "swallow_pass",
            "",
            f"Catches {types_str} and executes pass without re-raising.",
        )

    # Identify return-without-reraise handlers factually.
    if any(isinstance(s, ast.Return) for s in direct_stmts):
        return (
            "swallow_return",
            "",
            f"Catches {types_str} and returns a value without re-raising.",
        )

    return (
        "handle",
        "",
        f"Catches {types_str} and executes handler statements without re-raising.",
    )


def _walk_function_body(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    record: _FunctionRecord,
    unresolved: list[dict[str, Any]],
) -> None:
    """Scan a single function body without descending into nested defs/classes."""

    def _visit(stmt: ast.AST, handler_vars: frozenset[str]) -> None:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return

        if isinstance(stmt, ast.Raise):
            exc_type, is_dynamic = _extract_raise_type(stmt, handler_vars)
            expr = _safe_unparse(stmt)
            record.ast_raises.append(
                {
                    "exc_type": exc_type,
                    "lineno": stmt.lineno,
                    "expression": expr,
                }
            )
            if is_dynamic:
                unresolved.append(
                    {
                        "fn_id": record.fn_id,
                        "path": record.path,
                        "lineno": stmt.lineno,
                        "expression": expr,
                        "reason": _DYNAMIC_RAISE_REASON,
                    }
                )
            return

        if isinstance(stmt, ast.ExceptHandler):
            exc_types, is_broad = _extract_caught_types(stmt)
            behavior, converted_to, factual_summary = _classify_catch_behavior(stmt, exc_types)
            record.catches.append(
                {
                    "exc_types": exc_types,
                    "lineno": stmt.lineno,
                    "behavior": behavior,
                    "converted_to": converted_to,
                    "is_broad": is_broad,
                    "factual_summary": factual_summary,
                }
            )
            next_vars = handler_vars | ({stmt.name} if stmt.name else set())
            for child in stmt.body:
                _visit(child, next_vars)
            return

        if isinstance(stmt, ast.Call):
            callee = _dotted_name(stmt.func)
            if callee is not None:
                record.calls.append(callee)

        for sub_node in ast.iter_child_nodes(stmt):
            _visit(sub_node, handler_vars)

    for body_stmt in node.body:
        _visit(body_stmt, frozenset())


def _build_exception_hierarchy(raw_classes: Sequence[_RawClass]) -> list[dict[str, Any]]:
    """Compute transitive exception class hierarchy from raw AST class records."""
    known_exceptions: set[str] = set(_BROAD_EXCEPTION_NAMES)

    # Seed exception names from suffixes and explicit exception bases.
    for cls in raw_classes:
        if cls.name.endswith(_EXC_SUFFIXES) or any(
            base.rsplit(".", 1)[-1] in known_exceptions or base.endswith(_EXC_SUFFIXES)
            for base in cls.bases
        ):
            known_exceptions.add(cls.name)

    # Expand transitively so subclasses of custom exceptions are included.
    changed = True
    while changed:
        changed = False
        for cls in raw_classes:
            if cls.name in known_exceptions:
                continue
            if any(base.rsplit(".", 1)[-1] in known_exceptions for base in cls.bases):
                known_exceptions.add(cls.name)
                changed = True

    hierarchy = [
        {
            "name": cls.name,
            "bases": cls.bases,
            "module": cls.module,
            "path": cls.path,
            "lineno": cls.lineno,
        }
        for cls in raw_classes
        if cls.name in known_exceptions
    ]
    hierarchy.sort(key=lambda item: (item["name"], item["module"], item["lineno"]))
    return hierarchy


def _resolve_called_declared_raises(
    records: Sequence[_FunctionRecord],
) -> dict[str, list[dict[str, str]]]:
    """Resolve declared raises of statically matched internal callees."""
    declared_by_qname: dict[str, set[str]] = {}
    declared_by_name: dict[str, set[str]] = {}
    declared_by_mod_qname: dict[str, set[str]] = {}

    # Index declared raises (AST raises + docstring Raises) per function.
    for rec in records:
        exc_set: set[str] = {
            r["exc_type"] for r in rec.ast_raises if r["exc_type"] not in ("reraise", "<dynamic>")
        }
        exc_set.update(d["exc_type"] for d in rec.docstring_raises)
        if not exc_set:
            continue
        bare_name = rec.qname.rsplit(".", 1)[-1]
        declared_by_mod_qname.setdefault(f"{rec.module}.{rec.qname}", set()).update(exc_set)
        declared_by_qname.setdefault(rec.qname, set()).update(exc_set)
        declared_by_name.setdefault(bare_name, set()).update(exc_set)

    # Match each function's call sites against internal declared raises.
    resolved: dict[str, list[dict[str, str]]] = {}
    for rec in records:
        pairs: set[tuple[str, str]] = set()
        for callee in rec.calls:
            if callee == rec.qname or callee == f"{rec.module}.{rec.qname}":
                continue
            exc_types: set[str] | None = None
            if callee in declared_by_mod_qname:
                exc_types = declared_by_mod_qname[callee]
            elif f"{rec.module}.{callee}" in declared_by_mod_qname:
                exc_types = declared_by_mod_qname[f"{rec.module}.{callee}"]
            elif callee.startswith("self.") and rec.class_name:
                cls_key = f"{rec.class_name}.{callee.removeprefix('self.')}"
                exc_types = declared_by_qname.get(cls_key)
            elif callee in declared_by_qname:
                exc_types = declared_by_qname[callee]
            elif callee in declared_by_name:
                exc_types = declared_by_name[callee]

            if exc_types:
                for exc_type in exc_types:
                    pairs.add((callee, exc_type))

        if pairs:
            resolved[rec.fn_id] = [
                {"callee": callee, "exc_type": exc_type} for callee, exc_type in sorted(pairs)
            ]
    return resolved


def analyze_commit_errors(modules: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Analyze Python modules for static error propagation (`N10`).

    Args:
        modules: Sequence of module mappings containing `module_name`,
            `repo_path`, and optional `source` text.

    Returns:
        Dictionary with keys `errors_map` and `module_summaries` conforming
        to the Wave 23b shared contract.
    """
    sorted_modules = sorted(modules, key=lambda m: str(m.get("module_name", "")))
    all_records: list[_FunctionRecord] = []
    raw_classes: list[_RawClass] = []
    unresolved_external: list[dict[str, Any]] = []
    module_summaries: dict[str, dict[str, int]] = {}
    analyzed_modules = 0

    for mod in sorted_modules:
        mod_name = str(mod.get("module_name", ""))
        repo_path = str(mod.get("repo_path", ""))
        source = mod.get("source")
        module_summaries[mod_name] = {
            "raises_count": 0,
            "catches_count": 0,
            "broad_catch_count": 0,
            "conversion_count": 0,
        }
        if not isinstance(source, str) or not source:
            continue

        try:
            tree = ast.parse(source, filename=repo_path)
        except SyntaxError:
            continue

        analyzed_modules += 1

        # Collect module-level and class-level functions and class inheritance.
        def _collect_scope(
            body: Sequence[ast.stmt],
            class_name: str | None,
            *,
            _mod_name: str = mod_name,
            _repo_path: str = repo_path,
        ) -> None:
            for node in body:
                if isinstance(node, ast.ClassDef):
                    bases = [_dotted_name(b) or _safe_unparse(b) for b in node.bases]
                    raw_classes.append(
                        _RawClass(
                            name=node.name,
                            bases=bases,
                            module=_mod_name,
                            path=_repo_path,
                            lineno=node.lineno,
                        )
                    )
                    _collect_scope(node.body, node.name)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qname = f"{class_name}.{node.name}" if class_name else node.name
                    fn_id = f"fn:{_mod_name}.{qname}"
                    rec = _FunctionRecord(
                        fn_id=fn_id,
                        module=_mod_name,
                        path=_repo_path,
                        qname=qname,
                        class_name=class_name,
                        lineno=node.lineno,
                        docstring_raises=_parse_docstring_raises(ast.get_docstring(node)),
                    )
                    _walk_function_body(node, rec, unresolved_external)
                    all_records.append(rec)

        _collect_scope(tree.body, None)

    exception_hierarchy = _build_exception_hierarchy(raw_classes)
    called_raises_map = _resolve_called_declared_raises(all_records)

    by_function: dict[str, dict[str, Any]] = {}
    broad_catches: list[dict[str, Any]] = []
    total_raises = 0
    total_catches = 0
    broad_catch_count = 0
    conversion_count = 0

    for rec in sorted(all_records, key=lambda r: r.fn_id):
        called_declared = called_raises_map.get(rec.fn_id, [])
        if not (rec.ast_raises or rec.docstring_raises or rec.catches or called_declared):
            continue

        by_function[rec.fn_id] = {
            "module": rec.module,
            "path": rec.path,
            "lineno": rec.lineno,
            "ast_raises": rec.ast_raises,
            "docstring_raises": rec.docstring_raises,
            "catches": rec.catches,
            "called_declared_raises": called_declared,
        }

        mod_sum = module_summaries[rec.module]
        mod_sum["raises_count"] += len(rec.ast_raises)
        mod_sum["catches_count"] += len(rec.catches)
        total_raises += len(rec.ast_raises)
        total_catches += len(rec.catches)

        for catch in rec.catches:
            if catch["behavior"] == "convert":
                conversion_count += 1
                mod_sum["conversion_count"] += 1
            if catch["is_broad"]:
                broad_catch_count += 1
                mod_sum["broad_catch_count"] += 1
                broad_catches.append(
                    {
                        "fn_id": rec.fn_id,
                        "module": rec.module,
                        "path": rec.path,
                        "lineno": catch["lineno"],
                        "exc_types": catch["exc_types"],
                        "behavior": catch["behavior"],
                        "factual_summary": catch["factual_summary"],
                    }
                )

    broad_catches.sort(key=lambda item: (item["module"], item["fn_id"], item["lineno"]))
    unresolved_external.sort(
        key=lambda item: (item["path"], item["fn_id"], item["lineno"], item["expression"])
    )

    return {
        "errors_map": {
            "by_function": by_function,
            "exception_hierarchy": exception_hierarchy,
            "broad_catches": broad_catches,
            "unresolved_external": unresolved_external,
            "analysis_scope": {
                "natural_level": ERRORS_NATURAL_LEVEL,
                "analyzed_modules": analyzed_modules,
                "total_modules": len(sorted_modules),
                "analyzed_classes": len(raw_classes),
                "analyzed_functions": len(all_records),
                "markers_searched": list(ERRORS_MARKERS_SEARCHED),
            },
            "summary": {
                "total_raises": total_raises,
                "total_catches": total_catches,
                "broad_catch_count": broad_catch_count,
                "conversion_count": conversion_count,
                "exception_class_count": len(exception_hierarchy),
                "unresolved_external_count": len(unresolved_external),
            },
            "caveat": ERRORS_CAVEAT,
        },
        "module_summaries": module_summaries,
    }


__all__: list[str] = [
    "CATCH_BEHAVIORS",
    "ERRORS_CAVEAT",
    "ERRORS_MARKERS_SEARCHED",
    "ERRORS_NATURAL_LEVEL",
    "analyze_commit_errors",
]
