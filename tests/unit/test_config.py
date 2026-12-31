"""Unit tests for ATL runtime configuration (`AtlasSettings`)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from atl.config import AtlasSettings

ENV_VARS = (
    "ATL_APP_NAME",
    "ATL_LOG_LEVEL",
    "ATL_OUTPUT_DIR",
    "ATL_STATE_FILE",
    "ATL_MAX_WORKERS",
    "ATL_DATA_DIR",
    "ATL_WORKSPACE_DIR",
)


@pytest.fixture(autouse=True)
def _clean_atl_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear ATL-prefixed environment variables before each test."""
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_atlas_settings_loads_typed_defaults() -> None:
    """Verify AtlasSettings populates safe typed defaults with no env overrides."""
    settings = AtlasSettings()

    assert settings.app_name == "atl"
    assert settings.log_level == "INFO"
    assert settings.output_dir == Path("_site")
    assert settings.state_file == Path(".atlas_state.json")
    assert settings.max_workers == 4
    assert settings.data_dir == Path.home() / ".cache" / "atl"
    assert settings.workspace_dir is None


def test_atlas_settings_honors_atl_env_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify ATL_-prefixed environment variables override default field values."""
    monkeypatch.setenv("ATL_APP_NAME", "code-atlas")
    monkeypatch.setenv("ATL_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("ATL_OUTPUT_DIR", "build/atlas")
    monkeypatch.setenv("ATL_STATE_FILE", "tmp/state.json")
    monkeypatch.setenv("ATL_MAX_WORKERS", "8")
    monkeypatch.setenv("ATL_DATA_DIR", "/tmp/atl-cache")
    monkeypatch.setenv("ATL_WORKSPACE_DIR", "/tmp/atl-workspace")

    # Instantiate settings after populating environment overrides.
    settings = AtlasSettings()

    assert settings.app_name == "code-atlas"
    assert settings.log_level == "DEBUG"
    assert settings.output_dir == Path("build/atlas")
    assert settings.state_file == Path("tmp/state.json")
    assert settings.max_workers == 8
    assert settings.data_dir == Path("/tmp/atl-cache")
    assert settings.workspace_dir == Path("/tmp/atl-workspace")


def test_atlas_settings_is_immutable() -> None:
    """Verify constructed AtlasSettings instances reject attribute reassignment."""
    settings = AtlasSettings()
    dynamic_settings: Any = settings

    # Attempt mutation on frozen settings model.
    with pytest.raises(ValidationError):
        dynamic_settings.app_name = "mutated"


@pytest.mark.parametrize(
    ("env_name", "bad_value"),
    [
        ("ATL_LOG_LEVEL", "VERBOSE"),
        ("ATL_MAX_WORKERS", "0"),
        ("ATL_MAX_WORKERS", "not-an-int"),
    ],
)
def test_atlas_settings_rejects_invalid_env_overrides(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
    bad_value: str,
) -> None:
    """Verify invalid ATL_ environment values fail fast with ValidationError."""
    monkeypatch.setenv(env_name, bad_value)

    with pytest.raises(ValidationError):
        AtlasSettings()
