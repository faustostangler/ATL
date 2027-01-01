"""Atlas Synthesis bounded context package.

Responsibility:
    Transform commit histories, repository snapshots, and symbol deltas into the
    temporal schema v1.1 Atlas payload with weighted import evidences, cycle
    detection, validated context documentation, and cumulative metrics.

Start here if:
    You are inspecting edge weights, Tarjan SCC cycle detection, context doc
    validation, lineage tracking, or payload serialization.

Entry points:
    - `atl.atlas_synthesis.domain.payload_builder.build_atlas_payload`
    - `atl.atlas_synthesis.domain.graph_builder.build_edges`
    - `atl.atlas_synthesis.domain.graph_builder.detect_cycles`
    - `atl.atlas_synthesis.application.use_cases.SynthesizeAtlasUseCase`

Inputs:
    Aligned `CommitRecord`, `RepoSnapshot`, `SymbolDelta`, and `BranchRecord`
    sequences plus optional source text lookups.

Outputs:
    JSON-serializable schema v1.1 Atlas payloads containing contexts, modules,
    edges, import evidences, cycles, lineage, and embedded ADR/SPEC documents.

Non-responsibilities:
    Does not invoke Git CLI commands, run AST/tree-sitter parsers, or assemble
    HTML/CSS/JS bundles.

See also:
    - ADR-0011
    - ADR-0013
    - SPEC-0013
"""

from atl.atlas_synthesis.application import (
    AtlasPayloadStorePort,
    SourceReaderPort,
    SynthesizeAtlasUseCase,
)
from atl.atlas_synthesis.domain import (
    AtlasSynthesisError,
    CumulativeState,
    EmptyHistoryError,
    SnapshotMismatchError,
    SourceLookup,
    build_atlas_payload,
    build_edges,
    classify_commit_category,
    compute_docstring_coverage,
    derive_brand_mark,
    slice_snippet,
    update_cumulative_metrics,
)
from atl.atlas_synthesis.infrastructure import JsonAtlasWriter

__all__: list[str] = [
    "AtlasPayloadStorePort",
    "AtlasSynthesisError",
    "CumulativeState",
    "EmptyHistoryError",
    "JsonAtlasWriter",
    "SnapshotMismatchError",
    "SourceLookup",
    "SourceReaderPort",
    "SynthesizeAtlasUseCase",
    "build_atlas_payload",
    "build_edges",
    "classify_commit_category",
    "compute_docstring_coverage",
    "derive_brand_mark",
    "slice_snippet",
    "update_cumulative_metrics",
]
