"""Architectural edge graph builder and bounded source snippet slicer.

Pure Functional Core helpers emitting `atlas.js`-compatible edge dictionaries
and line-capped source snippets.
"""

from atl.contracts.ast_types import RepoSnapshot


def build_edges(snapshot: RepoSnapshot) -> dict[str, list[dict[str, str]]]:
    """Compute sorted deduplicated architectural edges for a repository snapshot."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("build_edges is not implemented yet.")


def slice_snippet(
    source: str | None,
    lineno: int,
    end_lineno: int,
    decorator_count: int,
    max_lines: int = 45,
) -> str:
    """Slice decorator-inclusive callable snippet capped at `max_lines`."""

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("slice_snippet is not implemented yet.")


__all__: list[str] = ["build_edges", "slice_snippet"]
