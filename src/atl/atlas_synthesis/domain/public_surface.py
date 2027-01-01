"""Deterministic AST-based Public Surface & Compatibility analyzer (`N5`).

Responsibility:
    Extract the externally exposed contract of a Python repository snapshot
    (`__all__` entries, package exports, public callables and signatures, public
    DTO fields, enums, CLI `@app.command` handlers, and `[project.scripts]`
    console scripts) and compute versioned structural compatibility diffs under
    `COMPAT_RULES_VERSION = "1.0.0"` (`PS001`..`PS010`).

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `re`,
    `tomllib`, `typing`).

Public exports:
    `COMPAT_RULES_VERSION`, `COMPAT_RULES`, `extract_public_surface`,
    `diff_public_surfaces`, `empty_public_surface_diff`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

COMPAT_RULES_VERSION: str = "1.0.0"

COMPAT_RULES: dict[str, dict[str, str]] = {
    "PS001": {
        "id": "PS001",
        "title": "Public symbol removed",
        "default_severity": "potentially_incompatible",
        "description": "A previously exported public symbol or package export was removed.",
    },
    "PS002": {
        "id": "PS002",
        "title": "Required parameter added",
        "default_severity": "potentially_incompatible",
        "description": "A new parameter without a default value was added to a public callable.",
    },
    "PS003": {
        "id": "PS003",
        "title": "Parameter removed",
        "default_severity": "potentially_incompatible",
        "description": "An existing parameter was removed from a public callable signature.",
    },
    "PS004": {
        "id": "PS004",
        "title": "Default value changed",
        "default_severity": "potentially_incompatible",
        "description": "A parameter or field default value was added, removed, or changed.",
    },
    "PS005": {
        "id": "PS005",
        "title": "Parameter or return type changed",
        "default_severity": "potentially_incompatible",
        "description": "A parameter, field, constant, or return type annotation changed.",
    },
    "PS006": {
        "id": "PS006",
        "title": "Public DTO field removed",
        "default_severity": "potentially_incompatible",
        "description": (
            "A field on a public dataclass, NamedTuple, TypedDict, or BaseModel was removed."
        ),
    },
    "PS007": {
        "id": "PS007",
        "title": "Enum member removed",
        "default_severity": "potentially_incompatible",
        "description": "A member was removed from a public Enum subclass.",
    },
    "PS008": {
        "id": "PS008",
        "title": "CLI command or script removed",
        "default_severity": "potentially_incompatible",
        "description": "A CLI @app.command entry or [project.scripts] console script was removed.",
    },
    "PS009": {
        "id": "PS009",
        "title": "Public symbol or member added",
        "default_severity": "additive",
        "description": (
            "A new public symbol, parameter, DTO field, enum member, or CLI entry was added."
        ),
    },
    "PS010": {
        "id": "PS010",
        "title": "Public symbol renamed with evidence",
        "default_severity": "potentially_incompatible",
        "description": (
            "A removed symbol matches an added symbol in the same module and kind "
            "with identical structural shape."
        ),
    },
}

_PREVIEW_MAX_LEN = 60
_REDACTED_SECRET_DEFAULT = "[REDACTED_SECRET_DEFAULT]"
_SECRET_NAME_PATTERNS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "passwd",
    "api_key",
    "apikey",
    "private_key",
    "credential",
    "auth_key",
    "client_secret",
)
_SECRET_TYPE_MARKERS: tuple[str, ...] = ("SecretStr", "SecretBytes")
_ENUM_BASES: frozenset[str] = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"})
_DTO_BASES: frozenset[str] = frozenset({"NamedTuple", "TypedDict", "BaseModel"})
_SCRIPT_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*=")
_SCRIPTS_HEADER_RE = re.compile(r"^\s*\[project\.scripts\]\s*$")
_SECTION_HEADER_RE = re.compile(r"^\s*\[[^\]]+\]\s*$")


@dataclass(frozen=True, slots=True)
class _ParsedPyproject:
    """Extracted metadata and console scripts from `pyproject.toml`."""

    version_declared: str | None
    versioning_policy_declared: bool
    scripts: tuple[dict[str, Any], ...]
    diagnostics: tuple[dict[str, str], ...]


def _truncate_preview(text: str) -> str:
    """Bound an unparsed AST expression string for deterministic payloads."""
    compact = " ".join(text.split())
    if len(compact) <= _PREVIEW_MAX_LEN:
        return compact
    return compact[: _PREVIEW_MAX_LEN - 3] + "..."


def _unparse_optional(node: ast.AST | None) -> str | None:
    """Return unparsed source text for an AST node or None when absent."""
    if node is None:
        return None
    return _truncate_preview(ast.unparse(node))


def _is_secret_ref(name: str, annotation: str | None) -> bool:
    """Return True when a symbol/field/parameter name or annotation indicates a secret."""
    lowered = name.lower()
    if any(pattern in lowered for pattern in _SECRET_NAME_PATTERNS):
        return True
    return bool(annotation and any(marker in annotation for marker in _SECRET_TYPE_MARKERS))


def _redacted_preview(
    name: str,
    annotation: str | None,
    node: ast.AST | None,
) -> str | None:
    """Return bounded source preview for a default/value, redacting secrets."""
    if node is None:
        return None
    if _is_secret_ref(name, annotation):
        return _REDACTED_SECRET_DEFAULT
    return _unparse_optional(node)


def _format_location(path: str, lineno: int) -> str:
    """Format a reconcilable `path:line` provenance string."""
    if not path:
        return ""
    if lineno > 0:
        return f"{path}:{lineno}"
    return path


def _find_script_lines(pyproject_text: str) -> dict[str, int]:
    """Locate 1-indexed line numbers for entries inside `[project.scripts]`."""
    line_map: dict[str, int] = {}
    in_scripts = False

    # Scan lines sequentially to capture key assignments inside [project.scripts].
    for lineno, line in enumerate(pyproject_text.splitlines(), start=1):
        if _SCRIPTS_HEADER_RE.match(line):
            in_scripts = True
            continue
        if in_scripts and _SECTION_HEADER_RE.match(line):
            in_scripts = False
            continue
        if in_scripts:
            match = _SCRIPT_LINE_RE.match(line)
            if match is not None:
                line_map[match.group(1)] = lineno

    return line_map


def _parse_pyproject(pyproject_text: str | None) -> _ParsedPyproject:
    """Parse version policy and `[project.scripts]` entries from `pyproject.toml`."""
    if not pyproject_text:
        return _ParsedPyproject(None, False, (), ())

    try:
        data = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError as exc:
        return _ParsedPyproject(
            None,
            False,
            (),
            ({"path": "pyproject.toml", "message": f"Invalid TOML: {exc}"},),
        )

    # Detect explicit static version declaration in [project.version].
    project = data.get("project")
    version_declared: str | None = None
    versioning_policy_declared = False
    scripts_out: list[dict[str, Any]] = []

    if isinstance(project, Mapping):
        dynamic_fields = project.get("dynamic")
        is_dynamic_version = isinstance(dynamic_fields, list) and "version" in dynamic_fields
        raw_version = project.get("version")
        if not is_dynamic_version and isinstance(raw_version, str) and raw_version.strip():
            version_declared = raw_version.strip()
            versioning_policy_declared = True

        # Extract console script entry points from [project.scripts].
        raw_scripts = project.get("scripts")
        if isinstance(raw_scripts, Mapping):
            script_lines = _find_script_lines(pyproject_text)
            for script_name, target_ref in sorted(raw_scripts.items()):
                if not isinstance(script_name, str) or not isinstance(target_ref, str):
                    continue
                target_mod = target_ref.split(":", 1)[0] if ":" in target_ref else target_ref
                scripts_out.append(
                    {
                        "id": f"script:{script_name}",
                        "name": script_name,
                        "module": target_mod,
                        "kind": "project_script",
                        "export_source": "project.scripts",
                        "signature": target_ref,
                        "params": [],
                        "returns": None,
                        "fields": [],
                        "enum_members": [],
                        "path": "pyproject.toml",
                        "lineno": script_lines.get(script_name, 0),
                    }
                )

    return _ParsedPyproject(
        version_declared=version_declared,
        versioning_policy_declared=versioning_policy_declared,
        scripts=tuple(scripts_out),
        diagnostics=(),
    )


def _extract_params(args: ast.arguments) -> list[dict[str, Any]]:
    """Extract normalized parameter metadata from a function `ast.arguments` node."""
    params: list[dict[str, Any]] = []
    positional = [*args.posonlyargs, *args.args]
    num_pos = len(positional)
    num_defaults = len(args.defaults)
    default_offset = num_pos - num_defaults

    # Collect positional-only and positional-or-keyword parameters with defaults.
    for idx, arg in enumerate(positional):
        kind = "positional_only" if idx < len(args.posonlyargs) else "positional_or_keyword"
        has_default = idx >= default_offset
        default_node = args.defaults[idx - default_offset] if has_default else None
        ann = _unparse_optional(arg.annotation)
        params.append(
            {
                "name": arg.arg,
                "annotation": ann,
                "has_default": has_default,
                "default_preview": _redacted_preview(arg.arg, ann, default_node),
                "kind": kind,
            }
        )

    # Include *args when declared.
    if args.vararg is not None:
        params.append(
            {
                "name": f"*{args.vararg.arg}",
                "annotation": _unparse_optional(args.vararg.annotation),
                "has_default": False,
                "default_preview": None,
                "kind": "var_positional",
            }
        )

    # Collect keyword-only parameters aligned with kw_defaults.
    for arg, default_node in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        has_default = default_node is not None
        ann = _unparse_optional(arg.annotation)
        params.append(
            {
                "name": arg.arg,
                "annotation": ann,
                "has_default": has_default,
                "default_preview": _redacted_preview(arg.arg, ann, default_node),
                "kind": "keyword_only",
            }
        )

    # Include **kwargs when declared.
    if args.kwarg is not None:
        params.append(
            {
                "name": f"**{args.kwarg.arg}",
                "annotation": _unparse_optional(args.kwarg.annotation),
                "has_default": False,
                "default_preview": None,
                "kind": "var_keyword",
            }
        )

    return params


def _format_signature(params: Sequence[Mapping[str, Any]], returns: str | None) -> str:
    """Format a compact deterministic callable signature string."""
    parts: list[str] = []
    inserted_star = False
    for param in params:
        if param["kind"] == "keyword_only" and not inserted_star:
            parts.append("*")
            inserted_star = True
        if param["kind"] == "var_positional":
            inserted_star = True
        chunk = str(param["name"])
        if param["annotation"]:
            chunk = f"{chunk}: {param['annotation']}"
        if param["has_default"] and param["default_preview"] is not None:
            chunk = f"{chunk} = {param['default_preview']}"
        parts.append(chunk)
    joined = ", ".join(parts)
    if returns:
        return f"({joined}) -> {returns}"
    return f"({joined})"


def _cli_command_name(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Return explicit or inferred CLI command name if decorated with `*.command`."""
    for dec in node.decorator_list:
        func_node: ast.AST | None = None
        call_node: ast.Call | None = None
        if isinstance(dec, ast.Call):
            call_node = dec
            func_node = dec.func
        elif isinstance(dec, ast.Attribute):
            func_node = dec

        if not isinstance(func_node, ast.Attribute) or func_node.attr != "command":
            continue

        if call_node is not None:
            if (
                call_node.args
                and isinstance(call_node.args[0], ast.Constant)
                and isinstance(call_node.args[0].value, str)
            ):
                return call_node.args[0].value
            for kw in call_node.keywords:
                if (
                    kw.arg == "name"
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                ):
                    return kw.value.value
        return node.name

    return None


def _base_leaf_name(base: ast.expr) -> str:
    """Extract the trailing class name from a base expression."""
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute):
        return base.attr
    return ast.unparse(base)


def _has_dataclass_decorator(node: ast.ClassDef) -> bool:
    """Return True when a class carries a `@dataclass` decorator."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        if isinstance(target, ast.Name) and target.id == "dataclass":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "dataclass":
            return True
    return False


def _extract_class_symbol(
    node: ast.ClassDef,
    *,
    module_name: str,
    repo_path: str,
    export_source: str,
) -> dict[str, Any]:
    """Extract public class, DTO, or enum contract details from an `ast.ClassDef`."""
    base_names = [_base_leaf_name(b) for b in node.bases]
    is_enum = any(name in _ENUM_BASES for name in base_names)
    is_dto = _has_dataclass_decorator(node) or any(name in _DTO_BASES for name in base_names)
    kind = "enum" if is_enum else ("dto" if is_dto else "class")

    fields: list[dict[str, Any]] = []
    enum_members: list[dict[str, Any]] = []

    # Collect enum members or public annotated DTO/class fields from the class body.
    for stmt in node.body:
        if is_enum and isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    enum_members.append(
                        {
                            "name": target.id,
                            "value": _truncate_preview(ast.unparse(stmt.value)),
                        }
                    )
        elif (
            is_enum
            and isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and not stmt.target.id.startswith("_")
            and stmt.value is not None
        ):
            enum_members.append(
                {
                    "name": stmt.target.id,
                    "value": _truncate_preview(ast.unparse(stmt.value)),
                }
            )
        elif (
            not is_enum
            and isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and not stmt.target.id.startswith("_")
        ):
            ann = _unparse_optional(stmt.annotation) or ""
            if ann.startswith("ClassVar"):
                continue
            has_default = stmt.value is not None
            fields.append(
                {
                    "name": stmt.target.id,
                    "annotation": ann or None,
                    "has_default": has_default,
                    "default_preview": _redacted_preview(stmt.target.id, ann, stmt.value),
                    "lineno": stmt.lineno,
                }
            )

    bases_text = ", ".join(ast.unparse(b) for b in node.bases)
    signature = f"class {node.name}({bases_text})" if bases_text else f"class {node.name}"
    return {
        "id": f"cls:{module_name}.{node.name}",
        "name": node.name,
        "module": module_name,
        "kind": kind,
        "export_source": export_source,
        "signature": signature,
        "params": [],
        "returns": None,
        "fields": fields,
        "enum_members": enum_members,
        "path": repo_path,
        "lineno": node.lineno,
    }


def _extract_all_declaration(
    tree: ast.Module,
) -> tuple[set[str], bool, bool]:
    """Inspect top-level `__all__` assignments.

    Returns:
        Tuple `(explicit_names, has_explicit_all, is_dynamic_all)`.
    """
    explicit_names: set[str] = set()
    has_explicit_all = False
    is_dynamic_all = False

    for stmt in tree.body:
        target_is_all = False
        value_node: ast.AST | None = None
        if isinstance(stmt, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "__all__" for t in stmt.targets):
                target_is_all = True
                value_node = stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "__all__":
                target_is_all = True
                value_node = stmt.value
        elif (
            isinstance(stmt, ast.AugAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
        ):
            is_dynamic_all = True
            continue

        if not target_is_all or value_node is None:
            continue

        if isinstance(value_node, (ast.List, ast.Tuple, ast.Set)) and all(
            isinstance(elt, ast.Constant) and isinstance(elt.value, str) for elt in value_node.elts
        ):
            has_explicit_all = True
            for elt in value_node.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    explicit_names.add(elt.value)
        else:
            is_dynamic_all = True

    return explicit_names, has_explicit_all, is_dynamic_all


def _extract_module_symbols(
    *,
    module_name: str,
    repo_path: str,
    source: str,
) -> tuple[list[dict[str, Any]], bool, list[dict[str, str]]]:
    """Extract all public surface symbols from a single Python module source."""
    try:
        tree = ast.parse(source, filename=repo_path)
    except SyntaxError as exc:
        return [], False, [{"path": repo_path, "message": f"SyntaxError: {exc.msg}"}]

    explicit_all, has_explicit_all, is_dynamic_all = _extract_all_declaration(tree)
    diagnostics: list[dict[str, str]] = []
    if is_dynamic_all:
        diagnostics.append(
            {
                "path": repo_path,
                "message": f"Dynamic __all__ in {module_name} cannot be resolved statically",
            }
        )

    is_init = repo_path.endswith("__init__.py")
    symbols: list[dict[str, Any]] = []
    defined_names: set[str] = set()
    imported_names: dict[str, int] = {}

    # Walk top-level statements to extract callables, CLI commands, classes, constants, and imports.
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cli_name = _cli_command_name(stmt)
            params = _extract_params(stmt.args)
            returns = _unparse_optional(stmt.returns)
            signature = _format_signature(params, returns)

            if cli_name is not None:
                defined_names.add(stmt.name)
                symbols.append(
                    {
                        "id": f"cli:{module_name}.{cli_name}",
                        "name": cli_name,
                        "module": module_name,
                        "kind": "cli_command",
                        "export_source": "cli_command",
                        "signature": signature,
                        "params": params,
                        "returns": returns,
                        "fields": [],
                        "enum_members": [],
                        "path": repo_path,
                        "lineno": stmt.lineno,
                    }
                )
                continue

            is_public = (
                (stmt.name in explicit_all) if has_explicit_all else (not stmt.name.startswith("_"))
            )
            if is_public:
                defined_names.add(stmt.name)
                export_source = "__all__" if stmt.name in explicit_all else "module_public"
                symbols.append(
                    {
                        "id": f"fn:{module_name}.{stmt.name}",
                        "name": stmt.name,
                        "module": module_name,
                        "kind": "function",
                        "export_source": export_source,
                        "signature": signature,
                        "params": params,
                        "returns": returns,
                        "fields": [],
                        "enum_members": [],
                        "path": repo_path,
                        "lineno": stmt.lineno,
                    }
                )

        elif isinstance(stmt, ast.ClassDef):
            is_public = (
                (stmt.name in explicit_all) if has_explicit_all else (not stmt.name.startswith("_"))
            )
            if is_public:
                defined_names.add(stmt.name)
                export_source = "__all__" if stmt.name in explicit_all else "module_public"
                symbols.append(
                    _extract_class_symbol(
                        stmt,
                        module_name=module_name,
                        repo_path=repo_path,
                        export_source=export_source,
                    )
                )

        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            name = stmt.target.id
            if name == "__all__":
                continue
            is_public = (name in explicit_all) if has_explicit_all else (not name.startswith("_"))
            if is_public:
                defined_names.add(name)
                export_source = "__all__" if name in explicit_all else "module_public"
                ann = _unparse_optional(stmt.annotation)
                symbols.append(
                    {
                        "id": f"const:{module_name}.{name}",
                        "name": name,
                        "module": module_name,
                        "kind": "constant",
                        "export_source": export_source,
                        "signature": _redacted_preview(name, ann, stmt.value) or "",
                        "params": [],
                        "returns": ann,
                        "fields": [],
                        "enum_members": [],
                        "path": repo_path,
                        "lineno": stmt.lineno,
                    }
                )

        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if not isinstance(target, ast.Name):
                    continue
                name = target.id
                if name == "__all__":
                    continue
                is_public = (
                    (name in explicit_all) if has_explicit_all else (not name.startswith("_"))
                )
                if is_public:
                    defined_names.add(name)
                    export_source = "__all__" if name in explicit_all else "module_public"
                    symbols.append(
                        {
                            "id": f"const:{module_name}.{name}",
                            "name": name,
                            "module": module_name,
                            "kind": "constant",
                            "export_source": export_source,
                            "signature": _redacted_preview(name, None, stmt.value) or "",
                            "params": [],
                            "returns": None,
                            "fields": [],
                            "enum_members": [],
                            "path": repo_path,
                            "lineno": stmt.lineno,
                        }
                    )

        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                bound = alias.asname or alias.name
                imported_names[bound] = stmt.lineno

    # Emit explicit __all__ or __init__.py package re-exports not defined locally.
    reexport_candidates = (
        explicit_all
        if has_explicit_all
        else ({name for name in imported_names if not name.startswith("_")} if is_init else set())
    )
    for name in sorted(reexport_candidates):
        if name in defined_names:
            continue
        export_source = "__all__" if name in explicit_all else "package_export"
        symbols.append(
            {
                "id": f"export:{module_name}.{name}",
                "name": name,
                "module": module_name,
                "kind": "export",
                "export_source": export_source,
                "signature": "",
                "params": [],
                "returns": None,
                "fields": [],
                "enum_members": [],
                "path": repo_path,
                "lineno": imported_names.get(name, 1),
            }
        )

    return symbols, is_dynamic_all, diagnostics


def extract_public_surface(
    modules: Sequence[Mapping[str, Any]],
    sources_by_path: Mapping[str, str | None],
    pyproject_text: str | None = None,
) -> dict[str, Any]:
    """Extract deterministic public surface inventory from snapshot modules and metadata.

    Args:
        modules: Sequence of module mappings containing `module_name` (or `module`)
            and `repo_path` (or `path`).
        sources_by_path: Mapping from repository-relative file path to source text.
        pyproject_text: Optional `pyproject.toml` content for version policy and scripts.

    Returns:
        JSON-serializable public surface dictionary stamped with `COMPAT_RULES_VERSION`.
    """
    parsed_pyproject = _parse_pyproject(pyproject_text)
    symbols: list[dict[str, Any]] = list(parsed_pyproject.scripts)
    diagnostics: list[dict[str, str]] = list(parsed_pyproject.diagnostics)
    dynamic_all_modules: list[str] = []

    # Process each Python module present in the snapshot source mapping.
    for mod in sorted(
        modules,
        key=lambda item: str(item.get("module_name") or item.get("module") or ""),
    ):
        module_name = str(mod.get("module_name") or mod.get("module") or "")
        repo_path = str(mod.get("repo_path") or mod.get("path") or "")
        if not repo_path.endswith(".py"):
            continue
        source = sources_by_path.get(repo_path)
        if not source:
            continue

        mod_symbols, is_dynamic, mod_diags = _extract_module_symbols(
            module_name=module_name,
            repo_path=repo_path,
            source=source,
        )
        symbols.extend(mod_symbols)
        diagnostics.extend(mod_diags)
        if is_dynamic:
            dynamic_all_modules.append(module_name)

    # Sort deterministically and summarize counts by symbol kind.
    symbols.sort(key=lambda sym: (str(sym["id"]), str(sym["path"]), int(sym["lineno"])))
    by_kind: dict[str, int] = {}
    for sym in symbols:
        kind = str(sym["kind"])
        by_kind[kind] = by_kind.get(kind, 0) + 1

    return {
        "compat_rules_version": COMPAT_RULES_VERSION,
        "versioning_policy_declared": parsed_pyproject.versioning_policy_declared,
        "version_declared": parsed_pyproject.version_declared,
        "symbol_count": len(symbols),
        "symbols": symbols,
        "by_kind": dict(sorted(by_kind.items())),
        "dynamic_all_modules": sorted(set(dynamic_all_modules)),
        "diagnostics": diagnostics,
    }


def _symbol_fingerprint(sym: Mapping[str, Any]) -> tuple[Any, ...]:
    """Compute structural shape fingerprint for 1-to-1 rename detection (`PS010`)."""
    params_fp = tuple(
        (
            str(p.get("name", "")),
            p.get("annotation"),
            bool(p.get("has_default", False)),
            str(p.get("kind", "")),
        )
        for p in sym.get("params", ())
    )
    fields_fp = tuple(
        (
            str(f.get("name", "")),
            f.get("annotation"),
            bool(f.get("has_default", False)),
        )
        for f in sym.get("fields", ())
    )
    enum_fp = tuple((str(m.get("name", "")), m.get("value")) for m in sym.get("enum_members", ()))
    return (
        str(sym.get("module", "")),
        str(sym.get("kind", "")),
        params_fp,
        sym.get("returns"),
        fields_fp,
        enum_fp,
    )


def _make_change(
    *,
    rule_id: str,
    policy_declared: bool,
    symbol_id: str,
    symbol_name: str,
    kind: str,
    summary: str,
    before: Any,
    after: Any,
    before_location: str,
    after_location: str,
    is_additive: bool = False,
) -> dict[str, Any]:
    """Construct a policy-aware compatibility diff entry."""
    if is_additive:
        severity = "additive"
        verdict_label = f"Added under rule {rule_id} (v{COMPAT_RULES_VERSION})"
    elif policy_declared:
        severity = "potentially_incompatible"
        verdict_label = f"potentially incompatible under rule {rule_id}"
    else:
        severity = "structural_change"
        verdict_label = "Structural change (no versioning policy declared)"

    return {
        "rule_id": rule_id,
        "rule_version": COMPAT_RULES_VERSION,
        "severity": severity,
        "verdict_label": verdict_label,
        "symbol_id": symbol_id,
        "symbol_name": symbol_name,
        "kind": kind,
        "summary": summary,
        "before": before,
        "after": after,
        "before_location": before_location,
        "after_location": after_location,
    }


def _summarize_changes(changes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate deterministic summary counts across diff change entries."""
    by_rule: dict[str, int] = {}
    potentially_incompatible_count = 0
    structural_change_count = 0
    additive_count = 0

    for item in changes:
        rule_id = str(item["rule_id"])
        by_rule[rule_id] = by_rule.get(rule_id, 0) + 1
        severity = str(item["severity"])
        if severity == "potentially_incompatible":
            potentially_incompatible_count += 1
        elif severity == "structural_change":
            structural_change_count += 1
        elif severity == "additive":
            additive_count += 1

    return {
        "total_changes": len(changes),
        "potentially_incompatible_count": potentially_incompatible_count,
        "structural_change_count": structural_change_count,
        "additive_count": additive_count,
        "by_rule": dict(sorted(by_rule.items())),
    }


def empty_public_surface_diff(target_surface: Mapping[str, Any]) -> dict[str, Any]:
    """Return an empty initial diff structure when a commit has no parent snapshot."""
    return {
        "compat_rules_version": COMPAT_RULES_VERSION,
        "versioning_policy_declared": bool(target_surface.get("versioning_policy_declared", False)),
        "base_version": None,
        "target_version": target_surface.get("version_declared"),
        "changes": [],
        "summary": _summarize_changes(()),
    }


def diff_public_surfaces(
    base_surface: Mapping[str, Any],
    target_surface: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare two public surface snapshots under `COMPAT_RULES_VERSION = "1.0.0"`.

    Args:
        base_surface: Baseline snapshot public surface dict.
        target_surface: Target snapshot public surface dict.

    Returns:
        Deterministically sorted structural change list and summary counts.
    """
    policy_declared = bool(
        target_surface.get("versioning_policy_declared")
        or base_surface.get("versioning_policy_declared")
    )

    base_map: dict[str, Mapping[str, Any]] = {
        str(s["id"]): s for s in base_surface.get("symbols", ())
    }
    target_map: dict[str, Mapping[str, Any]] = {
        str(s["id"]): s for s in target_surface.get("symbols", ())
    }

    removed_ids = sorted(set(base_map) - set(target_map))
    added_ids = sorted(set(target_map) - set(base_map))
    common_ids = sorted(set(base_map) & set(target_map))

    changes: list[dict[str, Any]] = []

    # Detect unambiguous 1-to-1 symbol renames (PS010) before emitting raw removals/additions.
    removed_by_fp: dict[tuple[Any, ...], list[str]] = {}
    for sym_id in removed_ids:
        fp = _symbol_fingerprint(base_map[sym_id])
        removed_by_fp.setdefault(fp, []).append(sym_id)

    added_by_fp: dict[tuple[Any, ...], list[str]] = {}
    for sym_id in added_ids:
        fp = _symbol_fingerprint(target_map[sym_id])
        added_by_fp.setdefault(fp, []).append(sym_id)

    matched_removed: set[str] = set()
    matched_added: set[str] = set()
    for fp, rem_list in removed_by_fp.items():
        add_list = added_by_fp.get(fp, [])
        if len(rem_list) == 1 and len(add_list) == 1:
            old_sym = base_map[rem_list[0]]
            new_sym = target_map[add_list[0]]
            matched_removed.add(rem_list[0])
            matched_added.add(add_list[0])
            changes.append(
                _make_change(
                    rule_id="PS010",
                    policy_declared=policy_declared,
                    symbol_id=str(new_sym["id"]),
                    symbol_name=str(new_sym["name"]),
                    kind=str(new_sym["kind"]),
                    summary=(
                        f"Symbol '{old_sym['name']}' renamed to '{new_sym['name']}' "
                        "with matching signature/shape"
                    ),
                    before=old_sym["name"],
                    after=new_sym["name"],
                    before_location=_format_location(
                        str(old_sym.get("path", "")), int(old_sym.get("lineno", 0))
                    ),
                    after_location=_format_location(
                        str(new_sym.get("path", "")), int(new_sym.get("lineno", 0))
                    ),
                )
            )

    # Emit removals for symbols not matched as renames.
    for sym_id in removed_ids:
        if sym_id in matched_removed:
            continue
        old_sym = base_map[sym_id]
        kind = str(old_sym["kind"])
        rule_id = "PS008" if kind in ("cli_command", "project_script") else "PS001"
        changes.append(
            _make_change(
                rule_id=rule_id,
                policy_declared=policy_declared,
                symbol_id=sym_id,
                symbol_name=str(old_sym["name"]),
                kind=kind,
                summary=f"Removed {kind} '{old_sym['name']}'",
                before=old_sym.get("signature") or old_sym["name"],
                after=None,
                before_location=_format_location(
                    str(old_sym.get("path", "")), int(old_sym.get("lineno", 0))
                ),
                after_location="",
            )
        )

    # Emit additions for symbols not matched as renames.
    for sym_id in added_ids:
        if sym_id in matched_added:
            continue
        new_sym = target_map[sym_id]
        kind = str(new_sym["kind"])
        changes.append(
            _make_change(
                rule_id="PS009",
                policy_declared=policy_declared,
                symbol_id=sym_id,
                symbol_name=str(new_sym["name"]),
                kind=kind,
                summary=f"Added {kind} '{new_sym['name']}'",
                before=None,
                after=new_sym.get("signature") or new_sym["name"],
                before_location="",
                after_location=_format_location(
                    str(new_sym.get("path", "")), int(new_sym.get("lineno", 0))
                ),
                is_additive=True,
            )
        )

    # Compare surviving symbols for signature, DTO field, enum member, and script changes.
    for sym_id in common_ids:
        old_sym = base_map[sym_id]
        new_sym = target_map[sym_id]
        kind = str(new_sym["kind"])
        symbol_name = str(new_sym["name"])
        before_loc = _format_location(str(old_sym.get("path", "")), int(old_sym.get("lineno", 0)))
        after_loc = _format_location(str(new_sym.get("path", "")), int(new_sym.get("lineno", 0)))

        if kind in ("function", "cli_command"):
            old_params = {str(p["name"]): p for p in old_sym.get("params", ())}
            new_params = {str(p["name"]): p for p in new_sym.get("params", ())}

            for pname in sorted(set(old_params) - set(new_params)):
                changes.append(
                    _make_change(
                        rule_id="PS003",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Parameter '{pname}' removed from '{symbol_name}'",
                        before=old_params[pname],
                        after=None,
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )

            for pname in sorted(set(new_params) - set(old_params)):
                param = new_params[pname]
                is_required = not bool(param.get("has_default")) and str(param.get("kind")) not in (
                    "var_positional",
                    "var_keyword",
                )
                rule_id = "PS002" if is_required else "PS009"
                summary = (
                    f"Required parameter '{pname}' added to '{symbol_name}'"
                    if is_required
                    else f"Optional parameter '{pname}' added to '{symbol_name}'"
                )
                changes.append(
                    _make_change(
                        rule_id=rule_id,
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=summary,
                        before=None,
                        after=param,
                        before_location=before_loc,
                        after_location=after_loc,
                        is_additive=not is_required,
                    )
                )

            for pname in sorted(set(old_params) & set(new_params)):
                op = old_params[pname]
                np = new_params[pname]
                if bool(op.get("has_default")) != bool(np.get("has_default")) or op.get(
                    "default_preview"
                ) != np.get("default_preview"):
                    changes.append(
                        _make_change(
                            rule_id="PS004",
                            policy_declared=policy_declared,
                            symbol_id=sym_id,
                            symbol_name=symbol_name,
                            kind=kind,
                            summary=(
                                f"Default value changed for parameter '{pname}' in '{symbol_name}'"
                            ),
                            before=op.get("default_preview"),
                            after=np.get("default_preview"),
                            before_location=before_loc,
                            after_location=after_loc,
                        )
                    )
                if op.get("annotation") != np.get("annotation"):
                    changes.append(
                        _make_change(
                            rule_id="PS005",
                            policy_declared=policy_declared,
                            symbol_id=sym_id,
                            symbol_name=symbol_name,
                            kind=kind,
                            summary=(
                                f"Type annotation changed for parameter '{pname}' "
                                f"in '{symbol_name}'"
                            ),
                            before=op.get("annotation"),
                            after=np.get("annotation"),
                            before_location=before_loc,
                            after_location=after_loc,
                        )
                    )

            if old_sym.get("returns") != new_sym.get("returns"):
                changes.append(
                    _make_change(
                        rule_id="PS005",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Return type changed for '{symbol_name}'",
                        before=old_sym.get("returns"),
                        after=new_sym.get("returns"),
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )

        elif kind in ("dto", "class"):
            old_fields = {str(f["name"]): f for f in old_sym.get("fields", ())}
            new_fields = {str(f["name"]): f for f in new_sym.get("fields", ())}

            for fname in sorted(set(old_fields) - set(new_fields)):
                changes.append(
                    _make_change(
                        rule_id="PS006",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Field '{fname}' removed from '{symbol_name}'",
                        before=old_fields[fname],
                        after=None,
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )
            for fname in sorted(set(new_fields) - set(old_fields)):
                changes.append(
                    _make_change(
                        rule_id="PS009",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Field '{fname}' added to '{symbol_name}'",
                        before=None,
                        after=new_fields[fname],
                        before_location=before_loc,
                        after_location=after_loc,
                        is_additive=True,
                    )
                )
            for fname in sorted(set(old_fields) & set(new_fields)):
                of = old_fields[fname]
                nf = new_fields[fname]
                if bool(of.get("has_default")) != bool(nf.get("has_default")) or of.get(
                    "default_preview"
                ) != nf.get("default_preview"):
                    changes.append(
                        _make_change(
                            rule_id="PS004",
                            policy_declared=policy_declared,
                            symbol_id=sym_id,
                            symbol_name=symbol_name,
                            kind=kind,
                            summary=f"Default value changed for field '{fname}' in '{symbol_name}'",
                            before=of.get("default_preview"),
                            after=nf.get("default_preview"),
                            before_location=before_loc,
                            after_location=after_loc,
                        )
                    )
                if of.get("annotation") != nf.get("annotation"):
                    changes.append(
                        _make_change(
                            rule_id="PS005",
                            policy_declared=policy_declared,
                            symbol_id=sym_id,
                            symbol_name=symbol_name,
                            kind=kind,
                            summary=(
                                f"Type annotation changed for field '{fname}' in '{symbol_name}'"
                            ),
                            before=of.get("annotation"),
                            after=nf.get("annotation"),
                            before_location=before_loc,
                            after_location=after_loc,
                        )
                    )

        elif kind == "enum":
            old_members = {str(m["name"]): m for m in old_sym.get("enum_members", ())}
            new_members = {str(m["name"]): m for m in new_sym.get("enum_members", ())}

            for mname in sorted(set(old_members) - set(new_members)):
                changes.append(
                    _make_change(
                        rule_id="PS007",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Enum member '{mname}' removed from '{symbol_name}'",
                        before=old_members[mname],
                        after=None,
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )
            for mname in sorted(set(new_members) - set(old_members)):
                changes.append(
                    _make_change(
                        rule_id="PS009",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Enum member '{mname}' added to '{symbol_name}'",
                        before=None,
                        after=new_members[mname],
                        before_location=before_loc,
                        after_location=after_loc,
                        is_additive=True,
                    )
                )

        elif kind == "project_script":
            if old_sym.get("signature") != new_sym.get("signature"):
                changes.append(
                    _make_change(
                        rule_id="PS008",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Script target changed for '{symbol_name}'",
                        before=old_sym.get("signature"),
                        after=new_sym.get("signature"),
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )

        elif kind == "constant":
            if old_sym.get("returns") != new_sym.get("returns"):
                changes.append(
                    _make_change(
                        rule_id="PS005",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Type annotation changed for constant '{symbol_name}'",
                        before=old_sym.get("returns"),
                        after=new_sym.get("returns"),
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )
            if old_sym.get("signature") != new_sym.get("signature"):
                changes.append(
                    _make_change(
                        rule_id="PS004",
                        policy_declared=policy_declared,
                        symbol_id=sym_id,
                        symbol_name=symbol_name,
                        kind=kind,
                        summary=f"Value changed for constant '{symbol_name}'",
                        before=old_sym.get("signature"),
                        after=new_sym.get("signature"),
                        before_location=before_loc,
                        after_location=after_loc,
                    )
                )

    changes.sort(
        key=lambda item: (
            str(item["rule_id"]),
            str(item["symbol_id"]),
            str(item["symbol_name"]),
            str(item["before_location"]),
            str(item["after_location"]),
            str(item["summary"]),
        )
    )

    return {
        "compat_rules_version": COMPAT_RULES_VERSION,
        "versioning_policy_declared": policy_declared,
        "base_version": base_surface.get("version_declared"),
        "target_version": target_surface.get("version_declared"),
        "changes": changes,
        "summary": _summarize_changes(changes),
    }


__all__: list[str] = [
    "COMPAT_RULES",
    "COMPAT_RULES_VERSION",
    "diff_public_surfaces",
    "empty_public_surface_diff",
    "extract_public_surface",
]
