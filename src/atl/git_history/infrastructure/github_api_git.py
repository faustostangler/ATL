"""Stdlib GitHub REST API adapter implementing `GitRepositoryPort`.

Provides read-only fallback repository inspection when bare cloning fails on a
GitHub URL, using `urllib.request`, memoized tree and `blob_sha` caches, and
secret-safe `GitCommandError` reporting on HTTP `403`/`429` rate limits.
"""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from atl.contracts.git_types import WORKTREE_REV, CommitRecord
from atl.git_history.domain.dag import extract_adr_spec_refs
from atl.git_history.domain.errors import GitCommandError, InvalidRevisionError

_API_BASE = "https://api.github.com"
_FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$", re.IGNORECASE)


class GitHubApiRepositoryAdapter:
    """Read-only `GitRepositoryPort` backed by the GitHub REST API v3.

    Attributes:
        _owner: Repository owner login or organization name.
        _repo: Repository name.
        _token: Optional bearer token sent only in the `Authorization` header.
        _max_commits: Default upper bound on commits fetched per branch.
        _timeout_seconds: Per-request HTTP timeout in seconds.
    """

    def __init__(
        self,
        owner: str,
        repo: str,
        *,
        token: str | None = None,
        max_commits: int = 40,
        timeout_seconds: float = 15.0,
    ) -> None:
        """Initialize adapter targeting `owner/repo` on github.com."""
        self._owner = owner
        self._repo = repo
        env_token = os.environ.get("ATL_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN") or None
        self._token = token if token is not None else env_token
        self._max_commits = max_commits
        self._timeout_seconds = timeout_seconds
        self._default_branch: str | None = None
        self._branch_tips: dict[str, str] | None = None
        self._tree_cache: dict[str, dict[str, str]] = {}
        self._blob_cache: dict[str, str] = {}

    def _sanitize_message(self, message: str) -> str:
        """Strip any configured bearer token from outward-facing error messages."""
        if self._token and self._token in message:
            return message.replace(self._token, "***")
        return message

    def _get_json(self, path: str, *, not_found_is_none: bool = False) -> Any:
        """Issue an authenticated or anonymous GET request returning parsed JSON."""
        url = f"{_API_BASE}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "atl-code-atlas",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            if err.code in (403, 429):
                raise GitCommandError(
                    f"GitHub API rate limit or access denied (HTTP {err.code}) "
                    f"for {self._owner}/{self._repo}. Set ATL_GITHUB_TOKEN to increase quota."
                ) from err
            if not_found_is_none and err.code == 404:
                return None
            detail = self._sanitize_message(str(err))
            raise GitCommandError(
                f"GitHub API request failed (HTTP {err.code}) for {self._owner}/{self._repo}: "
                f"{detail}"
            ) from err
        except (urllib.error.URLError, OSError) as err:
            detail = self._sanitize_message(str(err))
            raise GitCommandError(
                f"GitHub API request failed for {self._owner}/{self._repo}: {detail}"
            ) from err

        try:
            return json.loads(raw)
        except json.JSONDecodeError as err:
            raise GitCommandError(
                f"Invalid JSON from GitHub API for {self._owner}/{self._repo}"
            ) from err

    def _load_branch_tips(self) -> dict[str, str]:
        """Fetch and cache `{branch_name: tip_sha}` from GitHub branches endpoint."""
        if self._branch_tips is not None:
            return self._branch_tips
        data = self._get_json(f"/repos/{self._owner}/{self._repo}/branches?per_page=100")
        tips: dict[str, str] = {}
        if isinstance(data, list):
            for entry in data:
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name")
                commit_obj = entry.get("commit")
                sha = commit_obj.get("sha") if isinstance(commit_obj, dict) else None
                if isinstance(name, str) and isinstance(sha, str) and name and sha:
                    tips[name] = sha
        self._branch_tips = tips
        return tips

    def list_branch_tips(self) -> dict[str, str]:
        """Return `{branch_name: tip_sha}` for zero-clone freshness checks."""
        return dict(self._load_branch_tips())

    def list_local_branches(self) -> tuple[str, ...]:
        """Return sorted branch names fetched from GitHub."""
        return tuple(sorted(self._load_branch_tips().keys()))

    def get_current_branch(self) -> str | None:
        """Return the repository default branch name from GitHub metadata."""
        if self._default_branch is not None:
            return self._default_branch
        data = self._get_json(f"/repos/{self._owner}/{self._repo}")
        default_branch = data.get("default_branch") if isinstance(data, dict) else None
        if isinstance(default_branch, str) and default_branch:
            self._default_branch = default_branch
            return default_branch
        return None

    def resolve_ref(self, ref: str) -> str:
        """Resolve a branch name, HEAD, full SHA, or revision string to a full commit SHA."""
        if _FULL_SHA_RE.fullmatch(ref):
            return ref.lower()

        if ref == "HEAD":
            default_branch = self.get_current_branch()
            if default_branch is None:
                raise InvalidRevisionError(f"Cannot resolve revision: {ref}")
            ref = default_branch

        tips = self._load_branch_tips()
        if ref in tips:
            return tips[ref]

        quoted = urllib.parse.quote(ref, safe="")
        data = self._get_json(
            f"/repos/{self._owner}/{self._repo}/commits/{quoted}",
            not_found_is_none=True,
        )
        if not isinstance(data, dict) or not isinstance(data.get("sha"), str):
            raise InvalidRevisionError(f"Cannot resolve revision: {ref}")
        sha_val: str = data["sha"]
        return sha_val

    def _parse_iso_epoch(self, iso_date: str) -> int:
        """Parse an ISO-8601 timestamp string into non-negative Unix seconds."""
        if not iso_date:
            return 0
        try:
            return max(0, int(datetime.fromisoformat(iso_date.replace("Z", "+00:00")).timestamp()))
        except ValueError:
            return 0

    def list_commits_for_ref(
        self,
        target: str,
        base: str | None = None,
        commit_cache: dict[str, CommitRecord] | None = None,
        max_commits: int | None = None,
        include_changed_files: bool = True,
    ) -> tuple[CommitRecord, ...]:
        """Return bounded commits reachable from `target` ordered oldest-to-newest."""
        _ = include_changed_files
        target_sha = self.resolve_ref(target)
        base_sha = self.resolve_ref(base) if base else None
        limit = max_commits if (max_commits is not None and max_commits > 0) else self._max_commits

        # Paginate GitHub commits list endpoint up to the effective commit budget.
        collected: list[CommitRecord] = []
        page = 1
        while len(collected) < limit:
            per_page = min(100, limit - len(collected))
            quoted_sha = urllib.parse.quote(target_sha, safe="")
            data = self._get_json(
                f"/repos/{self._owner}/{self._repo}/commits"
                f"?sha={quoted_sha}&per_page={per_page}&page={page}"
            )
            if not isinstance(data, list) or not data:
                break

            reached_base = False
            for item in data:
                if not isinstance(item, dict):
                    continue
                sha = str(item.get("sha", ""))
                if not sha:
                    continue
                if base_sha is not None and sha == base_sha:
                    reached_base = True
                    break
                if commit_cache is not None and sha in commit_cache:
                    collected.append(commit_cache[sha])
                    continue

                raw_parents = item.get("parents")
                parents = (
                    tuple(
                        p["sha"]
                        for p in raw_parents
                        if isinstance(p, dict) and isinstance(p.get("sha"), str)
                    )
                    if isinstance(raw_parents, list)
                    else ()
                )
                raw_commit = item.get("commit")
                commit_info: dict[str, Any] = raw_commit if isinstance(raw_commit, dict) else {}
                raw_author = commit_info.get("author")
                author_info: dict[str, Any] = raw_author if isinstance(raw_author, dict) else {}
                iso_date = str(author_info.get("date", "")).strip()
                author = str(author_info.get("name", "")).strip()
                message = str(commit_info.get("message", "")).strip()
                subject, _, body = message.partition("\n")
                record = CommitRecord(
                    sha=sha,
                    short_sha=sha[:7],
                    parent=parents[0] if parents else None,
                    parents=parents,
                    iso_date=iso_date,
                    file_ts=self._parse_iso_epoch(iso_date),
                    author=author,
                    subject=subject.strip(),
                    body=body.strip(),
                    refs=extract_adr_spec_refs(message),
                    changed_files=(),
                )
                if commit_cache is not None:
                    commit_cache[sha] = record
                collected.append(record)

            if reached_base or len(data) < per_page:
                break
            page += 1

        collected.reverse()
        return tuple(collected)

    def _get_tree(self, rev: str) -> dict[str, str]:
        """Fetch and memoize `{repo_path: blob_sha}` for a revision."""
        rev_sha = self.resolve_ref(rev)
        cached = self._tree_cache.get(rev_sha)
        if cached is not None:
            return cached

        quoted = urllib.parse.quote(rev_sha, safe="")
        data = self._get_json(
            f"/repos/{self._owner}/{self._repo}/git/trees/{quoted}?recursive=1",
            not_found_is_none=True,
        )
        mapping: dict[str, str] = {}
        if isinstance(data, dict) and isinstance(data.get("tree"), list):
            for entry in data["tree"]:
                if not isinstance(entry, dict) or entry.get("type") != "blob":
                    continue
                path = entry.get("path")
                blob_sha = entry.get("sha")
                if isinstance(path, str) and isinstance(blob_sha, str) and path and blob_sha:
                    mapping[path] = blob_sha
        self._tree_cache[rev_sha] = mapping
        return mapping

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative POSIX paths under `prefix` at `rev`."""
        if rev == WORKTREE_REV:
            return ()
        tree = self._get_tree(rev)
        if prefix in ("", "."):
            return tuple(sorted(tree.keys()))
        normalized = prefix.rstrip("/")
        return tuple(
            sorted(path for path in tree if path == normalized or path.startswith(f"{normalized}/"))
        )

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, reusing `blob_sha` cache."""
        if rev == WORKTREE_REV:
            return None
        tree = self._get_tree(rev)
        blob_sha = tree.get(repo_path)
        if blob_sha is None:
            return None

        # Return memoized decoded content when blob_sha was already fetched.
        cached = self._blob_cache.get(blob_sha)
        if cached is not None:
            return cached

        data = self._get_json(
            f"/repos/{self._owner}/{self._repo}/git/blobs/{blob_sha}",
            not_found_is_none=True,
        )
        if not isinstance(data, dict):
            return None
        content_raw = data.get("content")
        encoding = data.get("encoding")
        if not isinstance(content_raw, str):
            return None
        if encoding == "base64":
            decoded = base64.b64decode(content_raw).decode("utf-8", errors="replace")
        else:
            decoded = content_raw
        self._blob_cache[blob_sha] = decoded
        return decoded

    def get_head_info(self) -> tuple[str, bool]:
        """Return `(short_head_sha, False)` for the remote default branch."""
        return self.resolve_ref("HEAD")[:7], False


__all__: list[str] = ["GitHubApiRepositoryAdapter"]
