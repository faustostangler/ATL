"""Domain layer for the Publishing bounded context."""

from atl.publishing.domain.errors import (
    AssetNotFoundError,
    HookInstallError,
    InvalidPayloadError,
    PublishingError,
)
from atl.publishing.domain.html_escaping import (
    assemble_atlas_document,
    escape_js_for_inline_script,
    escape_json_for_script,
)
from atl.publishing.domain.markdown_renderer import (
    render_commit_dossier,
    render_history_index,
    render_latest_atlas,
    render_master_readme,
    render_strategic_overview,
)
from atl.publishing.domain.mermaid_builders import (
    build_behavior_call_graph,
    build_class_diagram,
    build_commit_diff_diagram,
    build_dependency_graph,
    build_evolution_timeline,
    build_growth_chart,
    build_strategic_contexts_diagram,
    safe_class_member,
    safe_flow_label,
    safe_id,
)

__all__: list[str] = [
    "AssetNotFoundError",
    "HookInstallError",
    "InvalidPayloadError",
    "PublishingError",
    "assemble_atlas_document",
    "build_behavior_call_graph",
    "build_class_diagram",
    "build_commit_diff_diagram",
    "build_dependency_graph",
    "build_evolution_timeline",
    "build_growth_chart",
    "build_strategic_contexts_diagram",
    "escape_js_for_inline_script",
    "escape_json_for_script",
    "render_commit_dossier",
    "render_history_index",
    "render_latest_atlas",
    "render_master_readme",
    "render_strategic_overview",
    "safe_class_member",
    "safe_flow_label",
    "safe_id",
]
