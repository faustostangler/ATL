"""Deterministic AST-based Configuration & Secret References analyzer (`N2`).

Responsibility:
    Extract configuration definitions (Settings classes and dataclasses), literal
    environment reads, unresolved dynamic environment lookups, versioned
    `pyproject.toml` `[tool.*]` sections, and cross-module consumer attribution
    while enforcing strict TMaC secret non-collection invariants.

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `json`,
    `re`, `tomllib`, `typing`).

Public exports:
    `REDACTED_SECRET_DEFAULT`, `SECRET_NAME_PATTERNS`, `SECURITY_NOTICE`,
    `CONFIG_ROLES`, `CONFIG_MARKERS_SEARCHED`, `is_secret_name`,
    `is_secret_type`, `parse_versioned_pyproject`, `analyze_commit_config`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

REDACTED_SECRET_DEFAULT: str = "[REDACTED_SECRET_DEFAULT]"

SECURITY_NOTICE: str = (
    "Logical names and code locations only; zero secret values or unversioned "
    ".env files are ever collected."
)

SECRET_NAME_PATTERNS: tuple[str, ...] = (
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

CONFIG_ROLES: tuple[str, ...] = (
    "definition",
    "secret_reader",
    "reader",
    "receiver",
    "definition_stub",
    "none",
)

CONFIG_MARKERS_SEARCHED: tuple[str, ...] = (
    "BaseSettings",
    "*Settings",
    "@dataclass *Config",
    "os.environ",
    "os.getenv",
    "pyproject.toml",
)

_DYNAMIC_REASON: str = "Dynamic configuration key cannot be resolved statically"
_SECRET_TYPE_MARKERS: tuple[str, ...] = ("SecretStr", "SecretBytes")
_DOC_ATTR_HEADER_RE = re.compile(r"^\s*(?:Attributes|Fields):\s*$", re.IGNORECASE | re.MULTILINE)
_DOC_ATTR_ITEM_RE = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\([^)]*\))?\s*:")
_SETTINGS_VAR_HINTS: tuple[str, ...] = ("settings", "config", "cfg")
_SKIP_FIELD_NAMES: frozenset[str] = frozenset({"model_config"})
_ROLE_PRECEDENCE: dict[str, int] = {
    "none": 0,
    "definition_stub": 1,
    "receiver": 2,
    "reader": 3,
    "secret_reader": 4,
    "definition": 5,
}


@dataclass(slots=True)
class _SettingsClassMeta:
    """Internal index of one discovered Settings class definition."""

    class_name: str
    module_name: str
    repo_path: str
    lineno: int
    bases: list[str]
    env_prefix: str
    field_names: set[str]


def is_secret_name(name: str) -> bool:
    """Return True when a logical config or env var name matches secret patterns."""
    lowered = name.lower()
    return any(pattern in lowered for pattern in SECRET_NAME_PATTERNS)


def is_secret_type(annotation: str) -> bool:
    """Return True when a type annotation declares a Pydantic secret type."""
    return any(marker in annotation for marker in _SECRET_TYPE_MARKERS)


def _is_secret_ref(name: str, env_name: str, annotation: str) -> bool:
    """Return True when name, env var name, or type annotation marks a secret."""
    return is_secret_name(name) or is_secret_name(env_name) or is_secret_type(annotation)


def _dotted_name(node: ast.AST) -> str | None:
    """Extract a dotted identifier chain from `Name` and `Attribute` AST nodes."""
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _collect_import_aliases(tree: ast.Module) -> dict[str, str]:
    """Build a module-level map of local import names to dotted target names."""
    aliases: dict[str, str] = {}
    for stmt in ast.walk(tree):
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


def _resolve_alias(name: str, aliases: dict[str, str]) -> str:
    """Resolve the leading identifier of a dotted name via import aliases."""
    head, sep, tail = name.partition(".")
    mapped = aliases.get(head)
    if mapped is None:
        return name
    return f"{mapped}{sep}{tail}" if sep else mapped


def _safe_unparse(node: ast.AST) -> str:
    """Serialize an AST node to source text without raising."""
    try:
        return ast.unparse(node)
    except Exception:
        return "<expression>"


def _is_ellipsis_node(node: ast.expr) -> bool:
    """Return True when an AST expression is the literal `...` ellipsis."""
    return isinstance(node, ast.Constant) and node.value is Ellipsis


def _has_dataclass_decorator(cls_node: ast.ClassDef) -> bool:
    """Return True when a class carries a `@dataclass` decorator."""
    for dec in cls_node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        raw = _dotted_name(target) or ""
        if raw.split(".")[-1] == "dataclass":
            return True
    return False


def _is_settings_class(cls_node: ast.ClassDef, aliases: dict[str, str]) -> bool:
    """Return True when a class represents a Settings or dataclass Config object."""
    for base in cls_node.bases:
        raw = _dotted_name(base)
        if raw is None:
            continue
        resolved = _resolve_alias(raw, aliases)
        if resolved.split(".")[-1] == "BaseSettings":
            return True

    if cls_node.name.endswith("Settings"):
        return True

    return cls_node.name.endswith("Config") and _has_dataclass_decorator(cls_node)


def _extract_env_prefix(cls_node: ast.ClassDef) -> str:
    """Extract literal `env_prefix` from `SettingsConfigDict` or inner `Config`."""
    for stmt in cls_node.body:
        if (
            isinstance(stmt, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "model_config" for t in stmt.targets)
            and isinstance(stmt.value, ast.Call)
        ):
            for kw in stmt.value.keywords:
                if (
                    kw.arg == "env_prefix"
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                ):
                    return kw.value.value
        elif isinstance(stmt, ast.ClassDef) and stmt.name == "Config":
            for inner in stmt.body:
                if (
                    isinstance(inner, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "env_prefix" for t in inner.targets)
                    and isinstance(inner.value, ast.Constant)
                    and isinstance(inner.value.value, str)
                ):
                    return inner.value.value
    return ""


def _documented_attributes_from_docstring(cls_node: ast.ClassDef) -> set[str]:
    """Extract field names listed under `Attributes:` or `Fields:` in a class docstring."""
    doc = ast.get_docstring(cls_node, clean=False)
    if not doc:
        return set()
    match = _DOC_ATTR_HEADER_RE.search(doc)
    if match is None:
        return set()
    names: set[str] = set()
    for line in doc[match.end() :].splitlines():
        if not line.strip():
            continue
        item = _DOC_ATTR_ITEM_RE.match(line)
        if item is not None:
            names.add(item.group(1))
        elif not line.startswith((" ", "\t")):
            break
    return names


def _parse_field_default_and_doc(
    value_node: ast.expr | None,
) -> tuple[bool, ast.expr | None, str | None, bool]:
    """Return `(default_declared, default_expr, factory_label, has_description)` for a field."""
    if value_node is None:
        return False, None, None, False

    if isinstance(value_node, ast.Call):
        raw = _dotted_name(value_node.func) or ""
        if raw.split(".")[-1] in {"Field", "field"}:
            default_declared = False
            default_expr: ast.expr | None = None
            factory_label: str | None = None
            has_doc = False

            if value_node.args and not _is_ellipsis_node(value_node.args[0]):
                default_declared = True
                default_expr = value_node.args[0]

            for kw in value_node.keywords:
                if kw.arg == "default" and not _is_ellipsis_node(kw.value):
                    default_declared = True
                    default_expr = kw.value
                elif kw.arg == "default_factory":
                    default_declared = True
                    factory_label = f"factory:{_safe_unparse(kw.value)}"
                elif (
                    kw.arg == "description"
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                    and kw.value.value.strip()
                ):
                    has_doc = True

            return default_declared, default_expr, factory_label, has_doc

    return True, value_node, None, False


def _format_default_value(
    *,
    is_secret: bool,
    default_declared: bool,
    default_expr: ast.expr | None,
    factory_label: str | None,
) -> str | None:
    """Format a safe default representation, redacting secrets unconditionally."""
    if not default_declared:
        return None
    if is_secret:
        return REDACTED_SECRET_DEFAULT
    if factory_label is not None:
        return factory_label
    if default_expr is not None:
        return _safe_unparse(default_expr)
    return None


def _extract_settings_entries(
    tree: ast.Module,
    module_name: str,
    repo_path: str,
    aliases: dict[str, str],
) -> tuple[list[dict[str, Any]], list[_SettingsClassMeta]]:
    """Extract configuration field entries from Settings and Config classes in `tree`."""
    entries: list[dict[str, Any]] = []
    classes_meta: list[_SettingsClassMeta] = []

    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or not _is_settings_class(node, aliases):
            continue

        env_prefix = _extract_env_prefix(node)
        doc_attrs = _documented_attributes_from_docstring(node)
        field_names: set[str] = set()

        # Walk class body statements to capture typed fields and adjacent attribute docstrings.
        for idx, stmt in enumerate(node.body):
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                continue
            field_name = stmt.target.id
            if field_name in _SKIP_FIELD_NAMES or (
                field_name.startswith("__") and field_name.endswith("__")
            ):
                continue

            annotation = _safe_unparse(stmt.annotation)
            if "ClassVar" in annotation:
                continue

            default_declared, default_expr, factory_label, field_has_doc = (
                _parse_field_default_and_doc(stmt.value)
            )
            has_attr_doc = False
            if idx + 1 < len(node.body):
                nxt = node.body[idx + 1]
                if (
                    isinstance(nxt, ast.Expr)
                    and isinstance(nxt.value, ast.Constant)
                    and isinstance(nxt.value.value, str)
                    and nxt.value.value.strip()
                ):
                    has_attr_doc = True

            env_name = f"{env_prefix}{field_name.upper()}" if env_prefix else field_name.upper()
            secret = _is_secret_ref(field_name, env_name, annotation)
            required = not default_declared
            has_doc = field_has_doc or has_attr_doc or (field_name in doc_attrs)
            default_value = _format_default_value(
                is_secret=secret,
                default_declared=default_declared,
                default_expr=default_expr,
                factory_label=factory_label,
            )

            field_names.add(field_name)
            entries.append(
                {
                    "name": field_name,
                    "env_name": env_name,
                    "type_annotation": annotation,
                    "default_declared": default_declared,
                    "default_value": default_value,
                    "required": required,
                    "is_secret_ref": secret,
                    "has_doc": has_doc,
                    "doc_gap": required and not has_doc,
                    "definition_path": repo_path,
                    "definition_line": stmt.lineno,
                    "source_kind": "settings_class",
                    "consumers": [],
                }
            )

        classes_meta.append(
            _SettingsClassMeta(
                class_name=node.name,
                module_name=module_name,
                repo_path=repo_path,
                lineno=node.lineno,
                bases=[_safe_unparse(base) for base in node.bases],
                env_prefix=env_prefix,
                field_names=field_names,
            )
        )

    return entries, classes_meta


def _extract_env_lookups(
    tree: ast.Module,
    module_name: str,
    repo_path: str,
    aliases: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract literal env reads and unresolved dynamic env lookups from `tree`."""
    entries: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            raw = _dotted_name(node.func)
            if raw is None:
                continue
            resolved = _resolve_alias(raw, aliases)
            if resolved not in {"os.getenv", "os.environ.get"}:
                continue

            key_node: ast.expr | None = node.args[0] if node.args else None
            default_node: ast.expr | None = node.args[1] if len(node.args) >= 2 else None
            if default_node is None:
                for kw in node.keywords:
                    if kw.arg == "default":
                        default_node = kw.value
                        break

            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                key_name = key_node.value
                default_declared = default_node is not None
                secret = is_secret_name(key_name)
                default_value = _format_default_value(
                    is_secret=secret,
                    default_declared=default_declared,
                    default_expr=default_node,
                    factory_label=None,
                )
                entries.append(
                    {
                        "name": key_name,
                        "env_name": key_name,
                        "type_annotation": "str" if default_declared else "str | None",
                        "default_declared": default_declared,
                        "default_value": default_value,
                        "required": False,
                        "is_secret_ref": secret,
                        "has_doc": False,
                        "doc_gap": False,
                        "definition_path": repo_path,
                        "definition_line": node.lineno,
                        "source_kind": "env_read",
                        "consumers": [
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": node.lineno,
                                "access_kind": "secret_reader" if secret else "reader",
                            }
                        ],
                    }
                )
            else:
                expr_text = _safe_unparse(key_node) if key_node is not None else "<missing>"
                unresolved.append(
                    {
                        "path": repo_path,
                        "lineno": node.lineno,
                        "expression": expr_text,
                        "api": resolved,
                        "reason": _DYNAMIC_REASON,
                    }
                )

        elif isinstance(node, ast.Subscript):
            raw = _dotted_name(node.value)
            if raw is None:
                continue
            resolved = _resolve_alias(raw, aliases)
            if resolved != "os.environ":
                continue

            slice_node = node.slice
            if isinstance(slice_node, ast.Constant) and isinstance(slice_node.value, str):
                key_name = slice_node.value
                secret = is_secret_name(key_name)
                entries.append(
                    {
                        "name": key_name,
                        "env_name": key_name,
                        "type_annotation": "str",
                        "default_declared": False,
                        "default_value": None,
                        "required": True,
                        "is_secret_ref": secret,
                        "has_doc": False,
                        "doc_gap": True,
                        "definition_path": repo_path,
                        "definition_line": node.lineno,
                        "source_kind": "env_read",
                        "consumers": [
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": node.lineno,
                                "access_kind": "secret_reader" if secret else "reader",
                            }
                        ],
                    }
                )
            else:
                unresolved.append(
                    {
                        "path": repo_path,
                        "lineno": node.lineno,
                        "expression": _safe_unparse(slice_node),
                        "api": "os.environ[]",
                        "reason": _DYNAMIC_REASON,
                    }
                )

    return entries, unresolved


def _promote_role(roles: dict[str, str], module_name: str, candidate: str) -> None:
    """Upgrade a module's `config_role` only if `candidate` has higher precedence."""
    current = roles.get(module_name, "none")
    if _ROLE_PRECEDENCE.get(candidate, 0) > _ROLE_PRECEDENCE.get(current, 0):
        roles[module_name] = candidate


def _collect_settings_var_names(tree: ast.Module, settings_class_names: set[str]) -> set[str]:
    """Identify local variable names annotated with or assigned from a Settings class."""
    holder_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation is not None:
            ann_text = _safe_unparse(node.annotation)
            if any(cls_name in ann_text for cls_name in settings_class_names):
                holder_names.add(node.arg)
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and any(cls_name in _safe_unparse(node.annotation) for cls_name in settings_class_names)
        ):
            holder_names.add(node.target.id)
        elif (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and (_dotted_name(node.value.func) or "").split(".")[-1] in settings_class_names
        ):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    holder_names.add(target.id)
    return holder_names


def _is_settings_receiver(receiver_name: str, holder_names: set[str]) -> bool:
    """Return True when an attribute receiver likely holds a Settings instance."""
    leaf = receiver_name.split(".")[-1].lower()
    if receiver_name in holder_names or leaf in holder_names:
        return True
    return any(hint in leaf for hint in _SETTINGS_VAR_HINTS)


def parse_versioned_pyproject(pyproject_text: str | None) -> list[dict[str, Any]]:
    """Parse versioned `pyproject.toml` top-level `[tool.*]` sections without values."""
    if not pyproject_text:
        return []
    try:
        parsed = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError:
        return []

    tool_section = parsed.get("tool")
    if not isinstance(tool_section, dict) or not tool_section:
        return []

    sections = sorted(f"tool.{key}" for key in tool_section if isinstance(key, str))
    if not sections:
        return []

    return [
        {
            "path": "pyproject.toml",
            "format": "toml",
            "sections": sections,
        }
    ]


def _build_secret_reference_record(entry: dict[str, Any]) -> dict[str, Any]:
    """Project a secret-flagged entry down to logical name, locations, and redacted sentinel."""
    return {
        "name": entry["name"],
        "env_name": entry["env_name"],
        "definition_path": entry["definition_path"],
        "definition_line": entry["definition_line"],
        "source_kind": entry["source_kind"],
        "default_declared": entry["default_declared"],
        "default_value": REDACTED_SECRET_DEFAULT if entry["default_declared"] else None,
        "required": entry["required"],
        "consumers": list(entry["consumers"]),
    }


def _assert_no_raw_secret_leak(payload: dict[str, Any]) -> None:
    """Guardrail verifying every secret entry carries only `None` or redacted sentinel."""
    for entry in payload["entries"]:
        if entry["is_secret_ref"]:
            val = entry["default_value"]
            if val is not None and val != REDACTED_SECRET_DEFAULT:
                entry["default_value"] = REDACTED_SECRET_DEFAULT
    for ref in payload["secret_references"]:
        val = ref["default_value"]
        if val is not None and val != REDACTED_SECRET_DEFAULT:
            ref["default_value"] = REDACTED_SECRET_DEFAULT


def analyze_commit_config(
    modules: Sequence[dict[str, Any]],
    *,
    pyproject_text: str | None = None,
) -> dict[str, Any]:
    """Analyze configuration definitions, env reads, dynamic lookups, and consumers.

    Args:
        modules: Sequence of dicts containing `module_name`, `repo_path`, and `source`.
        pyproject_text: Optional tracked `pyproject.toml` file text.

    Returns:
        Dictionary containing `config_map`, `module_roles`, and `module_refs`.
        Never reads `.env`, unversioned files, or host `os.environ`.
    """
    entries: list[dict[str, Any]] = []
    unresolved_dynamic: list[dict[str, Any]] = []
    settings_meta: list[_SettingsClassMeta] = []
    parsed_trees: list[tuple[str, str, ast.Module, dict[str, str]]] = []
    module_roles: dict[str, str] = {}
    module_refs: dict[str, set[str]] = {}
    analyzed_modules = 0
    analyzed_classes = 0

    # Pass 1: parse module ASTs and extract Settings definitions and env lookups.
    for mod in sorted(modules, key=lambda item: str(item.get("module_name", ""))):
        module_name = str(mod.get("module_name", ""))
        repo_path = str(mod.get("repo_path", ""))
        source = mod.get("source")
        module_roles.setdefault(module_name, "none")
        module_refs.setdefault(module_name, set())

        if not isinstance(source, str) or not repo_path.endswith(".py"):
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        analyzed_modules += 1
        analyzed_classes += sum(1 for node in ast.walk(tree) if isinstance(node, ast.ClassDef))
        aliases = _collect_import_aliases(tree)
        parsed_trees.append((module_name, repo_path, tree, aliases))

        mod_settings, mod_meta = _extract_settings_entries(tree, module_name, repo_path, aliases)
        if mod_meta:
            for meta in mod_meta:
                _promote_role(
                    module_roles,
                    module_name,
                    "definition" if meta.field_names else "definition_stub",
                )
            settings_meta.extend(mod_meta)
        for entry in mod_settings:
            entries.append(entry)
            module_refs[module_name].add(entry["name"])

        mod_env_entries, mod_unresolved = _extract_env_lookups(
            tree, module_name, repo_path, aliases
        )
        for entry in mod_env_entries:
            entries.append(entry)
            module_refs[module_name].add(entry["name"])
            _promote_role(
                module_roles,
                module_name,
                "secret_reader" if entry["is_secret_ref"] else "reader",
            )
        unresolved_dynamic.extend(mod_unresolved)

    # Index Settings class names and field entries for cross-module consumer attribution.
    settings_class_names = {meta.class_name for meta in settings_meta}
    settings_entries_by_field: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if entry["source_kind"] == "settings_class":
            settings_entries_by_field.setdefault(entry["name"], []).append(entry)

    # Pass 2: attribute Settings imports, parameter receivers, and field readers.
    if settings_class_names:
        for module_name, repo_path, tree, _aliases in parsed_trees:
            imported_settings = False
            for stmt in ast.walk(tree):
                if isinstance(stmt, ast.ImportFrom) and any(
                    alias.name in settings_class_names for alias in stmt.names
                ):
                    imported_settings = True
                    break

            holder_names = _collect_settings_var_names(tree, settings_class_names)
            if imported_settings or holder_names:
                _promote_role(module_roles, module_name, "receiver")

            seen_consumers: set[tuple[str, str, int]] = set()
            for node in ast.walk(tree):
                if not isinstance(node, ast.Attribute):
                    continue
                if node.attr not in settings_entries_by_field:
                    continue
                receiver = _dotted_name(node.value)
                if receiver is None or not _is_settings_receiver(receiver, holder_names):
                    continue
                for target_entry in settings_entries_by_field[node.attr]:
                    dedup_key = (target_entry["name"], module_name, node.lineno)
                    if dedup_key in seen_consumers:
                        continue
                    seen_consumers.add(dedup_key)
                    access_kind = "secret_reader" if target_entry["is_secret_ref"] else "reader"
                    target_entry["consumers"].append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": node.lineno,
                            "access_kind": access_kind,
                        }
                    )
                    module_refs[module_name].add(target_entry["name"])
                    _promote_role(module_roles, module_name, access_kind)

    # Sort all emitted collections deterministically for reproducible payloads.
    entries.sort(
        key=lambda e: (e["definition_path"], e["definition_line"], e["name"], e["source_kind"])
    )
    for entry in entries:
        entry["consumers"].sort(key=lambda c: (c["path"], c["lineno"], c["module"]))

    unresolved_dynamic.sort(key=lambda u: (u["path"], u["lineno"], u["api"], u["expression"]))
    secret_references = [_build_secret_reference_record(e) for e in entries if e["is_secret_ref"]]
    versioned_config_files = parse_versioned_pyproject(pyproject_text)

    # Emit deterministic inventory of all Settings/Config classes including 0-field stubs.
    settings_classes = [
        {
            "class_name": meta.class_name,
            "module": meta.module_name,
            "file": meta.repo_path,
            "line": meta.lineno,
            "field_count": len(meta.field_names),
            "is_stub": len(meta.field_names) == 0,
            "bases": list(meta.bases),
        }
        for meta in sorted(
            settings_meta,
            key=lambda m: (m.repo_path, m.lineno, m.class_name),
        )
    ]

    config_map: dict[str, Any] = {
        "entries": entries,
        "secret_references": secret_references,
        "unresolved_dynamic": unresolved_dynamic,
        "versioned_config_files": versioned_config_files,
        "analyzed_modules": analyzed_modules,
        "analyzed_classes": analyzed_classes,
        "markers_searched": list(CONFIG_MARKERS_SEARCHED),
        "settings_classes": settings_classes,
        "summary": {
            "total_entries": len(entries),
            "required_count": sum(1 for e in entries if e["required"]),
            "doc_gap_count": sum(1 for e in entries if e["doc_gap"]),
            "secret_ref_count": len(secret_references),
            "unresolved_dynamic_count": len(unresolved_dynamic),
        },
        "security_notice": SECURITY_NOTICE,
    }
    _assert_no_raw_secret_leak(config_map)

    # Ensure JSON serializability without mutating values.
    _ = json.dumps(config_map["summary"])

    return {
        "config_map": config_map,
        "module_roles": dict(sorted(module_roles.items())),
        "module_refs": {name: sorted(refs) for name, refs in sorted(module_refs.items())},
    }


__all__: list[str] = [
    "CONFIG_MARKERS_SEARCHED",
    "CONFIG_ROLES",
    "REDACTED_SECRET_DEFAULT",
    "SECRET_NAME_PATTERNS",
    "SECURITY_NOTICE",
    "analyze_commit_config",
    "is_secret_name",
    "is_secret_type",
    "parse_versioned_pyproject",
]
