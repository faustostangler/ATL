"""Shared Port Contract suite for `LanguageExtractorPort` and Python 3.12 AST tests.

Runs identical behavioral assertions against both an in-memory reference
adapter and `PythonAstExtractor`, plus deep Python 3.12+ extraction tests
covering PEP 695 syntax, stereotypes, async/decorators, calls, raises,
inline comments, cyclomatic complexity, relative imports, exports, constants,
test discovery, and syntax error resilience.
"""

from __future__ import annotations

import textwrap

import pytest

from atl.code_analysis.application.ports import LanguageExtractorPort
from atl.code_analysis.infrastructure.python_ast_extractor import (
    PythonAstExtractor,
    _classify_class_kind,
    _extract_imports,
    _resolve_relative_module,
)
from atl.contracts.ast_types import (
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FunctionInfo,
    ModuleSnapshot,
    TestModuleInfo,
    TypeAliasInfo,
)
from atl.contracts.atlas_types import ZonePolicy

_SAMPLE_MODULE_PATH = "src/acme/orders/domain/model.py"
_SAMPLE_MODULE_SOURCE = textwrap.dedent(
    '''\
    """Order domain model."""

    from __future__ import annotations

    from dataclasses import dataclass

    type OrderId = str

    MAX_ITEMS: int = 100

    __all__ = ["MAX_ITEMS", "Order", "OrderId", "build_order"]


    @dataclass(frozen=True)
    class Order:
        """Represents a customer order."""

        order_id: OrderId


    def build_order(order_id: OrderId) -> Order:
        """Construct an Order."""
        return Order(order_id=order_id)
    '''
)

_SAMPLE_TEST_PATH = "tests/unit/test_orders.py"
_SAMPLE_TEST_SOURCE = textwrap.dedent(
    '''\
    """Unit tests for orders."""


    def test_top_level() -> None:
        assert True


    class TestOrder:
        def test_method(self) -> None:
            assert True
    '''
)


class InMemoryLanguageExtractorAdapter:
    """In-memory reference adapter implementing `LanguageExtractorPort` for contracts."""

    language_name: str = "python"
    supported_extensions: frozenset[str] = frozenset({".py"})

    def extract_module(
        self,
        repo_path: str,
        source: str,
        src_root: str,
        root_pkg: str,
        zone_policy: ZonePolicy,
    ) -> ModuleSnapshot | None:
        """Return deterministic `ModuleSnapshot` fixtures or `None` on broken syntax."""
        del src_root, root_pkg, zone_policy
        if "def broken(" in source:
            return None
        return ModuleSnapshot(
            module="acme.orders.domain.model",
            path=repo_path,
            doc=DocInfo(summary="Order domain model."),
            classes=(ClassInfo(name="Order", is_dataclass=True, lineno=14),),
            functions=(
                FunctionInfo(
                    name="build_order",
                    signature="def build_order(order_id: OrderId) -> Order",
                    lineno=21,
                ),
            ),
            type_aliases=(TypeAliasInfo(name="OrderId", value="str", lineno=7),),
            constants=(
                ConstantInfo(name="MAX_ITEMS", value="100", type_annotation="int", lineno=9),
            ),
            imports=("__future__", "dataclasses"),
            re_exports=("MAX_ITEMS", "Order", "OrderId", "build_order"),
        )

    def extract_test_module(
        self,
        repo_path: str,
        source: str,
        root_pkg: str,
    ) -> TestModuleInfo | None:
        """Return deterministic `TestModuleInfo` fixtures or `None` on broken syntax."""
        del root_pkg
        if "def broken(" in source:
            return None
        return TestModuleInfo(
            module="tests.unit.test_orders",
            path=repo_path,
            test_names=("TestOrder.test_method", "test_top_level"),
            doc=DocInfo(summary="Unit tests for orders."),
        )


def _make_adapter(adapter_kind: str) -> LanguageExtractorPort:
    """Instantiate the requested `LanguageExtractorPort` adapter under test."""
    if adapter_kind == "in_memory":
        return InMemoryLanguageExtractorAdapter()
    return PythonAstExtractor()


@pytest.fixture(params=["in_memory", "python_ast"])
def extractor(request: pytest.FixtureRequest) -> LanguageExtractorPort:
    """Parametrize contract tests across both reference and production adapters."""
    return _make_adapter(str(request.param))


class TestLanguageExtractorPortContract:
    """Shared behavioral contract executed against all `LanguageExtractorPort` adapters."""

    def test_exposes_language_metadata(self, extractor: LanguageExtractorPort) -> None:
        """Adapters expose non-empty `language_name` and `.py` in `supported_extensions`."""
        assert extractor.language_name == "python"
        assert ".py" in extractor.supported_extensions

    def test_extract_module_returns_populated_snapshot(
        self, extractor: LanguageExtractorPort
    ) -> None:
        """Valid source produces a populated `ModuleSnapshot` with core symbols."""
        policy = ZonePolicy.default_hexagonal("acme")
        snapshot = extractor.extract_module(
            repo_path=_SAMPLE_MODULE_PATH,
            source=_SAMPLE_MODULE_SOURCE,
            src_root="src",
            root_pkg="acme",
            zone_policy=policy,
        )

        assert snapshot is not None
        assert snapshot.is_populated
        assert snapshot.module == "acme.orders.domain.model"
        assert snapshot.path == _SAMPLE_MODULE_PATH
        assert {cls.name for cls in snapshot.classes} == {"Order"}
        assert {fn.name for fn in snapshot.functions} == {"build_order"}
        assert {alias.name for alias in snapshot.type_aliases} == {"OrderId"}
        assert {const.name for const in snapshot.constants} == {"MAX_ITEMS"}
        assert snapshot.re_exports == ("MAX_ITEMS", "Order", "OrderId", "build_order")

    def test_extract_module_returns_none_on_syntax_error(
        self, extractor: LanguageExtractorPort
    ) -> None:
        """Syntactically invalid source returns `None` instead of raising."""
        policy = ZonePolicy.default_hexagonal("acme")
        result = extractor.extract_module(
            repo_path=_SAMPLE_MODULE_PATH,
            source="def broken(:\n    pass\n",
            src_root="src",
            root_pkg="acme",
            zone_policy=policy,
        )

        assert result is None

    def test_extract_test_module_discovers_tests(self, extractor: LanguageExtractorPort) -> None:
        """Valid test module discovers both top-level functions and class methods."""
        result = extractor.extract_test_module(
            repo_path=_SAMPLE_TEST_PATH,
            source=_SAMPLE_TEST_SOURCE,
            root_pkg="acme",
        )

        assert result is not None
        assert result.path == _SAMPLE_TEST_PATH
        assert result.test_names == ("TestOrder.test_method", "test_top_level")
        assert result.doc.summary == "Unit tests for orders."

    def test_extract_test_module_returns_none_on_syntax_error(
        self, extractor: LanguageExtractorPort
    ) -> None:
        """Syntactically invalid test module returns `None` instead of raising."""
        result = extractor.extract_test_module(
            repo_path=_SAMPLE_TEST_PATH,
            source="def broken(:\n    pass\n",
            root_pkg="acme",
        )

        assert result is None


class TestPythonAstExtractorDeep:
    """Python 3.12+ specific AST and tokenize extraction assertions."""

    def test_extracts_pep695_generics_stereotypes_and_decorators(self) -> None:
        """Extracts PEP 695 aliases, generic signatures, enums, protocols, and decorators."""
        source = textwrap.dedent(
            '''\
            """Rich Python 3.12 module."""

            from dataclasses import dataclass
            from enum import StrEnum
            from typing import Protocol

            type Payload[T] = list[T]

            _PRIVATE_LIMIT = "x" * 120
            ANNOTATED_ALL: tuple[str, ...] = ("Status", "RepoPort")
            __all__: tuple[str, ...] = ("Status", "RepoPort")


            class Status(StrEnum):
                ACTIVE = "active"


            class RepoPort(Protocol):
                async def fetch[T](self, key: str) -> T:
                    ...


            @dataclass(frozen=True)
            class Box[T]:
                """Generic box container.

                Attributes:
                    item: Stored value.
                """

                item: T

                @property
                def unwrapped(self) -> T:
                    return self.item

                @classmethod
                def wrap(cls, value: T) -> Box[T]:
                    return cls(item=value)

                @staticmethod
                def label() -> str:
                    return "box"
            '''
        )
        extractor = PythonAstExtractor()
        snapshot = extractor.extract_module(
            repo_path="src/acme/core/__init__.py",
            source=source,
            src_root="src",
            root_pkg="acme",
            zone_policy=ZonePolicy.default_hexagonal("acme"),
        )

        assert snapshot is not None
        assert snapshot.module == "acme.core"
        assert snapshot.re_exports == ("Status", "RepoPort")
        assert snapshot.type_aliases[0].name == "Payload"
        assert snapshot.type_aliases[0].value == "list[T]"

        const_map = {const.name: const for const in snapshot.constants}
        assert "_PRIVATE_LIMIT" in const_map
        assert "ANNOTATED_ALL" in const_map

        cls_map = {cls.name: cls for cls in snapshot.classes}
        assert cls_map["Status"].is_enum
        assert cls_map["Status"].fields[0].name == "ACTIVE"
        assert cls_map["RepoPort"].is_protocol
        assert cls_map["RepoPort"].methods[0].is_async
        assert cls_map["RepoPort"].methods[0].signature == (
            "async def fetch[T](self, key: str) -> T"
        )

        box = cls_map["Box"]
        assert box.is_dataclass
        assert box.fields[0].description == "Stored value."
        method_map = {m.name: m for m in box.methods}
        assert method_map["unwrapped"].is_property
        assert method_map["unwrapped"].is_method
        assert method_map["wrap"].is_classmethod
        assert method_map["label"].is_staticmethod

    def test_resolves_relative_and_external_imports(self) -> None:
        """Resolves relative imports differently for packages vs leaf modules."""
        assert (
            _resolve_relative_module("acme.orders.domain.model", False, 1, "errors")
            == "acme.orders.domain.errors"
        )
        assert (
            _resolve_relative_module("acme.orders.domain", True, 2, "contracts")
            == "acme.orders.contracts"
        )
        assert _resolve_relative_module("acme", True, 3, "other") is None

        import ast

        tree = ast.parse(
            textwrap.dedent(
                """\
                import os as operating_system
                from .errors import DomainError as Err
                from ..contracts import *
                from pathlib import Path
                """
            )
        )
        internal, external, symbol_map = _extract_imports(
            tree, "acme.orders.domain.model", False, "acme"
        )
        assert internal == ("acme.orders.contracts", "acme.orders.domain.errors")
        assert external == ("os", "pathlib")
        assert symbol_map["operating_system"] == "os"
        assert symbol_map["Err"] == "DomainError"
        assert symbol_map["Path"] == "pathlib.Path"

    def test_classifies_settings_and_exception_stereotypes(self) -> None:
        """Helper classifies BaseSettings and Exception subclasses accurately."""
        assert _classify_class_kind(("BaseSettings",), ()) == "settings"
        assert _classify_class_kind(("ValueError",), ()) == "exception"
        assert _classify_class_kind(("object",), ()) == "class"

    def test_analyze_function_extracts_calls_raises_comments_and_complexity(self) -> None:
        """Extracts resolved calls, raises, inline comments, and McCabe complexity."""
        source = textwrap.dedent(
            """\
            from .helpers import normalize as norm

            # Outside comment must not be captured.
            def process(items: list[str]) -> list[str]:
                # Guard empty input.
                if not items:
                    raise ValueError("items must be non-empty and contain valid tokens for parsing")

                # Transform items with conditional filter.
                return [norm(item) for item in items if item and item.strip()]
            """
        )
        extractor = PythonAstExtractor()
        analysis = extractor.analyze_function(
            source=source,
            function_name="process",
            module_name="acme.orders.domain.service",
            root_pkg="acme",
        )

        assert analysis is not None
        assert "normalize" in analysis.calls
        assert any(r.startswith("ValueError(") and r.endswith("...)") for r in analysis.raises)
        assert analysis.comments == (
            "Guard empty input.",
            "Transform items with conditional filter.",
        )
        assert analysis.complexity >= 4

    def test_analyze_function_resolves_self_calls_and_handles_missing_or_invalid(self) -> None:
        """Handles class method self calls, missing functions, and SyntaxError safely."""
        source = textwrap.dedent(
            """\
            class Worker:
                def helper(self) -> None:
                    return None

                def run(self) -> None:
                    self.helper()
                    raise RuntimeError
            """
        )
        extractor = PythonAstExtractor()
        analysis = extractor.analyze_function(
            source=source,
            function_name="run",
            module_name="acme.worker",
            root_pkg="acme",
            owner_class="Worker",
        )

        assert analysis is not None
        assert "Worker.helper" in analysis.calls
        assert analysis.raises == ("RuntimeError",)
        assert extractor.analyze_function(source, "missing", "acme.worker", "acme") is None
        assert extractor.analyze_function("def broken(:", "run", "acme.worker", "acme") is None

    def test_extract_test_module_discovers_async_tests(self) -> None:
        """Discovers async test functions and async class test methods."""
        source = textwrap.dedent(
            """\
            async def test_async_fn() -> None:
                assert True

            class TestAsyncSuite:
                async def test_async_method(self) -> None:
                    assert True
            """
        )
        extractor = PythonAstExtractor()
        info = extractor.extract_test_module(
            repo_path="tests/unit/test_async.py",
            source=source,
            root_pkg="acme",
        )

        assert info is not None
        assert info.test_names == ("TestAsyncSuite.test_async_method", "test_async_fn")
