"""Domain layer for the Publishing bounded context."""

from atl.publishing.domain.errors import (
    AssetNotFoundError,
    HookInstallError,
    InvalidPayloadError,
    InvalidSlugError,
    ProjectStoreError,
    PublishingError,
)
from atl.publishing.domain.html_escaping import (
    assemble_atlas_document,
    assemble_server_shell_document,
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
from atl.publishing.domain.project_store import (
    PROJECT_SLUG_PATTERN,
    build_project_slug,
    compute_branch_tips_fingerprint,
    derive_repo_name_from_url,
    is_cache_fresh,
    is_remote_git_url,
    validate_project_slug,
)

__all__: list[str] = [
    "PROJECT_SLUG_PATTERN",
    "AssetNotFoundError",
    "HookInstallError",
    "InvalidPayloadError",
    "InvalidSlugError",
    "ProjectStoreError",
    "PublishingError",
    "assemble_atlas_document",
    "assemble_server_shell_document",
    "build_behavior_call_graph",
    "build_class_diagram",
    "build_commit_diff_diagram",
    "build_dependency_graph",
    "build_evolution_timeline",
    "build_growth_chart",
    "build_project_slug",
    "build_strategic_contexts_diagram",
    "compute_branch_tips_fingerprint",
    "derive_repo_name_from_url",
    "escape_js_for_inline_script",
    "escape_json_for_script",
    "is_cache_fresh",
    "is_remote_git_url",
    "render_commit_dossier",
    "render_history_index",
    "render_latest_atlas",
    "render_master_readme",
    "render_strategic_overview",
    "safe_class_member",
    "safe_flow_label",
    "safe_id",
    "validate_project_slug",
]
