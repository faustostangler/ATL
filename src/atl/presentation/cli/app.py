"""Typer and Rich command-line interface for ATL (Code Atlas).

Exposes `app` and `main(argv)` backing both `atl` and `code-atlas` console scripts.
"""

import webbrowser
from pathlib import Path
from typing import NoReturn

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from atl.config import AtlasSettings
from atl.contracts.atlas_types import AtlasStats
from atl.git_history.domain.errors import GitHistoryError
from atl.presentation.composition import AtlasOrchestrator
from atl.publishing.domain.errors import PublishingError

app = typer.Typer(
    name="atl",
    help="ATL (Code Atlas): temporal 5-Axis architecture cockpit and dossier generator.",
    no_args_is_help=True,
)
console = Console()


def _fail(message: str) -> NoReturn:
    """Print a friendly Rich error Panel and exit with status code 1."""
    console.print(Panel(message, title="ATL Error", border_style="red"))
    raise typer.Exit(code=1)


def _print_stats(stats: AtlasStats, out_dir: Path) -> None:
    """Render a compact Rich summary table after publishing."""
    table = Table(title=f"ATL Published -> {out_dir}")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right", style="green")
    table.add_row("Commits", str(stats.commit_count))
    table.add_row("Branches", str(stats.branch_count))
    table.add_row("Modules", str(stats.module_count))
    table.add_row("Classes", str(stats.class_count))
    table.add_row("Functions", str(stats.function_count))
    table.add_row("Tests", str(stats.test_count))
    console.print(table)


@app.command("sync")
def cmd_sync(
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
    out_dir: Path = typer.Option(Path("_site"), "--out-dir", help="Output directory."),  # noqa: B008
    target: str = typer.Option("main", "--target", help="Baseline default branch or ref."),
    all_branches: bool = typer.Option(
        True,
        "--all-branches/--single-branch",
        help="Include all local branches in DAG.",
    ),
    include_worktree: bool = typer.Option(
        False,
        "--worktree/--no-worktree",
        help="Attach uncommitted WORKTREE snapshot.",
    ),
    markdown: bool = typer.Option(False, "--markdown", help="Generate Markdown dossiers."),
) -> None:
    """Synchronize Atlas JSON, offline Cockpit HTML, and optional dossiers."""
    try:
        stats = AtlasOrchestrator(repo).run_sync(
            out_dir=out_dir,
            target=target,
            all_branches=all_branches,
            include_worktree=include_worktree,
            markdown=markdown,
            clean=False,
        )
    except (GitHistoryError, PublishingError, OSError, ValueError) as exc:
        _fail(str(exc))
    _print_stats(stats, out_dir)


@app.command("rebuild")
def cmd_rebuild(
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
    out_dir: Path = typer.Option(Path("_site"), "--out-dir", help="Output directory."),  # noqa: B008
    target: str = typer.Option("main", "--target", help="Baseline default branch or ref."),
    all_branches: bool = typer.Option(
        True,
        "--all-branches/--single-branch",
        help="Include all local branches in DAG.",
    ),
    include_worktree: bool = typer.Option(
        False,
        "--worktree/--no-worktree",
        help="Attach uncommitted WORKTREE snapshot.",
    ),
    markdown: bool = typer.Option(False, "--markdown", help="Generate Markdown dossiers."),
) -> None:
    """Clean output directory and rebuild the entire Atlas from scratch."""
    try:
        stats = AtlasOrchestrator(repo).run_sync(
            out_dir=out_dir,
            target=target,
            all_branches=all_branches,
            include_worktree=include_worktree,
            markdown=markdown,
            clean=True,
        )
    except (GitHistoryError, PublishingError, OSError, ValueError) as exc:
        _fail(str(exc))
    _print_stats(stats, out_dir)


@app.command("diff")
def cmd_diff(
    base: str = typer.Option(..., "--base", help="Exclusive lower-bound git ref."),
    target: str = typer.Option("HEAD", "--target", help="Upper-bound git ref."),
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
    out_dir: Path = typer.Option(Path("_site"), "--out-dir", help="Output directory."),  # noqa: B008
    markdown: bool = typer.Option(False, "--markdown", help="Generate Markdown dossiers."),
) -> None:
    """Generate a diff-scoped Atlas bundle comparing BASE to TARGET."""
    try:
        stats = AtlasOrchestrator(repo).run_diff_bundle(
            out_dir=out_dir,
            base=base,
            target=target,
            markdown=markdown,
        )
    except (GitHistoryError, PublishingError, OSError, ValueError) as exc:
        _fail(str(exc))
    _print_stats(stats, out_dir)


@app.command("serve")
def cmd_serve(
    repo: Path = typer.Option(Path("."), "--repo", help="Default git repository path."),  # noqa: B008
    workspace: Path | None = typer.Option(  # noqa: B008
        None,
        "--workspace",
        help="Workspace directory scanned for git repositories.",
    ),
    data_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--data-dir",
        help="Cache directory for workspace project payloads.",
    ),
    out_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--out-dir",
        help="Optional static output directory to serve instead of Workspace Server mode.",
    ),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (loopback default)."),
    port: int = typer.Option(8765, "--port", help="Bind TCP port."),
) -> None:
    """Serve the live Workspace Server, or a static `--out-dir` when provided."""
    if out_dir is not None:
        atlas_html = out_dir / "atlas.html"
        if not atlas_html.is_file():
            _fail(f"Missing atlas.html in {out_dir}. Run `atl rebuild --out-dir {out_dir}` first.")
        try:
            AtlasOrchestrator().run_serve(out_dir=out_dir, host=host, port=port)
        except (PublishingError, OSError) as exc:
            _fail(str(exc))
        return

    settings = AtlasSettings()
    resolved_data_dir = data_dir if data_dir is not None else settings.data_dir
    resolved_workspace = workspace if workspace is not None else settings.workspace_dir
    console.print(f"Serving ATL Workspace Server at http://{host}:{port}/")
    try:
        AtlasOrchestrator(repo).run_workspace_serve(
            data_dir=resolved_data_dir,
            workspace_dir=resolved_workspace,
            host=host,
            port=port,
            open_browser=False,
        )
    except (PublishingError, OSError) as exc:
        _fail(str(exc))


@app.command("open")
def cmd_open(
    repo: Path = typer.Option(Path("."), "--repo", help="Default git repository path."),  # noqa: B008
    workspace: Path | None = typer.Option(  # noqa: B008
        None,
        "--workspace",
        help="Workspace directory scanned for git repositories.",
    ),
    data_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--data-dir",
        help="Cache directory for workspace project payloads.",
    ),
    out_dir: Path | None = typer.Option(  # noqa: B008
        None,
        "--out-dir",
        help="Optional static output directory to serve instead of Workspace Server mode.",
    ),
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host (loopback default)."),
    port: int = typer.Option(8765, "--port", help="Bind TCP port."),
) -> None:
    """Open the Cockpit in the default browser and serve Workspace or static mode."""
    if out_dir is not None:
        atlas_html = out_dir / "atlas.html"
        if not atlas_html.is_file():
            _fail(f"Missing atlas.html in {out_dir}. Run `atl rebuild --out-dir {out_dir}` first.")
        url = f"http://{host}:{port}/"
        webbrowser.open(url)
        try:
            AtlasOrchestrator().run_serve(out_dir=out_dir, host=host, port=port)
        except (PublishingError, OSError) as exc:
            _fail(str(exc))
        return

    settings = AtlasSettings()
    resolved_data_dir = data_dir if data_dir is not None else settings.data_dir
    resolved_workspace = workspace if workspace is not None else settings.workspace_dir
    console.print(f"Opening ATL Workspace Server at http://{host}:{port}/")
    try:
        AtlasOrchestrator(repo).run_workspace_serve(
            data_dir=resolved_data_dir,
            workspace_dir=resolved_workspace,
            host=host,
            port=port,
            open_browser=True,
        )
    except (PublishingError, OSError) as exc:
        _fail(str(exc))


@app.command("watch")
def cmd_watch(
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
    out_dir: Path = typer.Option(Path("_site"), "--out-dir", help="Output directory."),  # noqa: B008
    interval: float = typer.Option(2.0, "--interval", help="Polling interval in seconds."),
    target: str = typer.Option("main", "--target", help="Baseline default branch or ref."),
    markdown: bool = typer.Option(False, "--markdown", help="Generate Markdown dossiers."),
) -> None:
    """Watch repository changes and regenerate Atlas artifacts automatically."""
    try:
        AtlasOrchestrator(repo).run_watch(
            out_dir=out_dir,
            interval_seconds=interval,
            target=target,
            markdown=markdown,
        )
    except (GitHistoryError, PublishingError, OSError, ValueError) as exc:
        _fail(str(exc))


@app.command("install-hook")
def cmd_install_hook(
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
    command: str = typer.Option("atl sync", "--command", help="Command executed on commit."),
) -> None:
    """Install the idempotent git post-commit hook."""
    try:
        hook_path = AtlasOrchestrator(repo).install_hook(command=command)
    except (GitHistoryError, PublishingError, OSError) as exc:
        _fail(str(exc))
    console.print(Panel(f"Installed post-commit hook at {hook_path}", border_style="green"))


@app.command("info")
def cmd_info(
    repo: Path = typer.Option(Path("."), "--repo", help="Target git repository path."),  # noqa: B008
) -> None:
    """Display detected repository layout and git status."""
    try:
        info = AtlasOrchestrator(repo).inspect_repo(repo)
    except (GitHistoryError, OSError, ValueError) as exc:
        _fail(str(exc))

    table = Table(title=f"Repository Info: {info['repo_name']}")
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="green")
    for key, value in info.items():
        table.add_row(key, str(value))
    console.print(table)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning POSIX exit status code."""
    try:
        app(args=argv, standalone_mode=False)
    except typer.Exit as exc:
        return exc.exit_code
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0


__all__: list[str] = ["app", "main"]
