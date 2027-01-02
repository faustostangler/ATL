"""Unit tests for `atl.atlas_synthesis.domain.coverage`."""

from __future__ import annotations

import json

import pytest

from atl.atlas_synthesis.domain.coverage import (
    QUALITY_COVERAGE_THRESHOLD_PCT,
    QUALITY_DOCSTRING_THRESHOLD,
    CoverageReport,
    classify_module_quality,
    parse_coverage_report,
)


def test_parse_coverage_absent_returns_honest_unavailable() -> None:
    """Absent coverage reports yield available=False with explicit reason."""
    report = parse_coverage_report(None, None, None)

    assert isinstance(report, CoverageReport)
    data = report.to_dict()
    assert data["available"] is False
    assert data["source"] is None
    assert data["measured_at"] is None
    assert data["by_path"] == {}
    assert "No structured coverage report" in data["reason"]


def test_parse_cobertura_xml_coverage() -> None:
    """Parses Cobertura coverage.xml with timestamp and normalized POSIX paths."""
    xml_text = """<?xml version="1.0" ?>
<coverage version="7.6" timestamp="1798718400000">
  <packages>
    <package name="atl">
      <classes>
        <class filename="src\\atl\\core.py" line-rate="0.75">
          <lines>
            <line number="1" hits="1"/>
            <line number="2" hits="1"/>
            <line number="3" hits="1"/>
            <line number="4" hits="0"/>
          </lines>
        </class>
      </classes>
    </package>
  </packages>
</coverage>
"""
    report = parse_coverage_report(xml_text, None, None)
    data = report.to_dict()

    assert data["available"] is True
    assert data["source"] == "coverage.xml"
    assert data["measured_at"] is not None
    assert data["by_path"]["src/atl/core.py"] == {
        "pct": 75.0,
        "covered_lines": 3,
        "total_lines": 4,
    }


def test_parse_cobertura_xml_rejects_doctype_entity_hazards() -> None:
    """Rejects XML containing DOCTYPE/ENTITY declarations without expanding entities."""
    malicious_xml = """<!DOCTYPE lolz [<!ENTITY lol "lol">]><coverage><packages/></coverage>"""

    report = parse_coverage_report(malicious_xml, None, None)

    assert report.available is False
    assert report.by_path == {}


def test_parse_coverage_json() -> None:
    """Parses coverage.py JSON format with meta.timestamp provenance."""
    raw = json.dumps(
        {
            "meta": {"timestamp": "2027-01-01T12:00:00Z"},
            "files": {
                "./src/atl/app.py": {
                    "summary": {
                        "percent_covered": 83.333,
                        "covered_lines": 5,
                        "num_statements": 6,
                    }
                }
            },
        }
    )

    report = parse_coverage_report(None, raw, None)
    data = report.to_dict()

    assert data["available"] is True
    assert data["source"] == "coverage.json"
    assert data["measured_at"] == "2027-01-01T12:00:00Z"
    assert data["by_path"]["src/atl/app.py"] == {
        "pct": 83.33,
        "covered_lines": 5,
        "total_lines": 6,
    }


def test_parse_lcov_info() -> None:
    """Parses LCOV SF/LF/LH records into normalized relative POSIX paths."""
    lcov = """TN:
SF:./src/atl/utils.py
LF:10
LH:8
end_of_record
"""
    report = parse_coverage_report(None, None, lcov)
    data = report.to_dict()

    assert data["available"] is True
    assert data["source"] == "lcov.info"
    assert data["measured_at"] is None
    assert data["by_path"]["src/atl/utils.py"] == {
        "pct": 80.0,
        "covered_lines": 8,
        "total_lines": 10,
    }


def test_parse_malformed_coverage_falls_back_to_next_source() -> None:
    """Malformed XML falls through cleanly to valid JSON coverage report."""
    valid_json = json.dumps(
        {
            "files": {
                "src/atl/ok.py": {
                    "summary": {"percent_covered": 100, "covered_lines": 2, "num_statements": 2}
                }
            }
        }
    )

    report = parse_coverage_report("<broken", valid_json, None)

    assert report.available is True
    assert report.source == "coverage.json"
    assert "src/atl/ok.py" in report.by_path


@pytest.mark.parametrize(
    (
        "is_populated",
        "is_generated",
        "mapped_tests_count",
        "docstring_coverage",
        "line_coverage_pct",
        "expected",
    ),
    [
        (False, False, 0, 0.0, None, "na_stub_or_generated"),
        (True, True, 1, 1.0, 100.0, "na_stub_or_generated"),
        (True, False, 2, 0.8, None, "complete"),
        (True, False, 0, 0.9, 80.0, "complete"),
        (True, False, 0, 0.9, 60.0, "missing_tests"),
        (True, False, 0, 0.9, None, "missing_tests"),
        (True, False, 1, 0.79, 95.0, "missing_docs"),
        (True, False, 1, 0.0, 50.0, "missing_docs"),
        (True, False, 0, 0.0, 0.0, "missing_both"),
    ],
)
def test_classify_module_quality_five_states(
    is_populated: bool,
    is_generated: bool,
    mapped_tests_count: int,
    docstring_coverage: float | None,
    line_coverage_pct: float | None,
    expected: str,
) -> None:
    """Classifies all five Quality states accurately across test/doc/coverage signals."""
    result = classify_module_quality(
        is_populated=is_populated,
        is_generated=is_generated,
        mapped_tests_count=mapped_tests_count,
        docstring_coverage=docstring_coverage,
        line_coverage_pct=line_coverage_pct,
    )
    assert result == expected


def test_quality_threshold_constants_and_stub_classification() -> None:
    """Verify SSOT threshold constants, 0.79/0.80 boundary, and stub handling."""
    assert QUALITY_DOCSTRING_THRESHOLD == 0.8
    assert QUALITY_COVERAGE_THRESHOLD_PCT == 80.0

    # Docstring coverage just below 0.80 must not classify as complete.
    assert (
        classify_module_quality(
            is_populated=True,
            is_generated=False,
            mapped_tests_count=1,
            docstring_coverage=0.79,
            line_coverage_pct=100.0,
        )
        == "missing_docs"
    )

    # Docstring coverage at exactly 0.80 with mapped tests classifies as complete.
    assert (
        classify_module_quality(
            is_populated=True,
            is_generated=False,
            mapped_tests_count=1,
            docstring_coverage=0.80,
            line_coverage_pct=None,
        )
        == "complete"
    )

    # Stub and generated modules always classify as na_stub_or_generated.
    assert (
        classify_module_quality(
            is_populated=True,
            is_generated=False,
            mapped_tests_count=3,
            docstring_coverage=1.0,
            line_coverage_pct=100.0,
            is_stub=True,
        )
        == "na_stub_or_generated"
    )
