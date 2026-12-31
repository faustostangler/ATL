# ATL (Code Atlas)

Evolutionary modular monolith for repository history analysis, static code analysis, Atlas synthesis, and static documentation publishing.

## Architecture

ATL follows Hexagonal Architecture and Tactical Domain-Driven Design across four independent bounded contexts:

- `atl.git_history`
- `atl.code_analysis`
- `atl.atlas_synthesis`
- `atl.publishing`

Supporting root packages:

- `atl.shared_kernel`: pure cross-context primitives
- `atl.contracts`: pure Published Language interchange schemas
- `atl.presentation`: Composition Root and Typer/Rich CLI
- `atl.config`: typed runtime settings (`AtlasSettings`, prefix `ATL_`)

See [ADR-0001](docs/adr/ADR-0001-root-modular-monolith-and-repository-foundation.md) and [CONTEXT-MAP.md](CONTEXT-MAP.md) for governing architecture decisions.

## Development

```bash
uv sync
uv run pytest
uv run lint-imports
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
```

## License

MIT License. Copyright (c) 2026 Fausto Stangler.
