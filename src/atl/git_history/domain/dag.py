"""Pure multi-branch DAG, ref extraction, and timestamp helpers.

Implements the Functional Core of the Git History bounded context with zero I/O,
subprocess, CLI, or configuration dependencies.
"""

import heapq
import re
from collections.abc import Sequence
from datetime import UTC, datetime

from atl.contracts.git_types import CommitRecord
from atl.git_history.domain.errors import TimestampFormatError

_REF_PATTERN = re.compile(r"\b(?:ADR|SPEC)-\d{3,4}\b")


def format_filename_timestamp(iso_date: str) -> str:
    """Convert an ISO-8601 timestamp string into sortable `YYYYMMDD_HHMMSS` form.

    Args:
        iso_date: ISO-8601 timestamp string (supports trailing `Z` and explicit offsets).

    Returns:
        Compact UTC-normalized filename-safe timestamp matching `YYYYMMDD_HHMMSS`.

    Raises:
        TimestampFormatError: If `iso_date` is empty or cannot be parsed.
    """

    # Reject empty or whitespace-only inputs before parsing.
    raw = iso_date.strip()
    if not raw:
        raise TimestampFormatError("timestamp must not be empty.")

    # Parse ISO-8601 string natively (Python 3.12+ supports trailing Z and offsets).
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise TimestampFormatError(f"Invalid ISO-8601 timestamp: {iso_date!r}.") from exc

    # Normalize timestamps to UTC and format deterministically.
    return parsed.astimezone(UTC).strftime("%Y%m%d_%H%M%S")


def extract_adr_spec_refs(text: str) -> tuple[str, ...]:
    """Extract unique ordered ADR and SPEC identifiers from commit text.

    Matches `\\b(?:ADR|SPEC)-\\d{3,4}\\b` preserving first-seen order.

    Args:
        text: Commit subject, body, or combined message text.

    Returns:
        Tuple of unique reference tags in first-occurrence order.
    """

    # Preserve first-occurrence ordering while removing duplicates.
    seen: set[str] = set()
    ordered: list[str] = []
    for match in _REF_PATTERN.findall(text):
        if match not in seen:
            seen.add(match)
            ordered.append(match)
    return tuple(ordered)


def toposort_commits(commits: Sequence[CommitRecord]) -> tuple[CommitRecord, ...]:
    """Order commits topologically honoring every parent including merge commits.

    Uses Kahn's algorithm with a min-heap keyed by `(iso_date, sha)`. Deduplicates
    by `sha` and appends any cycle members deterministically by `(iso_date, sha)`.

    Args:
        commits: Sequence of commit records from one or more branches.

    Returns:
        Topologically ordered tuple of unique `CommitRecord` instances.
    """

    # Deduplicate commits by SHA so graph edges reference unique nodes.
    unique: dict[str, CommitRecord] = {}
    for commit in commits:
        if commit.sha not in unique:
            unique[commit.sha] = commit

    if not unique:
        return ()

    # Build child adjacency lists and in-degree counts across ALL parents.
    children_by_parent: dict[str, list[str]] = {}
    in_degree: dict[str, int] = dict.fromkeys(unique, 0)
    for sha, commit in unique.items():
        for parent_sha in dict.fromkeys(commit.parents):
            if parent_sha in unique:
                children_by_parent.setdefault(parent_sha, []).append(sha)
                in_degree[sha] += 1

    # Seed priority queue with zero-in-degree commits ordered by (iso_date, sha).
    heap: list[tuple[str, str]] = [
        (unique[sha].iso_date, sha) for sha, deg in in_degree.items() if deg == 0
    ]
    heapq.heapify(heap)

    # Emit ready commits while unlocking children once all parents are emitted.
    ordered: list[CommitRecord] = []
    emitted: set[str] = set()
    while heap:
        _, sha = heapq.heappop(heap)
        ordered.append(unique[sha])
        emitted.add(sha)
        for child_sha in children_by_parent.get(sha, ()):
            in_degree[child_sha] -= 1
            if in_degree[child_sha] == 0:
                heapq.heappush(heap, (unique[child_sha].iso_date, child_sha))

    # Append any cycle participants deterministically so execution always terminates.
    remaining = [unique[sha] for sha in unique if sha not in emitted]
    remaining.sort(key=lambda c: (c.iso_date, c.sha))
    ordered.extend(remaining)

    return tuple(ordered)


def resolve_default_branch_name(
    target: str,
    head_branch: str | None,
    branch_names: Sequence[str],
) -> str:
    """Resolve the canonical default branch name from target, HEAD, and locals.

    Preference order: explicit non-`HEAD` target in `branch_names`, `head_branch`
    in `branch_names`, `"main"`, `"master"`, first branch name, or `target`.

    Args:
        target: Requested baseline ref or branch name.
        head_branch: Currently checked-out branch name, or None if detached.
        branch_names: Local branch names available in the repository.

    Returns:
        Resolved default branch name.
    """

    # Check explicit non-HEAD target first before consulting HEAD or defaults.
    if target != "HEAD" and target in branch_names:
        return target

    if head_branch is not None and head_branch in branch_names:
        return head_branch

    if "main" in branch_names:
        return "main"

    if "master" in branch_names:
        return "master"

    if branch_names:
        return branch_names[0]

    return target


__all__: list[str] = [
    "extract_adr_spec_refs",
    "format_filename_timestamp",
    "resolve_default_branch_name",
    "toposort_commits",
]
