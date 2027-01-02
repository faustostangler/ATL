"""Pure Z2 class structural cohesion analyzer using connected components.

Responsibility:
    Partition eligible instance methods of a class into connected components
    linked by shared static `self.<attr>` accesses or `self.<method>()` calls,
    enforcing deterministic `na_*` guard precedence and flagging dynamic `self`
    attribute reflection as `partial_dynamic`.

Key dependencies:
    Standard library (`ast`, `typing`) and `atl.contracts.ast_types`.

Public exports:
    `compute_class_cohesion`, `find_dynamic_self_attr_methods`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
from typing import Any

from atl.contracts.ast_types import ClassInfo, FunctionInfo

_PROTOCOL_OR_ABC_BASES = frozenset({"Protocol", "ABC", "ABCMeta"})
_ABSTRACT_DECORATORS = frozenset(
    {"abstractmethod", "abstractclassmethod", "abstractstaticmethod", "abstractproperty"}
)
_DYNAMIC_ATTR_CALLS = frozenset({"getattr", "setattr", "delattr"})


def _decorator_head(decorator: str) -> str:
    """Return the unqualified terminal identifier of a serialized decorator string."""
    return decorator.lstrip("@").split("(", 1)[0].split(".")[-1]


def _is_eligible_method(method: FunctionInfo) -> bool:
    """Return whether a method participates in Z2 class cohesion analysis.

    Excludes `@staticmethod`, `@classmethod`, `@property`, `@abstractmethod`,
    dunder methods other than `__init__`, and empty `__init__` methods with no
    recorded `self` attribute accesses or `self` method calls.
    """
    if method.is_staticmethod or method.is_classmethod or method.is_property:
        return False

    dec_heads = {_decorator_head(dec) for dec in method.decorators}
    if dec_heads & _ABSTRACT_DECORATORS:
        return False

    name = method.name
    if name.startswith("__") and name.endswith("__"):
        if name != "__init__":
            return False
        return bool(method.self_attrs or method.self_calls)

    return True


def _na_payload(
    status: str,
    *,
    methods_counted: int = 0,
    attributes_counted: int = 0,
    methods_without_attributes: int = 0,
) -> dict[str, Any]:
    """Build a canonical non-applicable cohesion payload matching SPEC-0032."""
    return {
        "status": status,
        "component_count": None,
        "methods_counted": methods_counted,
        "attributes_counted": attributes_counted,
        "methods_without_attributes": methods_without_attributes,
        "largest_component_size": None,
        "components": [],
    }


def find_dynamic_self_attr_methods(source: str | None, class_name: str) -> frozenset[str]:
    """Return method names using non-constant `getattr`/`setattr`/`delattr` on `self`.

    Args:
        source: Optional raw Python module source text.
        class_name: Class identifier to inspect within `source`.

    Returns:
        Frozen set of method names containing dynamic `self` attribute reflection.
    """
    if not source:
        return frozenset()

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return frozenset()

    # Locate the matching top-level class definition inside the parsed AST.
    target_cls: ast.ClassDef | None = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            target_cls = node
            break
    if target_cls is None:
        return frozenset()

    # Scan each method body for dynamic getattr/setattr/delattr calls targeting self.
    flagged: set[str] = set()
    for item in target_cls.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.walk(item):
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id in _DYNAMIC_ATTR_CALLS
                and len(child.args) >= 2
                and isinstance(child.args[0], ast.Name)
                and child.args[0].id == "self"
                and not isinstance(child.args[1], ast.Constant)
            ):
                flagged.add(item.name)
                break

    return frozenset(flagged)


def compute_class_cohesion(
    cls: ClassInfo,
    *,
    is_stub: bool = False,
    is_generated: bool = False,
    dynamic_self_methods: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Compute Z2 class structural cohesion connected components for `cls`.

    Guard precedence follows SPEC-0032 §6.1:
    `na_stub_or_generated` > `na_dataclass` > `na_protocol_or_abc` > `na_enum`
    > `na_insufficient_methods`.

    Args:
        cls: Immutable class metadata contract.
        is_stub: True when the owning module is a stub file (`.pyi`).
        is_generated: True when the owning module is generated or vendored code.
        dynamic_self_methods: Method names flagged for dynamic `self` reflection.

    Returns:
        Dictionary matching the shared `class["cohesion"]` JSON contract.
    """

    # Enforce deterministic non-applicable guard precedence before building the graph.
    if is_stub or is_generated:
        return _na_payload("na_stub_or_generated")
    if cls.is_dataclass:
        return _na_payload("na_dataclass")
    base_heads = {base.split("[", 1)[0].split(".")[-1] for base in cls.bases}
    if cls.is_protocol or cls.is_abc or bool(base_heads & _PROTOCOL_OR_ABC_BASES):
        return _na_payload("na_protocol_or_abc")
    if cls.is_enum:
        return _na_payload("na_enum")

    # Filter eligible instance methods and gather per-method attribute sets.
    eligible = [method for method in cls.methods if _is_eligible_method(method)]
    attr_sets: dict[str, set[str]] = {}
    all_attrs: set[str] = set()
    methods_without_attributes = 0
    for method in eligible:
        m_attrs = set(method.self_attrs)
        attr_sets[method.name] = m_attrs
        all_attrs.update(m_attrs)
        if not m_attrs:
            methods_without_attributes += 1

    if len(eligible) < 2:
        return _na_payload(
            "na_insufficient_methods",
            methods_counted=len(eligible),
            attributes_counted=len(all_attrs),
            methods_without_attributes=methods_without_attributes,
        )

    # Link methods sharing a static self attribute or calling each other via self.<method>().
    method_names = sorted(attr_sets.keys())
    parent: dict[str, str] = {name: name for name in method_names}

    def _find(item: str) -> str:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def _union(left: str, right: str) -> None:
        root_left = _find(left)
        root_right = _find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    attr_to_methods: dict[str, list[str]] = {}
    for name in method_names:
        for attr in attr_sets[name]:
            attr_to_methods.setdefault(attr, []).append(name)

    for linked in attr_to_methods.values():
        anchor = linked[0]
        for other in linked[1:]:
            _union(anchor, other)

    eligible_name_set = set(method_names)
    for method in eligible:
        for callee in method.self_calls:
            if callee in eligible_name_set:
                _union(method.name, callee)

    # Assemble deterministically sorted connected components and shared attribute lists.
    groups: dict[str, list[str]] = {}
    for name in method_names:
        groups.setdefault(_find(name), []).append(name)

    components: list[dict[str, list[str]]] = []
    for members in groups.values():
        sorted_members = sorted(members)
        shared_attrs: set[str] = set()
        for member in sorted_members:
            shared_attrs.update(attr_sets[member])
        components.append(
            {
                "methods": sorted_members,
                "shared_attributes": sorted(shared_attrs),
            }
        )

    components.sort(key=lambda comp: (-len(comp["methods"]), comp["methods"][0]))
    status = (
        "partial_dynamic"
        if any(name in dynamic_self_methods for name in eligible_name_set)
        else "measured"
    )

    return {
        "status": status,
        "component_count": len(components),
        "methods_counted": len(method_names),
        "attributes_counted": len(all_attrs),
        "methods_without_attributes": methods_without_attributes,
        "largest_component_size": max(len(comp["methods"]) for comp in components),
        "components": components,
    }


__all__: list[str] = ["compute_class_cohesion", "find_dynamic_self_attr_methods"]
