"""Published Language contracts for Atlas synthesis and rendering.

Responsibility:
    Define immutable, slotted zone classification policies, summary statistics,
    and render job descriptors shared across ATL bounded contexts.

Key dependencies:
    Standard library (`dataclasses`, `typing`) and `atl.contracts.git_types`.

Public exports:
    `SCHEMA_VERSION`, `ZoneRule`, `ZonePolicy`, `AtlasStats`, `RenderJob`,
    `ProjectMetadata`.

Import side effects:
    None.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from atl.contracts.git_types import WORKTREE_REV

SCHEMA_VERSION: str = "1.1"
_VALID_MATCH_KINDS: tuple[str, ...] = ("exact", "prefix", "suffix")


@dataclass(frozen=True, slots=True)
class ZoneRule:
    """Single declarative rule mapping a context pattern to a zone label.

    Object invariant:
        `pattern` and `zone` are non-empty after stripping whitespace, and
        `match_kind` is one of `"exact"`, `"prefix"`, or `"suffix"`.

    Attributes:
        pattern: Pattern text matched against a context identifier.
        zone: Target architectural zone label.
        match_kind: Matching strategy (`"exact"`, `"prefix"`, or `"suffix"`).
    """

    pattern: str
    zone: str
    match_kind: Literal["exact", "prefix", "suffix"] = "exact"

    def __post_init__(self) -> None:
        """Validate rule fields on construction.

        Raises:
            ValueError: If `pattern` or `zone` is blank, or if `match_kind`
                is unsupported.
        """
        if not self.pattern.strip():
            raise ValueError("pattern must be a non-empty string")

        if not self.zone.strip():
            raise ValueError("zone must be a non-empty string")

        if self.match_kind not in _VALID_MATCH_KINDS:
            raise ValueError(
                f"match_kind must be one of {_VALID_MATCH_KINDS}, got {self.match_kind!r}"
            )


@dataclass(frozen=True, slots=True)
class ZonePolicy:
    """Ordered policy classifying architectural contexts into named zones.

    Object invariant:
        `default_zone` is non-empty after stripping whitespace.

    Attributes:
        rules: Ordered tuple of `ZoneRule` entries evaluated first-match-wins.
        default_zone: Fallback zone label when no rule matches.
    """

    rules: tuple[ZoneRule, ...]
    default_zone: str = "Bounded Contexts"

    def __post_init__(self) -> None:
        """Validate policy fallback zone on construction.

        Raises:
            ValueError: If `default_zone` is blank.
        """
        if not self.default_zone.strip():
            raise ValueError("default_zone must be a non-empty string")

    @classmethod
    def default_hexagonal(cls, root_pkg: str) -> ZonePolicy:
        """Build the standard Hexagonal zone classification policy for a package.

        Preconditions:
            `root_pkg` is a non-empty Python package identifier.

        Postconditions:
            Returns a `ZonePolicy` matching shared kernel, published language,
            presentation, configuration, domain, application, and infrastructure
            segments in priority order, defaulting to `"Bounded Contexts"`.

        Raises:
            ValueError: If `root_pkg` is empty or whitespace-only.
        """
        # Normalize root package name before assembling prefix patterns.
        pkg = root_pkg.strip()
        if not pkg:
            raise ValueError("root_pkg must be a non-empty string")

        rules = (
            ZoneRule(pattern=f"{pkg}.shared_kernel", zone="Shared Kernel", match_kind="prefix"),
            ZoneRule(pattern=f"{pkg}.contracts", zone="Published Language", match_kind="prefix"),
            ZoneRule(pattern=f"{pkg}.presentation", zone="Presentation", match_kind="prefix"),
            ZoneRule(pattern=f"{pkg}.config", zone="Configuration", match_kind="prefix"),
            ZoneRule(pattern=".domain", zone="Domain Core", match_kind="suffix"),
            ZoneRule(pattern=".application", zone="Application", match_kind="suffix"),
            ZoneRule(pattern=".infrastructure", zone="Infrastructure", match_kind="suffix"),
        )
        return cls(rules=rules)

    def classify_zone(self, context: str) -> str:
        """Classify a context identifier using first-match-wins rule evaluation.

        Args:
            context: Dotted module or bounded context identifier to classify.

        Returns:
            Zone label of the first matching rule, or `default_zone` when no
            rule matches.

        Complexity:
            O(len(self.rules)).
        """
        # Evaluate declared rules sequentially to preserve priority semantics.
        for rule in self.rules:
            if rule.match_kind == "exact" and context == rule.pattern:
                return rule.zone
            if rule.match_kind == "prefix" and context.startswith(rule.pattern):
                return rule.zone
            if rule.match_kind == "suffix" and context.endswith(rule.pattern):
                return rule.zone

        return self.default_zone


@dataclass(frozen=True, slots=True)
class AtlasStats:
    """Aggregate numeric counters summarizing a synthesized Atlas.

    Object invariant:
        Every counter is a non-negative integer (booleans rejected).

    Attributes:
        commit_count: Total commits included in the Atlas.
        branch_count: Total branches included in the Atlas.
        module_count: Total source modules analyzed.
        class_count: Total classes extracted.
        function_count: Total functions and methods extracted.
        test_count: Total tests discovered.
    """

    commit_count: int
    branch_count: int
    module_count: int
    class_count: int
    function_count: int
    test_count: int

    def __post_init__(self) -> None:
        """Reject boolean and negative counter values on construction.

        Raises:
            ValueError: If any counter is a boolean or less than zero.
        """
        for field_name, value in (
            ("commit_count", self.commit_count),
            ("branch_count", self.branch_count),
            ("module_count", self.module_count),
            ("class_count", self.class_count),
            ("function_count", self.function_count),
            ("test_count", self.test_count),
        ):
            if isinstance(value, bool) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class RenderJob:
    """Immutable descriptor specifying an Atlas static publishing job.

    Object invariant:
        `output_dir`, `title`, `schema_version`, and `rev` are non-empty.

    Attributes:
        output_dir: Destination directory path for generated artifacts.
        title: Human-readable title displayed in rendered views.
        schema_version: Published schema version tag.
        rev: Revision identifier rendered by this job.
    """

    output_dir: str
    title: str
    schema_version: str = SCHEMA_VERSION
    rev: str = WORKTREE_REV

    def __post_init__(self) -> None:
        """Validate required render job fields on construction.

        Raises:
            ValueError: If any required string field is empty or blank.
        """
        for field_name, value in (
            ("output_dir", self.output_dir),
            ("title", self.title),
            ("schema_version", self.schema_version),
            ("rev", self.rev),
        ):
            if not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")


@dataclass(frozen=True, slots=True)
class ProjectMetadata:
    """Immutable metadata entry describing a workspace repository in the cache.

    Object invariant:
        `status` is either `"cached"` or `"not_built"`.

    Attributes:
        slug: Strict filesystem-safe project cache identifier.
        repo_path: Absolute resolved POSIX path to the repository root.
        repo_name: Display repository name.
        brand_mark: Short brand badge string shown in the Cockpit header.
        branch_tips_fingerprint: Deterministic digest of branch tips and flags.
        updated_at: ISO-8601 UTC timestamp of last cache update (empty if unbuilt).
        status: Whether the project payload is cached or not yet built.
        has_offline_html: True when an exported `atlas.html` exists in cache.
        source_kind: Origin kind (`"local"` or `"remote"`).
        source_url: Remote repository URL when `source_kind` is `"remote"`.
        display_name: Optional user-assigned alias shown in the Project Repertoire.
        last_accessed_at: ISO-8601 UTC timestamp when the project was last loaded.
        payload_size_bytes: Size in bytes of cached `atlas_data.json` (0 when absent).
    """

    slug: str
    repo_path: str
    repo_name: str
    brand_mark: str
    branch_tips_fingerprint: str
    updated_at: str
    status: Literal["cached", "not_built"] = "cached"
    has_offline_html: bool = False
    source_kind: Literal["local", "remote"] = "local"
    source_url: str = ""
    display_name: str = ""
    last_accessed_at: str = ""
    payload_size_bytes: int = 0
