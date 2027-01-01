"""Unit tests for GitHubApiRepositoryAdapter using mocked stdlib urllib."""

from __future__ import annotations

import base64
import io
import json
import urllib.error
from typing import Any
from unittest.mock import patch

import pytest

from atl.git_history.domain.errors import GitCommandError, InvalidRevisionError
from atl.git_history.infrastructure.github_api_git import GitHubApiRepositoryAdapter


class _FakeHttpResponse:
    """Minimal context-manager HTTP response stub for urllib.request.urlopen."""

    def __init__(self, payload: Any) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_github_api_adapter_branches_commits_and_blob_dedup() -> None:
    """Adapter lists branches/commits, reads files, and caches blobs by blob_sha."""
    content_b64 = base64.b64encode(b"VALUE = 42\n").decode("ascii")
    requests_seen: list[tuple[str, str | None]] = []

    def _fake_urlopen(req: Any, timeout: float = 15.0) -> _FakeHttpResponse:
        url = req.full_url
        auth = req.headers.get("Authorization")
        requests_seen.append((url, auth))
        if url.endswith("/repos/octo/demo"):
            return _FakeHttpResponse({"default_branch": "main"})
        if "/branches" in url:
            return _FakeHttpResponse(
                [
                    {"name": "main", "commit": {"sha": "a" * 40}},
                    {"name": "dev", "commit": {"sha": "b" * 40}},
                ]
            )
        if "/commits?" in url:
            return _FakeHttpResponse(
                [
                    {
                        "sha": "a" * 40,
                        "parents": [{"sha": "0" * 40}],
                        "commit": {
                            "author": {"name": "Octo", "date": "2026-01-02T00:00:00Z"},
                            "message": "feat: second (ADR-0001)",
                        },
                    },
                    {
                        "sha": "0" * 40,
                        "parents": [],
                        "commit": {
                            "author": {"name": "Octo", "date": "2026-01-01T00:00:00Z"},
                            "message": "feat: initial",
                        },
                    },
                ]
            )
        if "/git/trees/" in url:
            return _FakeHttpResponse(
                {
                    "tree": [
                        {"path": "src/pkg/app.py", "type": "blob", "sha": "blob123"},
                        {"path": "src/pkg", "type": "tree", "sha": "tree123"},
                    ]
                }
            )
        if "/git/blobs/blob123" in url:
            return _FakeHttpResponse({"encoding": "base64", "content": content_b64})
        raise AssertionError(f"Unexpected URL: {url}")

    adapter = GitHubApiRepositoryAdapter("octo", "demo", token="secret_tok", max_commits=10)
    with patch(
        "atl.git_history.infrastructure.github_api_git.urllib.request.urlopen",
        side_effect=_fake_urlopen,
    ):
        assert adapter.list_local_branches() == ("dev", "main")
        assert adapter.get_current_branch() == "main"
        assert adapter.resolve_ref("main") == "a" * 40
        assert adapter.get_head_info() == ("aaaaaaa", False)

        commits = adapter.list_commits_for_ref("main", max_commits=5)
        assert [c.sha for c in commits] == ["0" * 40, "a" * 40]
        assert commits[1].refs == ("ADR-0001",)

        assert adapter.list_tree_files("a" * 40, "src") == ("src/pkg/app.py",)
        assert adapter.read_file_at_rev("a" * 40, "src/pkg/app.py") == "VALUE = 42\n"
        # Second commit shares same blob_sha; blob endpoint must not be called twice.
        assert adapter.read_file_at_rev("0" * 40, "src/pkg/app.py") == "VALUE = 42\n"

    blob_calls = [url for url, _ in requests_seen if "/git/blobs/blob123" in url]
    assert len(blob_calls) == 1
    assert all(auth == "Bearer secret_tok" for _, auth in requests_seen)


@pytest.mark.parametrize("status_code", [403, 429])
def test_github_api_adapter_maps_rate_limit_without_leaking_token(status_code: int) -> None:
    """HTTP 403 and 429 raise descriptive GitCommandError without echoing token."""
    secret = "ghp_super_secret_token_value"

    def _raise_http(req: Any, timeout: float = 15.0) -> Any:
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=status_code,
            msg="rate limit exceeded",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"message": "rate limit"}'),
        )

    adapter = GitHubApiRepositoryAdapter("octo", "demo", token=secret)
    with (
        patch(
            "atl.git_history.infrastructure.github_api_git.urllib.request.urlopen",
            side_effect=_raise_http,
        ),
        pytest.raises(GitCommandError, match="rate limit") as exc_info,
    ):
        adapter.list_local_branches()

    assert secret not in str(exc_info.value)


def test_github_api_adapter_maps_missing_ref_to_invalid_revision() -> None:
    """HTTP 404 on commit lookup raises InvalidRevisionError."""

    def _stub_urlopen(req: Any, timeout: float = 15.0) -> Any:
        if "/branches" in req.full_url:
            return _FakeHttpResponse([])
        raise urllib.error.HTTPError(
            url=req.full_url,
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"message": "Not Found"}'),
        )

    adapter = GitHubApiRepositoryAdapter("octo", "demo")
    with (
        patch(
            "atl.git_history.infrastructure.github_api_git.urllib.request.urlopen",
            side_effect=_stub_urlopen,
        ),
        pytest.raises(InvalidRevisionError),
    ):
        adapter.resolve_ref("no-such-branch")
