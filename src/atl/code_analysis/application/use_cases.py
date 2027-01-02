"""Application use cases for the Code Analysis bounded context.

Orchestrates revision file enumeration, extension-routed language extraction,
cross-module composition resolution, and ADR/SPEC discovery to construct
immutable `RepoSnapshot` objects.
"""

import hashlib
import json
import os
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path, PurePosixPath
from typing import Any

from atl.code_analysis.application.ports import LanguageExtractorPort, RevisionFileSourcePort
from atl.code_analysis.domain.diff_engine import attach_compositions
from atl.contracts.ast_types import (
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ImportEvidence,
    ModuleSnapshot,
    RepoSnapshot,
    TestModuleInfo,
    TypeAliasInfo,
)
from atl.contracts.atlas_types import ZonePolicy

_IGNORED_PATH_SEGMENTS: frozenset[str] = frozenset(
    {
        "node_modules",
        "dist",
        "build",
        ".next",
        "target",
        "vendor",
        ".venv",
        "__pycache__",
        "coverage",
    }
)


def _is_ignored_path(repo_path: str) -> bool:
    """Return True when any path segment matches the ignored vendor/build set."""
    parts = PurePosixPath(repo_path.replace("\\", "/")).parts
    return any(part in _IGNORED_PATH_SEGMENTS for part in parts)


BlobCacheKey = tuple[str, str, str, str]

_CACHE_SCHEMA_VERSION = 1


def _tuple_of_pairs(raw: Any) -> tuple[tuple[str, str], ...]:
    """Convert a JSON list of 2-element pairs into a typed immutable tuple."""
    if not isinstance(raw, list):
        return ()
    pairs: list[tuple[str, str]] = []
    for item in raw:
        if isinstance(item, list | tuple) and len(item) == 2:
            pairs.append((str(item[0]), str(item[1])))
    return tuple(pairs)


def _tuple_of_str(raw: Any) -> tuple[str, ...]:
    """Convert a JSON list into an immutable tuple of strings."""
    if not isinstance(raw, list):
        return ()
    return tuple(str(item) for item in raw)


def _doc_info_from_dict(raw: Any) -> DocInfo:
    """Reconstruct an immutable `DocInfo` from a JSON dictionary."""
    if not isinstance(raw, dict):
        return DocInfo()
    return DocInfo(
        summary=str(raw.get("summary", "")),
        args=_tuple_of_pairs(raw.get("args")),
        returns=str(raw.get("returns", "")),
        raises=_tuple_of_pairs(raw.get("raises")),
        attributes=_tuple_of_pairs(raw.get("attributes")),
        notes=str(raw.get("notes", "")),
        responsibility=str(raw.get("responsibility", "")),
        start_here_if=str(raw.get("start_here_if", "")),
        entry_points=_tuple_of_str(raw.get("entry_points")),
        inputs=str(raw.get("inputs", "")),
        outputs=str(raw.get("outputs", "")),
        non_responsibilities=str(raw.get("non_responsibilities", "")),
        see_also=_tuple_of_str(raw.get("see_also")),
    )


def _function_info_from_dict(raw: dict[str, Any]) -> FunctionInfo:
    """Reconstruct an immutable `FunctionInfo` from a JSON dictionary."""
    return FunctionInfo(
        name=str(raw.get("name", "")),
        signature=str(raw.get("signature", "")),
        doc=_doc_info_from_dict(raw.get("doc")),
        is_async=bool(raw.get("is_async", False)),
        is_method=bool(raw.get("is_method", False)),
        is_classmethod=bool(raw.get("is_classmethod", False)),
        is_staticmethod=bool(raw.get("is_staticmethod", False)),
        is_property=bool(raw.get("is_property", False)),
        decorators=_tuple_of_str(raw.get("decorators")),
        lineno=int(raw.get("lineno", 1)),
        end_lineno=int(raw.get("end_lineno", 1)),
        qualified_name=str(raw.get("qualified_name", "")),
        returns=str(raw.get("returns", "")),
        calls=_tuple_of_str(raw.get("calls")),
        raises=_tuple_of_str(raw.get("raises")),
        comments=_tuple_of_str(raw.get("comments")),
        complexity=int(raw.get("complexity", 1)),
        ast_fingerprint=str(raw.get("ast_fingerprint", "")),
    )


def _field_info_from_dict(raw: dict[str, Any]) -> FieldInfo:
    """Reconstruct an immutable `FieldInfo` from a JSON dictionary."""
    raw_default = raw.get("default")
    return FieldInfo(
        name=str(raw.get("name", "")),
        type_annotation=str(raw.get("type_annotation", "")),
        default=str(raw_default) if raw_default is not None else None,
        description=str(raw.get("description", "")),
        lineno=int(raw.get("lineno", 1)),
    )


def _class_info_from_dict(raw: dict[str, Any]) -> ClassInfo:
    """Reconstruct an immutable `ClassInfo` from a JSON dictionary."""
    raw_fields = raw.get("fields", [])
    raw_methods = raw.get("methods", [])
    return ClassInfo(
        name=str(raw.get("name", "")),
        bases=_tuple_of_str(raw.get("bases")),
        doc=_doc_info_from_dict(raw.get("doc")),
        fields=tuple(_field_info_from_dict(item) for item in raw_fields if isinstance(item, dict))
        if isinstance(raw_fields, list)
        else (),
        methods=tuple(
            _function_info_from_dict(item) for item in raw_methods if isinstance(item, dict)
        )
        if isinstance(raw_methods, list)
        else (),
        is_dataclass=bool(raw.get("is_dataclass", False)),
        is_protocol=bool(raw.get("is_protocol", False)),
        is_enum=bool(raw.get("is_enum", False)),
        lineno=int(raw.get("lineno", 1)),
        kind=str(raw.get("kind", "class")),
        type_params=str(raw.get("type_params", "")),
        decorators=_tuple_of_str(raw.get("decorators")),
        end_lineno=int(raw.get("end_lineno", 1)),
        enum_members=_tuple_of_pairs(raw.get("enum_members")),
        compositions=_tuple_of_pairs(raw.get("compositions")),
        ast_fingerprint=str(raw.get("ast_fingerprint", "")),
    )


def _import_evidence_from_dict(raw: dict[str, Any]) -> ImportEvidence:
    """Reconstruct an immutable `ImportEvidence` from a JSON dictionary."""
    res_raw = str(raw.get("resolution", "resolved"))
    resolution = (
        res_raw if res_raw in ("resolved", "external", "ambiguous", "unresolved") else "resolved"
    )
    return ImportEvidence(
        target_module=str(raw.get("target_module", "")),
        symbols=_tuple_of_str(raw.get("symbols")),
        lineno=int(raw.get("lineno", 1)),
        kind=str(raw.get("kind", "import")),
        resolution=resolution,  # type: ignore[arg-type]
    )


def _module_snapshot_from_dict(raw: dict[str, Any]) -> ModuleSnapshot:
    """Reconstruct an immutable `ModuleSnapshot` from a JSON dictionary."""
    raw_classes = raw.get("classes", [])
    raw_functions = raw.get("functions", [])
    raw_aliases = raw.get("type_aliases", [])
    raw_constants = raw.get("constants", [])
    raw_evidences = raw.get("import_evidences", [])
    return ModuleSnapshot(
        module=str(raw.get("module", "")),
        path=str(raw.get("path", "")),
        doc=_doc_info_from_dict(raw.get("doc")),
        classes=tuple(_class_info_from_dict(item) for item in raw_classes if isinstance(item, dict))
        if isinstance(raw_classes, list)
        else (),
        functions=tuple(
            _function_info_from_dict(item) for item in raw_functions if isinstance(item, dict)
        )
        if isinstance(raw_functions, list)
        else (),
        type_aliases=tuple(
            TypeAliasInfo(
                name=str(item.get("name", "")),
                value=str(item.get("value", "")),
                doc=_doc_info_from_dict(item.get("doc")),
                lineno=int(item.get("lineno", 1)),
            )
            for item in raw_aliases
            if isinstance(item, dict)
        )
        if isinstance(raw_aliases, list)
        else (),
        constants=tuple(
            ConstantInfo(
                name=str(item.get("name", "")),
                value=str(item.get("value", "")),
                type_annotation=str(item.get("type_annotation", "")),
                doc=_doc_info_from_dict(item.get("doc")),
                lineno=int(item.get("lineno", 1)),
            )
            for item in raw_constants
            if isinstance(item, dict)
        )
        if isinstance(raw_constants, list)
        else (),
        imports=_tuple_of_str(raw.get("imports")),
        re_exports=_tuple_of_str(raw.get("re_exports")),
        context=str(raw.get("context", "")),
        layer=str(raw.get("layer", "")),
        loc=int(raw.get("loc", 0)),
        internal_imports=_tuple_of_str(raw.get("internal_imports")),
        external_imports=_tuple_of_str(raw.get("external_imports")),
        is_generated=bool(raw.get("is_generated", False)),
        import_evidences=tuple(
            _import_evidence_from_dict(item) for item in raw_evidences if isinstance(item, dict)
        )
        if isinstance(raw_evidences, list)
        else (),
    )


class BlobAstCache:
    """Content-addressed cache of extracted `ModuleSnapshot` entries.

    Keys combine `(sha256(source), repo_path, extractor_version, zone_policy_sig)`
    so identical files across commits are parsed once while extractor upgrades or
    zone reclassifications invalidate cached entries automatically. Optionally
    persists entries to disk as JSON so unchanged files survive restarts.

    Attributes:
        cache_hits: Count of cache lookups served without invoking the extractor.
        cache_misses: Count of cache lookups requiring extractor invocation.
        blobs_read: Count of source blobs read from the revision file source.
        files_parsed: Count of files actually passed to a language extractor.
    """

    def __init__(self, persist_path: Path | None = None) -> None:
        """Initialize a blob AST cache, optionally loading persisted entries from disk."""
        self._entries: dict[BlobCacheKey, ModuleSnapshot | None] = {}
        self._persist_path = persist_path
        self.cache_hits: int = 0
        self.cache_misses: int = 0
        self.blobs_read: int = 0
        self.files_parsed: int = 0

        # Warm in-memory index from disk when an existing cache file is configured.
        if self._persist_path is not None and self._persist_path.is_file():
            self.load_from_disk(self._persist_path)

    @property
    def persist_path(self) -> Path | None:
        """Return the configured persistence file path, if any."""
        return self._persist_path

    @staticmethod
    def zone_policy_signature(zone_policy: ZonePolicy) -> str:
        """Compute deterministic SHA-256 signature for a `ZonePolicy`."""
        payload = {
            "default_zone": zone_policy.default_zone,
            "rules": [
                {"pattern": r.pattern, "zone": r.zone, "match_kind": r.match_kind}
                for r in zone_policy.rules
            ],
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def build_key(
        source: str,
        repo_path: str,
        extractor_version: str,
        zone_policy_sig: str,
    ) -> BlobCacheKey:
        """Build the immutable content-addressed cache key tuple."""
        digest = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()
        return (digest, repo_path, extractor_version, zone_policy_sig)

    def get_or_extract(
        self,
        key: BlobCacheKey,
        parse_fn: Callable[[], ModuleSnapshot | None],
    ) -> ModuleSnapshot | None:
        """Return cached extraction result for `key`, or compute and store via `parse_fn`."""
        if key in self._entries:
            self.cache_hits += 1
            return self._entries[key]

        # Increment miss and parsed counters strictly on cache misses.
        self.cache_misses += 1
        self.files_parsed += 1
        result = parse_fn()
        self._entries[key] = result
        return result

    def save_to_disk(self, path: Path | None = None) -> Path | None:
        """Atomically persist all cached AST entries as JSON to `path` or `persist_path`."""
        target = path or self._persist_path
        if target is None:
            return None

        # Serialize tuple keys as compact JSON strings and ModuleSnapshots via dataclasses.asdict.
        serialized_entries: dict[str, dict[str, Any] | None] = {}
        for key, snapshot in self._entries.items():
            encoded_key = json.dumps(list(key), separators=(",", ":"))
            serialized_entries[encoded_key] = asdict(snapshot) if snapshot is not None else None

        envelope = {
            "schema_version": _CACHE_SCHEMA_VERSION,
            "entries": serialized_entries,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(envelope, handle, separators=(",", ":"))
            os.replace(tmp_path, target)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return target

    def load_from_disk(self, path: Path | None = None) -> int:
        """Load cached AST entries from JSON on disk, returning count of loaded entries."""
        source_path = path or self._persist_path
        if source_path is None or not source_path.is_file():
            return 0

        # Ignore corrupt or incompatible cache files so ingestion proceeds cleanly.
        try:
            raw: Any = json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return 0

        if not isinstance(raw, dict) or raw.get("schema_version") != _CACHE_SCHEMA_VERSION:
            return 0
        raw_entries = raw.get("entries")
        if not isinstance(raw_entries, dict):
            return 0

        loaded = 0
        for encoded_key, value in raw_entries.items():
            try:
                key_parts: Any = json.loads(str(encoded_key))
            except json.JSONDecodeError:
                continue
            if not isinstance(key_parts, list) or len(key_parts) != 4:
                continue
            key: BlobCacheKey = (
                str(key_parts[0]),
                str(key_parts[1]),
                str(key_parts[2]),
                str(key_parts[3]),
            )
            if value is None:
                self._entries[key] = None
                loaded += 1
            elif isinstance(value, dict):
                self._entries[key] = _module_snapshot_from_dict(value)
                loaded += 1
        return loaded

    def clear(self) -> None:
        """Evict all cached entries and reset telemetry counters."""
        self._entries.clear()
        self.cache_hits = 0
        self.cache_misses = 0
        self.blobs_read = 0
        self.files_parsed = 0

    def stats(self) -> dict[str, int]:
        """Return exact cache telemetry dict matching the Wave 30b contract."""
        return {
            "hits": self.cache_hits,
            "misses": self.cache_misses,
            "blobs_read": self.blobs_read,
            "files_parsed": self.files_parsed,
        }


class BuildRepoSnapshotUseCase:
    """Build an immutable `RepoSnapshot` for a revision using registered extractors.

    Attributes:
        _file_source: Revision file reader satisfying `RevisionFileSourcePort`.
        _extractors: Ordered sequence of language extractor ports.
        _zone_policy: Optional zone classification policy override.
        _blob_cache: Content-addressed AST cache shared across revisions.
    """

    def __init__(
        self,
        file_source: RevisionFileSourcePort,
        extractors: Sequence[LanguageExtractorPort],
        zone_policy: ZonePolicy | None = None,
        blob_cache: BlobAstCache | None = None,
    ) -> None:
        """Bind file source, extractors, optional zone policy, and optional blob cache."""
        self._file_source = file_source
        self._extractors = tuple(extractors)
        self._zone_policy = zone_policy
        self._blob_cache = blob_cache if blob_cache is not None else BlobAstCache()

    @property
    def blob_cache(self) -> BlobAstCache:
        """Return the active content-addressed `BlobAstCache`."""
        return self._blob_cache

    @property
    def cache_hits(self) -> int:
        """Return total `BlobAstCache` hits recorded by this use case."""
        return self._blob_cache.cache_hits

    @property
    def cache_misses(self) -> int:
        """Return total `BlobAstCache` misses recorded by this use case."""
        return self._blob_cache.cache_misses

    def _find_extractor(self, repo_path: str) -> LanguageExtractorPort | None:
        """Return the first extractor matching `repo_path`'s suffix, or `None`."""
        suffix = PurePosixPath(repo_path).suffix.lower()
        for extractor in self._extractors:
            if suffix in extractor.supported_extensions:
                return extractor
        return None

    def _list_markdown_docs(self, rev: str, prefix: str) -> tuple[str, ...]:
        """Return sorted POSIX `.md` file paths under `prefix` at `rev`."""
        files = self._file_source.list_tree_files(rev, prefix)
        return tuple(sorted(path for path in files if path.lower().endswith(".md")))

    def execute(
        self,
        rev: str,
        src_root: str,
        tests_root: str,
        root_pkg: str,
        docs_root: str = "docs",
    ) -> RepoSnapshot:
        """Enumerate files at `rev`, route to extractors, and build `RepoSnapshot`.

        Args:
            rev: Revision label or commit SHA to inspect.
            src_root: Repository-relative source root directory.
            tests_root: Repository-relative tests root directory.
            root_pkg: Root package identifier passed to extractors.
            docs_root: Repository-relative documentation root directory.

        Returns:
            Immutable `RepoSnapshot` containing enriched modules, test modules,
            and discovered ADR/SPEC Markdown files.
        """
        zone_policy = self._zone_policy or ZonePolicy.default_hexagonal(root_pkg)
        zone_policy_sig = self._blob_cache.zone_policy_signature(zone_policy)

        # Extract source modules routed by file extension while reusing cached blobs.
        raw_modules: dict[str, ModuleSnapshot] = {}
        for repo_path in self._file_source.list_tree_files(rev, src_root):
            if _is_ignored_path(repo_path):
                continue
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue

            # Count every source blob read from the revision store before cache lookup.
            self._blob_cache.blobs_read += 1
            extractor_version = str(
                getattr(extractor, "extractor_version", f"{extractor.language_name}:1")
            )
            cache_key = self._blob_cache.build_key(
                source=source,
                repo_path=repo_path,
                extractor_version=extractor_version,
                zone_policy_sig=zone_policy_sig,
            )

            def _extract(
                ext: LanguageExtractorPort = extractor,
                path: str = repo_path,
                src: str = source,
            ) -> ModuleSnapshot | None:
                return ext.extract_module(path, src, src_root, root_pkg, zone_policy)

            parsed = self._blob_cache.get_or_extract(cache_key, _extract)
            if parsed is not None:
                raw_modules[parsed.module] = parsed

        # Attach cross-module field compositions across all extracted modules.
        enriched_modules = attach_compositions(raw_modules)

        # Extract test modules routed by file extension while skipping unparseable files.
        test_modules: list[TestModuleInfo] = []
        for repo_path in self._file_source.list_tree_files(rev, tests_root):
            if _is_ignored_path(repo_path):
                continue
            extractor = self._find_extractor(repo_path)
            if extractor is None:
                continue
            source = self._file_source.read_file_at_rev(rev, repo_path)
            if source is None:
                continue
            parsed_test = extractor.extract_test_module(repo_path, source, root_pkg)
            if parsed_test is not None:
                test_modules.append(parsed_test)

        # Discover ADR and SPEC Markdown files under docs_root.
        norm_docs = docs_root.rstrip("/")
        adr_files = self._list_markdown_docs(rev, f"{norm_docs}/adr")
        spec_files = self._list_markdown_docs(rev, f"{norm_docs}/specs")

        return RepoSnapshot(
            rev=rev,
            commit_sha=rev,
            modules=tuple(enriched_modules[k] for k in sorted(enriched_modules)),
            test_modules=tuple(test_modules),
            adr_files=adr_files,
            spec_files=spec_files,
        )


ExtractSnapshotUseCase = BuildRepoSnapshotUseCase

__all__: list[str] = [
    "BlobAstCache",
    "BlobCacheKey",
    "BuildRepoSnapshotUseCase",
    "ExtractSnapshotUseCase",
]
