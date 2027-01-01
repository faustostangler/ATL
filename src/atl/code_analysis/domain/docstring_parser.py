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
    "responsibility": "responsibility",
    "start here if": "start_here_if",
    "entry points": "entry_points",
    "entry point": "entry_points",
    "inputs": "inputs",
    "outputs": "outputs",
    "non-responsibilities": "non_responsibilities",
    "non responsibilities": "non_responsibilities",
    "see also": "see_also",
}

_ENTRY_PATTERN = re.compile(r"^([A-Za-z_][A-Za-z0-9_.*]*)(?:\s*\([^)]*\))?\s*:\s*(.*)$")
_LIST_MARKERS: tuple[str, ...] = ("- ", "* ", "• ")


def _normalize_entry_list(items: list[tuple[str, list[str]]]) -> tuple[tuple[str, str], ...]:
    """Collapse accumulated multi-line entry descriptions into immutable pairs."""
    return tuple((name, " ".join(part for part in lines if part)) for name, lines in items)


def _normalize_ref_list(lines: list[str]) -> tuple[str, ...]:
    """Strip list markers/backticks, split commas, and deduplicate preserving order."""

    # Extract each non-empty item while maintaining declaration order.
    seen: set[str] = set()
    items: list[str] = []
    for raw_line in lines:
        cleaned = raw_line.strip()
        for marker in _LIST_MARKERS:
            if cleaned.startswith(marker):
                cleaned = cleaned[len(marker) :].strip()
                break
        for part in cleaned.split(","):
            token = part.strip().strip("`").strip()
            if token and token not in seen:
                seen.add(token)
                items.append(token)
    return tuple(items)


def parse_docstring(raw: str | None) -> DocInfo:
    """Parse a Google-style docstring into an immutable `DocInfo` instance.

    Supports `Args:`, `Arguments:`, `Attributes:`, `Returns:`, `Raises:`,
    `Notes:`, and structured context sections (`Responsibility:`,
    `Start here if:`, `Entry points:`, `Inputs:`, `Outputs:`,
    `Non-responsibilities:`, `See also:`). Returns `EMPTY_DOC` for `None` or
    blank text.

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
    text_sections: dict[str, list[str]] = {
        "responsibility": [],
        "start_here_if": [],
        "inputs": [],
        "outputs": [],
        "non_responsibilities": [],
    }
    list_sections: dict[str, list[str]] = {
        "entry_points": [],
        "see_also": [],
    }

    current_section: str = ""
    section_map: dict[str, list[tuple[str, list[str]]]] = {
        "args": args,
        "attributes": attributes,
        "raises": raises,
    }

    # Walk remaining lines tracking active Google-style and context sections.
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
        elif current_section in text_sections:
            text_sections[current_section].append(stripped)
        elif current_section in list_sections:
            list_sections[current_section].append(stripped)

    return DocInfo(
        summary=summary,
        args=_normalize_entry_list(args),
        returns=" ".join(returns_lines),
        raises=_normalize_entry_list(raises),
        attributes=_normalize_entry_list(attributes),
        notes=" ".join(notes_lines),
        responsibility=" ".join(text_sections["responsibility"]),
        start_here_if=" ".join(text_sections["start_here_if"]),
        entry_points=_normalize_ref_list(list_sections["entry_points"]),
        inputs=" ".join(text_sections["inputs"]),
        outputs=" ".join(text_sections["outputs"]),
        non_responsibilities=" ".join(text_sections["non_responsibilities"]),
        see_also=_normalize_ref_list(list_sections["see_also"]),
    )


__all__: list[str] = ["parse_docstring"]
