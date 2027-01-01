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


def test_parse_docstring_parses_all_structured_context_sections() -> None:
    """Verify all seven structured context docstring sections parse accurately."""
    raw = """Bounded context summary.

    Responsibility:
        Synthesize temporal Atlas payloads
        from repository snapshots.

    Start here if:
        You are inspecting edge weights
        or cycle detection.

    Entry points:
        - `atl.atlas_synthesis.domain.graph_builder`
        * `atl.atlas_synthesis.domain.payload_builder.build_atlas_payload`
        • atl.atlas_synthesis.domain.graph_builder, atl.atlas_synthesis.domain.metrics

    Inputs:
        RepoSnapshot and CommitRecord streams.

    Outputs:
        JSON-serializable schema v1.1 Atlas payload.

    Non-responsibilities:
        Parsing raw Python AST or rendering HTML.

    See also:
        - ADR-0013, SPEC-0013
        * `ADR-0011`
        • ADR-0013
    """

    doc = parse_docstring(raw)

    assert doc.summary == "Bounded context summary."
    assert doc.responsibility == "Synthesize temporal Atlas payloads from repository snapshots."
    assert doc.start_here_if == "You are inspecting edge weights or cycle detection."
    assert doc.entry_points == (
        "atl.atlas_synthesis.domain.graph_builder",
        "atl.atlas_synthesis.domain.payload_builder.build_atlas_payload",
        "atl.atlas_synthesis.domain.metrics",
    )
    assert doc.inputs == "RepoSnapshot and CommitRecord streams."
    assert doc.outputs == "JSON-serializable schema v1.1 Atlas payload."
    assert doc.non_responsibilities == "Parsing raw Python AST or rendering HTML."
    assert doc.see_also == ("ADR-0013", "SPEC-0013", "ADR-0011")


def test_parse_docstring_structured_context_sections_default_empty() -> None:
    """Verify absent structured context sections leave empty strings and tuples."""
    doc = parse_docstring("Simple summary only.")

    assert doc.summary == "Simple summary only."
    assert doc.responsibility == ""
    assert doc.start_here_if == ""
    assert doc.entry_points == ()
    assert doc.inputs == ""
    assert doc.outputs == ""
    assert doc.non_responsibilities == ""
    assert doc.see_also == ()


def test_parse_docstring_handles_singular_entry_point_and_space_non_responsibilities() -> None:
    """Verify Entry point: and Non responsibilities: header aliases work."""
    raw = """Alias test.

    Entry point:
        - `pkg.mod`

    Non responsibilities:
        Does not touch disk.
    """

    doc = parse_docstring(raw)

    assert doc.entry_points == ("pkg.mod",)
    assert doc.non_responsibilities == "Does not touch disk."
