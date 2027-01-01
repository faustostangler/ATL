"""Unit tests for `atl.atlas_synthesis.domain.documents`."""

import pytest

from atl.atlas_synthesis.domain.documents import (
    MAX_DOCUMENT_BODY_CHARS,
    extract_doc_id_from_path,
    parse_adr_spec_document,
)


@pytest.mark.parametrize(
    ("doc_path", "expected_id"),
    [
        ("docs/adr/ADR-0010-multilanguage-tree-sitter-extractors.md", "ADR-0010"),
        ("docs/specs/SPEC-0008-workspace-server.md", "SPEC-0008"),
        ("docs/adr/adr-123-short.md", "ADR-123"),
        ("docs/specs/spec-456-draft.md", "SPEC-456"),
        ("docs/architecture/overview.md", "overview"),
    ],
)
def test_extract_doc_id_from_path(doc_path: str, expected_id: str) -> None:
    """Verify canonical ADR/SPEC ID extraction and stem fallback."""
    assert extract_doc_id_from_path(doc_path) == expected_id


def test_parse_adr_with_yaml_frontmatter() -> None:
    """Verify YAML frontmatter parsing and clean frontmatter stripping."""
    doc_path = "docs/adr/ADR-0011-data-truth.md"
    raw = (
        "---\n"
        "id: ADR-0011\n"
        'title: "Data Truth and Coherence"\n'
        "status: Accepted\n"
        "date: 2027-01-01\n"
        "---\n\n"
        "# ADR-0011: Data Truth and Coherence\n\n"
        "Body prose here.\n"
    )

    record = parse_adr_spec_document(doc_path, raw)

    assert record["id"] == "ADR-0011"
    assert record["kind"] == "adr"
    assert record["path"] == doc_path
    assert record["title"] == "Data Truth and Coherence"
    assert record["status"] == "Accepted"
    assert record["date"] == "2027-01-01"
    assert "---" not in record["body"]
    assert record["body"].startswith("# ADR-0011: Data Truth and Coherence")
    assert "Body prose here." in record["body"]


def test_parse_spec_with_markdown_bold_metadata() -> None:
    """Verify bold Markdown metadata extraction when YAML frontmatter is absent."""
    doc_path = "docs/specs/SPEC-0010-multilanguage-extractors.md"
    raw = (
        "# SPEC-0010: Multilanguage Extractors\n\n"
        "**Linked ADR:** [ADR-0010](../adr/ADR-0010.md)\n"
        "**Status:** Approved\n"
        "**Date:** 2027-01-01\n\n"
        "## Overview\n\nSpec details.\n"
    )

    record = parse_adr_spec_document(doc_path, raw)

    assert record["id"] == "SPEC-0010"
    assert record["kind"] == "spec"
    assert record["path"] == doc_path
    assert record["title"] == "SPEC-0010: Multilanguage Extractors"
    assert record["status"] == "Approved"
    assert record["date"] == "2027-01-01"
    assert record["body"].startswith("# SPEC-0010: Multilanguage Extractors")


def test_parse_document_fallbacks_without_frontmatter_or_heading() -> None:
    """Verify defaults when frontmatter, bold metadata, and heading are absent."""
    doc_path = "docs/notes/plain-note.md"
    raw = "Plain markdown paragraph without metadata.\n"

    record = parse_adr_spec_document(doc_path, raw)

    assert record["id"] == "plain-note"
    assert record["kind"] == "doc"
    assert record["path"] == doc_path
    assert record["title"] == "plain-note"
    assert record["status"] == "Unknown"
    assert record["date"] == ""
    assert record["body"] == raw.strip()


def test_parse_document_truncates_oversized_body() -> None:
    """Verify body exceeding MAX_DOCUMENT_BODY_CHARS is capped with truncation marker."""
    doc_path = "docs/adr/ADR-0099-huge.md"
    oversized = "A" * (MAX_DOCUMENT_BODY_CHARS + 500)

    record = parse_adr_spec_document(doc_path, oversized)

    assert record["body"].endswith("\n\n[Truncated]")
    assert len(record["body"]) == MAX_DOCUMENT_BODY_CHARS + len("\n\n[Truncated]")
