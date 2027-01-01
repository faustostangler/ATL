"""Pure ADR and SPEC document parser for embedded Atlas payload records.

Extracts canonical identifiers, YAML frontmatter or Markdown bold metadata,
and sanitized body slices using the Python standard library only.
"""

import re
from pathlib import PurePosixPath

MAX_DOCUMENT_BODY_CHARS = 64_000
_TRUNCATION_SUFFIX = "\n\n[Truncated]"
_DOC_ID_RE = re.compile(r"\b((?:ADR|SPEC)-\d{3,4})\b", re.IGNORECASE)
_HEADING_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
_BOLD_STATUS_RE = re.compile(r"^\*\*Status:\*\*\s*(.+?)\s*$", re.MULTILINE | re.IGNORECASE)
_BOLD_DATE_RE = re.compile(r"^\*\*Date:\*\*\s*(.+?)\s*$", re.MULTILINE | re.IGNORECASE)


def extract_doc_id_from_path(doc_path: str) -> str:
    """Extract a canonical ADR or SPEC identifier from a repository path.

    Args:
        doc_path: Repository-relative POSIX path to a Markdown document.

    Returns:
        Uppercased canonical identifier such as ``"ADR-0010"`` or
        ``"SPEC-0008"``, falling back to the file stem when no pattern matches.
    """
    normalized = doc_path.replace("\\", "/")

    # Match canonical ADR/SPEC token first, falling back to the path stem.
    match = _DOC_ID_RE.search(normalized)
    if match is not None:
        return match.group(1).upper()
    return PurePosixPath(normalized).stem


def _strip_quotes(value: str) -> str:
    """Strip matching surrounding single or double quotes from a scalar string."""
    trimmed = value.strip()
    if len(trimmed) >= 2 and trimmed[0] == trimmed[-1] and trimmed[0] in {"'", '"'}:
        return trimmed[1:-1].strip()
    return trimmed


def _split_frontmatter(raw_content: str) -> tuple[dict[str, str], str]:
    """Split optional leading YAML frontmatter into scalar metadata and body text."""
    lines = raw_content.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, raw_content

    # Locate the closing frontmatter delimiter line.
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, raw_content

    # Parse top-level scalar key-value pairs using standard-library string splitting.
    metadata: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if not line or line[0].isspace() or ":" not in line:
            continue
        key, raw_value = line.split(":", 1)
        clean_key = key.strip().lower()
        clean_value = _strip_quotes(raw_value)
        if clean_key and clean_value:
            metadata[clean_key] = clean_value

    body = "\n".join(lines[end_idx + 1 :])
    return metadata, body


def _classify_doc_kind(doc_id: str, doc_path: str) -> str:
    """Classify a document record as ``adr``, ``spec``, or generic ``doc``."""
    normalized = f"/{doc_path.replace('\\', '/').lower()}/"
    if doc_id.startswith("ADR-") or "/adr/" in normalized:
        return "adr"
    if doc_id.startswith("SPEC-") or "/specs/" in normalized:
        return "spec"
    return "doc"


def parse_adr_spec_document(doc_path: str, raw_content: str) -> dict[str, str]:
    """Parse an ADR or SPEC Markdown file into a JSON-serializable payload record.

    Args:
        doc_path: Repository-relative path to the source Markdown document.
        raw_content: Full UTF-8 text read from the repository revision.

    Returns:
        Dictionary containing ``id``, ``kind``, ``path``, ``title``, ``status``,
        ``date``, and frontmatter-stripped ``body`` (capped at
        ``MAX_DOCUMENT_BODY_CHARS`` characters with a truncation marker when
        exceeded).
    """
    doc_id = extract_doc_id_from_path(doc_path)
    kind = _classify_doc_kind(doc_id, doc_path)

    # Separate optional YAML frontmatter from clean Markdown prose.
    metadata, raw_body = _split_frontmatter(raw_content)
    body = raw_body.strip()

    # Resolve title from frontmatter, first H1 heading, or canonical document ID.
    title = metadata.get("title", "")
    if not title:
        heading_match = _HEADING_RE.search(body)
        title = heading_match.group(1).strip() if heading_match is not None else doc_id

    # Resolve status from frontmatter, bold Markdown metadata, or Unknown default.
    status = metadata.get("status", "")
    if not status:
        status_match = _BOLD_STATUS_RE.search(body)
        status = status_match.group(1).strip() if status_match is not None else "Unknown"

    # Resolve date from frontmatter or bold Markdown metadata.
    date = metadata.get("date", "")
    if not date:
        date_match = _BOLD_DATE_RE.search(body)
        date = date_match.group(1).strip() if date_match is not None else ""

    # Cap oversized document bodies so embedded payloads stay bounded.
    if len(body) > MAX_DOCUMENT_BODY_CHARS:
        body = f"{body[:MAX_DOCUMENT_BODY_CHARS]}{_TRUNCATION_SUFFIX}"

    return {
        "id": doc_id,
        "kind": kind,
        "path": doc_path,
        "title": title,
        "status": status,
        "date": date,
        "body": body,
    }


__all__: list[str] = [
    "MAX_DOCUMENT_BODY_CHARS",
    "extract_doc_id_from_path",
    "parse_adr_spec_document",
]
