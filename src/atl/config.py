"""Runtime configuration module for ATL.

Exposes fail-fast typed settings loaded from `ATL_`-prefixed environment variables
via `pydantic_settings`. No import side effects occur when importing this module.

Responsibility:
    Define and validate immutable runtime configuration (`AtlasSettings`) from
    `ATL_`-prefixed environment variables.

Start here if:
    You are configuring output directories, cache paths, worker concurrency,
    workspace roots, or remote clone limits.

Entry points:
    - `atl.config.AtlasSettings`

Inputs:
    `ATL_`-prefixed environment variables and optional explicit keyword values.

Outputs:
    Frozen validated `AtlasSettings` instances.

Non-responsibilities:
    Does not perform Git operations, AST parsing, or HTTP server startup.

See also:
    - ADR-0008
    - ADR-0009
    - ADR-0013
    - SPEC-0013
"""

from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class AtlasSettings(BaseSettings):
    """Immutable runtime settings loaded from `ATL_`-prefixed environment variables.

    Invariant: Every field passes Pydantic type and range validation at instantiation,
    and instances reject attribute reassignment after construction.

    Attributes:
        app_name: Display identifier for the CLI application.
        log_level: Minimum severity level for runtime logging output.
        output_dir: Destination directory for generated static Atlas artifacts.
        state_file: Path to the local Atlas incremental state file.
        max_workers: Upper bound on worker concurrency (1 to 64 inclusive).
        data_dir: Per-user cache directory storing workspace project snapshots.
        workspace_dir: Optional root directory scanned for git repositories.
        remote_max_commits: Maximum commits fetched per remote branch (0 = unlimited).
        github_token: Optional GitHub API bearer token loaded from `ATL_GITHUB_TOKEN`.
    """

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="ATL_",
        frozen=True,
        extra="ignore",
    )

    app_name: str = Field(default="atl", min_length=1)
    log_level: LogLevel = "INFO"
    output_dir: Path = Path("_site")
    state_file: Path = Path(".atlas_state.json")
    max_workers: int = Field(default=4, ge=1, le=64)
    data_dir: Path = Field(default_factory=lambda: Path.home() / ".cache" / "atl")
    workspace_dir: Path | None = None
    remote_max_commits: int = Field(default=100, ge=0, le=10000)
    github_token: str | None = None


__all__: list[str] = ["AtlasSettings", "LogLevel"]
