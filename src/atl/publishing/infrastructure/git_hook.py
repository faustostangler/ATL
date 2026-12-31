"""Idempotent Git post-commit hook installer for automatic Atlas syncing.

Writes a marked shell snippet to `<repo_root>/.git/hooks/post-commit` and marks
the hook executable while preserving any pre-existing hook body.
No import side effects occur when importing this module.
"""

import stat
from pathlib import Path

from atl.publishing.domain.errors import HookInstallError

HOOK_MARKER: str = "# ATL_CODE_ATLAS_HOOK"


def install_post_commit_hook(
    repo_root: Path,
    command: str = "atl sync",
) -> Path:
    """Install or verify an idempotent post-commit hook in `repo_root`.

    Args:
        repo_root: Root directory of the target Git repository.
        command: Shell command appended inside the marked hook block.

    Returns:
        Absolute path to the installed `.git/hooks/post-commit` script.

    Raises:
        HookInstallError: If `.git/hooks` does not exist or cannot be written.
    """

    hooks_dir = repo_root / ".git" / "hooks"
    if not hooks_dir.is_dir():
        raise HookInstallError(f"Git hooks directory not found at: {hooks_dir}")

    hook_path = hooks_dir / "post-commit"
    snippet = f"\n{HOOK_MARKER}\n{command}\n"

    # Read existing hook content when present to preserve user-defined steps.
    try:
        if hook_path.exists():
            existing = hook_path.read_text(encoding="utf-8")
            if HOOK_MARKER in existing:
                updated = existing
            else:
                updated = existing.rstrip("\n") + "\n" + snippet
        else:
            updated = "#!/bin/sh\n" + snippet

        hook_path.write_text(updated, encoding="utf-8")

        # Apply executable permission bits for owner, group, and others as allowed.
        current_mode = hook_path.stat().st_mode
        hook_path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError as exc:
        raise HookInstallError(f"Failed to install post-commit hook at {hook_path}: {exc}") from exc

    return hook_path


__all__: list[str] = ["HOOK_MARKER", "install_post_commit_hook"]
