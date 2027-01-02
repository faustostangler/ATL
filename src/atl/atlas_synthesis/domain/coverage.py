"""Structured coverage artifact parsing and 5-state Quality classifier.

Responsibility:
    Parse Cobertura `coverage.xml`, coverage.py `coverage.json`, and
    `lcov.info` into normalized repository-relative coverage maps with explicit
    provenance and honest unavailable reporting. Classify modules into the
    five-state Quality model (`not_applicable`, `complete`, `missing_tests`,
    `missing_docs`, `missing_both`).

Key dependencies:
    Standard library only (`dataclasses`, `datetime`, `json`, `re`,
    `xml.etree.ElementTree`).

Public exports:
    `CoverageEntry`, `CoverageReport`, `parse_coverage_report`,
    `classify_module_quality`.

Import side effects:
    None.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

QUALITY_DOCSTRING_THRESHOLD: Final[float] = 0.8
QUALITY_COVERAGE_THRESHOLD_PCT: Final[float] = 80.0

_UNAVAILABLE_REASON = (
    "No structured coverage report (coverage.xml, coverage.json, or lcov.info) found."
)
_UNSAFE_XML_DECL_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class CoverageEntry:
    """Line coverage measurement for a single normalized POSIX source path.

    Attributes:
        pct: Percentage of covered lines in `[0.0, 100.0]`, rounded to 2 decimals.
        covered_lines: Number of executed lines or statements.
        total_lines: Total measurable lines or statements.
    """

    pct: float
    covered_lines: int
    total_lines: int


@dataclass(frozen=True, slots=True)
class CoverageReport:
    """Normalized coverage report with provenance metadata.

    Attributes:
        available: True when a structured coverage artifact parsed successfully.
        source: Repository-relative artifact filename when available.
        measured_at: Artifact timestamp string when present in the format.
        reason: Diagnostic explanation when `available` is False.
        by_path: Mapping from normalized POSIX path to `CoverageEntry`.
    """

    available: bool
    source: str | None
    measured_at: str | None
    reason: str
    by_path: dict[str, CoverageEntry]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the coverage report into a JSON-compatible dictionary."""
        return {
            "available": self.available,
            "source": self.source,
            "measured_at": self.measured_at,
            "reason": self.reason,
            "by_path": {
                path: {
                    "pct": entry.pct,
                    "covered_lines": entry.covered_lines,
                    "total_lines": entry.total_lines,
                }
                for path, entry in sorted(self.by_path.items())
            },
        }


def _normalize_posix_path(raw_path: str) -> str:
    """Normalize a raw artifact path to a relative POSIX path."""
    normalized = raw_path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _format_timestamp(raw_ts: str | None) -> str | None:
    """Convert numeric Unix seconds/milliseconds or ISO strings to ISO-8601 UTC."""
    if raw_ts is None:
        return None
    cleaned = raw_ts.strip()
    if not cleaned:
        return None
    try:
        numeric = float(cleaned)
    except ValueError:
        return cleaned
    if numeric > 1e12:
        numeric /= 1000.0
    try:
        return datetime.fromtimestamp(numeric, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return cleaned


def _parse_cobertura_xml(xml_text: str) -> CoverageReport | None:
    """Parse Cobertura `coverage.xml` while rejecting DTD/ENTITY declarations."""
    if _UNSAFE_XML_DECL_RE.search(xml_text):
        return None
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    measured_at = _format_timestamp(root.attrib.get("timestamp"))
    by_path: dict[str, CoverageEntry] = {}

    # Extract per-class coverage entries using line tags when present.
    for cls_el in root.iter("class"):
        raw_filename = cls_el.attrib.get("filename", "")
        if not raw_filename:
            continue
        path = _normalize_posix_path(raw_filename)
        if not path:
            continue

        line_elements = list(cls_el.findall("./lines/line"))
        if line_elements:
            total_lines = len(line_elements)
            covered_lines = 0
            for line_el in line_elements:
                try:
                    hits = int(line_el.attrib.get("hits", "0"))
                except ValueError:
                    hits = 0
                if hits > 0:
                    covered_lines += 1
            pct = round((covered_lines / total_lines) * 100.0, 2) if total_lines > 0 else 0.0
        else:
            total_lines = 0
            covered_lines = 0
            try:
                pct = round(float(cls_el.attrib.get("line-rate", "0.0")) * 100.0, 2)
            except ValueError:
                pct = 0.0

        by_path[path] = CoverageEntry(
            pct=pct,
            covered_lines=covered_lines,
            total_lines=total_lines,
        )

    return CoverageReport(
        available=True,
        source="coverage.xml",
        measured_at=measured_at,
        reason="",
        by_path=by_path,
    )


def _parse_coverage_json(json_text: str) -> CoverageReport | None:
    """Parse coverage.py `coverage.json` into normalized entries."""
    try:
        data = json.loads(json_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    files = data.get("files")
    if not isinstance(files, dict):
        return None

    meta = data.get("meta")
    measured_at: str | None = None
    if isinstance(meta, dict) and isinstance(meta.get("timestamp"), str):
        measured_at = _format_timestamp(meta["timestamp"])

    by_path: dict[str, CoverageEntry] = {}
    for raw_path, file_data in files.items():
        if not isinstance(raw_path, str) or not isinstance(file_data, dict):
            continue
        summary = file_data.get("summary")
        if not isinstance(summary, dict):
            continue
        path = _normalize_posix_path(raw_path)
        if not path:
            continue
        try:
            pct = round(float(summary.get("percent_covered", 0.0)), 2)
        except (TypeError, ValueError):
            pct = 0.0
        try:
            covered_lines = int(summary.get("covered_lines", 0))
        except (TypeError, ValueError):
            covered_lines = 0
        raw_total = summary.get("num_statements", summary.get("total_lines", 0))
        try:
            total_lines = int(raw_total) if raw_total is not None else 0
        except (TypeError, ValueError):
            total_lines = 0
        by_path[path] = CoverageEntry(
            pct=pct,
            covered_lines=covered_lines,
            total_lines=total_lines,
        )

    return CoverageReport(
        available=True,
        source="coverage.json",
        measured_at=measured_at,
        reason="",
        by_path=by_path,
    )


def _parse_lcov(lcov_text: str) -> CoverageReport | None:
    """Parse `lcov.info` `SF:`/`LF:`/`LH:` records into normalized entries."""
    by_path: dict[str, CoverageEntry] = {}
    current_path: str | None = None
    lf: int | None = None
    lh: int | None = None
    da_total = 0
    da_covered = 0

    for raw_line in lcov_text.splitlines():
        line = raw_line.strip()
        if line.startswith("SF:"):
            current_path = _normalize_posix_path(line[3:])
            lf = None
            lh = None
            da_total = 0
            da_covered = 0
        elif line.startswith("LF:"):
            try:
                lf = int(line[3:].strip())
            except ValueError:
                lf = None
        elif line.startswith("LH:"):
            try:
                lh = int(line[3:].strip())
            except ValueError:
                lh = None
        elif line.startswith("DA:"):
            parts = line[3:].split(",")
            if len(parts) >= 2:
                da_total += 1
                try:
                    if int(parts[1]) > 0:
                        da_covered += 1
                except ValueError:
                    pass
        elif line == "end_of_record" and current_path:
            total_lines = lf if lf is not None else da_total
            covered_lines = lh if lh is not None else da_covered
            pct = round((covered_lines / total_lines) * 100.0, 2) if total_lines > 0 else 0.0
            by_path[current_path] = CoverageEntry(
                pct=pct,
                covered_lines=covered_lines,
                total_lines=total_lines,
            )
            current_path = None

    if not by_path:
        return None

    return CoverageReport(
        available=True,
        source="lcov.info",
        measured_at=None,
        reason="",
        by_path=by_path,
    )


def parse_coverage_report(
    coverage_xml: str | None,
    coverage_json: str | None,
    lcov_text: str | None,
) -> CoverageReport:
    """Parse the first valid structured coverage report from candidate inputs.

    Args:
        coverage_xml: Optional contents of Cobertura `coverage.xml`.
        coverage_json: Optional contents of coverage.py `coverage.json`.
        lcov_text: Optional contents of `lcov.info`.

    Returns:
        `CoverageReport` with provenance and normalized POSIX path entries, or
        an honest unavailable report when no valid artifact is provided.
    """
    if coverage_xml is not None:
        parsed = _parse_cobertura_xml(coverage_xml)
        if parsed is not None:
            return parsed

    if coverage_json is not None:
        parsed = _parse_coverage_json(coverage_json)
        if parsed is not None:
            return parsed

    if lcov_text is not None:
        parsed = _parse_lcov(lcov_text)
        if parsed is not None:
            return parsed

    return CoverageReport(
        available=False,
        source=None,
        measured_at=None,
        reason=_UNAVAILABLE_REASON,
        by_path={},
    )


def classify_module_quality(
    *,
    is_populated: bool,
    is_generated: bool,
    mapped_tests_count: int,
    docstring_coverage: float | None,
    line_coverage_pct: float | None,
    is_stub: bool = False,
) -> str:
    """Classify a module into one of five Quality states.

    Args:
        is_populated: Whether the module contains meaningful code/symbols.
        is_generated: Whether the module is generated or vendored.
        mapped_tests_count: Number of test files mapped to this module.
        docstring_coverage: Docstring coverage fraction in `[0.0, 1.0]`.
        line_coverage_pct: Line coverage percentage in `[0.0, 100.0]`, if known.
        is_stub: Whether the module is a stub without runtime implementation.

    Returns:
        One of `"na_stub_or_generated"`, `"complete"`, `"missing_tests"`,
        `"missing_docs"`, or `"missing_both"`.
    """
    if is_stub or is_generated or not is_populated:
        return "na_stub_or_generated"

    has_tests = mapped_tests_count > 0 or (
        line_coverage_pct is not None and line_coverage_pct >= QUALITY_COVERAGE_THRESHOLD_PCT
    )
    has_docs = docstring_coverage is not None and docstring_coverage >= QUALITY_DOCSTRING_THRESHOLD

    if has_tests and has_docs:
        return "complete"
    if has_docs:
        return "missing_tests"
    if has_tests:
        return "missing_docs"
    return "missing_both"


__all__: list[str] = [
    "QUALITY_COVERAGE_THRESHOLD_PCT",
    "QUALITY_DOCSTRING_THRESHOLD",
    "CoverageEntry",
    "CoverageReport",
    "classify_module_quality",
    "parse_coverage_report",
]
