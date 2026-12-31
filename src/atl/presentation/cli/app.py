"""Typer and Rich command-line interface for ATL (Code Atlas).

Exposes `app` and `main(argv)` backing both `atl` and `code-atlas` console scripts.
"""

import typer

app = typer.Typer(
    name="atl",
    help="ATL (Code Atlas): temporal 5-Axis architecture cockpit and dossier generator.",
    no_args_is_help=True,
)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning POSIX exit status code."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("main is not implemented yet.")


__all__: list[str] = ["app", "main"]
