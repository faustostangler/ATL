"""Pure cross-context primitives and value types for ATL.

Remains isolated from bounded contexts, contracts, presentation, and settings.

Responsibility:
    Provide foundational immutable value objects and the `Result` (`Ok`/`Err`)
    algebraic type shared across all ATL bounded contexts.

Start here if:
    You need validated repository paths, commit SHAs, branch names, module
    names, or typed error-return wrappers.

Entry points:
    - `atl.shared_kernel.result.Ok`
    - `atl.shared_kernel.result.Err`
    - `atl.shared_kernel.value_objects.CommitSha`
    - `atl.shared_kernel.value_objects.RepoRelPath`

Inputs:
    Raw primitive strings and generic result payloads.

Outputs:
    Validated immutable value objects and `Result` containers.

Non-responsibilities:
    Must never import from bounded contexts, `atl.contracts`,
    `atl.presentation`, or `atl.config`.

See also:
    - ADR-0013
    - SPEC-0013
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
