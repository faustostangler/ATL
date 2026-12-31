"""Pure cross-context primitives and value types for ATL.

Remains isolated from bounded contexts, contracts, presentation, and settings.
"""

from atl.shared_kernel.result import Err, Ok, Result
from atl.shared_kernel.value_objects import (
    BranchName,
    CommitSha,
    ModuleName,
    RefTag,
    RepoRelPath,
)

__all__: list[str] = [
    "BranchName",
    "CommitSha",
    "Err",
    "ModuleName",
    "Ok",
    "RefTag",
    "RepoRelPath",
    "Result",
]
