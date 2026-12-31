"""Typed domain error hierarchy for the Publishing bounded context.

All publishing failures derive from `PublishingError`.
No import side effects occur when importing this module.
"""


class PublishingError(Exception):
    """Base exception for all Publishing bounded context failures."""


class AssetNotFoundError(PublishingError):
    """Raised when a required web asset or vendor bundle cannot be located."""


class InvalidPayloadError(PublishingError):
    """Raised when an Atlas payload is malformed or not JSON-serializable."""


class HookInstallError(PublishingError):
    """Raised when installing the optional git post-commit hook fails."""


class InvalidSlugError(PublishingError):
    """Raised when a project slug fails the strict cache identifier pattern."""


class ProjectStoreError(PublishingError):
    """Raised on cache store corruption or path-traversal attempts."""


__all__: list[str] = [
    "AssetNotFoundError",
    "HookInstallError",
    "InvalidPayloadError",
    "InvalidSlugError",
    "ProjectStoreError",
    "PublishingError",
]
