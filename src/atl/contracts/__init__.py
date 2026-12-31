"""Published Language contracts shared across ATL bounded contexts.

Responsibility:
    Re-export the canonical immutable DTOs for git history, AST snapshots,
    and Atlas synthesis/rendering.

Key dependencies:
    `atl.contracts.ast_types`, `atl.contracts.atlas_types`, and
    `atl.contracts.git_types`.

Import side effects:
    None.
"""

from atl.contracts.ast_types import (
    EMPTY_DOC,
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ModuleSnapshot,
    RepoSnapshot,
    SymbolDelta,
    TestModuleInfo,
    TypeAliasInfo,
)
from atl.contracts.atlas_types import (
    SCHEMA_VERSION,
    AtlasStats,
    ProjectMetadata,
    RenderJob,
    ZonePolicy,
    ZoneRule,
)
from atl.contracts.git_types import (
    WORKTREE_REV,
    BranchRecord,
    CommitRecord,
    FileChange,
)

__all__ = [
    "EMPTY_DOC",
    "SCHEMA_VERSION",
    "WORKTREE_REV",
    "AtlasStats",
    "BranchRecord",
    "ClassInfo",
    "CommitRecord",
    "ConstantInfo",
    "DocInfo",
    "FieldInfo",
    "FileChange",
    "FunctionInfo",
    "ModuleSnapshot",
    "ProjectMetadata",
    "RenderJob",
    "RepoSnapshot",
    "SymbolDelta",
    "TestModuleInfo",
    "TypeAliasInfo",
    "ZonePolicy",
    "ZoneRule",
]
