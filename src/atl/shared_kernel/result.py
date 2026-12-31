"""Explicit typed `Result` algebra for ATL domain and application layers.

Defines frozen slotted `Ok` and `Err` containers and the `Result` `TypeAlias`
union (chosen over PEP 695 `type` statement for `mutmut` 3.x compatibility).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Generic, NoReturn, TypeAlias, TypeVar

T = TypeVar("T")
U = TypeVar("U")
E = TypeVar("E")
F = TypeVar("F")


@dataclass(frozen=True, slots=True)
class Ok(Generic[T]):  # noqa: UP046 - keep Generic[T] for mutmut 3.x AST compatibility (ADR-0002)
    """Successful outcome container wrapping a typed value."""

    value: T

    @property
    def is_ok(self) -> bool:
        """Return True because this container represents success."""
        return True

    @property
    def is_err(self) -> bool:
        """Return False because this container represents success."""
        return False

    def unwrap(self) -> T:
        """Return the wrapped success value."""
        return self.value

    def unwrap_err(self) -> NoReturn:
        """Raise ValueError because an `Ok` container holds no error."""
        raise ValueError("Cannot call unwrap_err() on Ok.")

    def map(self, fn: Callable[[T], U]) -> "Ok[U]":
        """Transform the wrapped value using `fn`."""
        return Ok(fn(self.value))

    def map_err(self, fn: Callable[[E], object]) -> "Ok[T]":
        """Return self unchanged because no error is present."""
        return self

    def and_then(self, fn: Callable[[T], "Result[U, E]"]) -> "Result[U, E]":
        """Chain a fallible operation on the wrapped value."""
        return fn(self.value)


@dataclass(frozen=True, slots=True)
class Err(Generic[E]):  # noqa: UP046 - keep Generic[E] for mutmut 3.x AST compatibility (ADR-0002)
    """Failure outcome container wrapping a typed error."""

    error: E

    @property
    def is_ok(self) -> bool:
        """Return False because this container represents failure."""
        return False

    @property
    def is_err(self) -> bool:
        """Return True because this container represents failure."""
        return True

    def unwrap(self) -> NoReturn:
        """Raise ValueError because an `Err` container holds no value."""
        raise ValueError("Cannot call unwrap() on Err.")

    def unwrap_err(self) -> E:
        """Return the wrapped error."""
        return self.error

    def map(self, fn: Callable[[T], object]) -> "Err[E]":
        """Return self unchanged because an error short-circuits `map`."""
        return self

    def map_err(self, fn: Callable[[E], F]) -> "Err[F]":
        """Transform the wrapped error using `fn`."""
        return Err(fn(self.error))

    def and_then(self, fn: Callable[[T], "Result[U, E]"]) -> "Err[E]":
        """Return self unchanged because an error short-circuits `and_then`."""
        return self


Result: TypeAlias = Ok[T] | Err[E]  # noqa: UP040 - keep TypeAlias for mutmut 3.x (ADR-0002)

__all__: list[str] = ["Err", "Ok", "Result"]
