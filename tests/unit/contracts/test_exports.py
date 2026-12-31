"""Export contract tests for `atl.contracts`."""

from __future__ import annotations

import atl.contracts as contracts


def test_contracts_all_is_defined_and_sorted() -> None:
    """__all__ uses canonical isort ordering (constants then classes) and resolves cleanly."""
    expected_constants = [name for name in contracts.__all__ if name.isupper()]
    expected_classes = [name for name in contracts.__all__ if not name.isupper()]

    assert expected_constants == sorted(expected_constants)
    assert expected_classes == sorted(expected_classes)
    assert contracts.__all__ == [*expected_constants, *expected_classes]

    for symbol_name in contracts.__all__:
        assert hasattr(contracts, symbol_name)
