"""Unit tests for `atl.atlas_synthesis.domain.concurrency_analyzer`."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.concurrency_analyzer import (
    CONCURRENCY_CAVEAT,
    MARKER_KINDS,
    analyze_commit_concurrency,
)


def _mod(module_name: str, repo_path: str, source: str | None) -> dict[str, Any]:
    """Build a module input record for concurrency analysis."""
    return {
        "module_name": module_name,
        "repo_path": repo_path,
        "source": source,
    }


def test_detects_async_markers_and_task_spawns() -> None:
    """Detect async def, await, and asyncio task spawn markers."""
    src = (
        "import asyncio\n"
        "\n"
        "async def fetch() -> str:\n"
        "    await asyncio.sleep(0)\n"
        '    return "ok"\n'
        "\n"
        "async def run_all() -> list[str]:\n"
        "    task = asyncio.create_task(fetch())\n"
        "    return list(await asyncio.gather(task))\n"
    )
    result = analyze_commit_concurrency([_mod("atl.async_io", "src/atl/async_io.py", src)])
    cmap = result["concurrency_map"]

    assert cmap["caveat"] == CONCURRENCY_CAVEAT
    assert cmap["caveat"] == (
        "Presence of locks or absence of markers does not prove race-freedom; "
        "real execution order requires runtime artifacts."
    )

    mod = cmap["by_module"]["mod:atl.async_io"]
    assert mod["module"] == "atl.async_io"
    assert mod["path"] == "src/atl/async_io.py"
    assert mod["has_async"] is True
    assert mod["has_threads"] is False
    assert mod["has_processes"] is False
    assert mod["has_locks"] is False
    assert mod["has_shared_mutable_state"] is False

    kinds = {m["kind"] for m in mod["markers"]}
    assert {"async_def", "await", "task_spawn"}.issubset(kinds)
    assert kinds.issubset(set(MARKER_KINDS))

    assert result["module_summaries"]["atl.async_io"]["has_async"] is True
    assert result["module_summaries"]["atl.async_io"]["marker_count"] == len(mod["markers"])


def test_detects_threads_processes_locks_queues_and_shared_mutable_state() -> None:
    """Detect threading/process/lock/queue markers and global mutable readers/writers."""
    src = (
        "import multiprocessing\n"
        "import queue\n"
        "import threading\n"
        "\n"
        "_CACHE: dict[str, str] = {}\n"
        "_LOCK = threading.Lock()\n"
        "_JOBS = queue.Queue()\n"
        "\n"
        "def get_item(key: str) -> str | None:\n"
        "    with _LOCK:\n"
        "        return _CACHE.get(key)\n"
        "\n"
        "def set_item(key: str, val: str) -> None:\n"
        "    with _LOCK:\n"
        "        _CACHE[key] = val\n"
        "\n"
        "def start() -> None:\n"
        "    threading.Thread(target=get_item, args=('a',))\n"
        "    multiprocessing.Process(target=set_item, args=('a', 'b'))\n"
    )
    result = analyze_commit_concurrency([_mod("atl.worker", "src/atl/worker.py", src)])
    cmap = result["concurrency_map"]
    mod = cmap["by_module"]["mod:atl.worker"]

    assert mod["has_threads"] is True
    assert mod["has_processes"] is True
    assert mod["has_locks"] is True
    assert mod["has_shared_mutable_state"] is True

    marker_kinds = {m["kind"] for m in mod["markers"]}
    assert {"thread", "process", "lock", "queue", "global_mutable"}.issubset(marker_kinds)

    by_name = {s["name"]: s for s in mod["shared_states"]}
    cache = by_name["_CACHE"]
    assert cache["scope"] == "module_global"
    assert cache["path"] == "src/atl/worker.py"
    assert any(r["fn"] == "get_item" for r in cache["readers"])
    assert any(w["fn"] == "set_item" for w in cache["writers"])
    assert "threading.Lock" in cache["nearby_sync"]

    assert cmap["summary"] == {
        "async_modules": 0,
        "thread_modules": 1,
        "process_modules": 1,
        "lock_modules": 1,
        "shared_mutable_modules": 1,
        "total_markers": len(mod["markers"]),
        "total_shared_states": len(mod["shared_states"]),
    }


def test_detects_class_mutable_state_with_readers_and_writers() -> None:
    """Detect class-level mutable container attributes with method readers/writers."""
    src = (
        "class Registry:\n"
        "    items: list[str] = []\n"
        "\n"
        "    def add(self, item: str) -> None:\n"
        "        self.items.append(item)\n"
        "\n"
        "    def count(self) -> int:\n"
        "        return len(self.items)\n"
    )
    result = analyze_commit_concurrency([_mod("atl.reg", "src/atl/reg.py", src)])
    mod = result["concurrency_map"]["by_module"]["mod:atl.reg"]

    assert mod["has_shared_mutable_state"] is True
    assert any(m["kind"] == "class_mutable" for m in mod["markers"])
    by_name = {s["name"]: s for s in mod["shared_states"]}
    state = by_name["Registry.items"]
    assert state["scope"] == "class_attr"
    assert any(w["fn"] == "Registry.add" for w in state["writers"])
    assert any(r["fn"] == "Registry.count" for r in state["readers"])


def test_concurrency_analysis_handles_pure_invalid_and_is_deterministic() -> None:
    """Skip non-concurrent/invalid modules from by_module and emit deterministic output."""
    mods = [
        _mod("atl.pure", "src/atl/pure.py", "def add(a: int, b: int) -> int:\n    return a + b\n"),
        _mod("atl.bad", "src/atl/bad.py", "def broken(:\n    pass\n"),
        _mod("atl.none", "src/atl/none.py", None),
        _mod("atl.t", "src/atl/t.py", "from threading import RLock\nL = RLock()\n"),
    ]
    first = analyze_commit_concurrency(mods)
    second = analyze_commit_concurrency(list(reversed(mods)))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert "mod:atl.pure" not in first["concurrency_map"]["by_module"]
    assert "mod:atl.t" in first["concurrency_map"]["by_module"]
    assert first["module_summaries"]["atl.pure"] == {
        "has_async": False,
        "has_threads": False,
        "has_processes": False,
        "has_locks": False,
        "has_shared_mutable_state": False,
        "marker_count": 0,
        "shared_state_count": 0,
    }


def test_concurrency_analysis_scope_counts_and_natural_level() -> None:
    """Emit analysis_scope counting all parsed modules including marker-free ones."""
    pure_src = "class Calc:\n    def add(self, a: int, b: int) -> int:\n        return a + b\n"
    lock_src = "from threading import Lock\nGUARD = Lock()\n\nasync def run() -> None:\n    pass\n"
    result = analyze_commit_concurrency(
        [
            _mod("atl.pure", "src/atl/pure.py", pure_src),
            _mod("atl.lock", "src/atl/lock.py", lock_src),
            _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
            _mod("atl.none", "src/atl/none.py", None),
        ]
    )

    scope = result["concurrency_map"]["analysis_scope"]
    assert scope["natural_level"] == "Z1/Z3 (functions, locks, threads & shared state)"
    assert scope["analyzed_modules"] == 2
    assert scope["total_modules"] == 4
    assert scope["analyzed_classes"] == 1
    assert scope["analyzed_functions"] == 2
    assert isinstance(scope["markers_searched"], list)
    assert "lock" in scope["markers_searched"]
