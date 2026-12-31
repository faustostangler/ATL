"""Total Google-style docstring parser returning frozen `DocInfo` objects.

Never raises on arbitrary Unicode input or `None`.
"""

import inspect
import re

from atl.contracts.ast_types import EMPTY_DOC, DocInfo

_SECTION_HEADERS: dict[str, str] = {
    "args": "args",
    "arguments": "args",
    "attributes": "attributes",
    "returns": "returns",
    "return": "returns",
    "raises": "raises",
    "note": "notes",
    "notes": "notes",
}

_ENTRY_PATTERN = re.compile(r"^([A-Za-z_][A-Za-z0-9_.*]*)(?:\s*\([^)]*\))?\s*:\s*(.*)$")


def _normalize_entry_list(items: list[tuple[str, list[str]]]) -> tuple[tuple[str, str], ...]:
    """Collapse accumulated multi-line entry descriptions into immutable pairs."""
    return tuple((name, " ".join(part for part in lines if part)) for name, lines in items)


def parse_docstring(raw: str | None) -> DocInfo:
    """Parse a Google-style docstring into an immutable `DocInfo` instance.

    Supports `Args:`, `Arguments:`, `Attributes:`, `Returns:`, `Raises:`, and
    indented continuation lines. Returns `EMPTY_DOC` for `None` or blank text.

    Args:
        raw: Raw docstring text, or `None`.

    Returns:
        Frozen `DocInfo` with structured tuple pairs for section entries.
    """

    # Guard empty or None inputs immediately with the shared EMPTY_DOC sentinel.
    if not raw or not raw.strip():
        return EMPTY_DOC

    cleaned = inspect.cleandoc(raw)
    lines = cleaned.splitlines()
    summary = lines[0].strip()

    args: list[tuple[str, list[str]]] = []
    attributes: list[tuple[str, list[str]]] = []
    raises: list[tuple[str, list[str]]] = []
    returns_lines: list[str] = []
    notes_lines: list[str] = []

    current_section: str = ""
    section_map: dict[str, list[tuple[str, list[str]]]] = {
        "args": args,
        "attributes": attributes,
        "raises": raises,
    }

    # Walk remaining lines tracking active Google-style section and continuations.
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue

        if stripped.endswith(":") and stripped[:-1].lower() in _SECTION_HEADERS:
            current_section = _SECTION_HEADERS[stripped[:-1].lower()]
            continue

        if current_section in section_map:
            target = section_map[current_section]
            match = _ENTRY_PATTERN.match(stripped)
            if match and (len(line) - len(line.lstrip()) <= 4 or not target):
                target.append((match.group(1), [match.group(2).strip()]))
            elif target:
                target[-1][1].append(stripped)
            continue

        if current_section == "returns":
            returns_lines.append(stripped)
        elif current_section == "notes":
            notes_lines.append(stripped)

    return DocInfo(
        summary=summary,
        args=_normalize_entry_list(args),
        returns=" ".join(returns_lines),
        raises=_normalize_entry_list(raises),
        attributes=_normalize_entry_list(attributes),
        notes=" ".join(notes_lines),
    )


__all__: list[str] = ["parse_docstring"]
