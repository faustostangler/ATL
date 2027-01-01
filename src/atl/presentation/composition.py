"""Composition Root and repository layout detection for ATL.

Wires all four independent Hexagonal bounded contexts (`git_history`,
`code_analysis`, `atlas_synthesis`, `publishing`) together without introducing
cross-context imports inside bounded contexts.
"""

import threading
import time
import tomllib
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.application.use_cases import SynthesizeAtlasUseCase
from atl.atlas_synthesis.domain.metrics import derive_brand_mark
from atl.atlas_synthesis.infrastructure.json_writer import JsonAtlasWriter
from atl.code_analysis.application.use_cases import BuildRepoSnapshotUseCase
from atl.code_analysis.domain.diff_engine import diff_snapshots, update_lineage
from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import AtlasStats, ZonePolicy
from atl.contracts.git_types import WORKTREE_REV, CommitRecord
from atl.git_history.application.ports import GitRepositoryPort
from atl.git_history.application.use_cases import CollectBranchGraphUseCase
from atl.git_history.infrastructure.subprocess_git import SubprocessGitAdapter
from atl.publishing.application.use_cases import (
    PublishCockpitUseCase,
    PublishDossiersUseCase,
)
from atl.publishing.infrastructure.assets import PackageAssetLoader
from atl.publishing.infrastructure.filesystem import FilesystemWriter, JsonStateCache
from atl.publishing.infrastructure.git_hook import install_post_commit_hook
from atl.publishing.infrastructure.http_server import (
    create_workspace_server,
    serve_atlas_directory,
)


@dataclass(frozen=True, slots=True)
class RepoLayout:
    """Detected repository layout metadata consumed by `AtlasOrchestrator`."""

    repo_root: Path
    repo_name: str
    brand_mark: str
    src_root: str
    root_pkg: str
    tests_root: str


def _scan_package_root(repo_root: Path) -> tuple[str, str]:
    """Scan `src/<pkg>/__init__.py` or `<pkg>/__init__.py` as fallback layout."""
    src_dir = repo_root / "src"
    if src_dir.is_dir():
        for child in sorted(src_dir.iterdir()):
            if child.is_dir() and (child / "__init__.py").is_file():
                return "src", child.name

    for child in sorted(repo_root.iterdir()):
        if (
            child.is_dir()
            and not child.name.startswith(".")
            and child.name not in {"tests", "test", "docs", "sandbox", "dist", "build"}
            and (child / "__init__.py").is_file()
        ):
            return ".", child.name

    return "src", repo_root.name.replace("-", "_")


def _apply_pyproject_overrides(
    data: dict[str, Any],
    repo_name: str,
    src_root: str,
    root_pkg: str,
    tests_root: str,
) -> tuple[str, str | None, str, str, str]:
    """Apply optional `pyproject.toml` and `[tool.atl]` metadata overrides."""
    brand_mark: str | None = None
    project_tbl = data.get("project")
    if isinstance(project_tbl, dict) and isinstance(project_tbl.get("name"), str):
        repo_name = project_tbl["name"]

    hatch_packages = (
        data.get("tool", {})
        .get("hatch", {})
        .get("build", {})
        .get("targets", {})
        .get("wheel", {})
        .get("packages", [])
    )
    if isinstance(hatch_packages, list) and hatch_packages:
        first_pkg = str(hatch_packages[0]).strip("/")
        parts = first_pkg.split("/")
        if len(parts) >= 2:
            src_root = "/".join(parts[:-1])
            root_pkg = parts[-1]
        elif len(parts) == 1 and parts[0]:
            src_root = "."
            root_pkg = parts[0]

    atl_tbl = data.get("tool", {}).get("atl", {})
    if isinstance(atl_tbl, dict):
        if isinstance(atl_tbl.get("repo_name"), str):
            repo_name = atl_tbl["repo_name"]
        if isinstance(atl_tbl.get("brand_mark"), str):
            brand_mark = atl_tbl["brand_mark"]
        if isinstance(atl_tbl.get("src_root"), str):
            src_root = atl_tbl["src_root"]
        if isinstance(atl_tbl.get("root_pkg"), str):
            root_pkg = atl_tbl["root_pkg"]
        if isinstance(atl_tbl.get("tests_root"), str):
            tests_root = atl_tbl["tests_root"]

    return repo_name, brand_mark, src_root, root_pkg, tests_root


def detect_repo_layout_from_git(
    git_repo: GitRepositoryPort,
    rev: str,
    fallback_name: str,
    repo_root: Path,
) -> RepoLayout:
    """Detect repository layout directly from a `GitRepositoryPort` revision tree."""
    tree_files = git_repo.list_tree_files(rev)
    file_set = set(tree_files)
    repo_name = fallback_name
    src_root = "src"
    root_pkg = fallback_name.replace("-", "_")
    tests_root = "tests" if any(p.startswith("tests/") for p in file_set) else "test"

    # Infer Python package root from `src/<pkg>/__init__.py` or top-level `<pkg>/__init__.py`.
    src_pkgs = sorted(
        parts[1]
        for path in tree_files
        if len(parts := path.split("/")) == 3 and parts[0] == "src" and parts[2] == "__init__.py"
    )
    if src_pkgs:
        src_root, root_pkg = "src", src_pkgs[0]
    else:
        skip = {"tests", "test", "docs", "sandbox", "dist", "build"}
        top_pkgs = sorted(
            parts[0]
            for path in tree_files
            if len(parts := path.split("/")) == 2
            and not parts[0].startswith(".")
            and parts[0] not in skip
            and parts[1] == "__init__.py"
        )
        if top_pkgs:
            src_root, root_pkg = ".", top_pkgs[0]

    # Apply optional pyproject.toml metadata read straight from git tree.
    brand_mark: str | None = None
    pyproject_text = git_repo.read_file_at_rev(rev, "pyproject.toml")
    if pyproject_text is not None:
        try:
            data = tomllib.loads(pyproject_text)
        except tomllib.TOMLDecodeError:
            data = {}
        repo_name, brand_mark, src_root, root_pkg, tests_root = _apply_pyproject_overrides(
            data,
            repo_name,
            src_root,
            root_pkg,
            tests_root,
        )

    return RepoLayout(
        repo_root=repo_root,
        repo_name=repo_name,
        brand_mark=brand_mark or derive_brand_mark(repo_name),
        src_root=src_root,
        root_pkg=root_pkg,
        tests_root=tests_root,
    )


def detect_repo_layout(repo_root: Path) -> RepoLayout:
    """Detect repository name, brand mark, source root, package, and tests root."""
    root = repo_root.resolve()
    repo_name = root.name
    src_root, root_pkg = _scan_package_root(root)
    tests_root = "tests" if (root / "tests").is_dir() else "test"
    brand_mark: str | None = None

    # Read optional pyproject.toml metadata and [tool.atl] overrides when present.
    pyproject_path = root / "pyproject.toml"
    if pyproject_path.is_file():
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
            data = {}
        repo_name, brand_mark, src_root, root_pkg, tests_root = _apply_pyproject_overrides(
            data,
            repo_name,
            src_root,
            root_pkg,
            tests_root,
        )

    return RepoLayout(
        repo_root=root,
        repo_name=repo_name,
        brand_mark=brand_mark or derive_brand_mark(repo_name),
        src_root=src_root,
        root_pkg=root_pkg,
        tests_root=tests_root,
    )


class AtlasOrchestrator:
    """Composition Root orchestrating the end-to-end ATL pipeline."""

    def __init__(self, repo_root: Path | None = None) -> None:
        """Bind orchestrator to target repository root (defaults to cwd)."""
        self._repo_root = (repo_root or Path.cwd()).resolve()

    def _resolve_target(self, git_repo: GitRepositoryPort, target: str) -> str:
        """Fall back to current branch or HEAD when default 'main' is absent."""
        if target != "main":
            return target
        local_branches = git_repo.list_local_branches()
        if "main" in local_branches:
            return "main"
        return git_repo.get_current_branch() or "HEAD"

    def synthesize_payload(
        self,
        *,
        target: str = "main",
        all_branches: bool = True,
        base: str | None = None,
        include_worktree: bool = False,
        out_path: Path | None = None,
        git_repo_override: GitRepositoryPort | None = None,
        layout_override: RepoLayout | None = None,
        max_commits: int | None = None,
    ) -> tuple[
        dict[str, Any],
        RepoLayout,
        ZonePolicy,
        list[CommitRecord],
        list[RepoSnapshot],
        list[list[SymbolDelta]],
    ]:
        """Collect git history, extract snapshots, and synthesize Atlas JSON payload."""
        layout = layout_override or detect_repo_layout(self._repo_root)
        git_repo: GitRepositoryPort = git_repo_override or SubprocessGitAdapter(layout.repo_root)
        resolved_target = self._resolve_target(git_repo, target)
        zone_policy = ZonePolicy.default_hexagonal(layout.root_pkg)

        # Collect deduplicated multi-branch commit DAG and branch lineage metadata.
        commits_tuple, branches_tuple = CollectBranchGraphUseCase(git_repo).execute(
            default_target=resolved_target,
            all_branches=all_branches,
            base=base,
            max_commits=max_commits,
        )
        commits: list[CommitRecord] = list(commits_tuple)

        # Build AST snapshots and parent-relative symbol deltas for each commit.
        snapshot_builder = BuildRepoSnapshotUseCase(
            file_source=git_repo,
            extractors=(PythonAstExtractor(),),
            zone_policy=zone_policy,
        )
        snapshot_by_sha: dict[str, RepoSnapshot] = {}
        snapshots: list[RepoSnapshot] = []
        deltas_list: list[list[SymbolDelta]] = []
        lineage: dict[tuple[str, str, str], dict[str, str]] = {}

        for commit in commits:
            snap = snapshot_builder.execute(
                rev=commit.sha,
                src_root=layout.src_root,
                tests_root=layout.tests_root,
                root_pkg=layout.root_pkg,
            )
            parent_snap = snapshot_by_sha.get(commit.parent) if commit.parent else None
            deltas = diff_snapshots(parent_snap, snap)
            update_lineage(lineage, commit, deltas)
            snapshot_by_sha[commit.sha] = snap
            snapshots.append(snap)
            deltas_list.append(deltas)

        # Attach optional live working-tree snapshot to active branch tip.
        if include_worktree and commits:
            wt_commit = CommitRecord(
                sha=WORKTREE_REV,
                short_sha=WORKTREE_REV,
                parent=commits[-1].sha,
                parents=(commits[-1].sha,),
                iso_date="Uncommitted working tree",
                file_ts=commits[-1].file_ts,
                author="local",
                subject="Working tree (uncommitted changes)",
                body="",
                refs=(),
                changed_files=(),
            )
            wt_snap = snapshot_builder.execute(
                rev=WORKTREE_REV,
                src_root=layout.src_root,
                tests_root=layout.tests_root,
                root_pkg=layout.root_pkg,
            )
            wt_deltas = diff_snapshots(snapshot_by_sha.get(commits[-1].sha), wt_snap)
            commits.append(wt_commit)
            snapshots.append(wt_snap)
            deltas_list.append(wt_deltas)

        # Synthesize schema v1.1 JSON payload (writing to disk only when out_path is given).
        payload = SynthesizeAtlasUseCase(
            source_reader=git_repo,
            store=JsonAtlasWriter(),
        ).execute(
            commits=commits,
            snapshots=snapshots,
            deltas_list=deltas_list,
            external_lineage=lineage,
            branches=branches_tuple,
            repo_name=layout.repo_name,
            brand_mark=layout.brand_mark,
            repo_root=layout.repo_root.as_posix(),
            root_pkg=layout.root_pkg,
            zone_policy=zone_policy,
            out_path=out_path,
        )
        return payload, layout, zone_policy, commits, snapshots, deltas_list

    def run_sync(
        self,
        *,
        out_dir: Path,
        target: str = "main",
        all_branches: bool = True,
        base: str | None = None,
        include_worktree: bool = False,
        markdown: bool = False,
        clean: bool = False,
    ) -> AtlasStats:
        """Collect git history, analyze snapshots, synthesize JSON, and publish Cockpit."""
        writer = FilesystemWriter()
        if clean:
            writer.clean_dir(out_dir)

        payload, layout, zone_policy, commits, snapshots, deltas_list = self.synthesize_payload(
            target=target,
            all_branches=all_branches,
            base=base,
            include_worktree=include_worktree,
            out_path=out_dir / "atlas_data.json",
        )

        PublishCockpitUseCase(PackageAssetLoader(), writer).execute(
            payload=payload,
            out_path=out_dir / "atlas.html",
        )

        # Optionally generate Markdown/Mermaid dossier documentation.
        if markdown:
            PublishDossiersUseCase(writer).execute(
                out_dir=out_dir,
                commits=commits,
                snapshots=snapshots,
                deltas_list=deltas_list,
                repo_name=layout.repo_name,
                src_root=layout.src_root,
                root_pkg=layout.root_pkg,
                zone_policy=zone_policy,
            )

        git_repo = SubprocessGitAdapter(layout.repo_root)
        short_head, _ = git_repo.get_head_info()
        JsonStateCache().save(out_dir, {"head_sha": short_head}, short_head)

        latest_snap = snapshots[-1] if snapshots else RepoSnapshot(rev="EMPTY", commit_sha="")
        branch_count = len(payload.get("branches", []))
        return AtlasStats(
            commit_count=len(commits),
            branch_count=branch_count,
            module_count=len(latest_snap.modules),
            class_count=sum(len(m.classes) for m in latest_snap.modules),
            function_count=sum(len(m.functions) for m in latest_snap.modules),
            test_count=sum(len(t.test_names) for t in latest_snap.test_modules),
        )

    def run_diff_bundle(
        self,
        *,
        out_dir: Path,
        base: str,
        target: str = "HEAD",
        markdown: bool = False,
    ) -> AtlasStats:
        """Publish a diff-scoped Atlas bundle comparing `base` against `target`."""
        return self.run_sync(
            out_dir=out_dir,
            target=target,
            all_branches=False,
            base=base,
            include_worktree=False,
            markdown=markdown,
            clean=False,
        )

    def run_watch(
        self,
        *,
        out_dir: Path,
        interval_seconds: float = 2.0,
        target: str = "main",
        all_branches: bool = True,
        markdown: bool = False,
    ) -> None:
        """Poll working tree and regenerate the Atlas when changes are detected."""
        git_repo = SubprocessGitAdapter(self._repo_root)
        last_marker: tuple[str, bool] | None = None
        while True:
            current = git_repo.get_head_info()
            if current != last_marker:
                self.run_sync(
                    out_dir=out_dir,
                    target=target,
                    all_branches=all_branches,
                    include_worktree=current[1],
                    markdown=markdown,
                )
                last_marker = current
            time.sleep(interval_seconds)

    def run_serve(
        self,
        *,
        out_dir: Path,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        """Serve generated `atlas.html` over loopback HTTP."""
        serve_atlas_directory(out_dir=out_dir, host=host, port=port)

    def run_workspace_serve(
        self,
        *,
        data_dir: Path,
        workspace_dir: Path | None = None,
        host: str = "127.0.0.1",
        port: int = 8765,
        open_browser: bool = False,
    ) -> None:
        """Start the loopback Workspace Server, binding socket before opening browser."""
        from atl.presentation.workspace_service import WorkspaceProjectService

        default_repo = self._repo_root if (self._repo_root / ".git").exists() else None
        effective_workspace = (
            workspace_dir
            if workspace_dir is not None
            else (self._repo_root.parent if default_repo is not None else self._repo_root)
        )
        service = WorkspaceProjectService(
            data_dir=data_dir,
            workspace_dir=effective_workspace,
            default_repo=default_repo,
        )
        server = create_workspace_server(
            workspace_service=service,
            asset_loader=PackageAssetLoader(),
            host=host,
            port=port,
            default_repo=default_repo.as_posix() if default_repo is not None else "",
        )
        bound_host = str(server.server_address[0])
        bound_port = server.server_address[1]

        # Open browser only after the listening socket is bound and ready.
        if open_browser:
            url = f"http://{bound_host}:{bound_port}/"
            threading.Timer(0.1, webbrowser.open, args=(url,)).start()

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()

    def install_hook(self, *, command: str = "atl sync") -> Path:
        """Install the idempotent git post-commit hook inside the target repository."""
        return install_post_commit_hook(self._repo_root, command=command)

    def inspect_repo(self, repo_root: Path) -> dict[str, Any]:
        """Return diagnostic metadata describing repository layout and git status."""
        layout = detect_repo_layout(repo_root)
        git_repo = SubprocessGitAdapter(layout.repo_root)
        branches = git_repo.list_local_branches()
        current_branch = git_repo.get_current_branch()
        head_sha, is_dirty = git_repo.get_head_info()
        return {
            "repo_name": layout.repo_name,
            "brand_mark": layout.brand_mark,
            "repo_root": layout.repo_root.as_posix(),
            "src_root": layout.src_root,
            "root_pkg": layout.root_pkg,
            "tests_root": layout.tests_root,
            "branches": list(branches),
            "current_branch": current_branch,
            "head_sha": head_sha,
            "is_dirty": is_dirty,
        }


__all__: list[str] = [
    "AtlasOrchestrator",
    "RepoLayout",
    "detect_repo_layout",
    "detect_repo_layout_from_git",
]
