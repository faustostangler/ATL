"""Subprocess-backed adapter implementing `GitRepositoryPort`.

Runs read-only local `git` CLI commands with `shell=False`, explicit `cwd`,
`--` path separators, UTF-8 replacement decoding, and `WORKTREE_REV` path
containment validation.
"""

import subprocess
from pathlib import Path

from atl.contracts.git_types import WORKTREE_REV, CommitRecord, FileChange
from atl.git_history.domain.dag import extract_adr_spec_refs
from atl.git_history.domain.errors import (
    GitCommandError,
    InvalidRevisionError,
    RepositoryNotFoundError,
)


class SubprocessGitAdapter:
    """Read-only git repository adapter backed by the local `git` executable.

    Attributes:
        _repo_root: Filesystem path to the target git repository root.
    """

    def __init__(self, repo_root: Path) -> None:
        """Initialize adapter targeting `repo_root`."""
        self._repo_root = repo_root
        self._is_bare: bool | None = None

    def _run_git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        """Execute a read-only git command scoped to `_repo_root`."""
        self._ensure_repository()
        proc = subprocess.run(
            ["git", *args],
            cwd=self._repo_root,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if check and proc.returncode != 0:
            raise GitCommandError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc

    def _ensure_repository(self) -> None:
        """Verify `_repo_root` exists and is a git work tree or bare repository."""
        if not self._repo_root.exists() or not self._repo_root.is_dir():
            raise RepositoryNotFoundError(f"Repository path does not exist: {self._repo_root}")

        probe = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree", "--is-bare-repository"],
            cwd=self._repo_root,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        lines = [line.strip() for line in probe.stdout.splitlines() if line.strip()]
        is_work_tree = len(lines) >= 1 and lines[0] == "true"
        is_bare = len(lines) >= 2 and lines[1] == "true"
        if probe.returncode != 0 or (not is_work_tree and not is_bare):
            raise RepositoryNotFoundError(f"Not a git repository: {self._repo_root}")
        self._is_bare = is_bare

    def _resolve_worktree_path(self, repo_path: str) -> Path | None:
        """Resolve `repo_path` inside `_repo_root`, returning None if unsafe."""
        if not repo_path or "\x00" in repo_path or "\\" in repo_path:
            return None
        if repo_path.startswith("/") or ".." in repo_path.split("/"):
            return None

        root_resolved = self._repo_root.resolve()
        candidate = (root_resolved / repo_path).resolve()
        if not candidate.is_relative_to(root_resolved):
            return None
        return candidate

    def _list_commit_changed_files(
        self,
        sha: str,
        *,
        is_merge: bool = False,
    ) -> tuple[FileChange, ...]:
        """Return changed `FileChange` entries for a single commit SHA.

        Uses combined diff (`--cc`) for merge commits so clean merges emit an
        empty tuple and conflict-resolution merges emit only files modified
        directly by the merge commit. Non-merge commits enable rename detection
        (`-M`) and capture `previous_path`.
        """

        # Select merge-aware combined diff or standard root/rename diff arguments.
        if is_merge:
            args = ("diff-tree", "--no-commit-id", "--name-status", "-r", "-M", "--cc", sha)
        else:
            args = ("diff-tree", "--no-commit-id", "--name-status", "-r", "--root", "-M", sha)
        proc = self._run_git(*args)

        # Parse tab-separated status entries, skipping non-entry lines.
        changes: list[FileChange] = []
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            raw_status = parts[0].strip()
            if raw_status.startswith(("R", "C")) and len(parts) >= 3:
                status = raw_status
                previous_path: str | None = parts[1]
                repo_path = parts[2]
            elif len(parts) >= 2:
                status = raw_status
                previous_path = None
                repo_path = parts[-1]
            else:
                continue
            changes.append(
                FileChange(status=status, repo_path=repo_path, previous_path=previous_path)
            )
        return tuple(changes)

    def list_local_branches(self) -> tuple[str, ...]:
        """Return sorted local branch names under `refs/heads`."""
        proc = self._run_git("for-each-ref", "--format=%(refname:short)", "refs/heads")
        branches = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        return tuple(sorted(branches))

    def get_current_branch(self) -> str | None:
        """Return the checked-out branch name, or None when HEAD is detached."""
        proc = self._run_git("symbolic-ref", "--quiet", "--short", "HEAD", check=False)
        if proc.returncode != 0:
            return None
        name = proc.stdout.strip()
        return name or None

    def resolve_ref(self, ref: str) -> str:
        """Resolve a branch, tag, or revision expression to a full commit SHA."""
        proc = self._run_git("rev-parse", "--verify", f"{ref}^{{commit}}", check=False)
        if proc.returncode != 0:
            raise InvalidRevisionError(f"Cannot resolve revision: {ref}")
        return proc.stdout.strip()

    def list_commits_for_ref(
        self,
        target: str,
        base: str | None = None,
        commit_cache: dict[str, CommitRecord] | None = None,
        max_commits: int | None = None,
    ) -> tuple[CommitRecord, ...]:
        """Return commits reachable from `target` (excluding `base` if provided)."""
        target_sha = self.resolve_ref(target)
        rev_range = f"{self.resolve_ref(base)}..{target_sha}" if base else target_sha
        fmt = "%H%x1f%h%x1f%P%x1f%aI%x1f%at%x1f%an%x1f%s%x1f%b%x1e"
        args = ["log", "--reverse", f"--format={fmt}"]
        if max_commits is not None and max_commits > 0:
            args.extend(["-n", str(max_commits)])
        args.append(rev_range)
        proc = self._run_git(*args)

        # Hydrate each raw record while reusing entries stored in commit_cache.
        commits: list[CommitRecord] = []
        for raw in proc.stdout.split("\x1e"):
            raw = raw.strip()
            if not raw:
                continue
            fields = raw.split("\x1f")
            sha, short_sha, parents_str, iso_date, epoch_str, author, subject = fields[:7]
            if commit_cache is not None and sha in commit_cache:
                commits.append(commit_cache[sha])
                continue
            body = fields[7].strip() if len(fields) > 7 else ""
            parents = tuple(parents_str.split()) if parents_str.strip() else ()
            parent = parents[0] if parents else None
            refs = extract_adr_spec_refs(f"{subject}\n{body}")
            changed_files = self._list_commit_changed_files(sha, is_merge=len(parents) >= 2)
            record = CommitRecord(
                sha=sha,
                short_sha=short_sha,
                parent=parent,
                parents=parents,
                iso_date=iso_date.strip(),
                file_ts=max(0, int(epoch_str.strip())),
                author=author.strip(),
                subject=subject.strip(),
                body=body,
                refs=refs,
                changed_files=changed_files,
            )
            if commit_cache is not None:
                commit_cache[sha] = record
            commits.append(record)
        return tuple(commits)

    def list_tree_files(self, rev: str, prefix: str = "") -> tuple[str, ...]:
        """Return sorted repo-relative POSIX paths under `prefix` at `rev`."""
        self._ensure_repository()

        # Enumerate live working-tree files safely inside repository root.
        if rev == WORKTREE_REV:
            root_resolved = self._repo_root.resolve()
            if prefix not in ("", "."):
                target_dir = self._resolve_worktree_path(prefix)
                if target_dir is None or not target_dir.exists():
                    return ()
            else:
                target_dir = root_resolved
            files: list[str] = []
            for path in target_dir.rglob("*"):
                if path.is_file() and ".git" not in path.parts:
                    resolved = path.resolve()
                    if resolved.is_relative_to(root_resolved):
                        files.append(resolved.relative_to(root_resolved).as_posix())
            return tuple(sorted(files))

        # Enumerate tracked files at committed revision with `--` path separator.
        args = ["ls-tree", "-r", "--name-only", rev]
        if prefix not in ("", "."):
            args.extend(["--", prefix])
        proc = self._run_git(*args, check=False)
        if proc.returncode != 0:
            return ()
        return tuple(sorted(line.strip() for line in proc.stdout.splitlines() if line.strip()))

    def read_file_at_rev(self, rev: str, repo_path: str) -> str | None:
        """Return UTF-8 text of `repo_path` at `rev`, or None if absent or unsafe."""
        self._ensure_repository()

        # Enforce repository-root containment for live WORKTREE reads.
        if rev == WORKTREE_REV:
            resolved = self._resolve_worktree_path(repo_path)
            if resolved is None or not resolved.is_file():
                return None
            return resolved.read_text(encoding="utf-8", errors="replace")

        proc = self._run_git("show", f"{rev}:{repo_path}", check=False)
        if proc.returncode != 0:
            return None
        return proc.stdout

    def get_head_info(self) -> tuple[str, bool]:
        """Return `(short_head_sha, is_working_tree_dirty)`."""
        short_sha = self._run_git("rev-parse", "--short", "HEAD").stdout.strip()
        if self._is_bare:
            return short_sha, False
        status = self._run_git("status", "--porcelain").stdout
        return short_sha, bool(status.strip())


__all__: list[str] = ["SubprocessGitAdapter"]
