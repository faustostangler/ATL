"""Unit and property tests for `atl.atlas_synthesis.domain.effects_analyzer`."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.atlas_synthesis.domain.effects_analyzer import (
    EFFECT_CATEGORIES,
    EFFECTS_API_TABLE,
    EFFECTS_TABLE_VERSION,
    PURITY_STATES,
    analyze_module_effects,
    compute_effect_boundary_paths,
    summarize_commit_effects,
)


def test_version_and_canonical_categories_contract() -> None:
    """Verify table version is 1.0.0 and covers all 10 canonical categories."""
    assert EFFECTS_TABLE_VERSION == "1.0.0"
    assert EFFECT_CATEGORIES == (
        "read",
        "write",
        "network",
        "process",
        "time",
        "random",
        "env",
        "ui",
        "db",
        "queue",
    )
    assert PURITY_STATES == (
        "declared_pure",
        "no_known_effect_collected",
        "has_known_effects",
        "unknown_dynamic_effect",
        "declared_pure_conflict",
    )
    represented = {cat for cat, _label in EFFECTS_API_TABLE.values()}
    assert represented == set(EFFECT_CATEGORIES)


@pytest.mark.parametrize(
    ("code", "expected_category"),
    [
        ("def f(p):\n    return open(p).read()\n", "read"),
        ("def f(p):\n    return p.read_text()\n", "read"),
        ("def f(p):\n    return p.read_bytes()\n", "read"),
        ("def f(p):\n    p.write_text('x')\n", "write"),
        ("def f(p):\n    p.write_bytes(b'x')\n", "write"),
        ("def f(p):\n    p.mkdir()\n", "write"),
        ("def f(p):\n    p.unlink()\n", "write"),
        ("import os\ndef f(a, b):\n    os.replace(a, b)\n", "write"),
        ("import os\ndef f(a):\n    os.remove(a)\n", "write"),
        ("import shutil\ndef f(a, b):\n    shutil.copy(a, b)\n", "write"),
        ("import tempfile\ndef f():\n    return tempfile.mkdtemp()\n", "write"),
        ("import subprocess\ndef f():\n    subprocess.run(['ls'])\n", "process"),
        ("import subprocess\ndef f():\n    subprocess.Popen(['ls'])\n", "process"),
        ("import os\ndef f():\n    os.system('echo hi')\n", "process"),
        (
            "import urllib.request\ndef f(u):\n    return urllib.request.urlopen(u)\n",
            "network",
        ),
        ("import http.client\ndef f(h):\n    return http.client.HTTPConnection(h)\n", "network"),
        ("import socket\ndef f():\n    return socket.socket()\n", "network"),
        ("import requests\ndef f(u):\n    return requests.get(u)\n", "network"),
        ("import httpx\ndef f(u):\n    return httpx.get(u)\n", "network"),
        (
            "from http.server import ThreadingHTTPServer\n"
            "def f():\n"
            "    return ThreadingHTTPServer\n",
            "network",
        ),
        ("from http.server import HTTPServer\ndef f():\n    return HTTPServer\n", "network"),
        ("from datetime import datetime\ndef f():\n    return datetime.now()\n", "time"),
        ("from datetime import datetime\ndef f():\n    return datetime.utcnow()\n", "time"),
        ("import time\ndef f():\n    return time.time()\n", "time"),
        ("import time\ndef f():\n    return time.monotonic()\n", "time"),
        ("import time\ndef f():\n    time.sleep(0.1)\n", "time"),
        ("import random\ndef f():\n    return random.randint(1, 5)\n", "random"),
        ("import secrets\ndef f():\n    return secrets.token_hex(8)\n", "random"),
        ("import uuid\ndef f():\n    return uuid.uuid4()\n", "random"),
        ("import os\ndef f():\n    return os.getenv('X')\n", "env"),
        ("import os\ndef f():\n    return os.environ.get('X')\n", "env"),
        ("import os\ndef f():\n    return os.environ['X']\n", "env"),
        ("def f():\n    print('hi')\n", "ui"),
        ("def f():\n    return input('?')\n", "ui"),
        ("def f(console):\n    console.print('hi')\n", "ui"),
        ("import webbrowser\ndef f(u):\n    webbrowser.open(u)\n", "ui"),
        ("import sqlite3\ndef f(p):\n    return sqlite3.connect(p)\n", "db"),
        ("import psycopg\ndef f(u):\n    return psycopg.connect(u)\n", "db"),
        ("import redis\ndef f():\n    return redis.Redis()\n", "db"),
        ("import celery\ndef f():\n    return celery.Celery('app')\n", "queue"),
        ("import pika\ndef f():\n    return pika.BlockingConnection()\n", "queue"),
    ],
)
def test_detects_all_canonical_effect_categories(code: str, expected_category: str) -> None:
    """Verify every canonical API pattern resolves to its expected category."""
    result = analyze_module_effects(code, "src/pkg/sample.py", "pkg.sample")
    assert result["analyzed"] is True
    assert result["table_version"] == "1.0.0"
    fn = result["by_function"]["f"]
    assert fn["purity_state"] == "has_known_effects"
    categories = {ev["category"] for ev in fn["effects"]}
    assert expected_category in categories
    for ev in fn["effects"]:
        assert ev["file"] == "src/pkg/sample.py"
        assert isinstance(ev["line"], int)
        assert ev["line"] >= 1
        assert ev["api"]
        assert ev["category"] in EFFECT_CATEGORIES


def test_open_write_mode_emits_write_effect() -> None:
    """Verify open() with write/append mode records write effect evidence."""
    source = "def save(p, data):\n    with open(p, 'w') as fh:\n        fh.write(data)\n"
    result = analyze_module_effects(source, "src/pkg/io.py", "pkg.io")
    fn = result["by_function"]["save"]
    categories = {ev["category"] for ev in fn["effects"]}
    assert "write" in categories


def test_dynamic_calls_marked_unknown_dynamic() -> None:
    """Verify getattr()(), eval, exec, importlib.import_module, and __import__."""
    source = """
import importlib

def d1(obj, name):
    return getattr(obj, name)()

def d2(expr):
    return eval(expr)

def d3(stmt):
    exec(stmt)

def d4(mod):
    return importlib.import_module(mod)

def d5(mod):
    return __import__(mod)
"""
    result = analyze_module_effects(source, "src/pkg/dyn.py", "pkg.dyn")
    for name in ("d1", "d2", "d3", "d4", "d5"):
        fn = result["by_function"][name]
        assert fn["purity_state"] == "unknown_dynamic_effect"
        assert len(fn["unknown_calls"]) == 1
        assert fn["unknown_calls"][0]["resolution"] == "unknown_dynamic"
        assert fn["unknown_calls"][0]["file"] == "src/pkg/dyn.py"
        assert fn["unknown_calls"][0]["line"] >= 1


def test_purity_states_honest_no_effect_declared_pure_and_conflict() -> None:
    """Verify no_known_effect_collected, declared_pure, and declared_pure_conflict."""
    source = """
import requests

def add(a, b):
    return a + b

@pure
def mul(a, b):
    return a * b

def sub(a, b):
    \"\"\"Subtract two numbers.

    Purity: pure
    \"\"\"
    return a - b

def noop(x):
    \"\"\"Transform value.

    Effects: none
    \"\"\"
    return x

@pure
def bad_pure(url):
    return requests.get(url)

def bad_doc_pure(obj, name):
    \"\"\"Declared pure but dynamic.

    Purity: pure
    \"\"\"
    return getattr(obj, name)()

def declared_effects_fn():
    \"\"\"Documented effects.

    Effects: read, write
    \"\"\"
    return 42
"""
    result = analyze_module_effects(source, "src/pkg/purity.py", "pkg.purity")
    by_fn = result["by_function"]

    assert by_fn["add"]["purity_state"] == "no_known_effect_collected"
    assert by_fn["mul"]["purity_state"] == "declared_pure"
    assert by_fn["sub"]["purity_state"] == "declared_pure"
    assert by_fn["noop"]["purity_state"] == "declared_pure"
    assert by_fn["bad_pure"]["purity_state"] == "declared_pure_conflict"
    assert any(ev["category"] == "network" for ev in by_fn["bad_pure"]["effects"])
    assert by_fn["bad_doc_pure"]["purity_state"] == "declared_pure_conflict"
    assert by_fn["declared_effects_fn"]["purity_state"] == "has_known_effects"
    assert {ev["category"] for ev in by_fn["declared_effects_fn"]["effects"]} == {"read", "write"}

    summary = result["purity_summary"]
    assert summary == {
        "declared_pure": 3,
        "no_known_effect_collected": 1,
        "has_known_effects": 1,
        "unknown_dynamic_effect": 0,
        "declared_pure_conflict": 2,
    }


def test_class_methods_and_module_level_effects() -> None:
    """Verify nested class methods use ClassName.method keys and module calls are captured."""
    source = """
print("boot")

class Service:
    def fetch(self, url):
        import requests
        return requests.get(url)

    def helper(self, x):
        return x + 1
"""
    result = analyze_module_effects(source, "src/pkg/svc.py", "pkg.svc")
    assert len(result["module_effects"]) == 1
    assert result["module_effects"][0]["category"] == "ui"
    assert result["by_function"]["Service.fetch"]["purity_state"] == "has_known_effects"
    assert result["by_function"]["Service.helper"]["purity_state"] == "no_known_effect_collected"
    assert result["category_counts"]["ui"] == 1
    assert result["category_counts"]["network"] == 1


def test_unavailable_and_syntax_error_sources_degrade_honestly() -> None:
    """Verify None source and syntax error produce analyzed=False without fabricating purity."""
    missing = analyze_module_effects(None, "src/pkg/missing.py", "pkg.missing")
    assert missing["analyzed"] is False
    assert missing["table_version"] == "1.0.0"
    assert missing["by_function"] == {}
    assert missing["error"] == "source_unavailable"

    broken = analyze_module_effects("def oops(:\n", "src/pkg/broken.py", "pkg.broken")
    assert broken["analyzed"] is False
    assert broken["by_function"] == {}
    assert broken["error"] == "syntax_error"


def test_compute_effect_boundary_paths_bfs_shortest_and_depth_limit() -> None:
    """Verify shortest call paths to effectful callables respecting max_depth."""
    call_edges = [
        {"source": "fn:a.entry", "target": "fn:b.mid"},
        {"source": "fn:b.mid", "target": "fn:c.io"},
        {"source": "fn:c.io", "target": "fn:d.deep"},
        {"source": "fn:d.deep", "target": "fn:e.too_deep"},
        {"source": "fn:e.too_deep", "target": "fn:f.very_deep"},
        {"source": "fn:a.entry", "target": "fn:a.pure"},
        {"source": "fn:a.entry", "target": "fn:a.entry"},
    ]
    func_effects_map = {
        "fn:c.io": [{"file": "src/c.py", "line": 10, "api": "requests.get", "category": "network"}],
        "fn:f.very_deep": [{"file": "src/f.py", "line": 4, "api": "print", "category": "ui"}],
    }
    paths = compute_effect_boundary_paths(call_edges, func_effects_map, max_depth=4)
    assert "fn:a.entry" in paths
    entry_paths = paths["fn:a.entry"]
    assert len(entry_paths) == 1
    assert entry_paths[0]["target"] == "fn:c.io"
    assert entry_paths[0]["path"] == ["fn:a.entry", "fn:b.mid", "fn:c.io"]
    assert entry_paths[0]["depth"] == 2
    assert entry_paths[0]["categories"] == ["network"]
    assert "fn:a.pure" not in paths


def test_summarize_commit_effects_with_explicit_denominators() -> None:
    """Verify repo and per-context summaries include analyzed and total denominators."""
    modules_payload: list[dict[str, Any]] = [
        {
            "module_name": "pkg.alpha.svc",
            "context": "alpha",
            "effects": {
                "table_version": "1.0.0",
                "analyzed": True,
                "category_counts": {
                    cat: (2 if cat == "network" else 0) for cat in EFFECT_CATEGORIES
                },
                "purity_summary": {
                    "declared_pure": 0,
                    "no_known_effect_collected": 1,
                    "has_known_effects": 1,
                    "unknown_dynamic_effect": 0,
                    "declared_pure_conflict": 0,
                },
            },
            "functions": [
                {
                    "id": "fn:pkg.alpha.svc.call",
                    "purity_state": "has_known_effects",
                    "effects": [
                        {"file": "a.py", "line": 3, "api": "requests.get", "category": "network"}
                    ],
                    "boundary_paths": [
                        {
                            "target": "fn:pkg.beta.io.write",
                            "path": ["fn:pkg.alpha.svc.call", "fn:pkg.beta.io.write"],
                            "depth": 1,
                            "categories": ["write"],
                            "evidences": [
                                {"file": "b.py", "line": 5, "api": "open", "category": "write"}
                            ],
                        }
                    ],
                },
                {
                    "id": "fn:pkg.alpha.svc.pure_calc",
                    "purity_state": "no_known_effect_collected",
                    "effects": [],
                    "boundary_paths": [],
                },
            ],
            "classes": [],
        },
        {
            "module_name": "pkg.beta.io",
            "context": "beta",
            "effects": {
                "table_version": "1.0.0",
                "analyzed": False,
                "category_counts": {cat: 0 for cat in EFFECT_CATEGORIES},
                "purity_summary": {state: 0 for state in PURITY_STATES},
            },
            "functions": [
                {
                    "id": "fn:pkg.beta.io.write",
                    "purity_state": "unavailable",
                    "effects": [],
                    "boundary_paths": [],
                }
            ],
            "classes": [],
        },
    ]
    summary = summarize_commit_effects(modules_payload, {"call_edges": []})
    assert summary["table_version"] == "1.0.0"
    assert summary["total_modules"] == 2
    assert summary["analyzed_modules"] == 1
    assert summary["total_functions"] == 3
    assert summary["analyzed_functions"] == 2
    assert summary["by_category"]["network"] == 2
    assert summary["by_context"]["alpha"]["analyzed_modules"] == 1
    assert summary["by_context"]["alpha"]["total_modules"] == 1
    assert summary["by_context"]["alpha"]["analyzed_functions"] == 2
    assert summary["by_context"]["alpha"]["total_functions"] == 2
    assert summary["by_context"]["beta"]["analyzed_modules"] == 0
    assert summary["by_context"]["beta"]["total_modules"] == 1
    assert summary["by_context"]["beta"]["analyzed_functions"] == 0
    assert summary["by_context"]["beta"]["total_functions"] == 1
    assert summary["boundary_paths_count"] == 1
    assert len(summary["cross_context_boundary_paths"]) == 1


@given(
    x=st.integers(min_value=-1000, max_value=1000),
    y=st.integers(min_value=-1000, max_value=1000),
)
def test_classification_determinism_property(x: int, y: int) -> None:
    """Property: repeated analysis on identical source produces identical output."""
    source = f"def calc(a={x}, b={y}):\n    return a + b\n"
    first = analyze_module_effects(source, "src/pkg/calc.py", "pkg.calc")
    second = analyze_module_effects(source, "src/pkg/calc.py", "pkg.calc")
    assert first == second
