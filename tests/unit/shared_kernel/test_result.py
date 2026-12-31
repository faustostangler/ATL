"""Unit and property tests for `atl.shared_kernel.result`."""

from dataclasses import FrozenInstanceError
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atl.shared_kernel.result import Err, Ok


def test_ok_semantics_and_combinators() -> None:
    """Verify Ok properties, unwrap behavior, and functor/monad combinators."""
    ok: Ok[int] = Ok(10)

    assert ok.is_ok is True
    assert ok.is_err is False
    assert ok.unwrap() == 10
    assert ok.map(lambda x: x * 2) == Ok(20)
    assert ok.map_err(str.upper) == Ok(10)
    assert ok.and_then(lambda x: Ok(x + 5)) == Ok(15)
    assert ok.and_then(lambda _x: Err("boom")) == Err("boom")

    # Verify calling unwrap_err on Ok fails explicitly.
    with pytest.raises(ValueError, match=r"\ACannot call unwrap_err\(\) on Ok\.\Z"):
        ok.unwrap_err()


def test_err_semantics_and_short_circuiting() -> None:
    """Verify Err properties, unwrap behavior, and short-circuit combinators."""
    called = False

    def fail_if_called(value: int) -> int:
        nonlocal called
        called = True
        return value + 1

    def chain_fail(value: int) -> Ok[int]:
        return Ok(fail_if_called(value))

    err: Err[str] = Err("bad")

    assert err.is_ok is False
    assert err.is_err is True
    assert err.unwrap_err() == "bad"
    assert err.map(fail_if_called) == Err("bad")
    assert err.and_then(chain_fail) == Err("bad")
    assert called is False
    assert err.map_err(str.upper) == Err("BAD")

    # Verify calling unwrap on Err fails explicitly.
    with pytest.raises(ValueError, match=r"\ACannot call unwrap\(\) on Err\.\Z"):
        err.unwrap()


def test_ok_and_err_are_frozen() -> None:
    """Verify Ok and Err reject attribute reassignment."""
    ok: Any = Ok(1)
    err: Any = Err("e")

    with pytest.raises(FrozenInstanceError):
        ok.value = 2
    with pytest.raises(FrozenInstanceError):
        err.error = "x"


@given(value=st.integers())
def test_ok_map_property(value: int) -> None:
    """Verify Ok(x).map(f) equals Ok(f(x)) for any integer."""
    assert Ok(value).map(lambda x: x + 3) == Ok(value + 3)


@given(error=st.text())
def test_err_map_short_circuits_property(error: str) -> None:
    """Verify Err(e).map(f) preserves Err(e) without invoking f."""
    invoked = False

    def transform(value: int) -> int:
        nonlocal invoked
        invoked = True
        return value

    result = Err(error).map(transform)
    assert result == Err(error)
    assert invoked is False
