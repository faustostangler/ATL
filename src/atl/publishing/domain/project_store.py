"""Pure project cache identity, slug validation, and freshness checks.

Functional Core module enforcing strict filesystem-safe slugs and deterministic,
order-independent branch-tip digests without touching disk or git subprocesses.
"""

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path

from atl.publishing.domain.errors import InvalidSlugError

PROJECT_SLUG_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_NON_SLUG_CHARS: re.Pattern[str] = re.compile(r"[^a-z0-9_-]+")


def validate_project_slug(slug: str) -> str:
    """Validate that `slug` matches `^[a-z0-9][a-z0-9_-]{0,63}$`.

    Args:
        slug: Candidate cache directory identifier.

    Returns:
        The validated slug unchanged.

    Raises:
        InvalidSlugError: If `slug` fails the strict allowlist pattern.
    """

    # Reject empty strings, uppercase letters, slashes, dots, or oversized names.
    if not PROJECT_SLUG_PATTERN.fullmatch(slug):
        raise InvalidSlugError(f"Invalid project slug: {slug!r}")
    return slug


def build_project_slug(repo_path: Path | str, repo_name: str) -> str:
    """Build a deterministic lowercase slug disambiguating distinct repo paths.

    Args:
        repo_path: Repository path used as the hash disambiguator.
        repo_name: Human-readable repository name prefix.

    Returns:
        Slug matching `^[a-z0-9][a-z0-9_-]{0,63}$` with an 8-hex path digest suffix.
    """

    # Normalize repository name to lowercase ASCII slug characters.
    normalized = _NON_SLUG_CHARS.sub("-", repo_name.strip().lower()).strip("-_")
    if not normalized:
        normalized = "repo"

    # Compute an 8-character SHA-256 digest of the canonical path string.
    path_key = str(repo_path).replace("\\", "/")
    digest = hashlib.sha256(path_key.encode("utf-8")).hexdigest()[:8]

    # Cap prefix length so `<prefix>-<8-hex>` always fits within 64 characters.
    prefix = normalized[:55].rstrip("-_") or "repo"
    return f"{prefix}-{digest}"


def compute_branch_tips_fingerprint(
    branch_tips: Mapping[str, str],
    *,
    all_branches: bool = True,
    include_worktree: bool = False,
    worktree_marker: str = "",
) -> str:
    """Compute an order-independent SHA-256 digest of branch tips and flags.

    Args:
        branch_tips: Mapping of branch names to tip commit SHAs.
        all_branches: Whether synthesis includes all local branches.
        include_worktree: Whether uncommitted working-tree state is included.
        worktree_marker: Optional marker capturing working-tree dirtiness.

    Returns:
        Hex-encoded SHA-256 digest string.
    """

    # Serialize sorted branch pairs and synthesis flags canonically.
    canonical_payload = {
        "all_branches": all_branches,
        "include_worktree": include_worktree,
        "worktree_marker": worktree_marker,
        "tips": sorted(branch_tips.items()),
    }
    encoded = json.dumps(canonical_payload, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def is_cache_fresh(
    cached_fingerprint: str | None,
    current_fingerprint: str,
    *,
    force_rebuild: bool = False,
) -> bool:
    """Return True iff the cached fingerprint matches and rebuild is not forced.

    Args:
        cached_fingerprint: Stored fingerprint from cache metadata, or `None`.
        current_fingerprint: Freshly computed fingerprint for the live repository.
        force_rebuild: Explicit flag bypassing cache hits.

    Returns:
        `True` when the cached payload may be reused verbatim, `False` otherwise.
    """

    # Explicit rebuild always invalidates the cached snapshot.
    if force_rebuild:
        return False

    if cached_fingerprint is None:
        return False

    return cached_fingerprint == current_fingerprint


__all__: list[str] = [
    "PROJECT_SLUG_PATTERN",
    "build_project_slug",
    "compute_branch_tips_fingerprint",
    "is_cache_fresh",
    "validate_project_slug",
]
