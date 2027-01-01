"""ATL (Code Atlas) root package.

Defines the top-level package version and namespace for the modular monolith.
No import side effects occur when importing this module.

Responsibility:
    Host the top-level `atl` namespace package and canonical version string for
    the Code Atlas modular monolith.

Start here if:
    You need the installed ATL version or want to orient yourself across top-level
    bounded contexts.

Entry points:
    - `atl.presentation.composition.AtlasOrchestrator`
    - `atl.config.AtlasSettings`

Inputs:
    Environment configuration and CLI invocations routed to `atl.presentation`.

Outputs:
    Version metadata (`__version__`) and namespace root for all bounded contexts.

Non-responsibilities:
    Does not parse source ASTs, inspect Git history, synthesize payloads, or
    render HTML artifacts.

See also:
    - ADR-0013
    - SPEC-0013
"""

__version__: str = "0.1.0"

__all__: list[str] = ["__version__"]
