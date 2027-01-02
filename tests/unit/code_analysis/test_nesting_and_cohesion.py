"""Unit tests for max nesting depth, self accesses, and class stereotype flags."""

from __future__ import annotations

from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
from atl.contracts.ast_types import ModuleSnapshot
from atl.contracts.atlas_types import ZonePolicy


def _extract(source: str, repo_path: str = "src/pkg/sample.py") -> ModuleSnapshot:
    """Parse Python source into a `ModuleSnapshot` using default hexagonal policy."""
    extractor = PythonAstExtractor()
    policy = ZonePolicy.default_hexagonal("pkg")
    snap = extractor.extract_module(repo_path, source, "src", "pkg", policy)
    assert snap is not None
    return snap


def test_sequential_guards_vs_nested_blocks_same_cc() -> None:
    """Sequential `if` guards keep nesting at 1 while nested blocks increment depth."""
    source = """
def sequential_guards(a, b, c, d, e, f, g, h, i, j, k):
    if a:
        return 1
    if b:
        return 2
    if c:
        return 3
    if d:
        return 4
    if e:
        return 5
    if f:
        return 6
    if g:
        return 7
    if h:
        return 8
    if i:
        return 9
    if j:
        return 10
    if k:
        return 11
    return 0

def nested_blocks(a, b, c, d, e, f, g, h, i, j, k):
    if a:
        for _ in b:
            while c:
                with d:
                    try:
                        return 1
                    except Exception:
                        pass
    if e or f or g or h or i or j:
        return 2
    return 0
"""
    snap = _extract(source)
    by_name = {fn.name: fn for fn in snap.functions}

    # Verify both callables reach CC=12 while nesting depth separates flat vs deep flow.
    seq = by_name["sequential_guards"]
    nested = by_name["nested_blocks"]
    assert seq.complexity == 12
    assert seq.max_nesting_depth == 1
    assert nested.complexity == 12
    assert nested.max_nesting_depth == 5


def test_elif_chain_and_match_nesting_and_nested_def_excluded() -> None:
    """`elif` stays at sibling depth, `match` counts as nesting, nested `def` is excluded."""
    source = """
def classify(value, items):
    if value == 1:
        return "one"
    elif value == 2:
        return "two"
    elif value == 3:
        return "three"
    else:
        return "other"

def with_match_and_helper(value):
    def inner(x):
        if x:
            for _ in range(x):
                while x:
                    return 1
        return 0

    match value:
        case 1:
            return inner(1)
        case _:
            return 0
"""
    snap = _extract(source)
    by_name = {fn.name: fn for fn in snap.functions}

    assert by_name["classify"].max_nesting_depth == 1
    assert by_name["with_match_and_helper"].max_nesting_depth == 1


def test_self_attrs_and_self_calls_extraction() -> None:
    """Instance methods capture sorted static `self.<attr>` accesses and `self.<method>()` calls."""
    source = """
class Service:
    def __init__(self, repo, cache):
        self.repo = repo
        self.cache = cache

    def fetch(self, key):
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        value = self._load(key)
        return value

    def _load(self, key):
        return self.repo.read(key)

    @staticmethod
    def helper():
        return 42

    @classmethod
    def build(cls):
        return cls(None, None)
"""
    snap = _extract(source)
    cls = snap.classes[0]
    methods = {m.name: m for m in cls.methods}

    # Verify static self attribute accesses are separated from direct self method calls.
    assert methods["__init__"].self_attrs == ("cache", "repo")
    assert methods["__init__"].self_calls == ()
    assert methods["fetch"].self_attrs == ("cache",)
    assert methods["fetch"].self_calls == ("_load",)
    assert methods["_load"].self_attrs == ("repo",)
    assert methods["helper"].self_attrs == ()
    assert methods["build"].self_attrs == ()


def test_class_stereotype_flags_dataclass_protocol_abc_enum() -> None:
    """ClassInfo exposes accurate boolean flags for dataclass, Protocol, ABC, and Enum."""
    source = """
from abc import ABC, ABCMeta, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

@dataclass(frozen=True)
class RepoRelPath:
    value: str

class Reader(Protocol):
    def read(self) -> str: ...

class BaseHandler(ABC):
    @abstractmethod
    def handle(self) -> None: ...

class MetaHandler(metaclass=ABCMeta):
    pass

class Color(Enum):
    RED = 1
"""
    snap = _extract(source)
    classes = {c.name: c for c in snap.classes}

    assert classes["RepoRelPath"].is_dataclass is True
    assert classes["RepoRelPath"].is_protocol is False
    assert classes["RepoRelPath"].is_abc is False
    assert classes["RepoRelPath"].is_enum is False

    assert classes["Reader"].is_protocol is True
    assert classes["BaseHandler"].is_abc is True
    assert classes["MetaHandler"].is_abc is True
    assert classes["Color"].is_enum is True
