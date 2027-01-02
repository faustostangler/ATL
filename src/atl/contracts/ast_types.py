"""Published Language contracts for AST and repository snapshots.

Responsibility:
    Define deeply immutable, slotted data transfer objects representing parsed
    docstrings, Python symbols, module snapshots, test modules, repository
    snapshots, and symbol deltas shared across ATL bounded contexts.

Key dependencies:
    Standard library only (`dataclasses`, `typing`).

Public exports:
    `DocInfo`, `EMPTY_DOC`, `ImportEvidence`, `FieldInfo`, `FunctionInfo`,
    `ClassInfo`, `TypeAliasInfo`, `ConstantInfo`, `ModuleSnapshot`,
    `TestModuleInfo`, `RepoSnapshot`, `SymbolDelta`.

Import side effects:
    None.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Literal


@dataclass(frozen=True, slots=True)
class ImportEvidence:
    """Concrete source-level import occurrence with exact line and symbols."""

    target_module: str
    symbols: tuple[str, ...] = ()
    lineno: int = 1
    kind: str = "import"
    resolution: Literal["resolved", "external", "ambiguous", "unresolved"] = "resolved"


@dataclass(frozen=True, slots=True)
class DocInfo:
    """Structured, immutable representation of a parsed docstring.

    Object invariant:
        All collection fields are immutable tuples rather than mutable
        dictionaries or lists.

    Attributes:
        summary: One-line or leading docstring summary.
        args: Parameter documentation pairs `(param_name, description)`.
        returns: Return value documentation text.
        raises: Raised exception pairs `(exception_name, condition)`.
        attributes: Attribute documentation pairs `(attr_name, description)`.
        notes: Additional notes or remarks extracted from the docstring.
        responsibility: Structured context or package responsibility statement.
        start_here_if: Guidance indicating when readers should start here.
        entry_points: Declared module or symbol entry point references.
        inputs: Primary inputs accepted by the package or context.
        outputs: Primary outputs produced by the package or context.
        non_responsibilities: Explicit scope exclusions for the context.
        see_also: Related ADR, SPEC, or module references.
    """

    summary: str = ""
    args: tuple[tuple[str, str], ...] = ()
    returns: str = ""
    raises: tuple[tuple[str, str], ...] = ()
    attributes: tuple[tuple[str, str], ...] = ()
    notes: str = ""
    responsibility: str = ""
    start_here_if: str = ""
    entry_points: tuple[str, ...] = ()
    inputs: str = ""
    outputs: str = ""
    non_responsibilities: str = ""
    see_also: tuple[str, ...] = ()


EMPTY_DOC: DocInfo = DocInfo()


@dataclass(frozen=True, slots=True)
class FieldInfo:
    """Immutable descriptor for a class or dataclass field.

    Attributes:
        name: Field identifier.
        type_annotation: Unparsed type annotation text.
        default: Default expression text, or `None` when no default exists.
        description: Optional human-readable field description.
    """

    name: str
    type_annotation: str = ""
    default: str | None = None
    description: str = ""
    lineno: int = 1


@dataclass(frozen=True, slots=True)
class FunctionInfo:
    """Immutable descriptor for a function or method symbol.

    Attributes:
        name: Function or method identifier.
        signature: Canonical signature string.
        doc: Parsed docstring metadata.
        is_async: Whether declared with `async def`.
        is_method: Whether defined inside a class body.
        is_classmethod: Whether decorated as `@classmethod`.
        is_staticmethod: Whether decorated as `@staticmethod`.
        is_property: Whether decorated as `@property`.
        decorators: Ordered tuple of decorator expressions.
        lineno: 1-based source line number.
    """

    name: str
    signature: str
    doc: DocInfo = EMPTY_DOC
    is_async: bool = False
    is_method: bool = False
    is_classmethod: bool = False
    is_staticmethod: bool = False
    is_property: bool = False
    decorators: tuple[str, ...] = ()
    lineno: int = 1
    end_lineno: int = 1
    qualified_name: str = ""
    returns: str = ""
    calls: tuple[str, ...] = ()
    raises: tuple[str, ...] = ()
    comments: tuple[str, ...] = ()
    complexity: int = 1
    ast_fingerprint: str = ""
    max_nesting_depth: int = 0
    self_attrs: tuple[str, ...] = ()
    self_calls: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ClassInfo:
    """Immutable descriptor for a class symbol.

    Attributes:
        name: Class identifier.
        bases: Ordered tuple of base class expressions.
        doc: Parsed docstring metadata.
        fields: Ordered tuple of class or dataclass fields.
        methods: Ordered tuple of methods defined on the class.
        is_dataclass: Whether decorated as a dataclass.
        is_protocol: Whether inheriting from `Protocol`.
        is_enum: Whether inheriting from an `Enum` base.
        lineno: 1-based source line number.
    """

    name: str
    bases: tuple[str, ...] = ()
    doc: DocInfo = EMPTY_DOC
    fields: tuple[FieldInfo, ...] = ()
    methods: tuple[FunctionInfo, ...] = ()
    is_dataclass: bool = False
    is_protocol: bool = False
    is_enum: bool = False
    lineno: int = 1
    kind: str = "class"
    type_params: str = ""
    decorators: tuple[str, ...] = ()
    end_lineno: int = 1
    enum_members: tuple[tuple[str, str], ...] = ()
    compositions: tuple[tuple[str, str], ...] = ()
    ast_fingerprint: str = ""
    is_abc: bool = False


@dataclass(frozen=True, slots=True)
class TypeAliasInfo:
    """Immutable descriptor for a module-level type alias.

    Attributes:
        name: Alias identifier.
        value: Right-hand side type expression text.
        doc: Parsed docstring metadata.
        lineno: 1-based source line number.
    """

    name: str
    value: str
    doc: DocInfo = EMPTY_DOC
    lineno: int = 1


@dataclass(frozen=True, slots=True)
class ConstantInfo:
    """Immutable descriptor for a module-level constant.

    Attributes:
        name: Constant identifier.
        value: Initializer expression text.
        type_annotation: Unparsed type annotation text.
        doc: Parsed docstring metadata.
        lineno: 1-based source line number.
    """

    name: str
    value: str
    type_annotation: str = ""
    doc: DocInfo = EMPTY_DOC
    lineno: int = 1


@dataclass(frozen=True, slots=True)
class ModuleSnapshot:
    """Immutable AST snapshot of a single Python source module.

    Attributes:
        module: Dotted module name.
        path: POSIX repository-relative path to the module file.
        doc: Module-level docstring metadata.
        classes: Tuple of classes declared in the module.
        functions: Tuple of module-level functions declared in the module.
        type_aliases: Tuple of module-level type aliases.
        constants: Tuple of module-level constants.
        imports: Tuple of imported module identifiers.
        re_exports: Tuple of symbols re-exported via `__all__` or imports.
        is_generated: True when the module path matches generated, vendor, or web asset rules.
    """

    module: str
    path: str
    doc: DocInfo = EMPTY_DOC
    classes: tuple[ClassInfo, ...] = ()
    functions: tuple[FunctionInfo, ...] = ()
    type_aliases: tuple[TypeAliasInfo, ...] = ()
    constants: tuple[ConstantInfo, ...] = ()
    imports: tuple[str, ...] = ()
    re_exports: tuple[str, ...] = ()
    context: str = ""
    layer: str = ""
    loc: int = 0
    internal_imports: tuple[str, ...] = ()
    external_imports: tuple[str, ...] = ()
    is_generated: bool = False
    import_evidences: tuple[ImportEvidence, ...] = ()

    @property
    def is_populated(self) -> bool:
        """Report whether the module exposes at least one extracted symbol.

        Postconditions:
            Returns `True` if and only if at least one of `classes`,
            `functions`, `type_aliases`, or `constants` is non-empty.
        """
        return bool(self.classes or self.functions or self.type_aliases or self.constants)


@dataclass(frozen=True, slots=True)
class TestModuleInfo:
    """Immutable metadata for a test module and its discovered test names.

    Attributes:
        module: Dotted test module name.
        path: POSIX repository-relative path to the test file.
        test_names: Tuple of discovered test function or method names.
        doc: Module-level docstring metadata.
    """

    __test__: ClassVar[bool] = False

    module: str
    path: str
    test_names: tuple[str, ...] = ()
    doc: DocInfo = EMPTY_DOC
    imported_modules: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RepoSnapshot:
    """Immutable point-in-time capture of parsed repository modules and tests.

    Attributes:
        rev: Revision label (for example, a commit SHA or `WORKTREE_REV`).
        commit_sha: Full commit SHA associated with this snapshot.
        modules: Tuple of parsed source `ModuleSnapshot` entries.
        test_modules: Tuple of parsed `TestModuleInfo` entries.
    """

    rev: str
    commit_sha: str
    modules: tuple[ModuleSnapshot, ...] = ()
    test_modules: tuple[TestModuleInfo, ...] = ()
    adr_files: tuple[str, ...] = ()
    spec_files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SymbolDelta:
    """Immutable record describing how a symbol changed between snapshots.

    Attributes:
        module: Dotted module name containing the symbol.
        symbol: Symbol identifier.
        kind: Symbol category (for example, `"class"` or `"function"`).
        change: Lifecycle transition kind (`added`, `modified`, `removed`, `renamed`).
        detail: Optional human-readable explanation of the change.
    """

    module: str
    symbol: str
    kind: str
    change: Literal["added", "modified", "removed", "renamed"]
    detail: str = ""
    summary: str = ""
