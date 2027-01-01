"""Unit tests for `ImportEvidence` extraction in `PythonAstExtractor`."""

from atl.code_analysis.infrastructure.python_ast_extractor import PythonAstExtractor
from atl.contracts.ast_types import ImportEvidence
from atl.contracts.atlas_types import ZonePolicy


def test_python_ast_extractor_emits_exact_import_evidences() -> None:
    """Verify line numbers, symbols, kinds, and resolved vs external classification."""
    source = (
        '"""Sample module."""\n'
        "import os\n"
        "import acme.orders.models as order_models\n"
        "from typing import Any, Literal\n"
        "from acme.billing import Invoice, Ledger\n"
        "from .helpers import format_amount\n"
        "from acme.shared import *\n"
    )
    extractor = PythonAstExtractor()
    policy = ZonePolicy.default_hexagonal("acme")

    snapshot = extractor.extract_module(
        repo_path="src/acme/orders/service.py",
        source=source,
        src_root="src",
        root_pkg="acme",
        zone_policy=policy,
    )

    assert snapshot is not None
    assert snapshot.import_evidences == (
        ImportEvidence(
            target_module="acme.billing",
            symbols=("Invoice", "Ledger"),
            lineno=5,
            kind="import_from",
            resolution="resolved",
        ),
        ImportEvidence(
            target_module="acme.orders.helpers",
            symbols=("format_amount",),
            lineno=6,
            kind="import_from",
            resolution="resolved",
        ),
        ImportEvidence(
            target_module="acme.orders.models",
            symbols=("order_models",),
            lineno=3,
            kind="import",
            resolution="resolved",
        ),
        ImportEvidence(
            target_module="acme.shared",
            symbols=("*",),
            lineno=7,
            kind="import_from",
            resolution="resolved",
        ),
        ImportEvidence(
            target_module="os",
            symbols=("os",),
            lineno=2,
            kind="import",
            resolution="external",
        ),
        ImportEvidence(
            target_module="typing",
            symbols=("Any", "Literal"),
            lineno=4,
            kind="import_from",
            resolution="external",
        ),
    )


def test_python_ast_extractor_import_evidences_deduplicates_identical_occurrences() -> None:
    """Verify repeated identical import lines emit deterministic deduplicated tuples."""
    source = "from acme.core import Item\n"
    extractor = PythonAstExtractor()
    policy = ZonePolicy.default_hexagonal("acme")

    snapshot = extractor.extract_module(
        repo_path="src/acme/app.py",
        source=source,
        src_root="src",
        root_pkg="acme",
        zone_policy=policy,
    )

    assert snapshot is not None
    assert len(snapshot.import_evidences) == 1
    assert snapshot.import_evidences[0] == ImportEvidence(
        target_module="acme.core",
        symbols=("Item",),
        lineno=1,
        kind="import_from",
        resolution="resolved",
    )
