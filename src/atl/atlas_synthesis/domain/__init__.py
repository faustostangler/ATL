"""Domain layer for the Atlas Synthesis bounded context."""

from atl.atlas_synthesis.domain.documents import (
    MAX_DOCUMENT_BODY_CHARS,
    extract_doc_id_from_path,
    parse_adr_spec_document,
)
from atl.atlas_synthesis.domain.errors import (
    AtlasSynthesisError,
    EmptyHistoryError,
    SnapshotMismatchError,
    SynthesisCancelledError,
)
from atl.atlas_synthesis.domain.graph_builder import build_edges, slice_snippet
from atl.atlas_synthesis.domain.metrics import (
    CumulativeState,
    classify_commit_category,
    compute_docstring_coverage,
    derive_brand_mark,
    update_cumulative_metrics,
)
from atl.atlas_synthesis.domain.payload_builder import SourceLookup, build_atlas_payload

__all__: list[str] = [
    "MAX_DOCUMENT_BODY_CHARS",
    "AtlasSynthesisError",
    "CumulativeState",
    "EmptyHistoryError",
    "SnapshotMismatchError",
    "SourceLookup",
    "SynthesisCancelledError",
    "build_atlas_payload",
    "build_edges",
    "classify_commit_category",
    "compute_docstring_coverage",
    "derive_brand_mark",
    "extract_doc_id_from_path",
    "parse_adr_spec_document",
    "slice_snippet",
    "update_cumulative_metrics",
]
