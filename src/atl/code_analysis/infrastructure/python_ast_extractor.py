"""Stdlib Python 3.12+ AST and tokenize implementation of `LanguageExtractorPort`.

Responsibility:
    Parse Python source modules and test modules into deeply immutable
    `ModuleSnapshot` and `TestModuleInfo` contracts using standard-library
    `ast` and `tokenize` with zero code execution. Supports PEP 695 type
    aliases and generic type parameters, semantic class stereotypes, McCabe
    cyclomatic complexity, relative import resolution, call/raise extraction,
    inline step comment extraction, `__all__` exports, constant previews,
    AST fingerprints, and test-to-production import traceability.

Key dependencies:
    Standard library (`ast`, `io`, `posixpath`, `tokenize`),
    `atl.contracts.ast_types`, `atl.contracts.atlas_types`, and
    `atl.code_analysis.domain`.

Public exports:
    `PythonAstExtractor`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
import io
import posixpath
import tokenize
from dataclasses import dataclass

from atl.code_analysis.domain.classification import (
    classify_context_and_layer,
    is_generated_or_asset_path,
)
from atl.code_analysis.domain.docstring_parser import parse_docstring
from atl.contracts.ast_types import (
    ClassInfo,
    ConstantInfo,
    FieldInfo,
    FunctionInfo,
    ImportEvidence,
    ModuleSnapshot,
    TestModuleInfo,
    TypeAliasInfo,
)
from atl.contracts.atlas_types import ZonePolicy

_ENUM_BASES = frozenset({"Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"})
_SETTINGS_BASES = frozenset({"BaseSettings"})
_PROTOCOL_BASES = frozenset({"Protocol"})
_ABC_BASES = frozenset({"ABC", "ABCMeta"})
_EXCEPTION_BASES = frozenset({"Exception", "BaseException", "ValueError", "RuntimeError"})
_NESTING_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)
_NESTED_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass(frozen=True, slots=True)
class FunctionAnalysis:
    """Supplementary AST metrics extracted for a single function or method.

    Attributes:
        calls: Sorted tuple of resolved call target descriptors.
        raises: Sorted tuple of normalized raised exception descriptors.
        comments: Ordered tuple of inline comments within `[lineno, end_lineno]`.
        complexity: McCabe-style cyclomatic complexity score (`>= 1`).
        max_nesting_depth: Maximum nested control-flow block depth (`>= 0`).
        self_attrs: Sorted tuple of static `self.<attr>` attribute names accessed.
        self_calls: Sorted tuple of static `self.<method>()` calls made.
    """

    calls: tuple[str, ...]
    raises: tuple[str, ...]
    comments: tuple[str, ...]
    complexity: int
    max_nesting_depth: int = 0
    self_attrs: tuple[str, ...] = ()
    self_calls: tuple[str, ...] = ()


def _path_to_module(repo_path: str, src_root: str) -> str:
    """Convert a POSIX repository-relative file path into a dotted module name."""

    # Normalize POSIX separators and strip the configured src_root prefix when present.
    norm_path = posixpath.normpath(repo_path.replace("\\", "/"))
    norm_root = posixpath.normpath(src_root.replace("\\", "/")).strip("/")
    rel = norm_path
    if norm_root and norm_root != ".":
        prefix = f"{norm_root}/"
        if rel.startswith(prefix):
            rel = rel.removeprefix(prefix)

    # Drop the .py suffix and trailing __init__ segment for package modules.
    if rel.endswith(".py"):
        rel = rel[:-3]
    parts = [part for part in rel.split("/") if part and part != "."]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _extract_comments_by_line(source: str) -> dict[int, str]:
    """Return a mapping of 1-based line numbers to stripped comment text."""

    # Tokenize source text to capture comments keyed by their starting line number.
    comments: dict[int, str] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                text = tok.string.lstrip("#").strip()
                if text:
                    comments[tok.start[0]] = text
    except tokenize.TokenError:
        return comments
    return comments


def _resolve_relative_module(
    current_module: str,
    is_package: bool,
    level: int,
    node_module: str | None,
) -> str | None:
    """Resolve a relative `ImportFrom` node into an absolute dotted module path."""

    # Remove the leaf module segment when resolving relative imports from non-package files.
    parts = [part for part in current_module.split(".") if part]
    if not is_package and parts:
        parts = parts[:-1]

    # Walk upward according to the relative dot level.
    trim = level - 1
    if trim > len(parts):
        return None
    if trim > 0:
        parts = parts[:-trim]
    if node_module:
        parts.extend(node_module.split("."))
    return ".".join(parts) if parts else None


def _extract_imports(
    tree: ast.Module,
    module_name: str,
    is_package: bool,
    root_pkg: str,
) -> tuple[tuple[str, ...], tuple[str, ...], dict[str, str], tuple[ImportEvidence, ...]]:
    """Extract internal imports, external roots, alias origins, and import evidences.

    Args:
        tree: Parsed `ast.Module` node.
        module_name: Dotted import path of the analyzed module.
        is_package: True when the source file is an `__init__.py` package module.
        root_pkg: Top-level package name separating internal from external imports.

    Returns:
        Tuple `(internal_imports, external_imports, symbol_origin_map, import_evidences)`.
    """

    # Walk AST to separate internal/external imports and record exact import evidences.
    internal: set[str] = set()
    external: set[str] = set()
    symbol_map: dict[str, str] = {}
    evidences: set[ImportEvidence] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                asname = alias.asname or name.split(".")[0]
                symbol_map[asname] = name
                is_internal = name == root_pkg or name.startswith(f"{root_pkg}.")
                if is_internal:
                    internal.add(name)
                else:
                    external.add(name.split(".")[0])
                evidences.add(
                    ImportEvidence(
                        target_module=name,
                        symbols=(alias.asname or name.split(".")[-1],),
                        lineno=max(1, node.lineno),
                        kind="import",
                        resolution="resolved" if is_internal else "external",
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            resolved: str | None
            if node.level > 0:
                resolved = _resolve_relative_module(
                    module_name, is_package, node.level, node.module
                )
            else:
                resolved = node.module
            if not resolved:
                continue

            is_internal = resolved == root_pkg or resolved.startswith(f"{root_pkg}.")
            if is_internal:
                internal.add(resolved)
            else:
                external.add(resolved.split(".")[0])

            has_star = any(alias.name == "*" for alias in node.names)
            syms = (
                ("*",) if has_star else tuple(sorted(a.name for a in node.names if a.name != "*"))
            )
            evidences.add(
                ImportEvidence(
                    target_module=resolved,
                    symbols=syms,
                    lineno=max(1, node.lineno),
                    kind="import_from",
                    resolution="resolved" if is_internal else "external",
                )
            )

            for alias in node.names:
                if alias.name == "*":
                    continue
                asname = alias.asname or alias.name
                symbol_map[asname] = alias.name if is_internal else f"{resolved}.{alias.name}"

    sorted_evidences = tuple(
        sorted(evidences, key=lambda e: (e.target_module, e.lineno, e.kind, e.symbols))
    )
    return tuple(sorted(internal)), tuple(sorted(external)), symbol_map, sorted_evidences


def _max_nesting_depth(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute maximum control-flow nesting depth for a callable body.

    Counts nested `If`, `For`, `AsyncFor`, `While`, `Try`, `With`, `AsyncWith`,
    and `Match` statements. Sequential guards and `elif` chains remain at the
    same sibling depth, and nested `def`/`class` bodies are excluded.

    Args:
        node: Parsed function or coroutine AST node.

    Returns:
        Non-negative integer maximum nesting depth.
    """

    def _walk_statements(stmts: list[ast.stmt], depth: int) -> int:
        best = depth
        for stmt in stmts:
            # Skip nested callable and class scopes because each owns its own depth.
            if isinstance(stmt, _NESTED_SCOPE_NODES):
                continue

            if isinstance(stmt, ast.If):
                next_depth = depth + 1
                best = max(best, _walk_statements(stmt.body, next_depth))
                # Treat `elif` chains at the enclosing depth rather than stacking depth.
                if len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.If):
                    best = max(best, _walk_statements(stmt.orelse, depth))
                elif stmt.orelse:
                    best = max(best, _walk_statements(stmt.orelse, next_depth))
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                next_depth = depth + 1
                best = max(best, _walk_statements(stmt.body, next_depth))
                if stmt.orelse:
                    best = max(best, _walk_statements(stmt.orelse, next_depth))
            elif isinstance(stmt, ast.Try):
                next_depth = depth + 1
                best = max(best, _walk_statements(stmt.body, next_depth))
                for handler in stmt.handlers:
                    best = max(best, _walk_statements(handler.body, next_depth))
                if stmt.orelse:
                    best = max(best, _walk_statements(stmt.orelse, next_depth))
                if stmt.finalbody:
                    best = max(best, _walk_statements(stmt.finalbody, next_depth))
            elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                next_depth = depth + 1
                best = max(best, _walk_statements(stmt.body, next_depth))
            elif isinstance(stmt, ast.Match):
                next_depth = depth + 1
                for case in stmt.cases:
                    best = max(best, _walk_statements(case.body, next_depth))
        return best

    # Traverse only top-level body statements of the target callable.
    return _walk_statements(node.body, 0)


def _extract_self_accesses(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    is_instance_method: bool,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Extract sorted static `self.<attr>` accesses and `self.<method>()` calls.

    Args:
        node: Parsed method AST node.
        is_instance_method: True only for non-static, non-classmethod methods.

    Returns:
        Tuple `(self_attrs, self_calls)` of sorted unique identifiers.
    """
    if not is_instance_method:
        return (), ()

    # Walk the method body while skipping nested function and class definitions.
    self_attrs: set[str] = set()
    self_calls: set[str] = set()
    call_func_ids: set[int] = set()
    visited_nodes: list[ast.AST] = []

    stack: list[ast.AST] = list(node.body)
    while stack:
        current = stack.pop()
        if isinstance(current, _NESTED_SCOPE_NODES):
            continue
        visited_nodes.append(current)
        if isinstance(current, ast.Call) and isinstance(current.func, ast.Attribute):
            call_func_ids.add(id(current.func))
            if isinstance(current.func.value, ast.Name) and current.func.value.id == "self":
                self_calls.add(current.func.attr)
        stack.extend(ast.iter_child_nodes(current))

    # Record attribute accesses that are not the callee expression of a direct call.
    for current in visited_nodes:
        if (
            isinstance(current, ast.Attribute)
            and id(current) not in call_func_ids
            and isinstance(current.value, ast.Name)
            and current.value.id == "self"
        ):
            self_attrs.add(current.attr)

    return tuple(sorted(self_attrs)), tuple(sorted(self_calls))


def _cyclomatic_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute McCabe-style cyclomatic complexity for a function or method node.

    Args:
        node: Parsed function or coroutine AST node.

    Returns:
        Integer complexity score (`>= 1`).
    """

    # Count baseline path plus each control-flow branch, boolean operand, and filter clause.
    score = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.IfExp,
                ast.With,
                ast.AsyncWith,
                ast.match_case,
            ),
        ):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += max(0, len(child.values) - 1)
        elif isinstance(child, ast.comprehension):
            score += len(child.ifs)
    return score


def _extract_calls_and_raises(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    owner_class: str | None,
    symbol_map: dict[str, str],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Extract sorted unique call targets and raised exception descriptors.

    Args:
        node: Parsed function or method AST node.
        owner_class: Enclosing class name for `self`/`cls` resolution, or `None`.
        symbol_map: Mapping of local imported aliases to resolved symbol names.

    Returns:
        Tuple `(calls, raises)` of sorted unique descriptor strings.
    """

    # Collect resolved call targets and normalized raised exception descriptors.
    calls: set[str] = set()
    raises: set[str] = set()

    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                calls.add(symbol_map.get(func.id, func.id))
            elif isinstance(func, ast.Attribute):
                if isinstance(func.value, ast.Name) and func.value.id in {"self", "cls"}:
                    if owner_class:
                        calls.add(f"{owner_class}.{func.attr}")
                    else:
                        calls.add(func.attr)
                elif isinstance(func.value, ast.Name):
                    calls.add(f"{func.value.id}.{func.attr}")
                else:
                    calls.add(func.attr)
        elif isinstance(child, ast.Raise) and child.exc is not None:
            exc = child.exc
            if isinstance(exc, ast.Call):
                exc_name = ast.unparse(exc.func)
                if exc.args:
                    msg = ast.unparse(exc.args[0])
                    if len(msg) > 54:
                        msg = msg[:51] + "..."
                    raises.add(f"{exc_name}({msg})")
                else:
                    raises.add(exc_name)
            else:
                raises.add(ast.unparse(exc))

    return tuple(sorted(calls)), tuple(sorted(raises))


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[str, str]:
    """Return `(full_signature, return_annotation)` including PEP 695 generics."""

    # Assemble coroutine prefix, optional PEP 695 generics, parameters, and return annotation.
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    tparams = ""
    if node.type_params:
        tparams = "[" + ", ".join(ast.unparse(tp) for tp in node.type_params) + "]"
    args = ast.unparse(node.args)
    returns = ast.unparse(node.returns) if node.returns else ""
    ret_suffix = f" -> {returns}" if returns else ""
    return f"{prefix}{node.name}{tparams}({args}){ret_suffix}", returns


def _decorator_head(decorator: ast.expr) -> str:
    """Return the unqualified terminal identifier of a decorator expression."""
    unparsed = ast.unparse(decorator)
    return unparsed.split("(", 1)[0].split(".")[-1]


def _classify_class_kind(bases: tuple[str, ...], decorators: tuple[str, ...]) -> str:
    """Classify a class definition into a semantic stereotype string."""

    # Check dataclass decorators first, then match base class terminal names.
    if any("dataclass" in dec for dec in decorators):
        return "dataclass"
    base_heads = {base.split("[", 1)[0].split(".")[-1] for base in bases}
    if base_heads & _ENUM_BASES:
        return "enum"
    if base_heads & _SETTINGS_BASES:
        return "settings"
    if base_heads & _PROTOCOL_BASES:
        return "protocol"
    if base_heads & _EXCEPTION_BASES:
        return "exception"
    return "class"


def _extract_exports(tree: ast.Module) -> tuple[str, ...]:
    """Extract literal string names declared in a top-level `__all__` binding."""

    # Scan top-level assignments and annotated assignments for literal sequence __all__.
    for node in tree.body:
        target_name: str | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name) and node.targets[0].id == "__all__":
                target_name = "__all__"
                value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "__all__"
        ):
            target_name = "__all__"
            value = node.value
        if target_name and isinstance(value, (ast.List, ast.Tuple)):
            names = [
                elt.value
                for elt in value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            return tuple(names)
    return ()


def _preview_value(value: ast.expr | None, limit: int = 80) -> str:
    """Unparse an AST expression into a bounded single-line preview string."""
    if value is None:
        return ""
    text = ast.unparse(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _extract_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    owner_class: str | None,
    comments_by_line: dict[int, str],
    symbol_map: dict[str, str],
) -> FunctionInfo:
    """Build an immutable `FunctionInfo` contract from a function or method AST node."""

    # Derive qualified name, decorators, signature, docstring, and 5-axis metrics.
    qualified_name = f"{owner_class}.{node.name}" if owner_class else node.name
    decorators = tuple(f"@{ast.unparse(dec)}" for dec in node.decorator_list)
    dec_heads = {_decorator_head(dec) for dec in node.decorator_list}
    signature, returns = _format_signature(node)
    doc = parse_docstring(ast.get_docstring(node))
    calls, raises = _extract_calls_and_raises(node, owner_class, symbol_map)
    end_lineno = node.end_lineno or node.lineno
    body_comments = tuple(
        comments_by_line[ln] for ln in sorted(comments_by_line) if node.lineno <= ln <= end_lineno
    )

    is_classmethod = "classmethod" in dec_heads
    is_staticmethod = "staticmethod" in dec_heads
    is_instance_method = owner_class is not None and not is_classmethod and not is_staticmethod
    self_attrs, self_calls = _extract_self_accesses(node, is_instance_method=is_instance_method)

    return FunctionInfo(
        name=node.name,
        signature=signature,
        doc=doc,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        is_method=owner_class is not None,
        is_classmethod=is_classmethod,
        is_staticmethod=is_staticmethod,
        is_property="property" in dec_heads or "cached_property" in dec_heads,
        decorators=decorators,
        lineno=node.lineno,
        end_lineno=end_lineno,
        qualified_name=qualified_name,
        returns=returns,
        calls=calls,
        raises=raises,
        comments=body_comments,
        complexity=_cyclomatic_complexity(node),
        ast_fingerprint=ast.unparse(node),
        max_nesting_depth=_max_nesting_depth(node),
        self_attrs=self_attrs,
        self_calls=self_calls,
    )


def _extract_class(
    node: ast.ClassDef,
    comments_by_line: dict[int, str],
    symbol_map: dict[str, str],
) -> ClassInfo:
    """Build an immutable `ClassInfo` contract from a class definition AST node.

    Compositions are left empty until `attach_compositions` runs across the
    full repository snapshot.
    """

    # Classify semantic stereotypes and PEP 695 generic type parameters.
    bases = tuple(ast.unparse(base) for base in node.bases)
    decorators = tuple(f"@{ast.unparse(dec)}" for dec in node.decorator_list)
    kind = _classify_class_kind(bases, decorators)
    type_params = (
        "[" + ", ".join(ast.unparse(tp) for tp in node.type_params) + "]"
        if node.type_params
        else ""
    )
    doc = parse_docstring(ast.get_docstring(node))
    attr_docs = dict(doc.attributes)
    fields: list[FieldInfo] = []
    enum_members: list[tuple[str, str]] = []
    methods: list[FunctionInfo] = []

    # Collect annotated fields, enum members, and methods from the class body.
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            fname = item.target.id
            fields.append(
                FieldInfo(
                    name=fname,
                    type_annotation=ast.unparse(item.annotation),
                    default=_preview_value(item.value) if item.value is not None else None,
                    description=attr_docs.get(fname, ""),
                    lineno=item.lineno,
                )
            )
        elif isinstance(item, ast.Assign) and kind == "enum":
            for target in item.targets:
                if isinstance(target, ast.Name):
                    preview = _preview_value(item.value)
                    enum_members.append((target.id, preview))
                    fields.append(
                        FieldInfo(
                            name=target.id,
                            type_annotation="",
                            default=preview,
                            description=attr_docs.get(target.id, ""),
                            lineno=item.lineno,
                        )
                    )
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.append(_extract_function(item, node.name, comments_by_line, symbol_map))

    base_heads = {base.split("[", 1)[0].split(".")[-1] for base in bases}
    is_dataclass_flag = any("dataclass" in dec for dec in decorators)
    is_protocol_flag = bool(base_heads & _PROTOCOL_BASES)
    is_enum_flag = bool(base_heads & _ENUM_BASES)
    is_abc_flag = bool(base_heads & _ABC_BASES) or any(
        kw.arg == "metaclass" and ast.unparse(kw.value).split(".")[-1] == "ABCMeta"
        for kw in node.keywords
    )

    return ClassInfo(
        name=node.name,
        bases=bases,
        doc=doc,
        fields=tuple(fields),
        methods=tuple(methods),
        is_dataclass=is_dataclass_flag,
        is_protocol=is_protocol_flag,
        is_enum=is_enum_flag,
        lineno=node.lineno,
        kind=kind,
        type_params=type_params,
        decorators=decorators,
        end_lineno=node.end_lineno or node.lineno,
        enum_members=tuple(enum_members),
        compositions=(),
        ast_fingerprint=ast.unparse(node),
        is_abc=is_abc_flag,
    )


class PythonAstExtractor:
    """Python 3.12+ AST and `tokenize` adapter implementing `LanguageExtractorPort`.

    Object invariant:
        Stateless adapter with `language_name == "python"` and
        `supported_extensions == frozenset({".py"})`. Never executes analyzed
        source code.

    Public attributes:
        language_name: Language identifier (`"python"`).
        supported_extensions: Handled file suffix set (`frozenset({".py"})`).
    """

    language_name: str = "python"
    extractor_version: str = "python:2"
    supported_extensions: frozenset[str] = frozenset({".py"})

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Parse a Python source module into an immutable `ModuleSnapshot`.

        Args:
            repo_path: Repository-relative POSIX path to the `.py` file.
            source: UTF-8 Python source text.
            src_root: Repository-relative source root directory.
            root_pkg: Top-level package identifier separating internal imports.
            zone_policy: Declarative `ZonePolicy` used for context classification.

        Returns:
            Populated `ModuleSnapshot`, or `None` when `source` contains a
            `SyntaxError`.
        """

        # Guard historical or work-in-progress syntax errors without aborting extraction.
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return None

        # Derive module identity, architectural classification, imports, comments, and exports.
        module_name = _path_to_module(repo_path, src_root)
        is_package = posixpath.basename(repo_path.replace("\\", "/")) == "__init__.py"
        context, layer = classify_context_and_layer(module_name, root_pkg, zone_policy)
        internal_imports, external_imports, symbol_map, import_evidences = _extract_imports(
            tree, module_name, is_package, root_pkg
        )
        comments_by_line = _extract_comments_by_line(source)
        mod_doc = parse_docstring(ast.get_docstring(tree))
        re_exports = _extract_exports(tree)

        # Collect top-level classes, functions, PEP 695 type aliases, and constants.
        classes: list[ClassInfo] = []
        functions: list[FunctionInfo] = []
        type_aliases: list[TypeAliasInfo] = []
        constants: list[ConstantInfo] = []

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                classes.append(_extract_class(node, comments_by_line, symbol_map))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(_extract_function(node, None, comments_by_line, symbol_map))
            elif isinstance(node, ast.TypeAlias):
                type_aliases.append(
                    TypeAliasInfo(
                        name=node.name.id,
                        value=ast.unparse(node.value),
                        lineno=node.lineno,
                    )
                )
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id != "__all__"
                        and (target.id.isupper() or target.id.startswith("_"))
                    ):
                        constants.append(
                            ConstantInfo(
                                name=target.id,
                                value=_preview_value(node.value),
                                type_annotation="",
                                lineno=node.lineno,
                            )
                        )
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                cname = node.target.id
                if cname != "__all__" and (cname.isupper() or cname.startswith("_")):
                    constants.append(
                        ConstantInfo(
                            name=cname,
                            value=_preview_value(node.value),
                            type_annotation=ast.unparse(node.annotation),
                            lineno=node.lineno,
                        )
                    )

        return ModuleSnapshot(
            module=module_name,
            path=repo_path.replace("\\", "/"),
            doc=mod_doc,
            classes=tuple(classes),
            functions=tuple(functions),
            type_aliases=tuple(type_aliases),
            constants=tuple(constants),
            imports=tuple(sorted((*internal_imports, *external_imports))),
            re_exports=re_exports,
            context=context,
            layer=layer,
            loc=len(source.splitlines()),
            internal_imports=internal_imports,
            external_imports=external_imports,
            is_generated=is_generated_or_asset_path(repo_path),
            import_evidences=import_evidences,
        )

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        """Discover tests and internal production imports in a Python test file.

        Args:
            repo_path: Repository-relative POSIX path to the test `.py` file.
            source: UTF-8 Python test source text.
            root_pkg: Top-level package identifier used to trace imported modules.

        Returns:
            Populated `TestModuleInfo`, or `None` when `source` contains a
            `SyntaxError`.
        """

        # Guard invalid test module syntax during historical snapshot traversal.
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return None

        # Derive dotted test module name and parse module docstring.
        module_name = _path_to_module(repo_path, "")
        mod_doc = parse_docstring(ast.get_docstring(tree))
        test_names: list[str] = []
        imported: set[str] = set()

        # Collect top-level test_* functions and Test* class test_* methods.
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                test_names.append(node.name)
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                for item in node.body:
                    if isinstance(
                        item, (ast.FunctionDef, ast.AsyncFunctionDef)
                    ) and item.name.startswith("test_"):
                        test_names.append(f"{node.name}.{item.name}")

        # Record internal package imports for symbol-to-test traceability.
        for walk_node in ast.walk(tree):
            if isinstance(walk_node, ast.Import):
                for alias in walk_node.names:
                    if alias.name == root_pkg or alias.name.startswith(f"{root_pkg}."):
                        imported.add(alias.name)
            elif (
                isinstance(walk_node, ast.ImportFrom)
                and walk_node.module
                and (walk_node.module == root_pkg or walk_node.module.startswith(f"{root_pkg}."))
            ):
                imported.add(walk_node.module)

        return TestModuleInfo(
            module=module_name,
            path=repo_path.replace("\\", "/"),
            test_names=tuple(sorted(test_names)),
            doc=mod_doc,
            imported_modules=tuple(sorted(imported)),
        )

    def analyze_function(
        self,
        source: str,
        function_name: str,
        module_name: str,
        root_pkg: str,
        *,
        is_package: bool = False,
        owner_class: str | None = None,
    ) -> FunctionAnalysis | None:
        """Extract calls, raises, inline comments, and cyclomatic complexity.

        Args:
            source: UTF-8 Python source text containing the target callable.
            function_name: Unqualified function or method name to analyze.
            module_name: Dotted import path of the containing module.
            root_pkg: Top-level package name separating internal imports.
            is_package: True when `source` belongs to an `__init__.py` module.
            owner_class: Enclosing class name when inspecting a method.

        Returns:
            `FunctionAnalysis` metrics for the matched node, or `None` when
            parsing fails or the target callable is absent.
        """

        # Parse AST safely and locate matching function or class method node.
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return None

        _, _, symbol_map, _ = _extract_imports(tree, module_name, is_package, root_pkg)
        comments_by_line = _extract_comments_by_line(source)
        target: ast.FunctionDef | ast.AsyncFunctionDef | None = None

        if owner_class is not None:
            for node in tree.body:
                if isinstance(node, ast.ClassDef) and node.name == owner_class:
                    for item in node.body:
                        if (
                            isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and item.name == function_name
                        ):
                            target = item
                            break
        else:
            for node in tree.body:
                if (
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name == function_name
                ):
                    target = node
                    break

        if target is None:
            return None

        # Compute call/raise descriptors, scoped inline comments, and McCabe complexity.
        calls, raises = _extract_calls_and_raises(target, owner_class, symbol_map)
        end_lineno = target.end_lineno or target.lineno
        body_comments = tuple(
            comments_by_line[ln]
            for ln in sorted(comments_by_line)
            if target.lineno <= ln <= end_lineno
        )
        complexity = _cyclomatic_complexity(target)
        nesting = _max_nesting_depth(target)
        dec_heads = {_decorator_head(dec) for dec in target.decorator_list}
        is_instance_method = (
            owner_class is not None
            and "classmethod" not in dec_heads
            and "staticmethod" not in dec_heads
        )
        self_attrs, self_calls = _extract_self_accesses(
            target, is_instance_method=is_instance_method
        )
        return FunctionAnalysis(
            calls=calls,
            raises=raises,
            comments=body_comments,
            complexity=complexity,
            max_nesting_depth=nesting,
            self_attrs=self_attrs,
            self_calls=self_calls,
        )
