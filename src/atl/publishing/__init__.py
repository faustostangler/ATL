"""Publishing bounded context package.

Responsibility:
    Bundle offline HTML cockpit artifacts, serve the interactive workspace shell,
    render Markdown architectural dossiers, and generate Mermaid diagrams from
    synthesized Atlas payloads.

Start here if:
    You are modifying offline HTML assembly, workspace server shell rendering,
    cache freshness checks, or Markdown dossier exports.

Entry points:
    - `atl.publishing.application.use_cases.PublishCockpitUseCase`
    - `atl.publishing.application.use_cases.PublishDossiersUseCase`
    - `atl.publishing.application.use_cases.RenderServerShellUseCase`
    - `atl.publishing.domain.html_escaping.assemble_atlas_document`

Inputs:
    Schema v1.1 Atlas payloads, web asset templates, and output destination paths.

Outputs:
    Self-contained HTML cockpits, server shell pages, project caches, and
    Markdown dossier files.

Non-responsibilities:
    Does not execute Git subprocesses, parse source code ASTs, or compute
    snapshot deltas.

See also:
    - ADR-0006
    - ADR-0012
    - ADR-0013
    - SPEC-0013
"""

from atl.publishing.application import (
    AssetLoaderPort,
    OutputWriterPort,
    ProjectCacheStorePort,
    PublishCockpitUseCase,
    PublishDossiersUseCase,
    RenderServerShellUseCase,
    StateCachePort,
    WorkspaceServicePort,
)
from atl.publishing.domain import (
    PROJECT_SLUG_PATTERN,
    AssetNotFoundError,
    HookInstallError,
    InvalidPayloadError,
    InvalidSlugError,
    ProjectStoreError,
    PublishingError,
    assemble_atlas_document,
    assemble_server_shell_document,
    build_behavior_call_graph,
    build_class_diagram,
    build_commit_diff_diagram,
    build_dependency_graph,
    build_evolution_timeline,
    build_growth_chart,
    build_project_slug,
    build_strategic_contexts_diagram,
    compute_branch_tips_fingerprint,
    derive_repo_name_from_url,
    escape_js_for_inline_script,
    escape_json_for_script,
    is_cache_fresh,
    is_remote_git_url,
    render_commit_dossier,
    render_history_index,
    render_latest_atlas,
    render_master_readme,
    render_strategic_overview,
    safe_class_member,
    safe_flow_label,
    safe_id,
    validate_project_slug,
)

__all__: list[str] = [
    "PROJECT_SLUG_PATTERN",
    "AssetLoaderPort",
    "AssetNotFoundError",
    "HookInstallError",
    "InvalidPayloadError",
    "InvalidSlugError",
    "OutputWriterPort",
    "ProjectCacheStorePort",
    "ProjectStoreError",
    "PublishCockpitUseCase",
    "PublishDossiersUseCase",
    "PublishingError",
    "RenderServerShellUseCase",
    "StateCachePort",
    "WorkspaceServicePort",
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
