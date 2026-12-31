"""Explicit typed `Result` algebra for ATL domain and application layers.

Defines frozen slotted `Ok` and `Err` containers and the `Result` `TypeAlias`
union (chosen over PEP 695 `type` statement for `mutmut` 3.x compatibility).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Generic, TypeAlias, TypeVar

T = TypeVar("T")
U = TypeVar("U")
E = TypeVar("E")
F = TypeVar("F")


@dataclass(frozen=True, slots=True)
class Ok(Generic[T]):
    """Successful outcome container wrapping a typed value."""

    value: T

    @property
    def is_ok(self) -> bool:
        """Return True because this container represents success."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.is_ok is not implemented yet.")

    @property
    def is_err(self) -> bool:
        """Return False because this container represents success."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.is_err is not implemented yet.")

    def unwrap(self) -> T:
        """Return the wrapped success value."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.unwrap is not implemented yet.")

    def unwrap_err(self) -> E:
        """Raise ValueError because an `Ok` container holds no error."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.unwrap_err is not implemented yet.")

    def map(self, fn: Callable[[T], U]) -> "Ok[U]":
        """Transform the wrapped value using `fn`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.map is not implemented yet.")

    def map_err(self, fn: Callable[[E], F]) -> "Ok[T]":
        """Return self unchanged because no error is present."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.map_err is not implemented yet.")

    def and_then(self, fn: Callable[[T], "Result[U, E]"]) -> "Result[U, E]":
        """Chain a fallible operation on the wrapped value."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Ok.and_then is not implemented yet.")


@dataclass(frozen=True, slots=True)
class Err(Generic[E]):
    """Failure outcome container wrapping a typed error."""

    error: E

    @property
    def is_ok(self) -> bool:
        """Return False because this container represents failure."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.is_ok is not implemented yet.")

    @property
    def is_err(self) -> bool:
        """Return True because this container represents failure."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.is_err is not implemented yet.")

    def unwrap(self) -> T:
        """Raise ValueError because an `Err` container holds no value."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.unwrap is not implemented yet.")

    def unwrap_err(self) -> E:
        """Return the wrapped error."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.unwrap_err is not implemented yet.")

    def map(self, fn: Callable[[T], U]) -> "Err[E]":
        """Return self unchanged because an error short-circuits `map`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.map is not implemented yet.")

    def map_err(self, fn: Callable[[E], F]) -> "Err[F]":
        """Transform the wrapped error using `fn`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.map_err is not implemented yet.")

    def and_then(self, fn: Callable[[T], "Result[U, E]"]) -> "Err[E]":
        """Return self unchanged because an error short-circuits `and_then`."""

        # Defer implementation until Phase 4 Green.
        raise NotImplementedError("Err.and_then is not implemented yet.")


Result: TypeAlias = Ok[T] | Err[E]

__all__: list[str] = ["Err", "Ok", "Result"]
