"""Unit tests for `atl.atlas_synthesis.domain.errors_analyzer`."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.errors_analyzer import (
    CATCH_BEHAVIORS,
    ERRORS_CAVEAT,
    analyze_commit_errors,
)


def _mod(module_name: str, repo_path: str, source: str | None) -> dict[str, Any]:
    """Build a module input record for errors analysis."""
    return {
        "module_name": module_name,
        "repo_path": repo_path,
        "source": source,
    }


def test_extracts_ast_raises_docstring_raises_and_exception_hierarchy() -> None:
    """Distinguish AST raises from docstring Raises and build exception hierarchy."""
    src = (
        "class AppError(Exception):\n"
        "    pass\n"
        "\n"
        "class NotFoundError(AppError):\n"
        "    pass\n"
        "\n"
        "def load_user(user_id: str) -> str:\n"
        '    """Load a user record.\n'
        "\n"
        "    Raises:\n"
        "        PermissionError: When caller lacks read scope.\n"
        '    """\n'
        "    if not user_id:\n"
        '        raise ValueError("empty user_id")\n'
        '    raise NotFoundError("missing")\n'
    )
    result = analyze_commit_errors([_mod("atl.users", "src/atl/users.py", src)])
    emap = result["errors_map"]

    assert emap["caveat"] == ERRORS_CAVEAT
    assert emap["caveat"] == (
        "Static flow shows structural possibilities only; external library exceptions "
        "without declared contracts remain unknown."
    )

    hierarchy = emap["exception_hierarchy"]
    assert len(hierarchy) == 2
    by_name = {item["name"]: item for item in hierarchy}
    assert by_name["AppError"] == {
        "name": "AppError",
        "bases": ["Exception"],
        "module": "atl.users",
        "path": "src/atl/users.py",
        "lineno": 1,
    }
    assert by_name["NotFoundError"]["bases"] == ["AppError"]

    fn = emap["by_function"]["fn:atl.users.load_user"]
    assert fn["module"] == "atl.users"
    assert fn["path"] == "src/atl/users.py"
    assert fn["lineno"] == 7
    assert [r["exc_type"] for r in fn["ast_raises"]] == ["ValueError", "NotFoundError"]
    assert fn["docstring_raises"] == [
        {
            "exc_type": "PermissionError",
            "description": "When caller lacks read scope.",
        }
    ]

    mod_sum = result["module_summaries"]["atl.users"]
    assert mod_sum == {
        "raises_count": 2,
        "catches_count": 0,
        "broad_catch_count": 0,
        "conversion_count": 0,
    }


def test_classifies_all_catch_behaviors_and_broad_catches() -> None:
    """Classify reraise, convert, swallow_return, swallow_pass, and handle factually."""
    src = (
        "def do_reraise() -> None:\n"
        "    try:\n"
        "        work()\n"
        "    except ValueError:\n"
        "        raise\n"
        "\n"
        "def do_convert() -> None:\n"
        "    try:\n"
        "        work()\n"
        "    except KeyError as exc:\n"
        '        raise RuntimeError("converted") from exc\n'
        "\n"
        "def do_swallow_return() -> object:\n"
        "    try:\n"
        "        return work()\n"
        "    except Exception:\n"
        "        return None\n"
        "\n"
        "def do_swallow_pass() -> None:\n"
        "    try:\n"
        "        work()\n"
        "    except:\n"
        "        pass\n"
        "\n"
        "def do_handle() -> None:\n"
        "    try:\n"
        "        work()\n"
        "    except BaseException as err:\n"
        "        record(err)\n"
    )
    result = analyze_commit_errors([_mod("atl.handlers", "src/atl/handlers.py", src)])
    emap = result["errors_map"]
    by_fn = emap["by_function"]

    c_reraise = by_fn["fn:atl.handlers.do_reraise"]["catches"][0]
    assert c_reraise["behavior"] == "reraise"
    assert c_reraise["is_broad"] is False
    assert c_reraise["converted_to"] == ""

    c_convert = by_fn["fn:atl.handlers.do_convert"]["catches"][0]
    assert c_convert["behavior"] == "convert"
    assert c_convert["converted_to"] == "RuntimeError"
    assert c_convert["is_broad"] is False

    c_ret = by_fn["fn:atl.handlers.do_swallow_return"]["catches"][0]
    assert c_ret["behavior"] == "swallow_return"
    assert c_ret["is_broad"] is True
    assert c_ret["exc_types"] == ["Exception"]

    c_pass = by_fn["fn:atl.handlers.do_swallow_pass"]["catches"][0]
    assert c_pass["behavior"] == "swallow_pass"
    assert c_pass["is_broad"] is True
    assert c_pass["exc_types"] == ["<bare>"]

    c_handle = by_fn["fn:atl.handlers.do_handle"]["catches"][0]
    assert c_handle["behavior"] == "handle"
    assert c_handle["is_broad"] is True
    assert c_handle["exc_types"] == ["BaseException"]

    for fn_entry in by_fn.values():
        for catch in fn_entry["catches"]:
            assert catch["behavior"] in CATCH_BEHAVIORS
            assert catch["factual_summary"]
            assert "bug" not in catch["factual_summary"].lower()

    assert len(emap["broad_catches"]) == 3
    assert emap["summary"]["total_catches"] == 5
    assert emap["summary"]["broad_catch_count"] == 3
    assert emap["summary"]["conversion_count"] == 1
    assert result["module_summaries"]["atl.handlers"] == {
        "raises_count": 2,
        "catches_count": 5,
        "broad_catch_count": 3,
        "conversion_count": 1,
    }


def test_propagates_called_declared_raises_and_tracks_dynamic_raises() -> None:
    """Propagate declared raises from internal callees and flag dynamic raises."""
    src_a = (
        "class MissingError(Exception):\n"
        "    pass\n"
        "\n"
        "def fetch_row(key: str) -> str:\n"
        '    """Fetch a row.\n'
        "\n"
        "    Raises:\n"
        "        TimeoutError: On backend timeout.\n"
        '    """\n'
        "    if not key:\n"
        '        raise MissingError("missing")\n'
        "    return key\n"
    )
    src_b = (
        "def load(key: str) -> str:\n"
        "    return fetch_row(key)\n"
        "\n"
        "def raise_dynamic(factory) -> None:\n"
        "    raise factory()\n"
    )
    result = analyze_commit_errors(
        [
            _mod("atl.repo", "src/atl/repo.py", src_a),
            _mod("atl.svc", "src/atl/svc.py", src_b),
        ]
    )
    emap = result["errors_map"]

    load_fn = emap["by_function"]["fn:atl.svc.load"]
    assert {"callee": "fetch_row", "exc_type": "MissingError"} in load_fn["called_declared_raises"]
    assert {"callee": "fetch_row", "exc_type": "TimeoutError"} in load_fn["called_declared_raises"]

    assert len(emap["unresolved_external"]) == 1
    unres = emap["unresolved_external"][0]
    assert unres["fn_id"] == "fn:atl.svc.raise_dynamic"
    assert unres["path"] == "src/atl/svc.py"
    assert "factory()" in unres["expression"]
    assert unres["reason"]
    assert emap["summary"]["unresolved_external_count"] == 1


def test_errors_analysis_is_deterministic_and_handles_invalid_source() -> None:
    """Return byte-identical payloads and skip unparseable/None source safely."""
    mods = [
        _mod("atl.bad", "src/atl/bad.py", "def broken(:\n    pass\n"),
        _mod("atl.empty", "src/atl/empty.py", None),
        _mod("atl.ok", "src/atl/ok.py", 'def boom() -> None:\n    raise RuntimeError("x")\n'),
    ]
    first = analyze_commit_errors(mods)
    second = analyze_commit_errors(list(reversed(mods)))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert first["module_summaries"]["atl.bad"] == {
        "raises_count": 0,
        "catches_count": 0,
        "broad_catch_count": 0,
        "conversion_count": 0,
    }


def test_errors_analysis_scope_counts_and_natural_level() -> None:
    """Emit analysis_scope with Z3 natural level, denominators, and markers."""
    ok_src = (
        "class CustomError(Exception):\n"
        "    pass\n\n"
        "def run() -> None:\n"
        "    raise CustomError('boom')\n"
    )
    result = analyze_commit_errors(
        [
            _mod("atl.ok", "src/atl/ok.py", ok_src),
            _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
            _mod("atl.none", "src/atl/none.py", None),
        ]
    )

    scope = result["errors_map"]["analysis_scope"]
    assert scope["natural_level"] == "Z3 (functions, raises & handlers)"
    assert scope["analyzed_modules"] == 1
    assert scope["total_modules"] == 3
    assert scope["analyzed_classes"] == 1
    assert scope["analyzed_functions"] == 1
    assert isinstance(scope["markers_searched"], list)
    assert "raise" in scope["markers_searched"]
