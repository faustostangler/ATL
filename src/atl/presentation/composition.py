"""Composition Root and repository layout detection for ATL.

Wires all four independent Hexagonal bounded contexts (`git_history`,
`code_analysis`, `atlas_synthesis`, `publishing`) together without introducing
cross-context imports inside bounded contexts.
"""

import json
import re
import threading
import time
import tomllib
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.application.use_cases import SynthesizeAtlasUseCase
from atl.atlas_synthesis.domain.errors import SynthesisCancelledError
from atl.atlas_synthesis.domain.metrics import derive_brand_mark
from atl.atlas_synthesis.domain.payload_builder import _build_branches_payload
from atl.atlas_synthesis.infrastructure.json_writer import JsonAtlasWriter
from atl.code_analysis.application.use_cases import BlobAstCache, BuildRepoSnapshotUseCase
from atl.code_analysis.domain.diff_engine import diff_snapshots, update_lineage
from atl.code_analysis.infrastructure.tree_sitter_extractor import default_language_extractors
from atl.contracts.ast_types import RepoSnapshot, SymbolDelta
from atl.contracts.atlas_types import AtlasStats, ZonePolicy
from atl.contracts.git_types import WORKTREE_REV, BranchRecord, CommitRecord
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

ProgressCallback = Callable[[str, str, int, int, int], None]

COMPLETE_METRICS: tuple[str, ...] = (
    "snapshot_ast",
    "structure",
    "dependencies",
    "symbols",
    "docs",
)
PROVISIONAL_METRICS: tuple[str, ...] = (
    "churn",
    "hotspots",
    "dormancy",
    "lineage",
    "age",
    "historical_tests",
)


def empty_cache_stats() -> dict[str, int]:
    """Return a zeroed `cache_stats` dict matching the Wave 30b contract."""
    return {"hits": 0, "misses": 0, "blobs_read": 0, "files_parsed": 0}


def empty_phase_timings_ms() -> dict[str, int]:
    """Return a zeroed `phase_timings_ms` dict matching the Wave 30b contract."""
    return {
        "discover": 0,
        "git_history": 0,
        "head_ast": 0,
        "synthesize_head": 0,
        "backfill": 0,
    }


def build_ingestion_summary(
    *,
    commits_payload: Sequence[dict[str, Any]],
    target_sha: str,
    cache_stats: dict[str, int] | None = None,
    phase_timings_ms: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Compute exact Wave 30b `ingestion_summary` counts conserving commit totals."""
    ready = 0
    queued = 0
    partial = 0
    failed = 0
    for entry in commits_payload:
        state = str(entry.get("ingestion_state", "ready"))
        if state == "ready":
            ready += 1
        elif state == "queued":
            queued += 1
        elif state == "partial":
            partial += 1
        elif state == "failed":
            failed += 1
        else:
            ready += 1

    raw_cache = cache_stats or {}
    norm_cache = {
        "hits": raw_cache.get("hits", 0),
        "misses": raw_cache.get("misses", 0),
        "blobs_read": raw_cache.get("blobs_read", 0),
        "files_parsed": raw_cache.get("files_parsed", 0),
    }
    raw_timings = phase_timings_ms or {}
    norm_timings = {
        "discover": raw_timings.get("discover", 0),
        "git_history": raw_timings.get("git_history", 0),
        "head_ast": raw_timings.get("head_ast", 0),
        "synthesize_head": raw_timings.get("synthesize_head", 0),
        "backfill": raw_timings.get("backfill", 0),
    }
    return {
        "known_commits": len(commits_payload),
        "ready_commits": ready,
        "queued_commits": queued,
        "partial_commits": partial,
        "failed_commits": failed,
        "target_sha": target_sha,
        "complete_metrics": list(COMPLETE_METRICS),
        "provisional_metrics": list(PROVISIONAL_METRICS),
        "cache_stats": norm_cache,
        "phase_timings_ms": norm_timings,
    }


def _branch_names_for_commit_indices(
    commits: Sequence[CommitRecord],
    branches: Sequence[BranchRecord],
) -> dict[int, list[str]]:
    """Map commit indices to sorted branch names reaching each commit via parent edges."""
    if not commits or not branches:
        return {}
    index_by_sha = {c.sha: idx for idx, c in enumerate(commits)}
    parents_by_idx = [
        [
            index_by_sha[p]
            for p in (c.parents or ((c.parent,) if c.parent else ()))
            if p in index_by_sha
        ]
        for c in commits
    ]
    names_by_idx: dict[int, list[str]] = {}
    for branch in branches:
        tip_idx = index_by_sha.get(branch.full_tip_sha)
        if tip_idx is None:
            tip_idx = index_by_sha.get(branch.tip_sha)
        if tip_idx is None:
            continue
        stack = [tip_idx]
        visited: set[int] = set()
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            names_by_idx.setdefault(cur, []).append(branch.name)
            stack.extend(parents_by_idx[cur])
    return {idx: sorted(set(names)) for idx, names in names_by_idx.items()}


def _build_queued_commit_stub(
    index: int,
    commit: CommitRecord,
    branch_names: list[str],
    *,
    ingestion_state: str = "queued",
    ingestion_error: str = "",
) -> dict[str, Any]:
    """Build a minimal Git-metadata commit stub for unparsed historical commits."""
    return {
        "index": index,
        "sha": commit.sha,
        "short_sha": commit.short_sha,
        "parent": commit.parent or "",
        "parents": list(commit.parents)
        if commit.parents
        else ([commit.parent] if commit.parent else []),
        "iso_date": commit.iso_date,
        "file_ts": commit.file_ts,
        "author": commit.author,
        "subject": commit.subject,
        "body": commit.body,
        "refs": list(commit.refs),
        "branches": list(branch_names),
        "changed_files": [
            {
                "repo_path": cf.repo_path,
                "status": cf.status,
                "previous_path": cf.previous_path or "",
            }
            for cf in commit.changed_files
        ],
        "ingestion_state": ingestion_state,
        "ingestion_error": ingestion_error,
        "skipped_files": [],
        "category": "feat",
        "metrics": {
            "total_modules": 0,
            "populated_modules": 0,
            "total_loc": 0,
            "total_classes": 0,
            "total_methods": 0,
            "total_functions": 0,
            "total_type_aliases": 0,
            "total_symbols": 0,
            "total_tests": 0,
            "added": 0,
            "modified": 0,
            "removed": 0,
        },
        "deltas": [],
        "adrs": [],
        "specs": [],
        "ref_evidences": {},
        "contexts": [],
        "modules": [],
        "edges": [],
    }


@dataclass(frozen=True, slots=True)
class RepoLayout:
    """Detected repository layout metadata consumed by `AtlasOrchestrator`."""

    repo_root: Path
    repo_name: str
    brand_mark: str
    src_root: str
    root_pkg: str
    tests_root: str


_TEST_ROOT_CANDIDATES: tuple[str, ...] = ("tests", "test", "__tests__", "spec")
_GO_MODULE_RE = re.compile(r"(?m)^\s*module\s+(\S+)")


def _scan_package_root(repo_root: Path) -> tuple[str, str]:
    """Scan `src/<pkg>/__init__.py` or `<pkg>/__init__.py`, falling back to `.`."""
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

    return ".", "."


def _detect_tests_root(repo_root: Path) -> str:
    """Return the first existing conventional test root, else `.`."""
    for candidate in _TEST_ROOT_CANDIDATES:
        if (repo_root / candidate).is_dir():
            return candidate
    return "."


def _detect_tests_root_from_paths(file_set: set[str]) -> str:
    """Return the first matching conventional test root in a git tree, else `.`."""
    for candidate in _TEST_ROOT_CANDIDATES:
        prefix = f"{candidate}/"
        if any(path.startswith(prefix) for path in file_set):
            return candidate
    return "."


def _parse_package_json_name(text: str) -> str | None:
    """Extract non-empty `name` field from `package.json` text safely."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        raw_name = data.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            return raw_name.strip()
    return None


def _parse_cargo_toml_name(text: str) -> str | None:
    """Extract non-empty `[package].name` field from `Cargo.toml` text safely."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    pkg = data.get("package")
    if isinstance(pkg, dict):
        raw_name = pkg.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            return raw_name.strip()
    return None


def _parse_go_mod_name(text: str) -> str | None:
    """Extract module path basename from `go.mod` text safely."""
    match = _GO_MODULE_RE.search(text)
    if not match:
        return None
    mod_path = match.group(1).strip().strip('"')
    basename = mod_path.rsplit("/", 1)[-1].strip()
    return basename or None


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
    src_root = "."
    root_pkg = "."
    tests_root = _detect_tests_root_from_paths(file_set)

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

    # Inspect polyglot manifests in deterministic order: pyproject, package.json, Cargo, go.mod.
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
    elif (package_json := git_repo.read_file_at_rev(rev, "package.json")) is not None:
        if parsed_name := _parse_package_json_name(package_json):
            repo_name = parsed_name
        has_src = any(path.startswith("src/") for path in file_set)
        has_poly_top = any(
            path.startswith(prefix)
            for prefix in ("services/", "pages/", "lib/", "cmd/", "internal/", "crates/")
            for path in file_set
        )
        src_root = "src" if has_src and not has_poly_top else "."
        root_pkg = "."
    elif (cargo_toml := git_repo.read_file_at_rev(rev, "Cargo.toml")) is not None:
        if parsed_name := _parse_cargo_toml_name(cargo_toml):
            repo_name = parsed_name
        if any(path.startswith("crates/") for path in file_set):
            src_root = "crates"
        elif any(path.startswith("src/") for path in file_set):
            src_root = "src"
        else:
            src_root = "."
        root_pkg = "."
    elif (go_mod := git_repo.read_file_at_rev(rev, "go.mod")) is not None:
        if parsed_name := _parse_go_mod_name(go_mod):
            repo_name = parsed_name
        src_root = "."
        root_pkg = "."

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
    tests_root = _detect_tests_root(root)
    brand_mark: str | None = None

    # Inspect polyglot manifests in deterministic order: pyproject, package.json, Cargo, go.mod.
    pyproject_path = root / "pyproject.toml"
    package_json_path = root / "package.json"
    cargo_toml_path = root / "Cargo.toml"
    go_mod_path = root / "go.mod"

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
    elif package_json_path.is_file():
        try:
            pkg_text = package_json_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            pkg_text = ""
        if parsed_name := _parse_package_json_name(pkg_text):
            repo_name = parsed_name
        has_poly_top = any(
            (root / d).is_dir() for d in ("services", "pages", "lib", "cmd", "internal", "crates")
        )
        src_root = "src" if (root / "src").is_dir() and not has_poly_top else "."
        root_pkg = "."
    elif cargo_toml_path.is_file():
        try:
            cargo_text = cargo_toml_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            cargo_text = ""
        if parsed_name := _parse_cargo_toml_name(cargo_text):
            repo_name = parsed_name
        if (root / "crates").is_dir():
            src_root = "crates"
        elif (root / "src").is_dir():
            src_root = "src"
        else:
            src_root = "."
        root_pkg = "."
    elif go_mod_path.is_file():
        try:
            go_text = go_mod_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            go_text = ""
        if parsed_name := _parse_go_mod_name(go_text):
            repo_name = parsed_name
        src_root = "."
        root_pkg = "."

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
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[
        dict[str, Any],
        RepoLayout,
        ZonePolicy,
        list[CommitRecord],
        list[RepoSnapshot],
        list[list[SymbolDelta]],
    ]:
        """Collect git history, extract snapshots, and synthesize Atlas JSON payload."""

        def _check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise SynthesisCancelledError("Synthesis cancelled by user")

        def _emit(stage: str, label: str, current: int, total: int, percent: int) -> None:
            if progress_callback is not None:
                progress_callback(stage, label, current, total, percent)

        # Stage 1: discover repository layout and resolve active git target.
        _check_cancel()
        _emit("discover", "Discovering repository layout", 0, 1, 5)
        layout = layout_override or detect_repo_layout(self._repo_root)
        git_repo: GitRepositoryPort = git_repo_override or SubprocessGitAdapter(layout.repo_root)
        resolved_target = self._resolve_target(git_repo, target)
        zone_policy = ZonePolicy.default_hexagonal(layout.root_pkg)

        # Stage 2: collect deduplicated multi-branch commit DAG and branch lineage metadata.
        _check_cancel()
        _emit("git_history", "Reading Git branches & commits", 0, 1, 12)
        commits_tuple, branches_tuple = CollectBranchGraphUseCase(git_repo).execute(
            default_target=resolved_target,
            all_branches=all_branches,
            base=base,
            max_commits=max_commits,
        )
        commits: list[CommitRecord] = list(commits_tuple)
        total_commits = max(1, len(commits))
        _emit("git_history", f"Loaded {len(commits)} commits", len(commits), total_commits, 20)

        # Stage 3: build AST snapshots and parent-relative symbol deltas for each commit.
        snapshot_builder = BuildRepoSnapshotUseCase(
            file_source=git_repo,
            extractors=default_language_extractors(),
            zone_policy=zone_policy,
        )
        snapshot_by_sha: dict[str, RepoSnapshot] = {}
        snapshots: list[RepoSnapshot] = []
        deltas_list: list[list[SymbolDelta]] = []
        lineage: dict[tuple[str, str, str], dict[str, str]] = {}

        for idx, commit in enumerate(commits, start=1):
            _check_cancel()
            pct = 20 + int((idx / total_commits) * 62)
            _emit(
                "extract_ast",
                f"Parsing AST snapshot {idx}/{len(commits)} ({commit.short_sha})",
                idx,
                len(commits),
                pct,
            )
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
            _check_cancel()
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

        # Stage 4: synthesize schema v1.1 JSON payload (write to disk only when out_path is set).
        _check_cancel()
        _emit(
            "synthesize",
            "Synthesizing graph, metrics & documents",
            len(commits),
            max(1, len(commits)),
            88,
        )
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

        # Stage 5: emit terminal completion progress event.
        _emit("done", "Atlas ready", len(commits), max(1, len(commits)), 100)
        return payload, layout, zone_policy, commits, snapshots, deltas_list

    def synthesize_head_fast_path(
        self,
        *,
        target: str = "main",
        all_branches: bool = True,
        base: str | None = None,
        include_worktree: bool = False,
        git_repo_override: GitRepositoryPort | None = None,
        layout_override: RepoLayout | None = None,
        max_commits: int | None = None,
        blob_cache: BlobAstCache | None = None,
        target_sha_override: str | None = None,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[
        dict[str, Any],
        RepoLayout,
        ZonePolicy,
        list[CommitRecord],
        tuple[BranchRecord, ...],
        dict[str, RepoSnapshot],
        dict[str, list[SymbolDelta]],
        BuildRepoSnapshotUseCase,
        GitRepositoryPort,
        dict[str, int],
    ]:
        """Run fast-path HEAD-first ingestion emitting Generation 1 Partial Atlas Payload.

        Parses AST strictly for the target commit (`HEAD` or `target_sha_override`)
        and emits all remaining commits in the DAG as real Git metadata stubs with
        `ingestion_state = "queued"`.
        """

        def _check_cancel() -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise SynthesisCancelledError("Synthesis cancelled by user")

        def _emit(stage: str, label: str, current: int, total: int, percent: int) -> None:
            if progress_callback is not None:
                progress_callback(stage, label, current, total, percent)

        timings = empty_phase_timings_ms()

        # Stage 1: discover repository layout and resolve active git target.
        _check_cancel()
        t0 = time.monotonic()
        _emit("discover", "Discovering repository layout", 0, 1, 5)
        layout = layout_override or detect_repo_layout(self._repo_root)
        git_repo: GitRepositoryPort = git_repo_override or SubprocessGitAdapter(layout.repo_root)
        resolved_target = self._resolve_target(git_repo, target)
        zone_policy = ZonePolicy.default_hexagonal(layout.root_pkg)
        timings["discover"] = max(0, int((time.monotonic() - t0) * 1000))

        # Stage 2: collect minimal commit DAG without parsing any historical ASTs or diff-trees.
        _check_cancel()
        t1 = time.monotonic()
        _emit("git_history", "Reading Git branches & commits", 0, 1, 15)
        commits_tuple, branches_tuple = CollectBranchGraphUseCase(git_repo).execute(
            default_target=resolved_target,
            all_branches=all_branches,
            base=base,
            max_commits=max_commits,
            include_changed_files=False,
        )
        commits: list[CommitRecord] = list(commits_tuple)
        timings["git_history"] = max(0, int((time.monotonic() - t1) * 1000))
        _emit(
            "git_history", f"Loaded {len(commits)} commits", len(commits), max(1, len(commits)), 30
        )

        active_cache = blob_cache if blob_cache is not None else BlobAstCache()
        snapshot_builder = BuildRepoSnapshotUseCase(
            file_source=git_repo,
            extractors=default_language_extractors(),
            zone_policy=zone_policy,
            blob_cache=active_cache,
        )
        snapshot_by_sha: dict[str, RepoSnapshot] = {}
        deltas_by_sha: dict[str, list[SymbolDelta]] = {}

        if not commits:
            empty_payload = SynthesizeAtlasUseCase(
                source_reader=git_repo,
                store=JsonAtlasWriter(),
            ).execute(
                commits=[],
                snapshots=[],
                deltas_list=[],
                branches=branches_tuple,
                repo_name=layout.repo_name,
                brand_mark=layout.brand_mark,
                repo_root=layout.repo_root.as_posix(),
                root_pkg=layout.root_pkg,
                zone_policy=zone_policy,
            )
            empty_payload["payload_generation"] = 1
            empty_payload["provisional_metrics"] = False
            empty_payload["ingestion_summary"] = build_ingestion_summary(
                commits_payload=[],
                target_sha="",
                cache_stats=active_cache.stats(),
                phase_timings_ms=timings,
            )
            return (
                empty_payload,
                layout,
                zone_policy,
                commits,
                branches_tuple,
                snapshot_by_sha,
                deltas_by_sha,
                snapshot_builder,
                git_repo,
                timings,
            )

        # Select target commit (explicit override when present, else tip commit / HEAD).
        target_idx = len(commits) - 1
        if target_sha_override:
            for idx, item in enumerate(commits):
                if item.sha == target_sha_override or item.short_sha == target_sha_override:
                    target_idx = idx
                    break
        target_commit = commits[target_idx]

        # Hydrate changed_files strictly for the target commit when the adapter supports it.
        if not target_commit.changed_files:
            changed_loader = getattr(git_repo, "list_commit_changed_files", None)
            if callable(changed_loader):
                hydrated_changes = changed_loader(
                    target_commit.sha,
                    is_merge=len(target_commit.parents) >= 2,
                )
                target_commit = replace(target_commit, changed_files=hydrated_changes)
                commits[target_idx] = target_commit

        # Stage 3: parse AST exclusively for the target commit.
        _check_cancel()
        t2 = time.monotonic()
        _emit(
            "extract_ast",
            f"Parsing target snapshot ({target_commit.short_sha})",
            1,
            max(1, len(commits)),
            55,
        )
        target_snap = snapshot_builder.execute(
            rev=target_commit.sha,
            src_root=layout.src_root,
            tests_root=layout.tests_root,
            root_pkg=layout.root_pkg,
        )
        target_deltas = diff_snapshots(None, target_snap)
        snapshot_by_sha[target_commit.sha] = target_snap
        deltas_by_sha[target_commit.sha] = target_deltas
        timings["head_ast"] = max(0, int((time.monotonic() - t2) * 1000))

        # Persist freshly populated BlobAstCache entries when disk persistence is enabled.
        if active_cache.persist_path is not None:
            active_cache.save_to_disk()

        # Stage 4: synthesize Generation 1 Partial Atlas Payload with target ready & history queued.
        _check_cancel()
        t3 = time.monotonic()
        _emit(
            "synthesize",
            f"Synthesizing target commit ({target_commit.short_sha})",
            1,
            max(1, len(commits)),
            82,
        )
        branch_names_by_idx = _branch_names_for_commit_indices(commits, branches_tuple)
        target_payload = SynthesizeAtlasUseCase(
            source_reader=git_repo,
            store=JsonAtlasWriter(),
        ).execute(
            commits=[target_commit],
            snapshots=[target_snap],
            deltas_list=[target_deltas],
            branches=branches_tuple,
            repo_name=layout.repo_name,
            brand_mark=layout.brand_mark,
            repo_root=layout.repo_root.as_posix(),
            root_pkg=layout.root_pkg,
            zone_policy=zone_policy,
        )
        target_entry = dict(target_payload["commits"][0])
        target_entry["index"] = target_idx
        target_entry["branches"] = branch_names_by_idx.get(
            target_idx, target_entry.get("branches", [])
        )
        target_entry["ingestion_state"] = "ready"
        target_entry["ingestion_error"] = ""
        target_entry["skipped_files"] = []

        commits_payload: list[dict[str, Any]] = []
        for idx, commit in enumerate(commits):
            if idx == target_idx:
                commits_payload.append(target_entry)
            else:
                commits_payload.append(
                    _build_queued_commit_stub(
                        idx,
                        commit,
                        branch_names_by_idx.get(idx, []),
                    )
                )

        has_pending = any(
            c.get("ingestion_state") in ("queued", "partial") for c in commits_payload
        )
        target_payload["commits"] = commits_payload

        # Recompute branch commit_indices against the full DAG for accurate commit mapping.
        full_branches_payload, full_branch_names_by_idx, _ = _build_branches_payload(
            commits=commits,
            branches=branches_tuple,
            resolved_default_branch=resolved_target,
            target_branch_name=resolved_target,
        )
        for idx, entry in enumerate(commits_payload):
            if idx in full_branch_names_by_idx:
                entry["branches"] = full_branch_names_by_idx[idx]
        target_payload["branches"] = full_branches_payload
        target_payload["head_sha"] = target_commit.sha
        target_payload["payload_generation"] = 1
        target_payload["provisional_metrics"] = has_pending
        timings["synthesize_head"] = max(0, int((time.monotonic() - t3) * 1000))
        target_payload["ingestion_summary"] = build_ingestion_summary(
            commits_payload=commits_payload,
            target_sha=target_commit.sha,
            cache_stats=active_cache.stats(),
            phase_timings_ms=timings,
        )

        # Keep worktree flag acknowledged without blocking fast-path publication.
        _ = include_worktree
        _emit(
            "backfill" if has_pending else "done",
            "Target commit ready" if has_pending else "Atlas ready",
            1,
            max(1, len(commits)),
            100 if not has_pending else 90,
        )
        return (
            target_payload,
            layout,
            zone_policy,
            commits,
            branches_tuple,
            snapshot_by_sha,
            deltas_by_sha,
            snapshot_builder,
            git_repo,
            timings,
        )

    def run_incremental_backfill(
        self,
        *,
        commits: Sequence[CommitRecord],
        branches: Sequence[BranchRecord],
        layout: RepoLayout,
        zone_policy: ZonePolicy,
        snapshot_by_sha: dict[str, RepoSnapshot],
        deltas_by_sha: dict[str, list[SymbolDelta]],
        git_repo: GitRepositoryPort,
        snapshot_builder: BuildRepoSnapshotUseCase,
        base_payload: dict[str, Any] | None = None,
        next_commit_selector: Callable[[list[str]], str | None] | None = None,
        on_commit_ready: Callable[[int, dict[str, Any], dict[str, Any]], None] | None = None,
        cancel_event: threading.Event | None = None,
        errors_by_sha: dict[str, str] | None = None,
        start_generation: int = 1,
        target_sha: str = "",
        phase_timings_ms: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Backfill queued historical commits one at a time honoring live priority selection."""
        timings = (
            dict(phase_timings_ms) if phase_timings_ms is not None else empty_phase_timings_ms()
        )
        errors: dict[str, str] = dict(errors_by_sha) if errors_by_sha is not None else {}
        commit_by_sha = {c.sha: c for c in commits}
        index_by_sha = {c.sha: idx for idx, c in enumerate(commits)}
        branch_names_by_idx = _branch_names_for_commit_indices(commits, branches)

        # Resolve target SHA and its direct parents for default priority ordering.
        resolved_target_sha = target_sha or (
            str(base_payload.get("head_sha", "")) if base_payload is not None else ""
        )
        if not resolved_target_sha and commits:
            resolved_target_sha = commits[-1].sha
        target_commit = commit_by_sha.get(resolved_target_sha)
        target_parents: set[str] = set()
        if target_commit is not None:
            if target_commit.parents:
                target_parents.update(target_commit.parents)
            elif target_commit.parent:
                target_parents.add(target_commit.parent)

        # Initialize mutable payload copy preserving already-ready target commit entries.
        payload: dict[str, Any]
        if base_payload is not None:
            payload = dict(base_payload)
            commits_payload = [dict(c) for c in base_payload.get("commits", [])]
        else:
            commits_payload = [
                _build_queued_commit_stub(
                    idx,
                    commit,
                    branch_names_by_idx.get(idx, []),
                    ingestion_state="ready" if commit.sha in snapshot_by_sha else "queued",
                )
                for idx, commit in enumerate(commits)
            ]
            payload = {
                "schema_version": "1.1",
                "repo_name": layout.repo_name,
                "brand_mark": layout.brand_mark,
                "root_pkg": layout.root_pkg,
                "repo_root": layout.repo_root.as_posix(),
                "head_sha": resolved_target_sha,
                "commits": commits_payload,
            }

        # Seed existing error states into the payload commits list.
        for sha, err_msg in errors.items():
            idx = index_by_sha.get(sha)
            if idx is not None and idx < len(commits_payload):
                commits_payload[idx]["ingestion_state"] = "failed"
                commits_payload[idx]["ingestion_error"] = err_msg

        generation = start_generation
        backfill_started = time.monotonic()
        initial_backfill_ms = timings.get("backfill", 0)
        synthesizer = SynthesizeAtlasUseCase(source_reader=git_repo, store=JsonAtlasWriter())
        processed_since_save = 0

        # Drain queued commits one by one, allowing dynamic priority preemption each iteration.
        while True:
            if cancel_event is not None and cancel_event.is_set():
                break

            remaining_shas: list[str] = []
            for idx, commit in enumerate(commits):
                state = (
                    str(commits_payload[idx].get("ingestion_state", "queued"))
                    if idx < len(commits_payload)
                    else "queued"
                )
                if (
                    state in ("queued", "partial")
                    and commit.sha not in snapshot_by_sha
                    and commit.sha not in errors
                ):
                    remaining_shas.append(commit.sha)
            if not remaining_shas:
                break

            # Default order: direct parent(s) of target first, then newest-to-oldest.
            parents_pending = [sha for sha in remaining_shas if sha in target_parents]
            others_pending = [sha for sha in remaining_shas if sha not in target_parents]
            default_ordered = list(reversed(parents_pending)) + list(reversed(others_pending))
            remaining_set = set(default_ordered)

            selected = (
                next_commit_selector(default_ordered) if next_commit_selector is not None else None
            )
            chosen_sha = selected if selected in remaining_set else default_ordered[0]
            chosen_commit = commit_by_sha[chosen_sha]
            chosen_idx = index_by_sha[chosen_sha]

            # Hydrate changed_files lazily only when this commit is actually processed.
            if not chosen_commit.changed_files:
                changed_loader = getattr(git_repo, "list_commit_changed_files", None)
                if callable(changed_loader):
                    hydrated_changes = changed_loader(
                        chosen_commit.sha,
                        is_merge=len(chosen_commit.parents) >= 2,
                    )
                    chosen_commit = replace(chosen_commit, changed_files=hydrated_changes)
                    commit_by_sha[chosen_sha] = chosen_commit

            # Parse a single commit while isolating failures so ready commits remain untouched.
            commit_entry: dict[str, Any]
            try:
                snap = snapshot_builder.execute(
                    rev=chosen_commit.sha,
                    src_root=layout.src_root,
                    tests_root=layout.tests_root,
                    root_pkg=layout.root_pkg,
                )
                parent_snap = (
                    snapshot_by_sha.get(chosen_commit.parent) if chosen_commit.parent else None
                )
                deltas = diff_snapshots(parent_snap, snap)
                snapshot_by_sha[chosen_commit.sha] = snap
                deltas_by_sha[chosen_commit.sha] = deltas

                single_payload = synthesizer.execute(
                    commits=[chosen_commit],
                    snapshots=[snap],
                    deltas_list=[deltas],
                    branches=branches,
                    repo_name=layout.repo_name,
                    brand_mark=layout.brand_mark,
                    repo_root=layout.repo_root.as_posix(),
                    root_pkg=layout.root_pkg,
                    zone_policy=zone_policy,
                )
                commit_entry = dict(single_payload["commits"][0])
                commit_entry["index"] = chosen_idx
                commit_entry["branches"] = branch_names_by_idx.get(
                    chosen_idx,
                    commit_entry.get("branches", []),
                )
                commit_entry["ingestion_state"] = "ready"
                commit_entry["ingestion_error"] = ""
                commit_entry["skipped_files"] = []
            except Exception as exc:
                err_text = str(exc)
                errors[chosen_sha] = err_text
                commit_entry = _build_queued_commit_stub(
                    chosen_idx,
                    chosen_commit,
                    branch_names_by_idx.get(chosen_idx, []),
                    ingestion_state="failed",
                    ingestion_error=err_text,
                )

            if chosen_idx < len(commits_payload):
                commits_payload[chosen_idx] = commit_entry

            # Advance monotonic payload generation and update honest summary telemetry.
            generation += 1
            processed_since_save += 1
            timings["backfill"] = initial_backfill_ms + max(
                0,
                int((time.monotonic() - backfill_started) * 1000),
            )
            has_pending = any(
                c.get("ingestion_state") in ("queued", "partial") for c in commits_payload
            )
            payload["commits"] = commits_payload
            payload["payload_generation"] = generation
            payload["provisional_metrics"] = has_pending
            payload["ingestion_summary"] = build_ingestion_summary(
                commits_payload=commits_payload,
                target_sha=resolved_target_sha,
                cache_stats=snapshot_builder.blob_cache.stats(),
                phase_timings_ms=timings,
            )

            # Periodically flush persistent BlobAstCache entries to disk.
            if snapshot_builder.blob_cache.persist_path is not None and (
                processed_since_save >= 10 or not has_pending
            ):
                snapshot_builder.blob_cache.save_to_disk()
                processed_since_save = 0

            if on_commit_ready is not None:
                on_commit_ready(generation, payload, commit_entry)

        # Ensure final cache state is flushed even when cancelled early.
        if snapshot_builder.blob_cache.persist_path is not None and processed_since_save > 0:
            snapshot_builder.blob_cache.save_to_disk()

        return payload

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
    "COMPLETE_METRICS",
    "PROVISIONAL_METRICS",
    "AtlasOrchestrator",
    "ProgressCallback",
    "RepoLayout",
    "build_ingestion_summary",
    "detect_repo_layout",
    "detect_repo_layout_from_git",
    "empty_cache_stats",
    "empty_phase_timings_ms",
]
