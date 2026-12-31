"""Runtime configuration module for ATL.

Exposes typed environment-backed settings via `pydantic_settings`.
No import side effects occur when importing this module.
"""

from pydantic_settings import BaseSettings


class AtlasSettings(BaseSettings):
    """Typed runtime settings loaded from `ATL_`-prefixed environment variables.

    Stub definition for Phase 3 Red verification. Implementation follows in Phase 4.
    """

    def __init__(self) -> None:
        """Raise NotImplementedError during Phase 3 Red."""

        # Defer implementation until Phase 4 Green after Red test verification.
        raise NotImplementedError("AtlasSettings is not implemented yet.")


__all__: list[str] = ["AtlasSettings"]
