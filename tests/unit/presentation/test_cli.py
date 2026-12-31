"""Unit tests for the 8-command Typer/Rich CLI (`atl.presentation.cli.app`)."""

from pathlib import Path

from typer.testing import CliRunner

from atl.presentation.cli.app import app

runner = CliRunner()


def test_cli_registers_all_eight_commands() -> None:
    """Verify all 8 specified subcommands appear in --help output."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("sync", "rebuild", "diff", "serve", "open", "watch", "install-hook", "info"):
        assert command in result.output


def test_cli_serve_missing_atlas_html_exits_nonzero(tmp_path: Path) -> None:
    """Verify serve fails gracefully with exit code 1 when atlas.html is absent."""
    result = runner.invoke(app, ["serve", "--out-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "atlas.html" in result.output
