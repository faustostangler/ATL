"""Deterministic offline External Dependencies, Lockfiles, Licenses & SBOM analyzer (`N6`).

Responsibility:
    Parse git-tracked repository manifests and lockfiles (`pyproject.toml`,
    `uv.lock`, `package.json`, `package-lock.json`), vendored notices
    (`THIRD_PARTY_NOTICES.md`), optional CycloneDX/SPDX SBOM JSON artifacts, and
    optional structured vulnerability reports strictly as inert data. Computes
    cycle-safe BFS shortest transitive dependency paths, attributes internal
    module consumers via the auditable `IMPORT_TO_PACKAGE_TABLE`, preserves
    explicit honesty states (`"License missing"`, `"No vulnerability assessment"`),
    and diffs package versions across snapshots.

Key dependencies:
    Standard library only (`collections`, `collections.abc`, `dataclasses`,
    `json`, `re`, `sys`, `tomllib`, `typing`). Zero installer execution and zero
    network access.

Public exports:
    `IMPORT_TO_PACKAGE_TABLE`, `LICENSE_MISSING_LABEL`,
    `NO_VULN_ASSESSMENT_LABEL`, `NO_VULN_ASSESSMENT_REASON`,
    `analyze_external_dependencies`, `diff_external_dependencies`.

Import side effects:
    None.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

LICENSE_MISSING_LABEL: str = "License missing"
NO_VULN_ASSESSMENT_LABEL: str = "No vulnerability assessment"
NO_VULN_ASSESSMENT_REASON: str = (
    "No structured vulnerability artifact supplied; absence of warnings does not prove safety."
)

IMPORT_TO_PACKAGE_TABLE: dict[str, str] = {
    "Crypto": "pycryptodome",
    "MySQLdb": "mysqlclient",
    "OpenSSL": "pyopenssl",
    "PIL": "pillow",
    "attr": "attrs",
    "bs4": "beautifulsoup4",
    "cv2": "opencv-python",
    "dateutil": "python-dateutil",
    "discord": "discord-py",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "pymupdf",
    "git": "gitpython",
    "github": "pygithub",
    "google": "google-api-python-client",
    "import_linter": "import-linter",
    "importlinter": "import-linter",
    "jose": "python-jose",
    "jwt": "pyjwt",
    "magic": "python-magic",
    "multipart": "python-multipart",
    "pip_audit": "pip-audit",
    "pptx": "python-pptx",
    "psycopg2": "psycopg2-binary",
    "pydantic_settings": "pydantic-settings",
    "pytest_cov": "pytest-cov",
    "ruamel": "ruamel-yaml",
    "serial": "pyserial",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "telegram": "python-telegram-bot",
    "tomlkit": "tomlkit",
    "tree_sitter": "tree-sitter",
    "tree_sitter_go": "tree-sitter-go",
    "tree_sitter_javascript": "tree-sitter-javascript",
    "tree_sitter_rust": "tree-sitter-rust",
    "tree_sitter_typescript": "tree-sitter-typescript",
    "usb": "pyusb",
    "wx": "wxpython",
    "yaml": "pyyaml",
    "zmq": "pyzmq",
}

_PEP508_SPLIT_RE = re.compile(
    r"^([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(?:\[[^\]]*\])?(.*)$"
)
_MARKDOWN_ROW_RE = re.compile(r"^\s*\|(.+)\|\s*$")
_MARKDOWN_SEP_RE = re.compile(r"^[\s|:-]+$")
_MISSING_LICENSE_SENTINELS = frozenset({"", "noassertion", "none", "unknown"})
_STDLIB_NAMES: frozenset[str] = frozenset(sys.stdlib_module_names)
_SCOPE_PRIORITY: dict[str, int] = {
    "production": 0,
    "optional": 1,
    "dev": 2,
    "vendored": 3,
    "transitive": 4,
}


@dataclass
class _PackageRecord:
    """Mutable internal accumulator for one resolved or declared external package."""

    name: str
    ecosystem: str
    declared_spec: str | None = None
    resolved_version: str | None = None
    direct: bool = False
    scope: str = "transitive"
    license_value: str | None = None
    manifest_source: str = ""
    consumers: dict[tuple[str, str], dict[str, str]] = field(default_factory=dict)
    vulnerabilities: list[dict[str, Any]] = field(default_factory=list)


def _normalize_pkg_name(name: str, *, ecosystem: str = "python") -> str:
    """Normalize package names canonically per ecosystem rules.

    Preconditions:
        `name` is a raw distribution or npm package name string.
    Postconditions:
        Python names follow PEP 503 lowercasing with hyphen folding; npm scoped
        names preserve `@scope/` while lowercasing.
    """
    cleaned = name.strip()
    if ecosystem == "npm" and cleaned.startswith("@"):
        return cleaned.lower()
    return re.sub(r"[-_.]+", "-", cleaned).lower()


def _parse_pep508_spec(spec: str) -> tuple[str, str | None] | None:
    """Extract normalized package name and version constraint from a PEP 508 string."""
    base = spec.split(";", 1)[0].strip()
    if not base:
        return None
    match = _PEP508_SPLIT_RE.match(base)
    if match is None:
        return None
    raw_name = match.group(1)
    constraint = match.group(2).strip() or None
    return _normalize_pkg_name(raw_name, ecosystem="python"), constraint


def _clean_license(raw: Any) -> str | None:
    """Return a non-empty license identifier or None for missing/sentinel values."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if cleaned.lower() in _MISSING_LICENSE_SENTINELS:
        return None
    return cleaned


def _clean_md_cell(cell: str) -> str:
    """Strip surrounding whitespace and inline markdown backticks from a table cell."""
    return cell.strip().strip("`").strip()


def _upgrade_scope(record: _PackageRecord, new_scope: str, *, direct: bool) -> None:
    """Promote package scope monotonically toward higher directness/priority."""
    if direct:
        record.direct = True
    current_prio = _SCOPE_PRIORITY.get(record.scope, 99)
    new_prio = _SCOPE_PRIORITY.get(new_scope, 99)
    if new_prio < current_prio:
        record.scope = new_scope


def _get_or_create(
    records: dict[tuple[str, str], _PackageRecord],
    *,
    ecosystem: str,
    name: str,
    manifest_source: str,
) -> _PackageRecord:
    """Fetch existing package accumulator or create a new one keyed by `(ecosystem, name)`."""
    key = (ecosystem, name)
    existing = records.get(key)
    if existing is None:
        existing = _PackageRecord(
            name=name,
            ecosystem=ecosystem,
            manifest_source=manifest_source,
        )
        records[key] = existing
    return existing


def _extract_dep_names(raw_deps: Any) -> list[str]:
    """Extract normalized dependency names from a `uv.lock` dependency array."""
    names: list[str] = []
    if not isinstance(raw_deps, list):
        return names
    for item in raw_deps:
        if isinstance(item, Mapping):
            dep_name = item.get("name")
            if isinstance(dep_name, str) and dep_name.strip():
                names.append(_normalize_pkg_name(dep_name, ecosystem="python"))
    return names


def _parse_pyproject(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
    parse_errors: list[dict[str, str]],
) -> set[str]:
    """Parse `pyproject.toml` direct production, optional, and dev dependencies."""
    project_self_names: set[str] = set()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        parse_errors.append({"source": "pyproject.toml", "error": str(exc)})
        return project_self_names

    # Record declared project name so self-referential lockfile entries stay excluded.
    project = data.get("project")
    if isinstance(project, Mapping):
        proj_name = project.get("name")
        if isinstance(proj_name, str) and proj_name.strip():
            project_self_names.add(_normalize_pkg_name(proj_name, ecosystem="python"))

        # Parse direct production dependencies.
        deps = project.get("dependencies")
        if isinstance(deps, list):
            for entry in deps:
                if not isinstance(entry, str):
                    continue
                parsed = _parse_pep508_spec(entry)
                if parsed is None:
                    continue
                pkg_name, constraint = parsed
                rec = _get_or_create(
                    records,
                    ecosystem="python",
                    name=pkg_name,
                    manifest_source="pyproject.toml",
                )
                _upgrade_scope(rec, "production", direct=True)
                rec.declared_spec = constraint or entry.strip()
                rec.manifest_source = "pyproject.toml"

        # Parse optional dependency groups.
        opt_deps = project.get("optional-dependencies")
        if isinstance(opt_deps, Mapping):
            for group_items in opt_deps.values():
                if not isinstance(group_items, list):
                    continue
                for entry in group_items:
                    if not isinstance(entry, str):
                        continue
                    parsed = _parse_pep508_spec(entry)
                    if parsed is None:
                        continue
                    pkg_name, constraint = parsed
                    rec = _get_or_create(
                        records,
                        ecosystem="python",
                        name=pkg_name,
                        manifest_source="pyproject.toml",
                    )
                    _upgrade_scope(rec, "optional", direct=True)
                    if rec.declared_spec is None:
                        rec.declared_spec = constraint or entry.strip()

    # Parse PEP 735 dependency-groups as direct development dependencies.
    dep_groups = data.get("dependency-groups")
    if isinstance(dep_groups, Mapping):
        for group_items in dep_groups.values():
            if not isinstance(group_items, list):
                continue
            for entry in group_items:
                if not isinstance(entry, str):
                    continue
                parsed = _parse_pep508_spec(entry)
                if parsed is None:
                    continue
                pkg_name, constraint = parsed
                rec = _get_or_create(
                    records,
                    ecosystem="python",
                    name=pkg_name,
                    manifest_source="pyproject.toml",
                )
                _upgrade_scope(rec, "dev", direct=True)
                if rec.declared_spec is None:
                    rec.declared_spec = constraint or entry.strip()

    return project_self_names


def _parse_uv_lock(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
    python_graph: dict[str, list[str]],
    project_self_names: set[str],
    parse_errors: list[dict[str, str]],
) -> None:
    """Parse `uv.lock` resolved package versions and dependency adjacency edges."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        parse_errors.append({"source": "uv.lock", "error": str(exc)})
        return

    packages = data.get("package")
    if not isinstance(packages, list):
        return

    for pkg in packages:
        if not isinstance(pkg, Mapping):
            continue
        raw_name = pkg.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            continue
        pkg_name = _normalize_pkg_name(raw_name, ecosystem="python")

        # Skip virtual or editable root workspace self-entries from external package output.
        source_meta = pkg.get("source")
        is_virtual_self = pkg_name in project_self_names or (
            isinstance(source_meta, Mapping)
            and (source_meta.get("virtual") == "." or source_meta.get("editable") == ".")
        )
        if is_virtual_self:
            continue

        rec = _get_or_create(
            records,
            ecosystem="python",
            name=pkg_name,
            manifest_source="uv.lock",
        )
        version = pkg.get("version")
        if isinstance(version, str) and version.strip():
            rec.resolved_version = version.strip()

        raw_license = pkg.get("license")
        if isinstance(raw_license, Mapping):
            raw_license = raw_license.get("text")
        cleaned_license = _clean_license(raw_license)
        if cleaned_license is not None and rec.license_value is None:
            rec.license_value = cleaned_license

        # Collect dependency edges from regular, optional, and dev tables.
        edge_names: set[str] = set(_extract_dep_names(pkg.get("dependencies")))
        for table_key in ("optional-dependencies", "dev-dependencies"):
            nested = pkg.get(table_key)
            if isinstance(nested, Mapping):
                for group_deps in nested.values():
                    edge_names.update(_extract_dep_names(group_deps))
        python_graph[pkg_name] = sorted(edge_names)


def _parse_package_json(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
    parse_errors: list[dict[str, str]],
) -> None:
    """Parse npm `package.json` direct dependency declarations."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        parse_errors.append({"source": "package.json", "error": str(exc)})
        return

    if not isinstance(data, Mapping):
        return

    section_scopes = (
        ("dependencies", "production"),
        ("devDependencies", "dev"),
        ("optionalDependencies", "optional"),
        ("peerDependencies", "optional"),
    )
    for section_key, scope in section_scopes:
        section = data.get(section_key)
        if not isinstance(section, Mapping):
            continue
        for raw_name, raw_spec in section.items():
            if not isinstance(raw_name, str) or not raw_name.strip():
                continue
            pkg_name = _normalize_pkg_name(raw_name, ecosystem="npm")
            rec = _get_or_create(
                records,
                ecosystem="npm",
                name=pkg_name,
                manifest_source="package.json",
            )
            _upgrade_scope(rec, scope, direct=True)
            if isinstance(raw_spec, str) and raw_spec.strip() and rec.declared_spec is None:
                rec.declared_spec = raw_spec.strip()


def _parse_package_lock(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
    npm_graph: dict[str, list[str]],
    parse_errors: list[dict[str, str]],
) -> None:
    """Parse npm `package-lock.json` (v2/v3 `packages` or v1 `dependencies`) entries."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        parse_errors.append({"source": "package-lock.json", "error": str(exc)})
        return

    if not isinstance(data, Mapping):
        return

    packages = data.get("packages")
    if isinstance(packages, Mapping):
        for raw_path, meta in packages.items():
            if not isinstance(raw_path, str) or not raw_path or not isinstance(meta, Mapping):
                continue
            marker = "node_modules/"
            idx = raw_path.rfind(marker)
            raw_name = raw_path[idx + len(marker) :] if idx != -1 else raw_path
            if not raw_name.strip():
                continue
            pkg_name = _normalize_pkg_name(raw_name, ecosystem="npm")
            rec = _get_or_create(
                records,
                ecosystem="npm",
                name=pkg_name,
                manifest_source="package-lock.json",
            )
            version = meta.get("version")
            if isinstance(version, str) and version.strip():
                rec.resolved_version = version.strip()
            lic = _clean_license(meta.get("license"))
            if lic is not None and rec.license_value is None:
                rec.license_value = lic
            deps = meta.get("dependencies")
            if isinstance(deps, Mapping):
                edge_names = {
                    _normalize_pkg_name(k, ecosystem="npm")
                    for k in deps
                    if isinstance(k, str) and k.strip()
                }
                npm_graph[pkg_name] = sorted(edge_names)
        return

    legacy_deps = data.get("dependencies")
    if isinstance(legacy_deps, Mapping):
        for raw_name, meta in legacy_deps.items():
            if (
                not isinstance(raw_name, str)
                or not raw_name.strip()
                or not isinstance(meta, Mapping)
            ):
                continue
            pkg_name = _normalize_pkg_name(raw_name, ecosystem="npm")
            rec = _get_or_create(
                records,
                ecosystem="npm",
                name=pkg_name,
                manifest_source="package-lock.json",
            )
            version = meta.get("version")
            if isinstance(version, str) and version.strip():
                rec.resolved_version = version.strip()
            lic = _clean_license(meta.get("license"))
            if lic is not None and rec.license_value is None:
                rec.license_value = lic
            requires = meta.get("requires")
            if isinstance(requires, Mapping):
                npm_graph[pkg_name] = sorted(
                    _normalize_pkg_name(k, ecosystem="npm")
                    for k in requires
                    if isinstance(k, str) and k.strip()
                )


def _parse_notices(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
) -> None:
    """Parse vendored library rows (`Library | Version | License`) from `THIRD_PARTY_NOTICES.md`."""
    header_seen = False
    for line in text.splitlines():
        match = _MARKDOWN_ROW_RE.match(line)
        if match is None:
            continue
        raw_row = match.group(1)
        if _MARKDOWN_SEP_RE.match(raw_row):
            continue
        cells = [_clean_md_cell(part) for part in raw_row.split("|")]
        if len(cells) < 3:
            continue
        if not header_seen and cells[0].lower() in {"library", "package", "name", "component"}:
            header_seen = True
            continue
        raw_name, raw_version, raw_license = cells[0], cells[1], cells[2]
        if not raw_name:
            continue
        pkg_name = _normalize_pkg_name(raw_name, ecosystem="vendored")
        cleaned_license = _clean_license(raw_license)

        # Enrich existing matching package license if already tracked; otherwise add vendored entry.
        matched = next((rec for (_eco, n), rec in records.items() if n == pkg_name), None)
        if matched is not None:
            if cleaned_license is not None and matched.license_value is None:
                matched.license_value = cleaned_license
            if not matched.resolved_version and raw_version:
                matched.resolved_version = raw_version
            continue

        rec = _get_or_create(
            records,
            ecosystem="vendored",
            name=pkg_name,
            manifest_source="THIRD_PARTY_NOTICES.md",
        )
        _upgrade_scope(rec, "vendored", direct=True)
        rec.resolved_version = raw_version or None
        if cleaned_license is not None:
            rec.license_value = cleaned_license


def _extract_cdx_license(component: Mapping[str, Any]) -> str | None:
    """Extract the first usable license ID, name, or SPDX expression from a CycloneDX item."""
    licenses = component.get("licenses")
    if not isinstance(licenses, list):
        return None
    for entry in licenses:
        if not isinstance(entry, Mapping):
            continue
        expr = _clean_license(entry.get("expression"))
        if expr is not None:
            return expr
        lic_obj = entry.get("license")
        if isinstance(lic_obj, Mapping):
            lic_id = _clean_license(lic_obj.get("id"))
            if lic_id is not None:
                return lic_id
            lic_name = _clean_license(lic_obj.get("name"))
            if lic_name is not None:
                return lic_name
    return None


def _parse_sbom(
    text: str,
    records: dict[tuple[str, str], _PackageRecord],
    parse_errors: list[dict[str, str]],
) -> None:
    """Enrich package licenses and versions from CycloneDX or SPDX JSON SBOM documents."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        parse_errors.append({"source": "sbom", "error": str(exc)})
        return

    if not isinstance(data, Mapping):
        return

    entries: list[tuple[str, str | None, str | None]] = []
    components = data.get("components")
    if isinstance(components, list):
        for comp in components:
            if not isinstance(comp, Mapping):
                continue
            raw_name = comp.get("name")
            if not isinstance(raw_name, str) or not raw_name.strip():
                continue
            version = comp.get("version")
            ver_str = version.strip() if isinstance(version, str) and version.strip() else None
            entries.append((raw_name, ver_str, _extract_cdx_license(comp)))
    else:
        spdx_packages = data.get("packages")
        if isinstance(spdx_packages, list):
            for pkg in spdx_packages:
                if not isinstance(pkg, Mapping):
                    continue
                raw_name = pkg.get("name")
                if not isinstance(raw_name, str) or not raw_name.strip():
                    continue
                version = pkg.get("versionInfo")
                ver_str = version.strip() if isinstance(version, str) and version.strip() else None
                lic = _clean_license(pkg.get("licenseConcluded")) or _clean_license(
                    pkg.get("licenseDeclared")
                )
                entries.append((raw_name, ver_str, lic))

    for raw_name, ver_str, lic in entries:
        norm_name = _normalize_pkg_name(raw_name, ecosystem="python")
        matched = next((rec for (_eco, n), rec in records.items() if n == norm_name), None)
        if matched is not None:
            if lic is not None and matched.license_value is None:
                matched.license_value = lic
            if matched.resolved_version is None and ver_str is not None:
                matched.resolved_version = ver_str
        else:
            rec = _get_or_create(
                records,
                ecosystem="sbom",
                name=norm_name,
                manifest_source="sbom",
            )
            rec.resolved_version = ver_str
            if lic is not None:
                rec.license_value = lic


def _parse_vuln_report(
    text: str | None,
    records: dict[tuple[str, str], _PackageRecord],
    parse_errors: list[dict[str, str]],
) -> dict[str, Any]:
    """Parse optional structured vulnerability report or return honest unassessed state."""
    unassessed = {
        "assessed": False,
        "label": NO_VULN_ASSESSMENT_LABEL,
        "source": None,
        "updated_at": None,
        "reason": NO_VULN_ASSESSMENT_REASON,
        "finding_count": 0,
    }
    if text is None or not text.strip():
        return unassessed

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        parse_errors.append({"source": "vulns.json", "error": str(exc)})
        return unassessed

    if not isinstance(data, Mapping):
        parse_errors.append({"source": "vulns.json", "error": "Expected JSON object."})
        return unassessed

    source = data.get("source")
    source_str = source.strip() if isinstance(source, str) and source.strip() else None
    updated_at = data.get("updated_at")
    updated_str = updated_at.strip() if isinstance(updated_at, str) and updated_at.strip() else None
    raw_findings = data.get("findings")
    findings = (
        [dict(item) for item in raw_findings if isinstance(item, Mapping)]
        if isinstance(raw_findings, list)
        else []
    )

    for finding in findings:
        pkg_raw = finding.get("package") or finding.get("name")
        if not isinstance(pkg_raw, str) or not pkg_raw.strip():
            continue
        norm_name = _normalize_pkg_name(pkg_raw, ecosystem="python")
        for (_eco, name), rec in records.items():
            if name == norm_name:
                rec.vulnerabilities.append(finding)

    label = f"{len(findings)} finding(s)" if findings else "Assessed (0 findings reported)"
    return {
        "assessed": True,
        "label": label,
        "source": source_str,
        "updated_at": updated_str,
        "reason": None,
        "finding_count": len(findings),
    }


def _compute_bfs_paths(
    direct_roots: Sequence[str],
    graph: Mapping[str, Sequence[str]],
) -> dict[str, list[str]]:
    """Compute cycle-safe deterministic shortest dependency paths from direct root packages.

    Preconditions:
        `direct_roots` contains normalized direct package names; `graph` maps
        normalized package names to sorted neighbor names.
    Postconditions:
        Every returned path starts at a direct root, ends at the key package,
        and contains zero duplicate nodes.
    """
    paths: dict[str, list[str]] = {}
    queue: deque[str] = deque()

    # Seed BFS queue with sorted direct roots for deterministic tie-breaking.
    for root in sorted(set(direct_roots)):
        paths[root] = [root]
        queue.append(root)

    while queue:
        current = queue.popleft()
        current_path = paths[current]
        for neighbor in graph.get(current, ()):
            if neighbor in paths:
                continue
            paths[neighbor] = [*current_path, neighbor]
            queue.append(neighbor)

    return paths


def _attribute_consumers(
    modules: Sequence[Mapping[str, Any]],
    records: dict[tuple[str, str], _PackageRecord],
) -> list[dict[str, Any]]:
    """Map module `external_imports` to resolved packages and collect unresolved imports."""
    by_name: dict[str, _PackageRecord] = {}
    for (_eco, name), rec in sorted(records.items()):
        by_name.setdefault(name, rec)

    unresolved_map: dict[str, dict[tuple[str, str], dict[str, str]]] = {}
    for mod in modules:
        mod_name = str(mod.get("module_name") or mod.get("module") or "")
        mod_path = str(mod.get("repo_path") or mod.get("path") or "")
        ext_imports = mod.get("external_imports")
        if not isinstance(ext_imports, Sequence) or isinstance(ext_imports, str):
            continue
        for raw_imp in ext_imports:
            if not isinstance(raw_imp, str) or not raw_imp.strip():
                continue
            top = raw_imp.strip().split(".", 1)[0]
            if not top or top.startswith("_") or top in _STDLIB_NAMES:
                continue

            # Resolve import name via auditable mapping table or PEP 503 normalization.
            mapped = IMPORT_TO_PACKAGE_TABLE.get(top) or IMPORT_TO_PACKAGE_TABLE.get(top.lower())
            candidates: list[str] = []
            if mapped is not None:
                candidates.append(_normalize_pkg_name(mapped, ecosystem="python"))
            candidates.append(_normalize_pkg_name(top, ecosystem="python"))

            target: _PackageRecord | None = None
            for cand in candidates:
                if cand in by_name:
                    target = by_name[cand]
                    break

            consumer_entry = {"module": mod_name, "path": mod_path}
            if target is not None:
                target.consumers[(mod_name, mod_path)] = consumer_entry
            else:
                unresolved_map.setdefault(top, {})[(mod_name, mod_path)] = consumer_entry

    return [
        {
            "import_name": imp_name,
            "modules": [
                entry for _key, entry in sorted(mod_entries.items(), key=lambda item: item[0])
            ],
        }
        for imp_name, mod_entries in sorted(unresolved_map.items())
    ]


def analyze_external_dependencies(
    *,
    modules: Sequence[Mapping[str, Any]],
    pyproject_text: str | None = None,
    uv_lock_text: str | None = None,
    package_json_text: str | None = None,
    package_lock_text: str | None = None,
    notices_text: str | None = None,
    sbom_text: str | None = None,
    vuln_report_text: str | None = None,
) -> dict[str, Any]:
    """Analyze external dependencies, lockfiles, licenses, and SBOM strictly offline.

    Preconditions:
        All artifact arguments are raw text blobs (or `None`) read from tracked
        repository snapshots.
    Postconditions:
        Returns a JSON-serializable dictionary containing resolved `packages`,
        `summary`, `unresolved_imports`, `vulnerability_status`, `parse_errors`,
        and `version_diff_vs_parent` without executing any installer or network call.
    """
    records: dict[tuple[str, str], _PackageRecord] = {}
    python_graph: dict[str, list[str]] = {}
    npm_graph: dict[str, list[str]] = {}
    parse_errors: list[dict[str, str]] = []
    project_self_names: set[str] = set()

    # Parse manifest and lockfile artifacts strictly as inert data.
    if pyproject_text is not None:
        project_self_names = _parse_pyproject(pyproject_text, records, parse_errors)
    if uv_lock_text is not None:
        _parse_uv_lock(uv_lock_text, records, python_graph, project_self_names, parse_errors)
    if package_json_text is not None:
        _parse_package_json(package_json_text, records, parse_errors)
    if package_lock_text is not None:
        _parse_package_lock(package_lock_text, records, npm_graph, parse_errors)
    if notices_text is not None:
        _parse_notices(notices_text, records)
    if sbom_text is not None:
        _parse_sbom(sbom_text, records, parse_errors)

    vulnerability_status = _parse_vuln_report(vuln_report_text, records, parse_errors)

    # Compute cycle-safe BFS shortest paths from direct packages per ecosystem.
    python_direct_roots = [
        rec.name for (eco, _n), rec in records.items() if eco == "python" and rec.direct
    ]
    npm_direct_roots = [
        rec.name for (eco, _n), rec in records.items() if eco == "npm" and rec.direct
    ]
    python_paths = _compute_bfs_paths(python_direct_roots, python_graph)
    npm_paths = _compute_bfs_paths(npm_direct_roots, npm_graph)

    # Attribute internal module consumers and collect unresolved external imports.
    unresolved_imports = _attribute_consumers(modules, records)

    # Serialize deterministic sorted package inventory with explicit license honesty states.
    packages_payload: list[dict[str, Any]] = []
    direct_count = 0
    transitive_count = 0
    production_count = 0
    dev_count = 0
    optional_count = 0
    vendored_count = 0
    missing_license_count = 0

    for (eco, name), rec in sorted(records.items()):
        if eco == "python":
            dep_path = python_paths.get(name, [name] if rec.direct else [])
        elif eco == "npm":
            dep_path = npm_paths.get(name, [name] if rec.direct else [])
        else:
            dep_path = [name] if rec.direct else []

        depth = 0 if rec.direct else (len(dep_path) - 1 if dep_path else -1)
        license_missing = rec.license_value is None
        license_label = LICENSE_MISSING_LABEL if license_missing else str(rec.license_value)

        if rec.direct:
            direct_count += 1
        else:
            transitive_count += 1
        if rec.scope == "production":
            production_count += 1
        elif rec.scope == "dev":
            dev_count += 1
        elif rec.scope == "optional":
            optional_count += 1
        elif rec.scope == "vendored":
            vendored_count += 1
        if license_missing:
            missing_license_count += 1

        packages_payload.append(
            {
                "name": rec.name,
                "ecosystem": rec.ecosystem,
                "declared_spec": rec.declared_spec,
                "resolved_version": rec.resolved_version,
                "direct": rec.direct,
                "scope": rec.scope,
                "dependency_path": dep_path,
                "depth": depth,
                "license": license_label,
                "license_missing": license_missing,
                "consumers": [
                    entry for _key, entry in sorted(rec.consumers.items(), key=lambda item: item[0])
                ],
                "manifest_source": rec.manifest_source,
                "vulnerabilities": rec.vulnerabilities,
            }
        )

    return {
        "packages": packages_payload,
        "summary": {
            "total_packages": len(packages_payload),
            "direct_count": direct_count,
            "transitive_count": transitive_count,
            "production_count": production_count,
            "dev_count": dev_count,
            "optional_count": optional_count,
            "vendored_count": vendored_count,
            "missing_license_count": missing_license_count,
            "unresolved_import_count": len(unresolved_imports),
            "version_change_count": 0,
        },
        "unresolved_imports": unresolved_imports,
        "vulnerability_status": vulnerability_status,
        "parse_errors": parse_errors,
        "version_diff_vs_parent": [],
    }


def _index_package_versions(deps: Mapping[str, Any]) -> dict[tuple[str, str], str | None]:
    """Index package versions from an `external_deps` payload keyed by `(ecosystem, name)`."""
    indexed: dict[tuple[str, str], str | None] = {}
    packages = deps.get("packages")
    if not isinstance(packages, Sequence) or isinstance(packages, str):
        return indexed
    for pkg in packages:
        if not isinstance(pkg, Mapping):
            continue
        name = pkg.get("name")
        if not isinstance(name, str) or not name:
            continue
        eco = str(pkg.get("ecosystem") or "python")
        version = pkg.get("resolved_version")
        if version is None:
            version = pkg.get("declared_spec")
        indexed[(eco, name)] = str(version) if version is not None else None
    return indexed


def diff_external_dependencies(
    base_deps: Mapping[str, Any],
    target_deps: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Compute deterministic package version changes between two `external_deps` snapshots.

    Preconditions:
        `base_deps` and `target_deps` are mappings containing a `packages` sequence.
    Postconditions:
        Returns sorted diff entries for `added`, `removed`, and `changed` packages
        recording `before_version` and `after_version`.
    """
    base_versions = _index_package_versions(base_deps)
    target_versions = _index_package_versions(target_deps)
    all_keys = sorted(set(base_versions) | set(target_versions))

    diffs: list[dict[str, Any]] = []
    for eco, name in all_keys:
        in_base = (eco, name) in base_versions
        in_target = (eco, name) in target_versions
        if in_target and not in_base:
            diffs.append(
                {
                    "name": name,
                    "ecosystem": eco,
                    "change": "added",
                    "before_version": None,
                    "after_version": target_versions[(eco, name)],
                }
            )
        elif in_base and not in_target:
            diffs.append(
                {
                    "name": name,
                    "ecosystem": eco,
                    "change": "removed",
                    "before_version": base_versions[(eco, name)],
                    "after_version": None,
                }
            )
        else:
            before_ver = base_versions[(eco, name)]
            after_ver = target_versions[(eco, name)]
            if before_ver != after_ver:
                diffs.append(
                    {
                        "name": name,
                        "ecosystem": eco,
                        "change": "changed",
                        "before_version": before_ver,
                        "after_version": after_ver,
                    }
                )
    return diffs


__all__: list[str] = [
    "IMPORT_TO_PACKAGE_TABLE",
    "LICENSE_MISSING_LABEL",
    "NO_VULN_ASSESSMENT_LABEL",
    "NO_VULN_ASSESSMENT_REASON",
    "analyze_external_dependencies",
    "diff_external_dependencies",
]
