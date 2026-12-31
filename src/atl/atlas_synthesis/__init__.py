"""Atlas Synthesis bounded context package."""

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
