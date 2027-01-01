"""Remote git probe and ephemeral bare clone infrastructure helpers.

Uses `shell=False`, `GIT_TERMINAL_PROMPT=0`, and `--` option-injection
delimiters to inspect remote branch tips without cloning and to clone bare
repositories into self-cleaning temporary directories.
"""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from atl.git_history.domain.errors import GitCommandError
from atl.git_history.domain.remote import parse_ls_remote_heads


def _non_interactive_env() -> dict[str, str]:
    """Return process environment disabling interactive git credential prompts."""
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def _summarize_failure(proc: subprocess.CompletedProcess[str]) -> str:
    """Extract a concise single-line summary from a failed git subprocess."""
    lines = (proc.stderr or proc.stdout).strip().splitlines()
    return lines[-1] if lines else f"exit code {proc.returncode}"


def probe_remote_branch_tips(url: str, *, timeout_seconds: float = 15.0) -> dict[str, str]:
    """Probe remote branch head SHAs using `git ls-remote --heads` without cloning.

    Args:
        url: Remote git repository URL.
        timeout_seconds: Maximum duration in seconds before aborting the probe.

    Returns:
        Mapping of `{branch_name: full_sha}` parsed from `refs/heads/*` lines.

    Raises:
        GitCommandError: If `git ls-remote` fails, times out, or cannot start.
    """
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--heads", "--", url],
            shell=False,
            env=_non_interactive_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitCommandError(f"git ls-remote failed for {url}: {exc}") from exc

    if proc.returncode != 0:
        raise GitCommandError(f"git ls-remote failed for {url}: {_summarize_failure(proc)}")

    return parse_ls_remote_heads(proc.stdout)


@contextmanager
def ephemeral_bare_clone(url: str, *, timeout_seconds: float = 120.0) -> Generator[Path]:
    """Clone a remote repository as a bare repo in a self-cleaning temp directory.

    Attempts a partial bare clone (`--filter=blob:limit=256k`) first and falls
    back to a plain `git clone --bare` if partial clone is rejected. Guarantees
    removal of the temporary directory inside `finally`.

    Args:
        url: Remote git repository URL.
        timeout_seconds: Maximum duration in seconds for the clone subprocess.

    Yields:
        Path to the temporary bare git repository directory.

    Raises:
        GitCommandError: If both clone attempts fail, time out, or cannot start.
    """
    tmp_dir = tempfile.TemporaryDirectory(prefix="atl-bare-")
    target = Path(tmp_dir.name) / "repo.git"
    env = _non_interactive_env()

    try:
        # Attempt partial bare clone first to minimize transient disk and network load.
        attempts = (
            ["git", "clone", "--bare", "--filter=blob:limit=256k", "--", url, str(target)],
            ["git", "clone", "--bare", "--", url, str(target)],
        )
        last_error = "unknown clone error"
        succeeded = False

        for cmd in attempts:
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            try:
                proc = subprocess.run(
                    cmd,
                    shell=False,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                last_error = str(exc)
                break
            if proc.returncode == 0:
                succeeded = True
                break
            last_error = _summarize_failure(proc)

        if not succeeded:
            raise GitCommandError(f"git clone --bare failed for {url}: {last_error}")

        yield target
    finally:
        tmp_dir.cleanup()


__all__: list[str] = ["ephemeral_bare_clone", "probe_remote_branch_tips"]
