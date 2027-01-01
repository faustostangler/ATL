"""Declared ownership, package metadata, and windowed authorship analyzer (N9).

Pure stdlib module implementing ADR-0020 / SPEC-0020 N9 separation between:
1. Declared module/context owners (`CODEOWNERS`, module/context docstrings).
2. Package-level manifest metadata (`pyproject.toml` authors/maintainers).
3. Historical commit authorship across explicit bounded windows.
"""

import ast
import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from atl.atlas_synthesis.domain.metrics import TouchMetaEntry

OWNERSHIP_RULES_VERSION = "1.0.0"
CODEOWNERS_CANDIDATE_PATHS: tuple[str, ...] = (
    "CODEOWNERS",
    ".github/CODEOWNERS",
    "docs/CODEOWNERS",
)

_SECONDS_PER_DAY = 86_400
_BOT_TOKENS: tuple[str, ...] = (
    "[bot]",
    "dependabot",
    "renovate",
    "github-actions",
    "pre-commit-ci",
)
_SQUASH_IMPORT_RE = re.compile(
    r"\b(?:squash|initial\s+import|import\s+history|subtree)\b",
    re.IGNORECASE,
)
_DOCSTRING_OWNER_RE = re.compile(
    r"^\s*(owners?|maintainers?)\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)
_BASE_CAVEATS: tuple[str, ...] = (
    "Commit authorship reflects historical repository edits and does not establish "
    "declared ownership.",
    "No competence, availability, or intent is inferred from author concentration.",
    "No external code review or approval artifact was supplied.",
)


@dataclass(frozen=True, slots=True)
class CodeownersRule:
    """Single parsed CODEOWNERS pattern entry with 1-based line provenance."""

    pattern: str
    owners: tuple[str, ...]
    line: int
    file: str


def is_bot_author(author: str) -> bool:
    """Return True when git author string matches a known automation account token."""
    lowered = author.lower()
    return any(token in lowered for token in _BOT_TOKENS)


def is_squash_or_import_subject(subject: str) -> bool:
    """Return True when commit subject indicates a squash, subtree, or history import."""
    return bool(_SQUASH_IMPORT_RE.search(subject))


def _normalize_repo_path(repo_path: str) -> str:
    """Normalize a repository-relative POSIX path without leading `./` or `/`."""
    normalized = repo_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Convert a CODEOWNERS path glob into a compiled full-string regex."""
    regex_parts: list[str] = ["^"]
    idx = 0
    length = len(pattern)

    # Translate glob metacharacters while preserving single-segment vs `**` semantics.
    while idx < length:
        char = pattern[idx]
        if char == "*":
            if idx + 1 < length and pattern[idx + 1] == "*":
                if idx + 2 < length and pattern[idx + 2] == "/":
                    regex_parts.append("(?:.*/)?")
                    idx += 3
                    continue
                regex_parts.append(".*")
                idx += 2
                continue
            regex_parts.append("[^/]*")
            idx += 1
            continue
        if char == "?":
            regex_parts.append("[^/]")
            idx += 1
            continue
        if char == "[":
            end = pattern.find("]", idx + 1)
            if end != -1:
                regex_parts.append(pattern[idx : end + 1])
                idx = end + 1
                continue
        regex_parts.append(re.escape(char))
        idx += 1

    regex_parts.append("$")
    return re.compile("".join(regex_parts))


def _match_codeowners_pattern(pattern: str, repo_path: str) -> bool:
    """Return True when a CODEOWNERS pattern matches `repo_path`."""
    norm_path = _normalize_repo_path(repo_path)
    if not pattern or not norm_path:
        return False

    # Catch-all wildcard matches every repository path.
    if pattern == "*":
        return True

    # Directory patterns ending with `/` match any descendant file under that directory.
    is_dir_pattern = pattern.endswith("/")
    cleaned = pattern.rstrip("/")
    anchored = cleaned.startswith("/") or "/" in cleaned
    cleaned = cleaned.lstrip("/")

    if is_dir_pattern:
        prefix_re = _glob_to_regex(cleaned)
        parts = norm_path.split("/")
        for depth in range(1, len(parts)):
            candidate_dir = "/".join(parts[:depth])
            if prefix_re.match(candidate_dir):
                return True
            if not anchored and prefix_re.match(parts[depth - 1]):
                return True
        return False

    full_re = _glob_to_regex(cleaned)
    if anchored:
        return bool(full_re.match(norm_path))

    # Unanchored patterns match the basename or any parent directory name.
    path_parts = norm_path.split("/")
    return bool(full_re.match(path_parts[-1])) or any(
        full_re.match(part) for part in path_parts[:-1]
    )


def parse_codeowners(text: str | None, file_path: str) -> list[CodeownersRule]:
    """Parse CODEOWNERS rules top-to-bottom preserving 1-based line numbers."""
    if not text:
        return []

    rules: list[CodeownersRule] = []

    # Skip blank lines and comment lines while preserving exact 1-based line numbers.
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        pattern = parts[0]
        owners = tuple(parts[1:])
        rules.append(
            CodeownersRule(
                pattern=pattern,
                owners=owners,
                line=line_no,
                file=file_path,
            )
        )
    return rules


def resolve_codeowners(
    rules: Sequence[CodeownersRule],
    repo_path: str,
) -> CodeownersRule | None:
    """Resolve the effective CODEOWNERS rule using last-matching-pattern-wins."""
    matched: CodeownersRule | None = None
    for rule in rules:
        if _match_codeowners_pattern(rule.pattern, repo_path):
            matched = rule
    return matched


def parse_pyproject_maintainers(pyproject_text: str | None) -> list[dict[str, str]]:
    """Extract `[project.authors]` and `[project.maintainers]` as package metadata."""
    if not pyproject_text:
        return []

    try:
        parsed = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError:
        return []

    project = parsed.get("project")
    if not isinstance(project, Mapping):
        return []

    entries: list[dict[str, str]] = []
    for key, role in (("authors", "author"), ("maintainers", "maintainer")):
        raw_items = project.get(key)
        if not isinstance(raw_items, list):
            continue
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name", "")).strip()
            email = str(item.get("email", "")).strip()
            if name and email:
                display = f"{name} <{email}>"
            elif name:
                display = name
            elif email:
                display = email
            else:
                continue
            entries.append(
                {
                    "source_kind": "pyproject_manifest",
                    "role": role,
                    "name": display,
                    "file": "pyproject.toml",
                }
            )
    return entries


def _split_owner_tokens(raw_value: str) -> list[str]:
    """Split a docstring Owner/Maintainer field value into clean owner strings."""
    cleaned = raw_value.strip()
    if not cleaned:
        return []
    if "," in cleaned:
        return [part.strip() for part in cleaned.split(",") if part.strip()]
    if ";" in cleaned:
        return [part.strip() for part in cleaned.split(";") if part.strip()]
    tokens = cleaned.split()
    if len(tokens) > 1 and all(tok.startswith("@") for tok in tokens):
        return tokens
    return [cleaned]


def parse_docstring_owners(source: str | None, repo_path: str) -> list[dict[str, Any]]:
    """Parse structured Owner/Maintainer declarations from a Python module docstring."""
    if not source:
        return []

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []

    if not tree.body:
        return []

    first_stmt = tree.body[0]
    if not (
        isinstance(first_stmt, ast.Expr)
        and isinstance(first_stmt.value, ast.Constant)
        and isinstance(first_stmt.value.value, str)
    ):
        return []

    doc_text = first_stmt.value.value
    doc_start_line = first_stmt.lineno
    declarations: list[dict[str, Any]] = []

    # Scan each docstring line for structured owner or maintainer directives.
    for offset, line in enumerate(doc_text.splitlines()):
        match = _DOCSTRING_OWNER_RE.match(line)
        if not match:
            continue
        directive = match.group(1)
        owners = _split_owner_tokens(match.group(2))
        if not owners:
            continue
        declarations.append(
            {
                "source_kind": "docstring",
                "file": repo_path,
                "line": doc_start_line + offset,
                "pattern": f"{directive}:",
                "owners": owners,
            }
        )
    return declarations


def _build_authorship_window(
    period_label: str,
    commit_shas: Sequence[str],
    commit_history_meta: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Build an auditable `AuthorshipWindow` dictionary for a bounded commit set."""
    counts: dict[str, int] = {}

    # Aggregate commit counts by exact git author string.
    for sha in commit_shas:
        meta = commit_history_meta.get(sha)
        if not meta:
            continue
        author = str(meta.get("author", "")).strip() or "Unknown"
        counts[author] = counts.get(author, 0) + 1

    denominator = sum(counts.values())
    authors: list[dict[str, Any]] = []
    for author, commit_count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        share_pct = round((commit_count / denominator) * 100.0, 2) if denominator > 0 else 0.0
        authors.append(
            {
                "author": author,
                "commits": commit_count,
                "share_pct": share_pct,
                "is_bot": is_bot_author(author),
            }
        )

    top_author = str(authors[0]["author"]) if authors else ""
    top_share_pct = float(authors[0]["share_pct"]) if authors else 0.0
    return {
        "period_label": period_label,
        "denominator": denominator,
        "top_author": top_author,
        "top_share_pct": top_share_pct,
        "authors": authors,
    }


def _dedupe_owners(declaration_sources: Sequence[Mapping[str, Any]]) -> list[str]:
    """Collect unique owner handles preserving declaration order."""
    seen: set[str] = set()
    ordered: list[str] = []
    for source in declaration_sources:
        for owner in source.get("owners", ()):
            owner_str = str(owner)
            if owner_str and owner_str not in seen:
                seen.add(owner_str)
                ordered.append(owner_str)
    return ordered


def _compute_entity_ownership(
    *,
    declaration_sources: list[dict[str, Any]],
    touch_meta: Mapping[str, TouchMetaEntry] | None,
    commit_history_meta: Mapping[str, Mapping[str, Any]],
    current_ts: int,
) -> dict[str, Any]:
    """Compute ownership payload for a single module or bounded context."""
    declared_owners = _dedupe_owners(declaration_sources)
    sorted_items: list[tuple[str, TouchMetaEntry]] = (
        sorted(touch_meta.items(), key=lambda item: (item[1][0], item[1][2], item[1][1]))
        if touch_meta
        else []
    )

    last_author = ""
    last_touch_sha = ""
    last_touch_ts = 0
    if sorted_items:
        last_sha, (_idx, last_short, last_ts) = sorted_items[-1]
        last_meta = commit_history_meta.get(last_sha, {})
        last_author = str(last_meta.get("author", "")).strip()
        last_touch_sha = str(last_meta.get("short_sha", last_short))
        last_touch_ts = int(last_meta.get("file_ts", last_ts))

    # Partition touching commits into full, last-20-touch, and last-90-day windows.
    all_shas = [sha for sha, _entry in sorted_items]
    recent_20_shas = [sha for sha, _entry in sorted_items[-20:]]
    min_90d_ts = current_ts - 90 * _SECONDS_PER_DAY
    recent_90d_shas = (
        [
            sha
            for sha, (_idx, _short, ts) in sorted_items
            if ts > 0 and min_90d_ts <= ts <= current_ts
        ]
        if current_ts > 0
        else []
    )

    # Surface factual bot and squash/import caveats for touching commits.
    bot_count = 0
    squash_count = 0
    for sha in all_shas:
        meta = commit_history_meta.get(sha)
        if not meta:
            continue
        if is_bot_author(str(meta.get("author", ""))):
            bot_count += 1
        if is_squash_or_import_subject(str(meta.get("subject", ""))):
            squash_count += 1

    caveats: list[str] = []
    if bot_count > 0:
        caveats.append(f"{bot_count} touching commit(s) authored by bot accounts.")
    if squash_count > 0:
        caveats.append(f"{squash_count} touching commit(s) have squash or import subjects.")

    return {
        "has_declared_owner": bool(declared_owners),
        "declared_owners": declared_owners,
        "declaration_sources": declaration_sources,
        "last_author": last_author,
        "last_touch_sha": last_touch_sha,
        "last_touch_ts": last_touch_ts,
        "authorship_all": _build_authorship_window(
            "All commits",
            all_shas,
            commit_history_meta,
        ),
        "authorship_recent_20": _build_authorship_window(
            "Last 20 commits",
            recent_20_shas,
            commit_history_meta,
        ),
        "authorship_recent_90d": _build_authorship_window(
            "Last 90 days",
            recent_90d_shas,
            commit_history_meta,
        ),
        "caveats": caveats,
    }


def _find_context_init_module(
    ctx_modules: Sequence[Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    """Locate the canonical `__init__.py` module representing a bounded context."""
    init_candidates = [
        mod
        for mod in ctx_modules
        if PurePosixPath(_normalize_repo_path(str(mod.get("repo_path", "")))).name == "__init__.py"
    ]
    if not init_candidates:
        return None
    return min(
        init_candidates,
        key=lambda mod: (
            len(_normalize_repo_path(str(mod.get("repo_path", ""))).split("/")),
            str(mod.get("repo_path", "")),
        ),
    )


def analyze_commit_ownership(
    *,
    modules: Sequence[Mapping[str, Any]],
    contexts: Sequence[Mapping[str, Any]],
    sources_by_path: Mapping[str, str | None],
    codeowners_files: Mapping[str, str | None],
    pyproject_text: str | None,
    mod_touch_meta: Mapping[str, Mapping[str, TouchMetaEntry]],
    ctx_touch_meta: Mapping[str, Mapping[str, TouchMetaEntry]],
    commit_history_meta: Mapping[str, Mapping[str, Any]],
    current_ts: int,
) -> dict[str, Any]:
    """Build `commit['ownership_map']` separating declarations, metadata, and authorship."""
    # Select the first present CODEOWNERS file following GitHub precedence order.
    selected_codeowners_file: str | None = None
    selected_codeowners_text: str | None = None
    for candidate_path in CODEOWNERS_CANDIDATE_PATHS:
        content = codeowners_files.get(candidate_path)
        if content is not None:
            selected_codeowners_file = candidate_path
            selected_codeowners_text = content
            break

    codeowners_rules = parse_codeowners(selected_codeowners_text, selected_codeowners_file or "")
    package_maintainers = parse_pyproject_maintainers(pyproject_text)

    # Resolve module-level declared ownership and windowed authorship.
    by_module: dict[str, dict[str, Any]] = {}
    ctx_modules_map: dict[str, list[Mapping[str, Any]]] = {}
    for mod in modules:
        mod_name = str(mod["module_name"])
        repo_path = str(mod.get("repo_path", ""))
        ctx_name = str(mod.get("context", ""))
        ctx_modules_map.setdefault(ctx_name, []).append(mod)

        sources: list[dict[str, Any]] = []
        matched_rule = resolve_codeowners(codeowners_rules, repo_path)
        if matched_rule is not None and matched_rule.owners:
            sources.append(
                {
                    "source_kind": "codeowners",
                    "file": matched_rule.file,
                    "line": matched_rule.line,
                    "pattern": matched_rule.pattern,
                    "owners": list(matched_rule.owners),
                }
            )
        sources.extend(parse_docstring_owners(sources_by_path.get(repo_path), repo_path))

        by_module[mod_name] = _compute_entity_ownership(
            declaration_sources=sources,
            touch_meta=mod_touch_meta.get(repo_path),
            commit_history_meta=commit_history_meta,
            current_ts=current_ts,
        )

    # Resolve context-level declared ownership, module coverage counts, and authorship.
    by_context: dict[str, dict[str, Any]] = {}
    for ctx in contexts:
        ctx_name = str(ctx["name"])
        ctx_mods = ctx_modules_map.get(ctx_name, [])
        ctx_sources: list[dict[str, Any]] = []

        init_mod = _find_context_init_module(ctx_mods)
        if init_mod is not None:
            init_path = str(init_mod.get("repo_path", ""))
            matched_ctx_rule = resolve_codeowners(codeowners_rules, init_path)
            if matched_ctx_rule is not None and matched_ctx_rule.owners:
                ctx_sources.append(
                    {
                        "source_kind": "codeowners",
                        "file": matched_ctx_rule.file,
                        "line": matched_ctx_rule.line,
                        "pattern": matched_ctx_rule.pattern,
                        "owners": list(matched_ctx_rule.owners),
                    }
                )
            ctx_sources.extend(parse_docstring_owners(sources_by_path.get(init_path), init_path))

        ctx_ownership = _compute_entity_ownership(
            declaration_sources=ctx_sources,
            touch_meta=ctx_touch_meta.get(ctx_name),
            commit_history_meta=commit_history_meta,
            current_ts=current_ts,
        )
        declared_mod_count = sum(
            1 for mod in ctx_mods if by_module[str(mod["module_name"])]["has_declared_owner"]
        )
        ctx_ownership["declared_modules_count"] = declared_mod_count
        ctx_ownership["total_modules_count"] = len(ctx_mods)
        by_context[ctx_name] = ctx_ownership

    # Compute commit-level author, bot, and squash/import summary counters.
    distinct_authors: set[str] = set()
    bot_commit_count = 0
    squash_or_import_commit_count = 0
    for meta in commit_history_meta.values():
        author = str(meta.get("author", "")).strip()
        if author:
            distinct_authors.add(author)
            if is_bot_author(author):
                bot_commit_count += 1
        if is_squash_or_import_subject(str(meta.get("subject", ""))):
            squash_or_import_commit_count += 1

    declared_modules = sum(1 for item in by_module.values() if item["has_declared_owner"])
    declared_contexts = sum(1 for item in by_context.values() if item["has_declared_owner"])

    return {
        "rules_version": OWNERSHIP_RULES_VERSION,
        "codeowners_file": selected_codeowners_file,
        "codeowners_rule_count": len(codeowners_rules),
        "package_maintainers": package_maintainers,
        "by_context": by_context,
        "by_module": by_module,
        "summary": {
            "total_contexts": len(by_context),
            "declared_contexts": declared_contexts,
            "undeclared_contexts": len(by_context) - declared_contexts,
            "total_modules": len(by_module),
            "declared_modules": declared_modules,
            "undeclared_modules": len(by_module) - declared_modules,
            "distinct_commit_authors": len(distinct_authors),
            "bot_commit_count": bot_commit_count,
            "squash_or_import_commit_count": squash_or_import_commit_count,
        },
        "caveats": list(_BASE_CAVEATS),
    }


__all__: list[str] = [
    "CODEOWNERS_CANDIDATE_PATHS",
    "OWNERSHIP_RULES_VERSION",
    "CodeownersRule",
    "analyze_commit_ownership",
    "is_bot_author",
    "is_squash_or_import_subject",
    "parse_codeowners",
    "parse_docstring_owners",
    "parse_pyproject_maintainers",
    "resolve_codeowners",
]
