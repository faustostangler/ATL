"""Multi-language `tree-sitter` implementations of `LanguageExtractorPort`.

Responsibility:
    Parse TypeScript, JavaScript, TSX, JSX, Go, and Rust source modules and
    test files into deeply immutable `ModuleSnapshot` and `TestModuleInfo`
    contracts using targeted `abi3` `tree-sitter` grammar bindings with zero
    code execution.

Key dependencies:
    `tree_sitter`, `tree_sitter_javascript`, `tree_sitter_typescript`,
    `tree_sitter_go`, `tree_sitter_rust`, `atl.contracts.ast_types`,
    `atl.contracts.atlas_types`, `atl.code_analysis.domain`, and
    `atl.code_analysis.infrastructure.python_ast_extractor`.

Public exports:
    `GoExtractor`, `RustExtractor`, `TypeScriptJsExtractor`,
    `default_language_extractors`.

Import side effects:
    None.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from functools import cache

import tree_sitter_go
import tree_sitter_javascript
import tree_sitter_rust
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from atl.code_analysis.application.ports import LanguageExtractorPort
from atl.code_analysis.domain.classification import (
    classify_context_and_layer,
    is_generated_or_asset_path,
)
from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
from atl.contracts.ast_types import (
    EMPTY_DOC,
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ImportEvidence,
    ModuleSnapshot,
    TestModuleInfo,
    TypeAliasInfo,
)
from atl.contracts.atlas_types import ZonePolicy

_TS_EXTENSIONS: frozenset[str] = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
_GO_EXTENSIONS: frozenset[str] = frozenset({".go"})
_RUST_EXTENSIONS: frozenset[str] = frozenset({".rs"})

_TS_BRANCH_TYPES: frozenset[str] = frozenset(
    {
        "if_statement",
        "for_statement",
        "for_in_statement",
        "while_statement",
        "do_statement",
        "catch_clause",
        "switch_case",
        "ternary_expression",
    }
)
_GO_BRANCH_TYPES: frozenset[str] = frozenset(
    {
        "if_statement",
        "for_statement",
        "expression_case",
        "type_case",
        "communication_case",
    }
)
_RUST_BRANCH_TYPES: frozenset[str] = frozenset(
    {
        "if_expression",
        "for_expression",
        "while_expression",
        "loop_expression",
        "match_arm",
    }
)

_TS_TEST_NAME_RE = re.compile(r"\b(?:it|test)(?:\.(?:only|skip))?\s*\(\s*(['\"`])([^'\"`]+)\1")
_JSDOC_STAR_RE = re.compile(r"^\s*\*\s?")


@cache
def _get_parser(grammar: str) -> Parser:
    """Return a cached `tree-sitter` `Parser` for the requested grammar key."""
    if grammar == "ts":
        language = Language(tree_sitter_typescript.language_typescript())
    elif grammar == "tsx":
        language = Language(tree_sitter_typescript.language_tsx())
    elif grammar == "js":
        language = Language(tree_sitter_javascript.language())
    elif grammar == "go":
        language = Language(tree_sitter_go.language())
    elif grammar == "rust":
        language = Language(tree_sitter_rust.language())
    else:
        raise ValueError(f"unsupported grammar: {grammar}")
    return Parser(language)


def _node_text(node: Node | None, source_bytes: bytes) -> str:
    """Decode UTF-8 slice for `node`, returning empty string when `node` is `None`."""
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _preview_text(text: str, limit: int = 80) -> str:
    """Collapse whitespace and bound preview text length for compact snapshots."""
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def _walk_nodes(root: Node) -> Iterator[Node]:
    """Yield every node in pre-order traversal without Python recursion limits."""
    stack: list[Node] = [root]
    while stack:
        current = stack.pop()
        yield current
        children = current.children
        if children:
            stack.extend(reversed(children))


def _path_to_dotted_module(repo_path: str, src_root: str) -> str:
    """Convert a POSIX repository-relative path into a dotted module identifier."""
    norm_path = posixpath.normpath(repo_path.replace("\\", "/"))
    norm_root = posixpath.normpath(src_root.replace("\\", "/")).strip("/")
    rel = norm_path
    if norm_root and norm_root != ".":
        prefix = f"{norm_root}/"
        if rel.startswith(prefix):
            rel = rel.removeprefix(prefix)

    stem, _ = posixpath.splitext(rel)
    parts = [part for part in stem.split("/") if part and part != "."]
    if parts and parts[-1] == "index":
        parts = parts[:-1]
    return ".".join(parts)


def _clean_doc_comment(raw: str) -> DocInfo:
    """Normalize a JSDoc, `//`, or `///` comment block into a `DocInfo` summary."""
    lines: list[str] = []
    for raw_line in raw.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("/**"):
            stripped = stripped.removeprefix("/**")
        if stripped.startswith("/*"):
            stripped = stripped.removeprefix("/*")
        if stripped.endswith("*/"):
            stripped = stripped.removesuffix("*/")
        stripped = _JSDOC_STAR_RE.sub("", stripped)
        for prefix in ("///", "//!", "//"):
            if stripped.startswith(prefix):
                stripped = stripped.removeprefix(prefix)
                break
        cleaned = stripped.strip()
        if cleaned:
            lines.append(cleaned)
    return DocInfo(summary=lines[0]) if lines else EMPTY_DOC


def _leading_doc_comment(node: Node, source_bytes: bytes) -> DocInfo:
    """Collect immediately preceding comment sibling nodes as a `DocInfo` record."""
    target = node
    if node.parent is not None and node.parent.type in {"export_statement", "decorated_definition"}:
        target = node.parent

    comments: list[str] = []
    cursor = target.prev_sibling
    while cursor is not None:
        if cursor.type in {"comment", "line_comment", "block_comment"}:
            comments.append(_node_text(cursor, source_bytes))
            cursor = cursor.prev_sibling
            continue
        break

    if not comments:
        return EMPTY_DOC
    comments.reverse()
    return _clean_doc_comment("\n".join(comments))


def _first_doc_comment_in_file(root: Node, source_bytes: bytes) -> DocInfo:
    """Extract leading module/package doc comment from top of file if present."""
    comments: list[str] = []
    for child in root.children:
        if child.type in {"comment", "line_comment", "block_comment"}:
            comments.append(_node_text(child, source_bytes))
        else:
            break
    if not comments:
        return EMPTY_DOC
    return _clean_doc_comment("\n".join(comments))


def _collect_inline_comments(node: Node, source_bytes: bytes) -> tuple[str, ...]:
    """Collect stripped inline comment strings nested inside `node`."""
    found: list[str] = []
    for sub in _walk_nodes(node):
        if sub.type in {"comment", "line_comment", "block_comment"}:
            doc = _clean_doc_comment(_node_text(sub, source_bytes))
            if doc.summary:
                found.append(doc.summary)
    return tuple(found)


def _strip_quotes(text: str) -> str:
    """Remove surrounding single, double, or backtick quote characters."""
    cleaned = text.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"', "`"}:
        return cleaned[1:-1]
    return cleaned


def _compute_ts_metrics(
    node: Node,
    source_bytes: bytes,
) -> tuple[int, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Compute `(complexity, calls, raises, comments)` for a TS/JS callable node."""

    # Walk subtree counting branches, boolean operators, call targets, and throw expressions.
    complexity = 1
    calls: set[str] = set()
    raises: set[str] = set()
    comments: list[str] = []

    for sub in _walk_nodes(node):
        if sub.type in _TS_BRANCH_TYPES:
            complexity += 1
        elif sub.type == "binary_expression":
            op = sub.child_by_field_name("operator")
            if op is not None and _node_text(op, source_bytes) in {"&&", "||", "??"}:
                complexity += 1
        elif sub.type == "call_expression":
            fn_node = sub.child_by_field_name("function")
            if fn_node is not None:
                calls.add(_preview_text(_node_text(fn_node, source_bytes), limit=64))
        elif sub.type == "throw_statement":
            raw = _node_text(sub, source_bytes).removeprefix("throw").strip().rstrip(";")
            if raw:
                raises.add(_preview_text(raw, limit=64))
        elif sub.type == "comment":
            doc = _clean_doc_comment(_node_text(sub, source_bytes))
            if doc.summary:
                comments.append(doc.summary)

    return complexity, tuple(sorted(calls)), tuple(sorted(raises)), tuple(comments)


def _extract_ts_signature(node: Node, source_bytes: bytes, name: str) -> tuple[str, str, bool]:
    """Return `(signature, return_type, is_async)` for a TS/JS callable node."""
    header = _node_text(node, source_bytes)
    is_async = header.lstrip().startswith("async ")
    params = _node_text(node.child_by_field_name("parameters"), source_bytes)
    if not params:
        param_single = node.child_by_field_name("parameter")
        params = f"({_node_text(param_single, source_bytes)})" if param_single else "()"
    ret_node = node.child_by_field_name("return_type")
    returns = _node_text(ret_node, source_bytes).lstrip(":").strip() if ret_node else ""
    prefix = "async function " if is_async else "function "
    suffix = f": {returns}" if returns else ""
    return f"{prefix}{name}{params}{suffix}", returns, is_async


def _is_ts_test_path(repo_path: str) -> bool:
    """Return True when `repo_path` matches Jest/Vitest/Mocha test conventions."""
    norm = repo_path.replace("\\", "/")
    parts = norm.split("/")
    if "__tests__" in parts:
        return True
    name = posixpath.basename(norm).lower()
    return ".test." in name or ".spec." in name


def _unwrap_iife_body_statements(node: Node) -> list[Node]:
    """Unwrap top-level JS/TS IIFE expressions into their body statement nodes.

    Args:
        node: Top-level AST statement node from a parsed program root.

    Returns:
        Body statement nodes when `node` is a top-level immediately invoked
        `function_expression` or `arrow_function` with a `statement_block` body;
        otherwise `[node]`.
    """

    # Only inspect top-level expression statements that wrap an invoked callable.
    if node.type != "expression_statement" or not node.named_children:
        return [node]

    # Unwrap surrounding parentheses or unary operators to reach a call_expression.
    expr = node.named_children[0]
    while expr.type in {"parenthesized_expression", "unary_expression"}:
        if not expr.named_children:
            return [node]
        expr = expr.named_children[0]
    if expr.type != "call_expression":
        return [node]

    # Unwrap parenthesized callee and extract body statements from function/arrow nodes.
    callee = expr.child_by_field_name("function")
    while callee is not None and callee.type == "parenthesized_expression":
        callee = callee.named_children[0] if callee.named_children else None
    if callee is None or callee.type not in {"function_expression", "arrow_function"}:
        return [node]

    body = callee.child_by_field_name("body")
    if body is None or body.type != "statement_block":
        return [node]

    return list(body.named_children)


class TypeScriptJsExtractor:
    """TypeScript/JavaScript/TSX/JSX `tree-sitter` adapter for `LanguageExtractorPort`.

    Object invariant:
        Stateless adapter with `language_name == "typescript"` and
        `supported_extensions == frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})`.
    """

    language_name: str = "typescript"
    supported_extensions: frozenset[str] = _TS_EXTENSIONS

    def _parser_for_path(self, repo_path: str) -> Parser:
        """Select TypeScript, TSX, or JavaScript grammar parser by file extension."""
        suffix = posixpath.splitext(repo_path)[1].lower()
        if suffix in {".tsx", ".jsx"}:
            return _get_parser("tsx")
        if suffix == ".ts":
            return _get_parser("ts")
        return _get_parser("js")

    def _extract_imports_and_requires(
        self,
        root: Node,
        source_bytes: bytes,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[ImportEvidence, ...]]:
        """Extract relative `internal_imports`, bare `external_imports`, and import evidences."""

        # Inspect ES `import` statements and CommonJS `require(...)` calls.
        internal: set[str] = set()
        external: set[str] = set()
        evidences: set[ImportEvidence] = set()
        for sub in _walk_nodes(root):
            specifier = ""
            kind = "import"
            if sub.type == "import_statement":
                src_node = sub.child_by_field_name("source")
                specifier = _strip_quotes(_node_text(src_node, source_bytes))
            elif sub.type == "call_expression":
                fn_node = sub.child_by_field_name("function")
                if _node_text(fn_node, source_bytes) == "require":
                    args = sub.child_by_field_name("arguments")
                    if args is not None and args.named_children:
                        first = args.named_children[0]
                        if first.type == "string":
                            specifier = _strip_quotes(_node_text(first, source_bytes))
                            kind = "require"
            if not specifier:
                continue
            is_internal = specifier.startswith("./") or specifier.startswith("../")
            if is_internal:
                internal.add(specifier)
            else:
                external.add(specifier)
            evidences.add(
                ImportEvidence(
                    target_module=specifier,
                    symbols=(),
                    lineno=sub.start_point[0] + 1,
                    kind=kind,
                    resolution="resolved" if is_internal else "external",
                )
            )
        sorted_evidences = tuple(sorted(evidences, key=lambda e: (e.target_module, e.lineno)))
        return tuple(sorted(internal)), tuple(sorted(external)), sorted_evidences

    def _extract_function_info(
        self,
        node: Node,
        name: str,
        source_bytes: bytes,
        owner_class: str | None,
        doc: DocInfo,
    ) -> FunctionInfo:
        """Build immutable `FunctionInfo` from a TS/JS function, method, or arrow node."""
        signature, returns, is_async = _extract_ts_signature(node, source_bytes, name)
        complexity, calls, raises, comments = _compute_ts_metrics(node, source_bytes)
        qualified = f"{owner_class}.{name}" if owner_class else name
        return FunctionInfo(
            name=name,
            signature=signature,
            doc=doc,
            is_async=is_async,
            is_method=owner_class is not None,
            lineno=node.start_point[0] + 1,
            end_lineno=node.end_point[0] + 1,
            qualified_name=qualified,
            returns=returns,
            calls=calls,
            raises=raises,
            comments=comments,
            complexity=complexity,
            ast_fingerprint=_node_text(node, source_bytes),
        )

    def _extract_class_info(
        self,
        node: Node,
        source_bytes: bytes,
        kind: str,
    ) -> ClassInfo | None:
        """Build immutable `ClassInfo` from a class, interface, or enum declaration."""
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return None
        name = _node_text(name_node, source_bytes)
        doc = _leading_doc_comment(node, source_bytes)
        fields: list[FieldInfo] = []
        methods: list[FunctionInfo] = []
        enum_members: list[tuple[str, str]] = []

        body = node.child_by_field_name("body")
        if body is not None:
            for member in body.named_children:
                if member.type in {"method_definition", "method_signature"}:
                    m_name_node = member.child_by_field_name("name")
                    if m_name_node is not None:
                        m_name = _node_text(m_name_node, source_bytes)
                        m_doc = _leading_doc_comment(member, source_bytes)
                        methods.append(
                            self._extract_function_info(member, m_name, source_bytes, name, m_doc)
                        )
                elif member.type in {"public_field_definition", "property_signature"}:
                    f_name_node = member.child_by_field_name("name")
                    if f_name_node is not None:
                        t_node = member.child_by_field_name("type")
                        v_node = member.child_by_field_name("value")
                        fields.append(
                            FieldInfo(
                                name=_node_text(f_name_node, source_bytes),
                                type_annotation=_node_text(t_node, source_bytes)
                                .lstrip(":")
                                .strip(),
                                default=_preview_text(_node_text(v_node, source_bytes))
                                if v_node is not None
                                else None,
                                lineno=member.start_point[0] + 1,
                            )
                        )
                elif kind == "enum" and member.type in {"enum_assignment", "property_identifier"}:
                    if member.type == "property_identifier":
                        e_name = _node_text(member, source_bytes)
                        e_val = ""
                    else:
                        e_name = _node_text(member.child_by_field_name("name"), source_bytes)
                        e_val = _preview_text(
                            _node_text(member.child_by_field_name("value"), source_bytes)
                        )
                    if e_name:
                        enum_members.append((e_name, e_val))
                        fields.append(
                            FieldInfo(
                                name=e_name,
                                default=e_val or None,
                                lineno=member.start_point[0] + 1,
                            )
                        )

        return ClassInfo(
            name=name,
            doc=doc,
            fields=tuple(fields),
            methods=tuple(methods),
            is_protocol=kind == "protocol",
            is_enum=kind == "enum",
            lineno=node.start_point[0] + 1,
            end_lineno=node.end_point[0] + 1,
            kind=kind,
            enum_members=tuple(enum_members),
            ast_fingerprint=_node_text(node, source_bytes),
        )

    def _collect_declaration(
        self,
        decl: Node,
        source_bytes: bytes,
        is_exported: bool,
        classes: list[ClassInfo],
        functions: list[FunctionInfo],
        type_aliases: list[TypeAliasInfo],
        constants: list[ConstantInfo],
        exports: list[str],
    ) -> None:
        """Classify a top-level TS/JS declaration node into snapshot collections."""
        if decl.type in {"class_declaration", "abstract_class_declaration"}:
            cls = self._extract_class_info(decl, source_bytes, "class")
            if cls is not None:
                classes.append(cls)
                if is_exported:
                    exports.append(cls.name)
        elif decl.type == "interface_declaration":
            cls = self._extract_class_info(decl, source_bytes, "protocol")
            if cls is not None:
                classes.append(cls)
                if is_exported:
                    exports.append(cls.name)
        elif decl.type == "enum_declaration":
            cls = self._extract_class_info(decl, source_bytes, "enum")
            if cls is not None:
                classes.append(cls)
                if is_exported:
                    exports.append(cls.name)
        elif decl.type == "type_alias_declaration":
            name = _node_text(decl.child_by_field_name("name"), source_bytes)
            value = _preview_text(_node_text(decl.child_by_field_name("value"), source_bytes))
            if name:
                type_aliases.append(
                    TypeAliasInfo(
                        name=name,
                        value=value,
                        doc=_leading_doc_comment(decl, source_bytes),
                        lineno=decl.start_point[0] + 1,
                    )
                )
                if is_exported:
                    exports.append(name)
        elif decl.type in {"function_declaration", "generator_function_declaration"}:
            name = _node_text(decl.child_by_field_name("name"), source_bytes)
            if name:
                doc = _leading_doc_comment(decl, source_bytes)
                functions.append(self._extract_function_info(decl, name, source_bytes, None, doc))
                if is_exported:
                    exports.append(name)
        elif decl.type == "lexical_declaration":
            doc = _leading_doc_comment(decl, source_bytes)
            for child in decl.named_children:
                if child.type != "variable_declarator":
                    continue
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                value_node = child.child_by_field_name("value")
                if not name or value_node is None:
                    continue
                if value_node.type in {"arrow_function", "function_expression"}:
                    functions.append(
                        self._extract_function_info(value_node, name, source_bytes, None, doc)
                    )
                    if is_exported:
                        exports.append(name)
                elif name.isupper() or is_exported:
                    t_node = child.child_by_field_name("type")
                    constants.append(
                        ConstantInfo(
                            name=name,
                            value=_preview_text(_node_text(value_node, source_bytes)),
                            type_annotation=_node_text(t_node, source_bytes).lstrip(":").strip(),
                            doc=doc,
                            lineno=child.start_point[0] + 1,
                        )
                    )
                    if is_exported:
                        exports.append(name)

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Parse a TS/JS/TSX/JSX module into an immutable `ModuleSnapshot`."""
        if not source.strip():
            return None

        source_bytes = source.encode("utf-8")
        tree = self._parser_for_path(repo_path).parse(source_bytes)
        root = tree.root_node

        # Derive module identity, architectural context/layer, and imports.
        module_name = _path_to_dotted_module(repo_path, src_root)
        context, layer = classify_context_and_layer(module_name, root_pkg, zone_policy)
        internal_imports, external_imports, import_evidences = self._extract_imports_and_requires(
            root, source_bytes
        )
        mod_doc = _first_doc_comment_in_file(root, source_bytes)

        classes: list[ClassInfo] = []
        functions: list[FunctionInfo] = []
        type_aliases: list[TypeAliasInfo] = []
        constants: list[ConstantInfo] = []
        exports: list[str] = []

        # Traverse top-level statements, unwrap top-level IIFEs, and handle exports.
        for child in root.named_children:
            for stmt in _unwrap_iife_body_statements(child):
                if stmt.type == "export_statement":
                    decl = stmt.child_by_field_name("declaration")
                    if decl is not None:
                        self._collect_declaration(
                            decl,
                            source_bytes,
                            True,
                            classes,
                            functions,
                            type_aliases,
                            constants,
                            exports,
                        )
                else:
                    self._collect_declaration(
                        stmt,
                        source_bytes,
                        False,
                        classes,
                        functions,
                        type_aliases,
                        constants,
                        exports,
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
            re_exports=tuple(dict.fromkeys(exports)),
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
        """Discover Jest/Vitest/Mocha test names in matching TS/JS test files."""
        del root_pkg
        if not source.strip() or not _is_ts_test_path(repo_path):
            return None

        source_bytes = source.encode("utf-8")
        root = self._parser_for_path(repo_path).parse(source_bytes).root_node
        internal_imports, _, _ = self._extract_imports_and_requires(root, source_bytes)
        test_names = sorted({match.group(2) for match in _TS_TEST_NAME_RE.finditer(source)})
        if not test_names:
            return None

        return TestModuleInfo(
            module=_path_to_dotted_module(repo_path, ""),
            path=repo_path.replace("\\", "/"),
            test_names=tuple(test_names),
            doc=_first_doc_comment_in_file(root, source_bytes),
            imported_modules=internal_imports,
        )


def _compute_go_metrics(
    node: Node,
    source_bytes: bytes,
) -> tuple[int, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Compute `(complexity, calls, raises, comments)` for a Go function/method."""
    complexity = 1
    calls: set[str] = set()
    raises: set[str] = set()
    comments: list[str] = []

    for sub in _walk_nodes(node):
        if sub.type in _GO_BRANCH_TYPES:
            complexity += 1
        elif sub.type == "binary_expression":
            op = sub.child_by_field_name("operator")
            if op is not None and _node_text(op, source_bytes) in {"&&", "||"}:
                complexity += 1
        elif sub.type == "call_expression":
            fn_node = sub.child_by_field_name("function")
            fn_text = _preview_text(_node_text(fn_node, source_bytes), limit=64)
            if fn_text:
                calls.add(fn_text)
                if fn_text == "panic":
                    raises.add(_preview_text(_node_text(sub, source_bytes), limit=64))
        elif sub.type == "comment":
            doc = _clean_doc_comment(_node_text(sub, source_bytes))
            if doc.summary:
                comments.append(doc.summary)

    return complexity, tuple(sorted(calls)), tuple(sorted(raises)), tuple(comments)


def _extract_go_receiver_type(receiver_node: Node | None, source_bytes: bytes) -> str | None:
    """Extract unadorned receiver struct type name from a Go method declaration."""
    if receiver_node is None:
        return None
    for child in receiver_node.named_children:
        if child.type == "parameter_declaration":
            type_node = child.child_by_field_name("type")
            raw = _node_text(type_node, source_bytes).lstrip("*").strip()
            return raw.split("[", 1)[0] or None
    return None


class GoExtractor:
    """Go `tree-sitter` adapter implementing `LanguageExtractorPort`.

    Object invariant:
        Stateless adapter with `language_name == "go"` and
        `supported_extensions == frozenset({".go"})`.
    """

    language_name: str = "go"
    supported_extensions: frozenset[str] = _GO_EXTENSIONS

    def _extract_imports(
        self,
        root: Node,
        source_bytes: bytes,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[ImportEvidence, ...]]:
        """Collect Go import paths separating relative paths from module/stdlib imports."""
        internal: set[str] = set()
        external: set[str] = set()
        evidences: set[ImportEvidence] = set()
        for sub in _walk_nodes(root):
            if sub.type == "import_spec":
                path_node = sub.child_by_field_name("path")
                spec = _strip_quotes(_node_text(path_node, source_bytes))
                if not spec:
                    continue
                is_internal = spec.startswith("./") or spec.startswith("../")
                if is_internal:
                    internal.add(spec)
                else:
                    external.add(spec)
                evidences.add(
                    ImportEvidence(
                        target_module=spec,
                        symbols=(),
                        lineno=sub.start_point[0] + 1,
                        kind="import",
                        resolution="resolved" if is_internal else "external",
                    )
                )
        sorted_evidences = tuple(sorted(evidences, key=lambda e: (e.target_module, e.lineno)))
        return tuple(sorted(internal)), tuple(sorted(external)), sorted_evidences

    def _extract_function_info(
        self,
        node: Node,
        source_bytes: bytes,
        owner_struct: str | None,
    ) -> FunctionInfo:
        """Build immutable `FunctionInfo` from a Go function or method node."""
        name = _node_text(node.child_by_field_name("name"), source_bytes)
        params = _node_text(node.child_by_field_name("parameters"), source_bytes)
        result = _node_text(node.child_by_field_name("result"), source_bytes).strip()
        suffix = f" {result}" if result else ""
        receiver_prefix = f"({owner_struct}) " if owner_struct else ""
        signature = f"func {receiver_prefix}{name}{params}{suffix}"
        complexity, calls, raises, comments = _compute_go_metrics(node, source_bytes)
        qualified = f"{owner_struct}.{name}" if owner_struct else name

        return FunctionInfo(
            name=name,
            signature=signature,
            doc=_leading_doc_comment(node, source_bytes),
            is_method=owner_struct is not None,
            lineno=node.start_point[0] + 1,
            end_lineno=node.end_point[0] + 1,
            qualified_name=qualified,
            returns=result,
            calls=calls,
            raises=raises,
            comments=comments,
            complexity=complexity,
            ast_fingerprint=_node_text(node, source_bytes),
        )

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Parse a Go source file into an immutable `ModuleSnapshot`."""
        if not source.strip():
            return None

        source_bytes = source.encode("utf-8")
        root = _get_parser("go").parse(source_bytes).root_node
        module_name = _path_to_dotted_module(repo_path, src_root)
        context, layer = classify_context_and_layer(module_name, root_pkg, zone_policy)
        internal_imports, external_imports, import_evidences = self._extract_imports(
            root, source_bytes
        )
        mod_doc = _first_doc_comment_in_file(root, source_bytes)

        structs: dict[str, ClassInfo] = {}
        struct_methods: dict[str, list[FunctionInfo]] = {}
        functions: list[FunctionInfo] = []
        type_aliases: list[TypeAliasInfo] = []
        constants: list[ConstantInfo] = []

        # Collect structs, interfaces, type aliases, constants, functions, and methods.
        for child in root.named_children:
            if child.type == "type_declaration":
                doc = _leading_doc_comment(child, source_bytes)
                for spec in child.named_children:
                    if spec.type == "type_alias":
                        name = _node_text(spec.child_by_field_name("name"), source_bytes)
                        type_val = _preview_text(
                            _node_text(spec.child_by_field_name("type"), source_bytes)
                        )
                        if name:
                            type_aliases.append(
                                TypeAliasInfo(
                                    name=name,
                                    value=type_val,
                                    doc=doc,
                                    lineno=spec.start_point[0] + 1,
                                )
                            )
                    elif spec.type == "type_spec":
                        name = _node_text(spec.child_by_field_name("name"), source_bytes)
                        type_node = spec.child_by_field_name("type")
                        if not name or type_node is None:
                            continue
                        if type_node.type == "struct_type":
                            fields: list[FieldInfo] = []
                            for f_decl in _walk_nodes(type_node):
                                if f_decl.type == "field_declaration":
                                    f_name = _node_text(
                                        f_decl.child_by_field_name("name"), source_bytes
                                    )
                                    f_type = _node_text(
                                        f_decl.child_by_field_name("type"), source_bytes
                                    )
                                    if f_name:
                                        fields.append(
                                            FieldInfo(
                                                name=f_name,
                                                type_annotation=f_type,
                                                lineno=f_decl.start_point[0] + 1,
                                            )
                                        )
                            structs[name] = ClassInfo(
                                name=name,
                                doc=doc,
                                fields=tuple(fields),
                                lineno=spec.start_point[0] + 1,
                                end_lineno=spec.end_point[0] + 1,
                                kind="class",
                                ast_fingerprint=_node_text(spec, source_bytes),
                            )
                        elif type_node.type == "interface_type":
                            iface_methods: list[FunctionInfo] = []
                            for elem in _walk_nodes(type_node):
                                if elem.type == "method_elem":
                                    m_name = _node_text(
                                        elem.child_by_field_name("name"), source_bytes
                                    )
                                    if m_name:
                                        iface_methods.append(
                                            FunctionInfo(
                                                name=m_name,
                                                signature=_preview_text(
                                                    _node_text(elem, source_bytes)
                                                ),
                                                is_method=True,
                                                lineno=elem.start_point[0] + 1,
                                                end_lineno=elem.end_point[0] + 1,
                                                qualified_name=f"{name}.{m_name}",
                                            )
                                        )
                            structs[name] = ClassInfo(
                                name=name,
                                doc=doc,
                                methods=tuple(iface_methods),
                                is_protocol=True,
                                lineno=spec.start_point[0] + 1,
                                end_lineno=spec.end_point[0] + 1,
                                kind="protocol",
                                ast_fingerprint=_node_text(spec, source_bytes),
                            )
                        else:
                            type_aliases.append(
                                TypeAliasInfo(
                                    name=name,
                                    value=_preview_text(_node_text(type_node, source_bytes)),
                                    doc=doc,
                                    lineno=spec.start_point[0] + 1,
                                )
                            )
            elif child.type == "const_declaration":
                doc = _leading_doc_comment(child, source_bytes)
                for spec in child.named_children:
                    if spec.type == "const_spec":
                        name = _node_text(spec.child_by_field_name("name"), source_bytes)
                        val = _preview_text(
                            _node_text(spec.child_by_field_name("value"), source_bytes)
                        )
                        if name:
                            constants.append(
                                ConstantInfo(
                                    name=name,
                                    value=val,
                                    doc=doc,
                                    lineno=spec.start_point[0] + 1,
                                )
                            )
            elif child.type == "function_declaration":
                functions.append(self._extract_function_info(child, source_bytes, None))
            elif child.type == "method_declaration":
                owner = _extract_go_receiver_type(
                    child.child_by_field_name("receiver"), source_bytes
                )
                fn_info = self._extract_function_info(child, source_bytes, owner)
                if owner is not None:
                    struct_methods.setdefault(owner, []).append(fn_info)
                else:
                    functions.append(fn_info)

        # Attach receiver methods onto their owning struct ClassInfo contracts.
        classes: list[ClassInfo] = []
        for name, cls in structs.items():
            attached = tuple(struct_methods.get(name, ()))
            if attached:
                classes.append(
                    ClassInfo(
                        name=cls.name,
                        bases=cls.bases,
                        doc=cls.doc,
                        fields=cls.fields,
                        methods=(*cls.methods, *attached),
                        is_dataclass=cls.is_dataclass,
                        is_protocol=cls.is_protocol,
                        is_enum=cls.is_enum,
                        lineno=cls.lineno,
                        kind=cls.kind,
                        end_lineno=cls.end_lineno,
                        ast_fingerprint=cls.ast_fingerprint,
                    )
                )
            else:
                classes.append(cls)

        return ModuleSnapshot(
            module=module_name,
            path=repo_path.replace("\\", "/"),
            doc=mod_doc,
            classes=tuple(classes),
            functions=tuple(functions),
            type_aliases=tuple(type_aliases),
            constants=tuple(constants),
            imports=tuple(sorted((*internal_imports, *external_imports))),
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
        """Discover `Test*`, `Benchmark*`, and `Fuzz*` functions inside `*_test.go` files."""
        del root_pkg
        if not source.strip() or not repo_path.lower().endswith("_test.go"):
            return None

        source_bytes = source.encode("utf-8")
        root = _get_parser("go").parse(source_bytes).root_node
        test_names: list[str] = []
        for child in root.named_children:
            if child.type == "function_declaration":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                if name.startswith(("Test", "Benchmark", "Fuzz")):
                    test_names.append(name)

        if not test_names:
            return None

        internal_imports, _, _ = self._extract_imports(root, source_bytes)
        return TestModuleInfo(
            module=_path_to_dotted_module(repo_path, ""),
            path=repo_path.replace("\\", "/"),
            test_names=tuple(sorted(test_names)),
            doc=_first_doc_comment_in_file(root, source_bytes),
            imported_modules=internal_imports,
        )


def _compute_rust_metrics(
    node: Node,
    source_bytes: bytes,
) -> tuple[int, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Compute `(complexity, calls, raises, comments)` for a Rust `fn` node."""
    complexity = 1
    calls: set[str] = set()
    raises: set[str] = set()
    comments: list[str] = []

    for sub in _walk_nodes(node):
        if sub.type in _RUST_BRANCH_TYPES:
            complexity += 1
        elif sub.type == "binary_expression":
            op = sub.child_by_field_name("operator")
            if op is not None and _node_text(op, source_bytes) in {"&&", "||"}:
                complexity += 1
        elif sub.type == "call_expression":
            fn_node = sub.child_by_field_name("function")
            fn_text = _preview_text(_node_text(fn_node, source_bytes), limit=64)
            if fn_text:
                calls.add(fn_text)
        elif sub.type == "macro_invocation":
            macro = _node_text(sub.child_by_field_name("macro"), source_bytes)
            if macro == "panic":
                raises.add(_preview_text(_node_text(sub, source_bytes), limit=64))
        elif sub.type in {"line_comment", "block_comment"}:
            doc = _clean_doc_comment(_node_text(sub, source_bytes))
            if doc.summary:
                comments.append(doc.summary)

    return complexity, tuple(sorted(calls)), tuple(sorted(raises)), tuple(comments)


def _has_rust_test_attr(node: Node, source_bytes: bytes) -> bool:
    """Return True when a Rust `function_item` is preceded by a `#[*test]` attribute."""
    cursor = node.prev_sibling
    while cursor is not None and cursor.type in {"attribute_item", "line_comment", "block_comment"}:
        if cursor.type == "attribute_item":
            text = _node_text(cursor, source_bytes)
            if "test" in text:
                return True
        cursor = cursor.prev_sibling
    return False


class RustExtractor:
    """Rust `tree-sitter` adapter implementing `LanguageExtractorPort`.

    Object invariant:
        Stateless adapter with `language_name == "rust"` and
        `supported_extensions == frozenset({".rs"})`.
    """

    language_name: str = "rust"
    supported_extensions: frozenset[str] = _RUST_EXTENSIONS

    def _extract_imports(
        self,
        root: Node,
        source_bytes: bytes,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[ImportEvidence, ...]]:
        """Separate `crate::`/`super::`/`self::` imports from external crate imports."""
        internal: set[str] = set()
        external: set[str] = set()
        evidences: set[ImportEvidence] = set()
        for sub in _walk_nodes(root):
            if sub.type == "use_declaration":
                arg = _node_text(sub.child_by_field_name("argument"), source_bytes).strip()
                if not arg:
                    continue
                is_internal = arg.startswith(("crate::", "super::", "self::"))
                if is_internal:
                    internal.add(arg)
                else:
                    external.add(arg)
                evidences.add(
                    ImportEvidence(
                        target_module=arg,
                        symbols=(),
                        lineno=sub.start_point[0] + 1,
                        kind="import",
                        resolution="resolved" if is_internal else "external",
                    )
                )
        sorted_evidences = tuple(sorted(evidences, key=lambda e: (e.target_module, e.lineno)))
        return tuple(sorted(internal)), tuple(sorted(external)), sorted_evidences

    def _extract_function_info(
        self,
        node: Node,
        source_bytes: bytes,
        owner_type: str | None,
    ) -> FunctionInfo:
        """Build immutable `FunctionInfo` from a Rust `function_item` or signature."""
        name = _node_text(node.child_by_field_name("name"), source_bytes)
        raw_header = _node_text(node, source_bytes).split("{", 1)[0].strip()
        is_async = "async fn " in raw_header
        ret_node = node.child_by_field_name("return_type")
        returns = _node_text(ret_node, source_bytes).strip()
        complexity, calls, raises, comments = _compute_rust_metrics(node, source_bytes)
        qualified = f"{owner_type}.{name}" if owner_type else name

        return FunctionInfo(
            name=name,
            signature=_preview_text(raw_header, limit=120),
            doc=_leading_doc_comment(node, source_bytes),
            is_async=is_async,
            is_method=owner_type is not None,
            lineno=node.start_point[0] + 1,
            end_lineno=node.end_point[0] + 1,
            qualified_name=qualified,
            returns=returns,
            calls=calls,
            raises=raises,
            comments=comments,
            complexity=complexity,
            ast_fingerprint=_node_text(node, source_bytes),
        )

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Parse a Rust source file into an immutable `ModuleSnapshot`."""
        if not source.strip():
            return None

        source_bytes = source.encode("utf-8")
        root = _get_parser("rust").parse(source_bytes).root_node
        module_name = _path_to_dotted_module(repo_path, src_root)
        context, layer = classify_context_and_layer(module_name, root_pkg, zone_policy)
        internal_imports, external_imports, import_evidences = self._extract_imports(
            root, source_bytes
        )
        mod_doc = _first_doc_comment_in_file(root, source_bytes)

        items: dict[str, ClassInfo] = {}
        impl_methods: dict[str, list[FunctionInfo]] = {}
        functions: list[FunctionInfo] = []
        type_aliases: list[TypeAliasInfo] = []
        constants: list[ConstantInfo] = []

        # Collect structs, enums, traits, impl methods, free functions, aliases, and constants.
        for child in root.named_children:
            if child.type == "struct_item":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                if not name:
                    continue
                fields: list[FieldInfo] = []
                body = child.child_by_field_name("body")
                if body is not None:
                    for f_node in body.named_children:
                        if f_node.type == "field_declaration":
                            f_name = _node_text(f_node.child_by_field_name("name"), source_bytes)
                            f_type = _node_text(f_node.child_by_field_name("type"), source_bytes)
                            if f_name:
                                fields.append(
                                    FieldInfo(
                                        name=f_name,
                                        type_annotation=f_type,
                                        lineno=f_node.start_point[0] + 1,
                                    )
                                )
                items[name] = ClassInfo(
                    name=name,
                    doc=_leading_doc_comment(child, source_bytes),
                    fields=tuple(fields),
                    lineno=child.start_point[0] + 1,
                    end_lineno=child.end_point[0] + 1,
                    kind="class",
                    ast_fingerprint=_node_text(child, source_bytes),
                )
            elif child.type == "enum_item":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                if not name:
                    continue
                variants: list[tuple[str, str]] = []
                v_fields: list[FieldInfo] = []
                body = child.child_by_field_name("body")
                if body is not None:
                    for variant in body.named_children:
                        if variant.type == "enum_variant":
                            v_name = _node_text(variant.child_by_field_name("name"), source_bytes)
                            if v_name:
                                variants.append((v_name, ""))
                                v_fields.append(
                                    FieldInfo(name=v_name, lineno=variant.start_point[0] + 1)
                                )
                items[name] = ClassInfo(
                    name=name,
                    doc=_leading_doc_comment(child, source_bytes),
                    fields=tuple(v_fields),
                    is_enum=True,
                    enum_members=tuple(variants),
                    lineno=child.start_point[0] + 1,
                    end_lineno=child.end_point[0] + 1,
                    kind="enum",
                    ast_fingerprint=_node_text(child, source_bytes),
                )
            elif child.type == "trait_item":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                if not name:
                    continue
                trait_methods: list[FunctionInfo] = []
                body = child.child_by_field_name("body")
                if body is not None:
                    for member in body.named_children:
                        if member.type in {"function_signature_item", "function_item"}:
                            trait_methods.append(
                                self._extract_function_info(member, source_bytes, name)
                            )
                items[name] = ClassInfo(
                    name=name,
                    doc=_leading_doc_comment(child, source_bytes),
                    methods=tuple(trait_methods),
                    is_protocol=True,
                    lineno=child.start_point[0] + 1,
                    end_lineno=child.end_point[0] + 1,
                    kind="protocol",
                    ast_fingerprint=_node_text(child, source_bytes),
                )
            elif child.type == "impl_item":
                owner = (
                    _node_text(child.child_by_field_name("type"), source_bytes)
                    .split("<", 1)[0]
                    .strip()
                )
                body = child.child_by_field_name("body")
                if owner and body is not None:
                    for member in body.named_children:
                        if member.type == "function_item":
                            impl_methods.setdefault(owner, []).append(
                                self._extract_function_info(member, source_bytes, owner)
                            )
            elif child.type == "function_item":
                functions.append(self._extract_function_info(child, source_bytes, None))
            elif child.type == "type_item":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                value = _preview_text(_node_text(child.child_by_field_name("type"), source_bytes))
                if name:
                    type_aliases.append(
                        TypeAliasInfo(
                            name=name,
                            value=value,
                            doc=_leading_doc_comment(child, source_bytes),
                            lineno=child.start_point[0] + 1,
                        )
                    )
            elif child.type == "const_item":
                name = _node_text(child.child_by_field_name("name"), source_bytes)
                value = _preview_text(_node_text(child.child_by_field_name("value"), source_bytes))
                t_ann = _node_text(child.child_by_field_name("type"), source_bytes)
                if name:
                    constants.append(
                        ConstantInfo(
                            name=name,
                            value=value,
                            type_annotation=t_ann,
                            doc=_leading_doc_comment(child, source_bytes),
                            lineno=child.start_point[0] + 1,
                        )
                    )

        # Attach impl block methods onto their owning struct/enum ClassInfo contracts.
        classes: list[ClassInfo] = []
        for name, cls in items.items():
            attached = tuple(impl_methods.get(name, ()))
            if attached:
                classes.append(
                    ClassInfo(
                        name=cls.name,
                        bases=cls.bases,
                        doc=cls.doc,
                        fields=cls.fields,
                        methods=(*cls.methods, *attached),
                        is_dataclass=cls.is_dataclass,
                        is_protocol=cls.is_protocol,
                        is_enum=cls.is_enum,
                        lineno=cls.lineno,
                        kind=cls.kind,
                        end_lineno=cls.end_lineno,
                        enum_members=cls.enum_members,
                        ast_fingerprint=cls.ast_fingerprint,
                    )
                )
            else:
                classes.append(cls)

        return ModuleSnapshot(
            module=module_name,
            path=repo_path.replace("\\", "/"),
            doc=mod_doc,
            classes=tuple(classes),
            functions=tuple(functions),
            type_aliases=tuple(type_aliases),
            constants=tuple(constants),
            imports=tuple(sorted((*internal_imports, *external_imports))),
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
        """Discover Rust `#[test]` / `#[tokio::test]` functions in `source`."""
        del root_pkg
        if not source.strip():
            return None

        source_bytes = source.encode("utf-8")
        root = _get_parser("rust").parse(source_bytes).root_node
        test_names: list[str] = []
        for sub in _walk_nodes(root):
            if sub.type == "function_item" and _has_rust_test_attr(sub, source_bytes):
                name = _node_text(sub.child_by_field_name("name"), source_bytes)
                if name:
                    test_names.append(name)

        if not test_names:
            return None

        internal_imports, _, _ = self._extract_imports(root, source_bytes)
        return TestModuleInfo(
            module=_path_to_dotted_module(repo_path, ""),
            path=repo_path.replace("\\", "/"),
            test_names=tuple(sorted(set(test_names))),
            doc=_first_doc_comment_in_file(root, source_bytes),
            imported_modules=internal_imports,
        )


def default_language_extractors() -> tuple[LanguageExtractorPort, ...]:
    """Return the default ordered tuple of supported language extractors."""
    return (
        PythonAstExtractor(),
        TypeScriptJsExtractor(),
        GoExtractor(),
        RustExtractor(),
    )


__all__: list[str] = [
    "GoExtractor",
    "RustExtractor",
    "TypeScriptJsExtractor",
    "default_language_extractors",
]
