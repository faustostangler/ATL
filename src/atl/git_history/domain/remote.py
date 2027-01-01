"""Pure parsers for remote git branch probes and GitHub repository URLs.

Functional Core module with zero I/O or subprocess side effects.
"""

import re

_HEADS_PREFIX = "refs/heads/"
_GITHUB_HTTP_RE = re.compile(
    r"^https?://github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?/*$",
    re.IGNORECASE,
)
_GITHUB_SSH_RE = re.compile(
    r"^git@github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?/*$",
    re.IGNORECASE,
)


def parse_ls_remote_heads(stdout: str) -> dict[str, str]:
    """Parse `git ls-remote --heads` output into `{branch_name: full_sha}`.

    Ignores blank lines, malformed lines missing a tab separator, empty SHAs,
    non-head references, and empty branch names.

    Args:
        stdout: Raw text emitted by `git ls-remote --heads`.

    Returns:
        Mapping of branch name to commit SHA.
    """
    heads: dict[str, str] = {}
    for line in stdout.splitlines():
        if "\t" not in line:
            continue
        sha_part, ref_part = line.split("\t", 1)
        sha = sha_part.strip()
        ref = ref_part.strip()
        if not sha or not ref.startswith(_HEADS_PREFIX):
            continue
        branch = ref[len(_HEADS_PREFIX) :]
        if not branch:
            continue
        heads[branch] = sha
    return heads


def parse_github_owner_repo(url: str) -> tuple[str, str] | None:
    """Extract `(owner, repo)` from a GitHub HTTPS, HTTP, or SCP SSH URL.

    Strips optional trailing slashes and `.git` suffix. Returns `None` for
    non-GitHub hosts, missing segments, or extra path depth.

    Args:
        url: Candidate GitHub repository URL.

    Returns:
        Tuple `(owner, repo)` when matched, otherwise `None`.
    """
    cleaned = url.strip()
    match = _GITHUB_HTTP_RE.match(cleaned) or _GITHUB_SSH_RE.match(cleaned)
    if match is None:
        return None
    return match.group(1), match.group(2)


__all__: list[str] = [
    "parse_github_owner_repo",
    "parse_ls_remote_heads",
]
