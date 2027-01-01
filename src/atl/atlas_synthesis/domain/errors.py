"""Typed domain error hierarchy for the Atlas Synthesis bounded context.

All synthesis failures derive from `AtlasSynthesisError`.
No import side effects occur when importing this module.
"""


class AtlasSynthesisError(Exception):
    """Base exception for all Atlas Synthesis bounded context failures."""


class EmptyHistoryError(AtlasSynthesisError):
    """Raised when a caller explicitly requires non-empty commit history."""


class SnapshotMismatchError(AtlasSynthesisError):
    """Raised when commits, snapshots, and deltas_list differ in length."""


class SynthesisCancelledError(AtlasSynthesisError):
    """Raised when an in-flight Atlas synthesis is cancelled via cancel_event."""


__all__: list[str] = [
    "AtlasSynthesisError",
    "EmptyHistoryError",
    "SnapshotMismatchError",
    "SynthesisCancelledError",
]
