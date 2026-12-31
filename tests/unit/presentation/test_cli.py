"""Unit tests for the 8-command Typer/Rich CLI (`atl.presentation.cli.app`)."""

from pathlib import Path
from unittest.mock import patch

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
    """Verify serve fails gracefully with exit code 1 when --out-dir lacks atlas.html."""
    result = runner.invoke(app, ["serve", "--out-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "atlas.html" in result.output


def test_cli_serve_without_out_dir_starts_workspace_server(tmp_path: Path) -> None:
    """Verify serve without --out-dir launches Workspace Server mode."""
    with patch(
        "atl.presentation.cli.app.AtlasOrchestrator.run_workspace_serve"
    ) as mock_serve:
        result = runner.invoke(
            app,
            [
                "serve",
                "--repo",
                str(tmp_path),
                "--workspace",
                str(tmp_path),
                "--data-dir",
                str(tmp_path / "cache"),
                "--port",
                "9123",
            ],
        )

    assert result.exit_code == 0
    mock_serve.assert_called_once()
    call_kwargs = mock_serve.call_args.kwargs
    assert call_kwargs["port"] == 9123
    assert call_kwargs["open_browser"] is False
    assert call_kwargs["data_dir"] == tmp_path / "cache"
    assert call_kwargs["workspace_dir"] == tmp_path


def test_cli_open_without_out_dir_opens_browser_in_workspace_mode(tmp_path: Path) -> None:
    """Verify open without --out-dir launches Workspace Server with open_browser=True."""
    with patch(
        "atl.presentation.cli.app.AtlasOrchestrator.run_workspace_serve"
    ) as mock_serve:
        result = runner.invoke(
            app,
            [
                "open",
                "--repo",
                str(tmp_path),
                "--data-dir",
                str(tmp_path / "cache"),
            ],
        )

    assert result.exit_code == 0
    mock_serve.assert_called_once()
    assert mock_serve.call_args.kwargs["open_browser"] is True
