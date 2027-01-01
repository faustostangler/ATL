"""Pure stdlib static delivery pipeline analyzer (N14).

Parses GitHub Actions workflow YAML files, ``pyproject.toml``, ``package.json``,
``Makefile``, and optional ``ci_results.json`` strictly as inert text data
with zero external YAML dependencies and zero subprocess/command execution.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

DELIVERY_RULES_VERSION = "1.0.0"

DELIVERY_STAGE_ORDER: tuple[str, ...] = (
    "setup",
    "install",
    "verify",
    "test",
    "build",
    "package",
    "publish",
)

DEFAULT_WORKFLOW_PATHS: tuple[str, ...] = (
    ".github/workflows/ci.yml",
    ".github/workflows/pages.yml",
    ".github/workflows/release.yml",
)

_DEFAULT_CAVEATS: tuple[str, ...] = (
    "ATL parses versioned workflows and manifests statically and never executes project commands.",
    "Workflow presence does not prove execution passed without a supplied result artifact.",
    "Absence of a stage in repository files does not prove absence in external services.",
    "CI secrets are referenced strictly by logical name; values are never collected.",
)

_ABSENT_RESULTS_REASON = (
    "No structured CI execution result artifact supplied (ci_results.json). "
    "Presence of workflow commands does not prove execution passed."
)

_SECRET_REF_RE = re.compile(r"\$\{\{\s*secrets\.([A-Za-z0-9_]+)\s*\}\}")
_MAKEFILE_TARGET_RE = re.compile(r"^([A-Za-z0-9_.-]+):(?!=)\s*(.*)$")
_UV_BUILD_RE = re.compile(r"\buv\s+build\b")
_ATL_REBUILD_OUT_RE = re.compile(r"\batl\s+rebuild\b[^\n]*?--out-dir\s+([^\s\"']+)")
_INLINE_KEY_VALUE_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:\s*(.*)$")
_BLOCK_SCALAR_INDICATORS = frozenset({"|", "|-", "|+", ">", ">-", ">+"})


def _strip_quotes(value: str) -> str:
    """Strip matching surrounding single or double quotes from a YAML scalar."""
    stripped = value.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ("'", '"'):
        return stripped[1:-1]
    return stripped


def _strip_inline_comment(value: str) -> str:
    """Remove unquoted trailing YAML comments starting with ``#``."""
    in_quote: str | None = None
    for idx, ch in enumerate(value):
        if ch in ("'", '"'):
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
        elif ch == "#" and in_quote is None and (idx == 0 or value[idx - 1].isspace()):
            return value[:idx].rstrip()
    return value.rstrip()


def _parse_inline_list(raw: str) -> list[str]:
    """Parse a flat YAML inline list such as ``[push, pull_request]``."""
    inner = raw.strip()
    if not (inner.startswith("[") and inner.endswith("]")):
        return [_strip_quotes(inner)] if inner else []
    body = inner[1:-1].strip()
    if not body:
        return []
    return [_strip_quotes(item) for item in body.split(",") if _strip_quotes(item)]


def _count_indent(line: str) -> int:
    """Return the number of leading space characters in a line."""
    return len(line) - len(line.lstrip(" "))


def _read_block_scalar(lines: Sequence[str], start_idx: int, parent_indent: int) -> tuple[str, int]:
    """Collect a YAML literal (``|``) or folded (``>``) block scalar starting after its key."""
    block_lines: list[str] = []
    idx = start_idx
    min_indent: int | None = None

    # Advance through indented block lines and blank separators.
    while idx < len(lines):
        raw = lines[idx]
        stripped = raw.strip()
        if not stripped:
            block_lines.append("")
            idx += 1
            continue
        indent = _count_indent(raw)
        if indent <= parent_indent:
            break
        if min_indent is None or indent < min_indent:
            min_indent = indent
        block_lines.append(raw)
        idx += 1

    while block_lines and not block_lines[-1].strip():
        block_lines.pop()

    if min_indent is None:
        return "", idx

    dedented = [line[min_indent:] if line.strip() else "" for line in block_lines]
    return "\n".join(dedented), idx


def _classify_stage(name: str, uses: str | None, command: str | None) -> str:
    """Map a workflow step into one canonical delivery stage."""
    name_l = name.lower()
    uses_l = (uses or "").lower()
    cmd_l = (command or "").lower()
    combined = f"{name_l} {uses_l} {cmd_l}"

    # Match publication actions first so publish steps are never downgraded to build/package.
    if any(
        token in combined
        for token in (
            "pypi-publish",
            "deploy-pages",
            "twine upload",
            "npm publish",
            "cargo publish",
        )
    ) or re.search(r"\bpublish\b", name_l):
        return "publish"

    # Match packaging and artifact transfer actions.
    if any(
        token in combined
        for token in (
            "upload-artifact",
            "upload-pages-artifact",
            "download-artifact",
            "action-gh-release",
            "create github release",
            "package",
        )
    ):
        return "package"

    # Match test execution before generic build keywords (covers smoke tests).
    if any(
        token in combined
        for token in (
            "pytest",
            "unittest",
            "vitest",
            "jest",
            "cargo test",
            "go test",
            "smoke test",
            "run tests",
        )
    ) or re.search(r"\btest\b", name_l):
        return "test"

    # Match static verification, lint, type checking, and supply-chain audits.
    if any(
        token in combined
        for token in (
            "ruff",
            "mypy",
            "pyrefly",
            "lint-imports",
            "pip-audit",
            "eslint",
            "flake8",
            "verify",
            "lint",
            "type check",
            "audit",
            "format check",
        )
    ):
        return "verify"

    # Match dependency installation steps.
    if any(
        token in combined
        for token in (
            "uv sync",
            "pip install",
            "npm ci",
            "npm install",
            "pnpm install",
            "poetry install",
            "yarn install",
            "install locked",
            "install",
        )
    ):
        return "install"

    # Match build and compilation steps.
    if any(
        token in combined
        for token in (
            "uv build",
            "atl rebuild",
            "python -m build",
            "npm run build",
            "vite build",
            "cargo build",
            "go build",
            "prepare pages",
            "build",
        )
    ):
        return "build"

    # Default remaining environment bootstrap steps to setup.
    return "setup"


def _extract_artifacts_for_step(
    *,
    workflow_name: str,
    job_id: str,
    step_name: str,
    uses: str | None,
    command: str | None,
    with_values: Mapping[str, str],
    file_path: str,
    line: int,
) -> list[dict[str, Any]]:
    """Extract declared artifact definitions linked to their producing step."""
    artifacts: list[dict[str, Any]] = []
    uses_l = (uses or "").lower()

    # Extract artifacts declared by GitHub Actions upload/release actions.
    if "upload-artifact" in uses_l:
        artifacts.append(
            {
                "name": with_values.get("name") or "artifact",
                "path": with_values.get("path") or "",
                "producer_workflow": workflow_name,
                "producer_job": job_id,
                "producer_step": step_name,
                "file": file_path,
                "line": line,
            }
        )
    elif "upload-pages-artifact" in uses_l:
        artifacts.append(
            {
                "name": with_values.get("name") or "github-pages",
                "path": with_values.get("path") or "",
                "producer_workflow": workflow_name,
                "producer_job": job_id,
                "producer_step": step_name,
                "file": file_path,
                "line": line,
            }
        )
    elif "action-gh-release" in uses_l:
        artifacts.append(
            {
                "name": with_values.get("name") or "github-release",
                "path": with_values.get("files") or with_values.get("path") or "",
                "producer_workflow": workflow_name,
                "producer_job": job_id,
                "producer_step": step_name,
                "file": file_path,
                "line": line,
            }
        )

    # Extract artifacts implied by known static build commands.
    if command:
        if _UV_BUILD_RE.search(command):
            artifacts.append(
                {
                    "name": "dist",
                    "path": "dist/",
                    "producer_workflow": workflow_name,
                    "producer_job": job_id,
                    "producer_step": step_name,
                    "file": file_path,
                    "line": line,
                }
            )
        for match in _ATL_REBUILD_OUT_RE.finditer(command):
            raw_dir = match.group(1)
            normalized = raw_dir if raw_dir.endswith("/") else f"{raw_dir}/"
            artifacts.append(
                {
                    "name": raw_dir.rstrip("/") or raw_dir,
                    "path": normalized,
                    "producer_workflow": workflow_name,
                    "producer_job": job_id,
                    "producer_step": step_name,
                    "file": file_path,
                    "line": line,
                }
            )

    return artifacts


def _parse_workflow_yaml(
    file_path: str,
    text: str,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a GitHub Actions workflow YAML file using pure stdlib line scanning.

    Returns:
        Tuple of ``(workflow_dict, artifacts_list, secret_refs_list)``.
    """
    lines = text.splitlines()
    workflow_name = PurePosixPath(file_path).stem
    triggers: list[str] = []
    jobs: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    secret_refs: list[dict[str, Any]] = []

    top_section: str | None = None
    on_indent: int | None = None
    jobs_indent: int | None = None
    job_key_indent: int | None = None
    current_job: dict[str, Any] | None = None
    current_job_section: str | None = None
    current_job_section_indent: int | None = None
    current_step: dict[str, Any] | None = None
    current_step_indent: int | None = None
    current_step_with: dict[str, str] = {}
    in_step_with = False
    step_with_indent: int | None = None
    step_meta: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def _finalize_step() -> None:
        nonlocal current_step, current_step_with, in_step_with, step_with_indent
        if current_job is None or current_step is None:
            return
        step_name = str(current_step["name"])
        step_uses = current_step["uses"]
        step_cmd = current_step["command"]
        current_step["stage"] = _classify_stage(step_name, step_uses, step_cmd)
        current_job["steps"].append(current_step)
        step_meta.append((str(current_job["job_id"]), current_step, dict(current_step_with)))
        current_step = None
        current_step_with = {}
        in_step_with = False
        step_with_indent = None

    def _finalize_job() -> None:
        nonlocal current_job, current_job_section, current_job_section_indent
        _finalize_step()
        if current_job is not None:
            jobs.append(current_job)
        current_job = None
        current_job_section = None
        current_job_section_indent = None

    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        line_no = idx + 1
        stripped = raw.strip()

        # Skip empty lines and full-line YAML comments while preserving line indices.
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue

        indent = _count_indent(raw)

        # Record logical CI secret references without ever reading or storing values.
        for secret_match in _SECRET_REF_RE.finditer(raw):
            secret_refs.append(
                {
                    "secret_name": secret_match.group(1),
                    "workflow": workflow_name,
                    "job_id": str(current_job["job_id"]) if current_job is not None else "",
                    "step": str(current_step["name"]) if current_step is not None else "",
                    "file": file_path,
                    "line": line_no,
                }
            )

        # Handle top-level workflow keys at indentation 0.
        if indent == 0:
            _finalize_job()
            in_step_with = False
            step_with_indent = None
            key_match = _INLINE_KEY_VALUE_RE.match(stripped)
            if key_match is None:
                top_section = None
                idx += 1
                continue
            key = key_match.group(1)
            val = _strip_inline_comment(key_match.group(2)).strip()
            if key == "name" and val:
                workflow_name = _strip_quotes(val)
                top_section = None
            elif key == "on":
                top_section = "on"
                on_indent = 0
                if val:
                    triggers.extend(_parse_inline_list(val))
            elif key == "jobs":
                top_section = "jobs"
                jobs_indent = 0
            else:
                top_section = key
            idx += 1
            continue

        # Parse workflow trigger names under `on:`.
        if top_section == "on":
            if on_indent is not None and on_indent < indent <= 2:
                if stripped.startswith("- "):
                    trig = _strip_quotes(_strip_inline_comment(stripped[2:]))
                    if trig and trig not in triggers:
                        triggers.append(trig)
                else:
                    # Only treat first child indentation level under `on:` as trigger event names.
                    trig_match = _INLINE_KEY_VALUE_RE.match(stripped)
                    if trig_match is not None:
                        trig = trig_match.group(1)
                        if trig and trig not in triggers:
                            triggers.append(trig)
            idx += 1
            continue

        if top_section != "jobs":
            idx += 1
            continue

        # Detect each job id directly nested under `jobs:`.
        if job_key_indent is None and jobs_indent is not None and indent > jobs_indent:
            job_key_indent = indent

        if job_key_indent is not None and indent == job_key_indent:
            _finalize_job()
            j_match = _INLINE_KEY_VALUE_RE.match(stripped)
            if j_match is not None:
                current_job = {
                    "job_id": j_match.group(1),
                    "runs_on": None,
                    "needs": [],
                    "environment": None,
                    "file": file_path,
                    "line": line_no,
                    "steps": [],
                }
            idx += 1
            continue

        if current_job is None:
            idx += 1
            continue

        # Close active step `with:` block when indentation drops back to step/job level.
        if in_step_with and step_with_indent is not None and indent <= step_with_indent:
            in_step_with = False
            step_with_indent = None

        # Close active job subsection when indentation returns to job attribute level.
        if (
            current_job_section is not None
            and current_job_section_indent is not None
            and indent <= current_job_section_indent
            and not (
                current_job_section == "steps"
                and indent == current_job_section_indent
                and stripped.startswith("- ")
            )
        ):
            if current_job_section == "steps":
                _finalize_step()
            current_job_section = None
            current_job_section_indent = None

        # Parse entries inside a job's `steps:` sequence.
        if current_job_section == "steps":
            if stripped.startswith("- ") and (
                current_step_indent is None or indent <= current_step_indent
            ):
                _finalize_step()
                current_step_indent = indent
                current_step = {
                    "name": "",
                    "stage": "setup",
                    "uses": None,
                    "command": None,
                    "file": file_path,
                    "line": line_no,
                }
                rest = stripped[2:].strip()
                item_match = _INLINE_KEY_VALUE_RE.match(rest)
                if item_match is not None:
                    s_key = item_match.group(1)
                    s_val = _strip_inline_comment(item_match.group(2)).strip()
                    if s_key == "name":
                        current_step["name"] = _strip_quotes(s_val)
                    elif s_key == "uses":
                        current_step["uses"] = _strip_quotes(s_val)
                    elif s_key == "run":
                        if s_val in _BLOCK_SCALAR_INDICATORS:
                            block, next_idx = _read_block_scalar(lines, idx + 1, indent)
                            current_step["command"] = block or None
                            current_step["line"] = line_no
                            idx = next_idx
                            continue
                        current_step["command"] = _strip_quotes(s_val) or None
                        current_step["line"] = line_no
                idx += 1
                continue

            if current_step is not None:
                if in_step_with:
                    w_match = _INLINE_KEY_VALUE_RE.match(stripped)
                    if w_match is not None:
                        w_key = w_match.group(1)
                        w_val = _strip_quotes(_strip_inline_comment(w_match.group(2)))
                        current_step_with[w_key] = w_val
                    idx += 1
                    continue

                s_match = _INLINE_KEY_VALUE_RE.match(stripped)
                if s_match is not None:
                    s_key = s_match.group(1)
                    s_val = _strip_inline_comment(s_match.group(2)).strip()
                    if s_key == "name":
                        current_step["name"] = _strip_quotes(s_val)
                    elif s_key == "uses":
                        current_step["uses"] = _strip_quotes(s_val)
                    elif s_key == "run":
                        if s_val in _BLOCK_SCALAR_INDICATORS:
                            block, next_idx = _read_block_scalar(lines, idx + 1, indent)
                            current_step["command"] = block or None
                            current_step["line"] = line_no
                            idx = next_idx
                            continue
                        current_step["command"] = _strip_quotes(s_val) or None
                        current_step["line"] = line_no
                    elif s_key == "with":
                        in_step_with = True
                        step_with_indent = indent
            idx += 1
            continue

        # Parse multiline `needs:` list entries.
        if current_job_section == "needs" and stripped.startswith("- "):
            dep = _strip_quotes(_strip_inline_comment(stripped[2:]))
            if dep:
                current_job["needs"].append(dep)
            idx += 1
            continue

        # Parse nested `environment:` mapping for `name:`.
        if current_job_section == "environment":
            env_match = _INLINE_KEY_VALUE_RE.match(stripped)
            if env_match is not None and env_match.group(1) == "name":
                env_val = _strip_quotes(_strip_inline_comment(env_match.group(2)))
                if env_val:
                    current_job["environment"] = env_val
            idx += 1
            continue

        # Parse direct job attributes (`runs-on`, `needs`, `environment`, `steps`).
        attr_match = _INLINE_KEY_VALUE_RE.match(stripped)
        if attr_match is not None:
            attr = attr_match.group(1)
            val = _strip_inline_comment(attr_match.group(2)).strip()
            if attr == "runs-on" and val:
                current_job["runs_on"] = _strip_quotes(val)
            elif attr == "needs":
                if val:
                    current_job["needs"].extend(_parse_inline_list(val))
                else:
                    current_job_section = "needs"
                    current_job_section_indent = indent
            elif attr == "environment":
                if val:
                    current_job["environment"] = _strip_quotes(val)
                else:
                    current_job_section = "environment"
                    current_job_section_indent = indent
            elif attr == "steps":
                current_job_section = "steps"
                current_job_section_indent = indent
                current_step_indent = None

        idx += 1

    _finalize_job()

    # Backfill final workflow name on secret refs if `name:` appeared after a line.
    for ref in secret_refs:
        ref["workflow"] = workflow_name

    # Extract declared artifacts linked to their producing workflow, job, and step.
    for job_id, step_dict, with_vals in step_meta:
        artifacts.extend(
            _extract_artifacts_for_step(
                workflow_name=workflow_name,
                job_id=job_id,
                step_name=str(step_dict["name"]),
                uses=step_dict["uses"],
                command=step_dict["command"],
                with_values=with_vals,
                file_path=file_path,
                line=int(step_dict["line"]),
            )
        )

    workflow_dict: dict[str, Any] = {
        "name": workflow_name,
        "file": file_path,
        "triggers": triggers,
        "jobs": jobs,
    }
    return workflow_dict, artifacts, secret_refs


def _find_line_number(lines: Sequence[str], key: str, *, section_header: str | None = None) -> int:
    """Find a 1-based line number for a key, optionally scoped inside a TOML section."""
    in_section = section_header is None
    key_pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    json_pattern = re.compile(rf'^\s*"{re.escape(key)}"\s*:')

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if section_header is not None and stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped == f"[{section_header}]"
            continue
        if not in_section:
            continue
        if key_pattern.match(line) or json_pattern.match(line):
            return idx + 1
    return 1


def _extract_pyproject_targets(pyproject_text: str | None) -> list[dict[str, Any]]:
    """Extract scripts, build backend, test config, and lint config from ``pyproject.toml``."""
    if not pyproject_text:
        return []
    try:
        data = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError:
        return []

    lines = pyproject_text.splitlines()
    targets: list[dict[str, Any]] = []

    # Extract console script entry points under [project.scripts].
    scripts = data.get("project", {}).get("scripts")
    if isinstance(scripts, dict):
        for name, value in scripts.items():
            targets.append(
                {
                    "source": "pyproject.toml",
                    "kind": "script",
                    "name": str(name),
                    "value": str(value),
                    "file": "pyproject.toml",
                    "line": _find_line_number(lines, str(name), section_header="project.scripts"),
                }
            )

    # Extract build backend under [build-system].
    build_backend = data.get("build-system", {}).get("build-backend")
    if isinstance(build_backend, str) and build_backend:
        targets.append(
            {
                "source": "pyproject.toml",
                "kind": "build_backend",
                "name": "build-backend",
                "value": build_backend,
                "file": "pyproject.toml",
                "line": _find_line_number(lines, "build-backend", section_header="build-system"),
            }
        )

    # Extract test configuration keys under [tool.pytest.ini_options].
    tool_section = data.get("tool", {})
    if isinstance(tool_section, dict):
        pytest_opts = tool_section.get("pytest", {}).get("ini_options")
        if isinstance(pytest_opts, dict):
            for key in ("testpaths", "addopts", "pythonpath"):
                if key in pytest_opts:
                    targets.append(
                        {
                            "source": "pyproject.toml",
                            "kind": "test_config",
                            "name": f"pytest.{key}",
                            "value": str(pytest_opts[key]),
                            "file": "pyproject.toml",
                            "line": _find_line_number(
                                lines,
                                key,
                                section_header="tool.pytest.ini_options",
                            ),
                        }
                    )

        # Extract concise lint, type-check, and boundary settings.
        lint_specs: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
            (("ruff",), "tool.ruff", ("target-version", "line-length")),
            (("ruff", "lint"), "tool.ruff.lint", ("select",)),
            (("mypy",), "tool.mypy", ("strict", "python_version")),
            (("pyrefly",), "tool.pyrefly", ("python-version",)),
            (("importlinter",), "tool.importlinter", ("root_package",)),
        )
        for path_parts, header, keys in lint_specs:
            cursor: Any = tool_section
            for part in path_parts:
                cursor = cursor.get(part) if isinstance(cursor, dict) else None
            if not isinstance(cursor, dict):
                continue
            for key in keys:
                if key in cursor:
                    targets.append(
                        {
                            "source": "pyproject.toml",
                            "kind": "lint_config",
                            "name": f"{'.'.join(path_parts)}.{key}",
                            "value": str(cursor[key]),
                            "file": "pyproject.toml",
                            "line": _find_line_number(lines, key, section_header=header),
                        }
                    )

    return targets


def _extract_package_json_targets(package_json_text: str | None) -> list[dict[str, Any]]:
    """Extract ``scripts`` entries from ``package.json``."""
    if not package_json_text:
        return []
    try:
        data = json.loads(package_json_text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    scripts = data.get("scripts")
    if not isinstance(scripts, dict):
        return []

    lines = package_json_text.splitlines()
    return [
        {
            "source": "package.json",
            "kind": "script",
            "name": str(name),
            "value": str(value),
            "file": "package.json",
            "line": _find_line_number(lines, str(name)),
        }
        for name, value in scripts.items()
    ]


def _extract_makefile_targets(makefile_text: str | None) -> list[dict[str, Any]]:
    """Extract non-special targets from a ``Makefile`` without executing commands."""
    if not makefile_text:
        return []

    targets: list[dict[str, Any]] = []
    for idx, line in enumerate(makefile_text.splitlines(), start=1):
        if line.startswith(("\t", " ", "#")):
            continue
        match = _MAKEFILE_TARGET_RE.match(line)
        if match is None:
            continue
        target_name = match.group(1)
        if target_name.startswith("."):
            continue
        targets.append(
            {
                "source": "Makefile",
                "kind": "makefile_target",
                "name": target_name,
                "value": match.group(2).strip(),
                "file": "Makefile",
                "line": idx,
            }
        )
    return targets


def _parse_ci_results(ci_results_text: str | None) -> dict[str, Any]:
    """Parse optional structured ``ci_results.json`` execution artifact."""
    if ci_results_text is None or not ci_results_text.strip():
        return {
            "available": False,
            "source": None,
            "commit_sha": None,
            "collected_at": None,
            "reason": _ABSENT_RESULTS_REASON,
            "runs": [],
        }

    try:
        parsed = json.loads(ci_results_text)
    except json.JSONDecodeError as exc:
        return {
            "available": False,
            "source": "ci_results.json",
            "commit_sha": None,
            "collected_at": None,
            "reason": f"Malformed ci_results.json artifact ({exc.msg}).",
            "runs": [],
        }

    if not isinstance(parsed, dict):
        return {
            "available": False,
            "source": "ci_results.json",
            "commit_sha": None,
            "collected_at": None,
            "reason": "Malformed ci_results.json artifact (root JSON value must be an object).",
            "runs": [],
        }

    raw_runs = parsed.get("runs")
    runs = (
        [item for item in raw_runs if isinstance(item, dict)] if isinstance(raw_runs, list) else []
    )
    source = parsed.get("source")
    commit_sha = parsed.get("commit_sha")
    collected_at = parsed.get("collected_at")
    return {
        "available": True,
        "source": str(source) if source is not None else "ci_results.json",
        "commit_sha": str(commit_sha) if commit_sha is not None else None,
        "collected_at": str(collected_at) if collected_at is not None else None,
        "reason": None,
        "runs": runs,
    }


def analyze_commit_delivery(
    *,
    workflow_files: Mapping[str, str | None],
    pyproject_text: str | None = None,
    package_json_text: str | None = None,
    makefile_text: str | None = None,
    ci_results_text: str | None = None,
) -> dict[str, Any]:
    """Build the versioned ``commit["delivery_map"]`` payload for a commit snapshot.

    Args:
        workflow_files: Mapping of repo-relative workflow path to file content or ``None``.
        pyproject_text: Raw ``pyproject.toml`` text if present.
        package_json_text: Raw ``package.json`` text if present.
        makefile_text: Raw ``Makefile`` text if present.
        ci_results_text: Raw optional ``ci_results.json`` text if present.

    Returns:
        Deterministic JSON-serializable ``delivery_map`` payload dictionary.
    """
    workflows: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    secret_refs: list[dict[str, Any]] = []
    steps_by_stage: dict[str, list[dict[str, Any]]] = {stage: [] for stage in DELIVERY_STAGE_ORDER}

    # Parse workflows in deterministic sorted path order.
    for path in sorted(workflow_files.keys()):
        raw_text = workflow_files[path]
        if raw_text is None or not raw_text.strip():
            continue
        wf_dict, wf_artifacts, wf_secrets = _parse_workflow_yaml(path, raw_text)
        workflows.append(wf_dict)
        artifacts.extend(wf_artifacts)
        secret_refs.extend(wf_secrets)
        for job in wf_dict["jobs"]:
            for step in job["steps"]:
                stage_key = str(step["stage"])
                steps_by_stage.setdefault(stage_key, []).append(
                    {
                        "workflow": wf_dict["name"],
                        "job_id": job["job_id"],
                        "name": step["name"],
                        "command": step["command"],
                        "uses": step["uses"],
                        "file": step["file"],
                        "line": step["line"],
                    }
                )

    stages_payload = [
        {"stage": stage, "steps": steps_by_stage.get(stage, [])} for stage in DELIVERY_STAGE_ORDER
    ]

    manifest_targets = [
        *_extract_pyproject_targets(pyproject_text),
        *_extract_package_json_targets(package_json_text),
        *_extract_makefile_targets(makefile_text),
    ]

    execution_results = _parse_ci_results(ci_results_text)

    job_count = sum(len(wf["jobs"]) for wf in workflows)
    step_count = sum(len(job["steps"]) for wf in workflows for job in wf["jobs"])
    command_count = sum(
        1 for wf in workflows for job in wf["jobs"] for step in job["steps"] if step["command"]
    )

    return {
        "rules_version": DELIVERY_RULES_VERSION,
        "stage_order": list(DELIVERY_STAGE_ORDER),
        "workflows": workflows,
        "stages": stages_payload,
        "artifacts": artifacts,
        "manifest_targets": manifest_targets,
        "ci_secret_refs": secret_refs,
        "execution_results": execution_results,
        "summary": {
            "workflow_count": len(workflows),
            "job_count": job_count,
            "step_count": step_count,
            "command_count": command_count,
            "artifact_count": len(artifacts),
            "secret_ref_count": len(secret_refs),
            "manifest_target_count": len(manifest_targets),
        },
        "caveats": list(_DEFAULT_CAVEATS),
    }


__all__: list[str] = [
    "DEFAULT_WORKFLOW_PATHS",
    "DELIVERY_RULES_VERSION",
    "DELIVERY_STAGE_ORDER",
    "analyze_commit_delivery",
]
