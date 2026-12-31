"""Unit and property tests for `atl.code_analysis.domain.docstring_parser`."""

from hypothesis import given
from hypothesis import strategies as st

from atl.code_analysis.domain.docstring_parser import parse_docstring
from atl.contracts.ast_types import EMPTY_DOC, DocInfo


def test_parse_docstring_empty_and_none_return_empty_doc() -> None:
    """Verify None and whitespace-only docstrings return EMPTY_DOC."""
    assert parse_docstring(None) is EMPTY_DOC
    assert parse_docstring("") is EMPTY_DOC
    assert parse_docstring("   \n\t  ") is EMPTY_DOC


def test_parse_docstring_parses_google_style_sections() -> None:
    """Verify summary, Args/Arguments, Attributes, Returns, Raises, and Notes parsing."""
    raw = """Build an atlas artifact.

    Extended summary line.

    CustomHeader:
        ignored text.

    Arguments:
        source: Input source text
            spanning two lines.
        rev: Revision identifier.

    Attributes:
        name: Artifact display name.

    Returns:
        Rendered output path
        as a string.

    Raises:
        ValueError: When source is empty.

    Note:
        Pure helper
        without side effects.
    """

    doc = parse_docstring(raw)

    assert doc.summary == "Build an atlas artifact."
    assert doc.args == (
        ("source", "Input source text spanning two lines."),
        ("rev", "Revision identifier."),
    )
    assert doc.attributes == (("name", "Artifact display name."),)
    assert doc.returns == "Rendered output path as a string."
    assert doc.raises == (("ValueError", "When source is empty."),)
    assert doc.notes == "Pure helper without side effects."


def test_parse_docstring_handles_args_alias() -> None:
    """Verify Args: directly after summary, colon continuations, and deep indents."""
    raw = """Do work.
    Args:
        count (int): Number of items.
         note: stays attached to count.
    """
    doc = parse_docstring(raw)
    assert doc.summary == "Do work."
    assert doc.args == (("count", "Number of items. note: stays attached to count."),)


@given(text=st.one_of(st.none(), st.text()))
def test_parse_docstring_totality_property(text: str | None) -> None:
    """Verify parse_docstring never raises on arbitrary Unicode input or None."""
    result = parse_docstring(text)
    assert isinstance(result, DocInfo)
    assert isinstance(result.args, tuple)
    assert isinstance(result.raises, tuple)
    assert isinstance(result.attributes, tuple)
