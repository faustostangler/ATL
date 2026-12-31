# ATL C4 Context and Container Architecture

Living architectural diagrams for ATL (Code Atlas), reflecting [ADR-0001](../adr/ADR-0001-root-modular-monolith-and-repository-foundation.md) and [CONTEXT-MAP.md](../../CONTEXT-MAP.md).

## C4 Level 1: System Context

```mermaid
flowchart TB
    dev["Developer / Architect<br/>(Person)"]
    ci["CI/CD Pipeline<br/>(External System)"]
    git_repo["Target Git Repository<br/>(External System)"]
    atl["ATL (Code Atlas)<br/>(Software System: Local Modular Monolith CLI)"]
    artifacts["Published Atlas Artifacts<br/>(Cockpit, Dossier, Static Docs)"]

    dev -->|"Runs atl / code-atlas CLI"| atl
    ci -->|"Runs automated analysis"| atl
    atl -->|"Reads history and source files"| git_repo
    atl -->|"Generates navigable output"| artifacts
    dev -->|"Inspects"| artifacts
```

## C4 Level 2: Container & Bounded Context Component View

```mermaid
flowchart TB
    subgraph cli_container["ATL Modular Monolith (Python 3.12+ Process)"]
        presentation["presentation<br/>(Composition Root & Typer/Rich CLI)"]
        config["config.py<br/>(AtlasSettings, env_prefix='ATL_')"]

        subgraph bcs["Independent Hexagonal Bounded Contexts"]
            git_history["git_history<br/>(domain / application / infrastructure)"]
            code_analysis["code_analysis<br/>(domain / application / infrastructure)"]
            atlas_synthesis["atlas_synthesis<br/>(domain / application / infrastructure)"]
            publishing["publishing<br/>(domain / application / infrastructure)"]
        end

        contracts["contracts<br/>(Pure Published Language DTOs)"]
        shared_kernel["shared_kernel<br/>(Pure Primitive Types)"]
    end

    workspace_server["Loopback Workspace Server<br/>(127.0.0.1: /assets/* & /api/projects*)"]
    project_cache["Project Cache Store<br/>(~/.cache/atl/projects/&lt;slug&gt;/)"]

    presentation --> config
    presentation --> git_history
    presentation --> code_analysis
    presentation --> atlas_synthesis
    presentation --> publishing

    publishing --> workspace_server
    workspace_server --> project_cache
    presentation --> project_cache

    git_history --> contracts
    code_analysis --> contracts
    atlas_synthesis --> contracts
    publishing --> contracts

    contracts --> shared_kernel
    git_history --> shared_kernel
    code_analysis --> shared_kernel
    atlas_synthesis --> shared_kernel
    publishing --> shared_kernel
```

## Dependency Enforcement Notes

- Arrows indicate allowed compile-time and import-time dependencies enforced by `import-linter`.
- No bounded context imports any sibling bounded context.
- Within each bounded context, imports flow strictly inward: `infrastructure -> application -> domain`.
- `domain`, `contracts`, and `shared_kernel` remain pure and free of CLI, subprocess, and `pydantic_settings` dependencies.
