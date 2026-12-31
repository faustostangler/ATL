"""Unit tests for `atl.contracts.ast_types`."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from atl.contracts.ast_types import (
    EMPTY_DOC,
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
    TestModuleInfo,
    TypeAliasInfo,
)


def test_empty_doc_defaults_and_immutability() -> None:
    """EMPTY_DOC has empty immutable tuple/string fields and is frozen."""
    assert DocInfo() == EMPTY_DOC
    assert EMPTY_DOC.summary == ""
    assert EMPTY_DOC.args == ()
    assert EMPTY_DOC.returns == ""
    assert EMPTY_DOC.raises == ()
    assert EMPTY_DOC.attributes == ()
    assert EMPTY_DOC.notes == ""
    with pytest.raises(FrozenInstanceError):
        EMPTY_DOC.summary = "mutated"  # type: ignore[misc]


def test_module_snapshot_is_populated_empty_vs_each_symbol_kind() -> None:
    """is_populated returns False only when all four symbol tuples are empty."""
    empty = ModuleSnapshot(module="pkg.empty", path="src/pkg/empty.py")
    assert empty.is_populated is False

    # Imports and re-exports alone do not make a module populated.
    imports_only = ModuleSnapshot(
        module="pkg.reexport",
        path="src/pkg/reexport.py",
        imports=("os",),
        re_exports=("path",),
    )
    assert imports_only.is_populated is False

    with_class = ModuleSnapshot(
        module="pkg.c",
        path="src/pkg/c.py",
        classes=(ClassInfo(name="Widget"),),
    )
    with_function = ModuleSnapshot(
        module="pkg.f",
        path="src/pkg/f.py",
        functions=(FunctionInfo(name="run", signature="() -> None"),),
    )
    with_alias = ModuleSnapshot(
        module="pkg.t",
        path="src/pkg/t.py",
        type_aliases=(TypeAliasInfo(name="ItemId", value="str"),),
    )
    with_constant = ModuleSnapshot(
        module="pkg.k",
        path="src/pkg/k.py",
        constants=(ConstantInfo(name="MAX_ITEMS", value="10"),),
    )

    assert with_class.is_populated is True
    assert with_function.is_populated is True
    assert with_alias.is_populated is True
    assert with_constant.is_populated is True


def test_ast_dto_defaults_and_immutability() -> None:
    """AST DTOs default to EMPTY_DOC / empty tuples and reject mutation."""
    doc = DocInfo(
        summary="Summary.",
        args=(("x", "Input value."),),
        returns="Output value.",
        raises=(("ValueError", "If invalid."),),
        attributes=(("id", "Identifier."),),
        notes="Note.",
    )
    field_info = FieldInfo(name="id", type_annotation="str", default="''", description="ID.")
    func = FunctionInfo(name="fn", signature="(x: int) -> int", doc=doc, is_async=True, lineno=10)
    cls_info = ClassInfo(
        name="Model",
        bases=("object",),
        doc=doc,
        fields=(field_info,),
        methods=(func,),
        is_dataclass=True,
        lineno=5,
    )
    alias = TypeAliasInfo(name="Ids", value="tuple[str, ...]", doc=doc, lineno=2)
    const = ConstantInfo(name="LIMIT", value="5", type_annotation="int", doc=doc, lineno=1)
    test_mod = TestModuleInfo(module="tests.test_m", path="tests/test_m.py", test_names=("test_a",))
    snap = RepoSnapshot(
        rev="WORKTREE",
        commit_sha="aaa1111",
        modules=(ModuleSnapshot(module="pkg.m", path="src/pkg/m.py", classes=(cls_info,)),),
        test_modules=(test_mod,),
    )
    delta = SymbolDelta(module="pkg.m", symbol="Model", kind="class", change="added", detail="new")

    assert alias.doc == doc
    assert const.type_annotation == "int"
    assert snap.rev == "WORKTREE"
    assert delta.change == "added"

    with pytest.raises(FrozenInstanceError):
        snap.rev = "HEAD"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        delta.symbol = "Other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        func.is_async = False  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        cls_info.is_dataclass = False  # type: ignore[misc]
