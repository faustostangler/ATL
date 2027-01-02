"""Unit tests for `atl.atlas_synthesis.domain.persistence_analyzer`."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.persistence_analyzer import (
    ASYMMETRY_STATES,
    PERSISTENCE_ROLES,
    SECURITY_NOTICE,
    analyze_commit_persistence,
    diff_persistence_maps,
)


def _mod(module_name: str, repo_path: str, source: str | None) -> dict[str, Any]:
    """Build a module input record for persistence analysis."""
    return {
        "module_name": module_name,
        "repo_path": repo_path,
        "source": source,
    }


def test_resolves_module_level_filename_constants_and_balances_rw() -> None:
    """Resolve known filename constants and classify balanced read/write store."""
    writer_src = (
        "from pathlib import Path\n"
        "import json\n"
        '_METADATA_FILE = "project.json"\n'
        '_PAYLOAD_FILE = "atlas_data.json"\n'
        '_STATE_FILE = ".atlas_state.json"\n'
        '_OFFLINE_HTML_FILE = "atlas.html"\n'
        '_REGISTRY_FILE = "registry.json"\n'
        '_WORKSPACE_INDEX_FILE = "workspace_index.json"\n'
        "\n"
        "def write_meta(root: Path) -> None:\n"
        "    (root / _METADATA_FILE).write_text(\n"
        '        json.dumps({"name": "demo", "schema_version": "1.1"})\n'
        "    )\n"
        '    (root / _OFFLINE_HTML_FILE).write_text("<html/>")\n'
    )
    reader_src = (
        "from pathlib import Path\n"
        "import json\n"
        '_METADATA_FILE = "project.json"\n'
        "\n"
        "def read_meta(root: Path) -> dict:\n"
        "    return json.loads((root / _METADATA_FILE).read_text())\n"
    )

    result = analyze_commit_persistence(
        [
            _mod("atl.writer", "src/atl/writer.py", writer_src),
            _mod("atl.reader", "src/atl/reader.py", reader_src),
        ]
    )
    pmap = result["persistence_map"]
    roles = result["module_roles"]

    assert pmap["security_notice"] == SECURITY_NOTICE
    assert "zero persisted user data" in pmap["security_notice"].lower()
    by_name = {s["name"]: s for s in pmap["stores"]}

    assert "project.json" in by_name
    proj = by_name["project.json"]
    assert proj["kind"] == "file"
    assert proj["format"] == "json"
    assert proj["asymmetry"] == "balanced"
    assert proj["schema_version"] == "1.1"
    assert "name" in proj["schema_fields"]
    assert len(proj["writers"]) == 1
    assert len(proj["readers"]) == 1
    assert proj["cache_invalidation_declared"] is None
    assert proj["cache_note"] == ""

    assert "atlas.html" in by_name
    html = by_name["atlas.html"]
    assert html["kind"] == "artifact"
    assert html["format"] == "html"
    assert html["asymmetry"] == "write_only"

    assert roles["atl.writer"] == "writer"
    assert roles["atl.reader"] == "reader"
    assert pmap["summary"]["total_stores"] == 2
    assert pmap["summary"]["write_only_count"] == 1
    assert pmap["summary"]["read_only_count"] == 0


def test_detects_open_json_dump_load_and_read_only_store() -> None:
    """Detect `open` context managers with `json.dump`/`json.load` and read-only store."""
    src = (
        "import json\n"
        "\n"
        "def save_reg(path_root):\n"
        '    with open("registry.json", "w") as fh:\n'
        '        json.dump({"entries": []}, fh)\n'
        "\n"
        "def load_idx():\n"
        '    with open("workspace_index.json", "r") as fh:\n'
        "        return json.load(fh)\n"
    )
    result = analyze_commit_persistence([_mod("atl.store", "src/atl/store.py", src)])
    pmap = result["persistence_map"]
    by_name = {s["name"]: s for s in pmap["stores"]}

    assert by_name["registry.json"]["asymmetry"] == "write_only"
    assert by_name["workspace_index.json"]["asymmetry"] == "read_only"
    assert result["module_roles"]["atl.store"] == "read_write"
    assert pmap["summary"]["read_only_count"] == 1
    assert pmap["summary"]["write_only_count"] == 1


def test_detects_sqlite_table_read_write_and_dynamic_sql() -> None:
    """Detect static SQLite table access and record dynamic SQL in unresolved_dynamic."""
    src = (
        "import sqlite3\n"
        "\n"
        "def init_db(conn: sqlite3.Connection) -> None:\n"
        '    conn.execute("CREATE TABLE users (id INTEGER, email TEXT)")\n'
        '    conn.execute("INSERT INTO users (id, email) VALUES (?, ?)", (1, "a@b"))\n'
        "\n"
        "def get_users(conn: sqlite3.Connection) -> list:\n"
        '    return conn.execute("SELECT id, email FROM users").fetchall()\n'
        "\n"
        "def run_dyn(conn: sqlite3.Connection, table: str) -> list:\n"
        '    return conn.execute(f"SELECT * FROM {table}").fetchall()\n'
    )
    result = analyze_commit_persistence([_mod("atl.db", "src/atl/db.py", src)])
    pmap = result["persistence_map"]
    by_name = {s["name"]: s for s in pmap["stores"]}

    assert "users" in by_name
    users = by_name["users"]
    assert users["kind"] == "table"
    assert users["format"] == "sqlite"
    assert users["asymmetry"] == "balanced"
    assert "id" in users["schema_fields"]
    assert "email" in users["schema_fields"]
    assert pmap["summary"]["unresolved_dynamic_count"] == 1
    assert pmap["unresolved_dynamic"][0]["module"] == "atl.db"


def test_detects_cache_with_and_without_invalidation() -> None:
    """Report factual cache invalidation declaration status for cache stores."""
    src_no_inv = (
        "session_cache: dict[str, str] = {}\n"
        "\n"
        "def put(k: str, v: str) -> None:\n"
        "    session_cache[k] = v\n"
    )
    src_with_inv = (
        "token_cache: dict[str, str] = {}\n"
        "\n"
        "def set_item(k: str, v: str) -> None:\n"
        "    token_cache[k] = v\n"
        "\n"
        "def get_item(k: str) -> str | None:\n"
        "    return token_cache.get(k)\n"
        "\n"
        "def clear_cache() -> None:\n"
        "    token_cache.clear()\n"
    )
    result = analyze_commit_persistence(
        [
            _mod("atl.no_inv", "src/atl/no_inv.py", src_no_inv),
            _mod("atl.with_inv", "src/atl/with_inv.py", src_with_inv),
        ]
    )
    pmap = result["persistence_map"]
    by_name = {s["name"]: s for s in pmap["stores"]}

    sc = by_name["session_cache"]
    assert sc["kind"] == "cache"
    assert sc["asymmetry"] == "write_only"
    assert sc["cache_invalidation_declared"] is False
    assert sc["cache_note"]

    tc = by_name["token_cache"]
    assert tc["kind"] == "cache"
    assert tc["asymmetry"] == "balanced"
    assert tc["cache_invalidation_declared"] is True
    assert pmap["summary"]["cache_without_invalidation_count"] == 1


def test_detects_schema_mismatch_and_diffs_snapshots() -> None:
    """Detect schema_mismatch between writer/reader and compute schema_diffs vs parent."""
    v1_writer = (
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class OrderV1:\n"
        "    order_id: str\n"
        "    total: int\n"
        "\n"
        "def write(root):\n"
        '    (root / "orders.json").write_text(OrderV1)\n'
    )
    v1_reader = (
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class OrderLegacy:\n"
        "    order_id: str\n"
        "\n"
        "def read(root):\n"
        '    return (root / "orders.json").read_text(), OrderLegacy\n'
    )
    v2_writer = (
        "from dataclasses import dataclass\n"
        "@dataclass\n"
        "class OrderV2:\n"
        "    order_id: str\n"
        "    currency: str\n"
        "\n"
        "def write(root):\n"
        '    (root / "orders.json").write_text(OrderV2)\n'
    )

    res1 = analyze_commit_persistence(
        [
            _mod("atl.w", "src/atl/w.py", v1_writer),
            _mod("atl.r", "src/atl/r.py", v1_reader),
        ]
    )
    res2 = analyze_commit_persistence([_mod("atl.w", "src/atl/w.py", v2_writer)])
    orders1 = res1["persistence_map"]["stores"][0]
    assert orders1["asymmetry"] in ASYMMETRY_STATES
    assert orders1["asymmetry"] == "schema_mismatch"
    assert res1["persistence_map"]["summary"]["schema_mismatch_count"] == 1

    diffs = diff_persistence_maps(res1["persistence_map"], res2["persistence_map"])
    assert len(diffs) == 1
    assert diffs[0]["store_name"] == "orders.json"
    assert "currency" in diffs[0]["added_fields"]
    assert "total" in diffs[0]["removed_fields"]


def test_empty_and_unparseable_sources_are_safe_and_deterministic() -> None:
    """Return deterministic empty maps for empty or unparseable source inputs."""
    result = analyze_commit_persistence(
        [
            _mod("atl.empty", "src/atl/empty.py", ""),
            _mod("atl.none", "src/atl/none.py", None),
            _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
        ]
    )
    pmap = result["persistence_map"]
    assert pmap["stores"] == []
    assert pmap["unresolved_dynamic"] == []
    assert pmap["schema_diffs"] == []
    assert pmap["security_notice"] == SECURITY_NOTICE
    assert pmap["summary"] == {
        "total_stores": 0,
        "balanced_count": 0,
        "write_only_count": 0,
        "read_only_count": 0,
        "declared_only_count": 0,
        "schema_mismatch_count": 0,
        "cache_without_invalidation_count": 0,
        "unresolved_dynamic_count": 0,
    }
    for role in result["module_roles"].values():
        assert role in PERSISTENCE_ROLES
        assert role == "none"

    again = analyze_commit_persistence(
        [
            _mod("atl.empty", "src/atl/empty.py", ""),
            _mod("atl.none", "src/atl/none.py", None),
            _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
        ]
    )
    assert json.dumps(result, sort_keys=True) == json.dumps(again, sort_keys=True)


def test_persistence_analysis_scope_counts_and_natural_level() -> None:
    """Emit analysis_scope with natural level, denominators, and searched markers."""
    valid_src = (
        "class Repo:\n"
        "    def save(self, path):\n"
        '        path.write_text("ok")\n'
        "    def load(self, path):\n"
        "        return path.read_text()\n"
    )
    result = analyze_commit_persistence(
        [
            _mod("atl.repo", "src/atl/repo.py", valid_src),
            _mod("atl.empty", "src/atl/empty.py", ""),
            _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
        ]
    )

    scope = result["persistence_map"]["analysis_scope"]
    assert scope["natural_level"] == "Z1/Z3 (stores & read/write modules)"
    assert scope["analyzed_modules"] == 1
    assert scope["total_modules"] == 3
    assert scope["analyzed_classes"] == 1
    assert scope["analyzed_functions"] == 2
    assert isinstance(scope["markers_searched"], list)
    assert len(scope["markers_searched"]) > 0


def test_rejects_bare_immutable_cache_constants_zero_stores() -> None:
    """Reject immutable literals and unused plain mappings as persistence stores."""
    src = (
        'STATE_CACHE_FILENAME = "state_cache.json"\n'
        '_CACHE_HAS_INV_NOTE = "No TTL, clear, invalidate..."\n'
        '_CACHE_INVALIDATION_HINTS = ("clear", "pop")\n'
        'CACHE_TAGS = frozenset({"a", "b"})\n'
        'CACHE_NAMES = ["alpha", "beta"]\n'
        'CACHE_SET_LITERAL = {"one", "two"}\n'
        'CACHE_SET_CALL = set(["x", "y"])\n'
        "CACHE_LIMIT = 128\n"
        "CACHE_ENABLED = True\n"
        "CACHE_DEFAULT = None\n"
        "idle_cache = {}\n"
    )
    result = analyze_commit_persistence([_mod("atl.consts", "src/atl/consts.py", src)])
    pmap = result["persistence_map"]

    assert pmap["stores"] == []
    assert pmap["summary"]["total_stores"] == 0
    assert pmap["summary"]["balanced_count"] == 0
    assert pmap["summary"]["write_only_count"] == 0
    assert pmap["summary"]["read_only_count"] == 0
    assert pmap["summary"]["declared_only_count"] == 0
    assert pmap["summary"]["total_stores"] == len(pmap["stores"])


def test_clear_only_plain_dict_without_rw_is_not_a_store() -> None:
    """Do not emit a store for a plain dict that has only clear() and zero R/W sites."""
    src = "unused_cache: dict[str, str] = {}\n\ndef reset() -> None:\n    unused_cache.clear()\n"
    result = analyze_commit_persistence([_mod("atl.idle", "src/atl/idle.py", src)])
    pmap = result["persistence_map"]

    assert pmap["stores"] == []
    assert pmap["summary"]["total_stores"] == 0


def test_accepts_mutable_cache_with_rw_and_explicit_cache_constructors() -> None:
    """Accept R/W-backed mutable mappings, explicit cache constructors, and decorators."""
    src = (
        "from collections import OrderedDict, defaultdict\n"
        "from functools import cache, lru_cache\n"
        "\n"
        "item_cache = {}\n"
        "ordered_cache = OrderedDict()\n"
        "default_cache = defaultdict(list)\n"
        "dict_cache = dict()\n"
        "ttl_cache = TTLCache(maxsize=64, ttl=30)\n"
        "lru_store = LRUCache(maxsize=128)\n"
        "lfu_store = LFUCache(maxsize=32)\n"
        "ext_cache = Cache()\n"
        "\n"
        "def write_and_read(k: str, v: str) -> str:\n"
        "    item_cache[k] = v\n"
        "    ordered_cache[k] = v\n"
        "    default_cache[k] = v\n"
        "    dict_cache[k] = v\n"
        "    return item_cache[k]\n"
        "\n"
        "@lru_cache(maxsize=64)\n"
        "def compute_bounded(x: int) -> int:\n"
        "    return x * 2\n"
        "\n"
        "@cache\n"
        "def compute_unbounded(x: int) -> int:\n"
        "    return x + 1\n"
    )
    result = analyze_commit_persistence([_mod("atl.caches", "src/atl/caches.py", src)])
    pmap = result["persistence_map"]
    stores = pmap["stores"]
    by_name = {s["name"]: s for s in stores}
    summary = pmap["summary"]

    assert by_name["item_cache"]["kind"] == "cache"
    assert by_name["item_cache"]["asymmetry"] == "balanced"
    assert by_name["ordered_cache"]["asymmetry"] == "write_only"
    assert by_name["default_cache"]["asymmetry"] == "write_only"
    assert by_name["dict_cache"]["asymmetry"] == "write_only"

    for name in ("ttl_cache", "lru_store", "lfu_store", "ext_cache", "compute_bounded"):
        assert by_name[name]["kind"] == "cache"
        assert by_name[name]["asymmetry"] == "declared_only"
        assert by_name[name]["asymmetry"] in ASYMMETRY_STATES

    assert by_name["compute_bounded"]["cache_invalidation_declared"] is True
    assert by_name["compute_unbounded"]["asymmetry"] == "declared_only"
    assert by_name["compute_unbounded"]["cache_invalidation_declared"] is False

    assert summary["total_stores"] == len(stores)
    assert summary["total_stores"] == 10
    assert summary["balanced_count"] == 1
    assert summary["write_only_count"] == 3
    assert summary["read_only_count"] == 0
    assert summary["declared_only_count"] == 6
    assert (
        summary["balanced_count"]
        + summary["write_only_count"]
        + summary["read_only_count"]
        + summary["declared_only_count"]
        + summary["schema_mismatch_count"]
        == summary["total_stores"]
    )
