"""Total Google-style docstring parser returning frozen `DocInfo` objects.

Never raises on arbitrary Unicode input or `None`.
"""

from atl.contracts.ast_types import DocInfo


def parse_docstring(raw: str | None) -> DocInfo:
    """Parse a Google-style docstring into an immutable `DocInfo` instance.

    Supports `Args:`, `Arguments:`, `Attributes:`, `Returns:`, `Raises:`, and
    indented continuation lines. Returns `EMPTY_DOC` for `None` or blank text.

    Args:
        raw: Raw docstring text, or `None`.

    Returns:
        Frozen `DocInfo` with structured tuple pairs for section entries.
    """

    # Defer implementation until Phase 4 Green.
    raise NotImplementedError("parse_docstring is not implemented yet.")


__all__: list[str] = ["parse_docstring"]
