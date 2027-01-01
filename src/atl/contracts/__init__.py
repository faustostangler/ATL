"""Published Language contracts shared across ATL bounded contexts.

Responsibility:
    Re-export canonical immutable DTOs for git history, AST snapshots, import
    evidences, structured docstrings, and Atlas synthesis/rendering.

Start here if:
    You are inspecting cross-context data transfer schemas or extending snapshot
    or payload contracts.

Entry points:
    - `atl.contracts.ast_types.ModuleSnapshot`
    - `atl.contracts.ast_types.DocInfo`
    - `atl.contracts.ast_types.ImportEvidence`
    - `atl.contracts.atlas_types.ZonePolicy`
    - `atl.contracts.git_types.CommitRecord`

Inputs:
    Pure typed field values passed by bounded context producers.

Outputs:
    Frozen slotted immutable DTOs safe to share across contexts with zero I/O.

Non-responsibilities:
    Does not perform file I/O, subprocess execution, AST parsing, or rendering.

Key dependencies:
    `atl.contracts.ast_types`, `atl.contracts.atlas_types`, and
    `atl.contracts.git_types`.

Import side effects:
    None.

See also:
    - ADR-0013
    - SPEC-0013
"""

from atl.contracts.ast_types import (
    EMPTY_DOC,
    ClassInfo,
    ConstantInfo,
    DocInfo,
    FieldInfo,
    FunctionInfo,
    ImportEvidence,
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
    "ImportEvidence",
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
