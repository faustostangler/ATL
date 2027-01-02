"""Unit and security tests for `atl.atlas_synthesis.domain.config_analyzer` (`N2`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from atl.atlas_synthesis.domain.config_analyzer import (
    REDACTED_SECRET_DEFAULT,
    SECRET_NAME_PATTERNS,
    SECURITY_NOTICE,
    analyze_commit_config,
    is_secret_name,
    is_secret_type,
    parse_versioned_pyproject,
)


def _snapshot_module(
    module_name: str,
    repo_path: str,
    source: str | None,
) -> dict[str, Any]:
    """Build a minimal module input record for `analyze_commit_config`."""
    return {
        "module_name": module_name,
        "repo_path": repo_path,
        "source": source,
    }


def test_secret_name_and_type_detection() -> None:
    """Verify every auditable secret pattern and SecretStr type annotation is recognized."""
    assert "token" in SECRET_NAME_PATTERNS
    assert "secret" in SECRET_NAME_PATTERNS
    assert "password" in SECRET_NAME_PATTERNS
    assert "passwd" in SECRET_NAME_PATTERNS
    assert "api_key" in SECRET_NAME_PATTERNS
    assert "apikey" in SECRET_NAME_PATTERNS
    assert "private_key" in SECRET_NAME_PATTERNS
    assert "credential" in SECRET_NAME_PATTERNS
    assert "auth_key" in SECRET_NAME_PATTERNS
    assert "client_secret" in SECRET_NAME_PATTERNS

    for pattern in SECRET_NAME_PATTERNS:
        assert is_secret_name(f"service_{pattern}") is True
        assert is_secret_name(f"SERVICE_{pattern.upper()}") is True

    assert is_secret_name("host") is False
    assert is_secret_name("timeout_seconds") is False
    assert is_secret_type("SecretStr") is True
    assert is_secret_type("pydantic.SecretStr | None") is True
    assert is_secret_type("str") is False


def test_extracts_settings_class_with_env_prefix_defaults_required_and_doc_gaps() -> None:
    """Extract Pydantic BaseSettings fields, env_prefix, defaults, required, and doc gaps."""
    source = (
        "from pydantic import Field, SecretStr\n"
        "from pydantic_settings import BaseSettings, SettingsConfigDict\n\n"
        "class AtlasSettings(BaseSettings):\n"
        '    model_config = SettingsConfigDict(env_prefix="ATL_")\n'
        '    host: str = "localhost"\n'
        "    api_url: str\n"
        '    timeout: int = Field(default=30, description="Request timeout in seconds.")\n'
        '    api_token: str = "sk-live-secret-12345"\n'
        '    signing_val: SecretStr = Field(default="super-secret-value")\n'
        '    db_dsn: str = Field(..., description="Database DSN.")\n'
    )
    result = analyze_commit_config(
        [_snapshot_module("atl.config", "src/atl/config.py", source)],
        pyproject_text=None,
    )

    entries = {e["name"]: e for e in result["config_map"]["entries"]}
    assert set(entries.keys()) == {
        "host",
        "api_url",
        "timeout",
        "api_token",
        "signing_val",
        "db_dsn",
    }

    host = entries["host"]
    assert host["env_name"] == "ATL_HOST"
    assert host["type_annotation"] == "str"
    assert host["default_declared"] is True
    assert host["default_value"] == "'localhost'"
    assert host["required"] is False
    assert host["is_secret_ref"] is False
    assert host["source_kind"] == "settings_class"
    assert host["definition_path"] == "src/atl/config.py"
    assert host["definition_line"] == 6

    api_url = entries["api_url"]
    assert api_url["env_name"] == "ATL_API_URL"
    assert api_url["default_declared"] is False
    assert api_url["default_value"] is None
    assert api_url["required"] is True
    assert api_url["has_doc"] is False
    assert api_url["doc_gap"] is True

    timeout = entries["timeout"]
    assert timeout["default_declared"] is True
    assert timeout["required"] is False
    assert timeout["has_doc"] is True
    assert timeout["doc_gap"] is False

    db_dsn = entries["db_dsn"]
    assert db_dsn["required"] is True
    assert db_dsn["has_doc"] is True
    assert db_dsn["doc_gap"] is False

    api_token = entries["api_token"]
    assert api_token["is_secret_ref"] is True
    assert api_token["default_declared"] is True
    assert api_token["default_value"] == REDACTED_SECRET_DEFAULT

    signing_val = entries["signing_val"]
    assert signing_val["is_secret_ref"] is True
    assert signing_val["default_declared"] is True
    assert signing_val["default_value"] == REDACTED_SECRET_DEFAULT

    assert result["module_roles"]["atl.config"] == "definition"
    assert result["config_map"]["security_notice"] == SECURITY_NOTICE


def test_extracts_dataclass_config_and_legacy_inner_config_env_prefix() -> None:
    """Extract dataclass *Config and BaseSettings inner Config.env_prefix."""
    source = (
        "from dataclasses import dataclass\n\n"
        "@dataclass\n"
        "class WorkerConfig:\n"
        "    max_workers: int = 4\n"
        "    queue_name: str\n"
        '    """Target queue name."""\n\n'
        "class LegacySettings(BaseSettings):\n"
        "    class Config:\n"
        '        env_prefix = "LEGACY_"\n'
        "    endpoint: str\n"
    )
    result = analyze_commit_config(
        [_snapshot_module("svc.config", "src/svc/config.py", source)],
        pyproject_text=None,
    )

    entries = {e["name"]: e for e in result["config_map"]["entries"]}
    assert entries["max_workers"]["source_kind"] == "settings_class"
    assert entries["max_workers"]["required"] is False
    assert entries["queue_name"]["required"] is True
    assert entries["queue_name"]["has_doc"] is True
    assert entries["queue_name"]["doc_gap"] is False
    assert entries["endpoint"]["env_name"] == "LEGACY_ENDPOINT"
    assert entries["endpoint"]["required"] is True
    assert entries["endpoint"]["doc_gap"] is True


def test_extracts_literal_and_dynamic_env_reads() -> None:
    """Distinguish literal env reads from unresolved_dynamic lookups."""
    source = (
        "import os\n\n"
        "def load(key_name: str) -> None:\n"
        '    mode = os.getenv("APP_MODE", "dev")\n'
        '    host = os.environ.get("APP_HOST")\n'
        '    secret = os.environ["API_KEY"]\n'
        "    dyn_a = os.getenv(key_name)\n"
        "    dyn_b = os.environ[build_key(key_name)]\n"
        "    return mode, host, secret, dyn_a, dyn_b\n"
    )
    result = analyze_commit_config(
        [_snapshot_module("app.loader", "src/app/loader.py", source)],
        pyproject_text=None,
    )

    cmap = result["config_map"]
    by_name = {e["name"]: e for e in cmap["entries"]}

    assert by_name["APP_MODE"]["source_kind"] == "env_read"
    assert by_name["APP_MODE"]["default_declared"] is True
    assert by_name["APP_MODE"]["required"] is False
    assert by_name["APP_MODE"]["is_secret_ref"] is False
    assert by_name["APP_MODE"]["definition_line"] == 4

    assert by_name["APP_HOST"]["default_declared"] is False
    assert by_name["APP_HOST"]["required"] is False
    assert by_name["APP_HOST"]["definition_line"] == 5

    assert by_name["API_KEY"]["default_declared"] is False
    assert by_name["API_KEY"]["required"] is True
    assert by_name["API_KEY"]["is_secret_ref"] is True
    assert by_name["API_KEY"]["doc_gap"] is True
    assert by_name["API_KEY"]["definition_line"] == 6

    unresolved = cmap["unresolved_dynamic"]
    assert len(unresolved) == 2
    assert unresolved[0]["path"] == "src/app/loader.py"
    assert unresolved[0]["lineno"] == 7
    assert unresolved[0]["expression"] == "key_name"
    assert unresolved[0]["api"] == "os.getenv"
    assert unresolved[0]["reason"] == "Dynamic configuration key cannot be resolved statically"
    assert unresolved[1]["lineno"] == 8
    assert unresolved[1]["expression"] == "build_key(key_name)"
    assert unresolved[1]["api"] == "os.environ[]"

    assert result["module_roles"]["app.loader"] == "secret_reader"
    assert cmap["summary"]["unresolved_dynamic_count"] == 2
    assert cmap["summary"]["secret_ref_count"] == 1


def test_consumer_attribution_and_module_roles() -> None:
    """Attribute definition, reader, secret_reader, receiver, and none roles across modules."""
    cfg_src = (
        "from pydantic_settings import BaseSettings\n\n"
        "class AtlasSettings(BaseSettings):\n"
        '    host: str = "127.0.0.1"\n'
        '    api_token: str = "canary-never-emit"\n'
    )
    reader_src = (
        "from atl.config import AtlasSettings\n\n"
        "def get_host(settings: AtlasSettings) -> str:\n"
        "    return settings.host\n"
    )
    secret_reader_src = (
        "from atl.config import AtlasSettings\n\n"
        "def get_token(settings: AtlasSettings) -> str:\n"
        "    return settings.api_token\n"
    )
    receiver_src = (
        "from atl.config import AtlasSettings\n\n"
        "def forward(settings: AtlasSettings) -> AtlasSettings:\n"
        "    return settings\n"
    )
    plain_src = "def add(a: int, b: int) -> int:\n    return a + b\n"

    result = analyze_commit_config(
        [
            _snapshot_module("atl.config", "src/atl/config.py", cfg_src),
            _snapshot_module("atl.reader", "src/atl/reader.py", reader_src),
            _snapshot_module("atl.auth", "src/atl/auth.py", secret_reader_src),
            _snapshot_module("atl.di", "src/atl/di.py", receiver_src),
            _snapshot_module("atl.math", "src/atl/math.py", plain_src),
        ],
        pyproject_text=None,
    )

    assert result["module_roles"] == {
        "atl.config": "definition",
        "atl.reader": "reader",
        "atl.auth": "secret_reader",
        "atl.di": "receiver",
        "atl.math": "none",
    }

    entries = {e["name"]: e for e in result["config_map"]["entries"]}
    host_consumers = {c["module"] for c in entries["host"]["consumers"]}
    assert "atl.reader" in host_consumers

    token_consumers = entries["api_token"]["consumers"]
    assert any(
        c["module"] == "atl.auth" and c["access_kind"] == "secret_reader" for c in token_consumers
    )

    assert "host" in result["module_refs"]["atl.reader"]
    assert "api_token" in result["module_refs"]["atl.auth"]
    assert result["module_refs"]["atl.math"] == []


def test_parse_versioned_pyproject_extracts_tool_sections_only() -> None:
    """Extract only top-level [tool.*] section names from pyproject.toml."""
    toml_text = (
        '[project]\nname = "atl"\n\n'
        "[tool.ruff]\nline-length = 100\n\n"
        "[tool.mypy]\nstrict = true\n\n"
        '[tool.pytest.ini_options]\naddopts = "-ra"\n'
    )
    records = parse_versioned_pyproject(toml_text)
    assert records == [
        {
            "path": "pyproject.toml",
            "format": "toml",
            "sections": ["tool.mypy", "tool.pytest", "tool.ruff"],
        }
    ]
    serialized = json.dumps(records)
    assert "100" not in serialized
    assert "-ra" not in serialized

    assert parse_versioned_pyproject(None) == []
    assert parse_versioned_pyproject("not valid toml [[[") == []


def test_security_canary_never_leaks_secret_default_env_or_dotenv(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """TMaC Canary: secret default, host os.environ, and .env values never appear in output."""
    canary_default = "sk-live-secret-12345"
    canary_env = "CANARY_HOST_ENV_99999"
    canary_dotenv = "CANARY_DOTENV_77777"

    monkeypatch.setenv("API_TOKEN", canary_env)
    assert os.environ["API_TOKEN"] == canary_env
    (tmp_path / ".env").write_text(f"API_TOKEN={canary_dotenv}\n", encoding="utf-8")

    source = (
        "from pydantic_settings import BaseSettings\n"
        "import os\n\n"
        "class AppSettings(BaseSettings):\n"
        f'    api_token: str = "{canary_default}"\n\n'
        "def read_key() -> str:\n"
        f'    return os.getenv("API_TOKEN", "{canary_default}")\n'
    )
    result = analyze_commit_config(
        [_snapshot_module("app.settings", "src/app/settings.py", source)],
        pyproject_text="[tool.ruff]\nline-length = 100\n",
    )

    dumped = json.dumps(result)
    assert canary_default not in dumped
    assert canary_env not in dumped
    assert canary_dotenv not in dumped

    secret_refs = result["config_map"]["secret_references"]
    assert len(secret_refs) == 2
    for ref in secret_refs:
        assert ref["default_value"] == REDACTED_SECRET_DEFAULT


def test_zero_field_settings_stub_and_analysis_scope_metadata() -> None:
    """Emit zero-field Settings stubs as definition_stub plus analyzed scope denominators."""
    stub_source = (
        "from pydantic_settings import BaseSettings\n\n"
        "class FooSettings(BaseSettings):\n"
        "    pass\n\n"
        "class Helper:\n"
        "    x: int = 1\n"
    )
    populated_source = (
        "from pydantic_settings import BaseSettings\n\n"
        "class AppSettings(BaseSettings):\n"
        "    host: str = 'localhost'\n"
    )
    result = analyze_commit_config(
        [
            _snapshot_module("atl.stub_cfg", "src/atl/stub_cfg.py", stub_source),
            _snapshot_module("atl.app_cfg", "src/atl/app_cfg.py", populated_source),
            _snapshot_module("atl.notes", "README.md", "# Readme\n"),
        ]
    )

    cmap = result["config_map"]
    assert cmap["analyzed_modules"] == 2
    assert cmap["analyzed_classes"] == 3
    assert "BaseSettings" in cmap["markers_searched"]
    assert "pyproject.toml" in cmap["markers_searched"]

    assert cmap["settings_classes"] == [
        {
            "class_name": "AppSettings",
            "module": "atl.app_cfg",
            "file": "src/atl/app_cfg.py",
            "line": 3,
            "field_count": 1,
            "is_stub": False,
            "bases": ["BaseSettings"],
        },
        {
            "class_name": "FooSettings",
            "module": "atl.stub_cfg",
            "file": "src/atl/stub_cfg.py",
            "line": 3,
            "field_count": 0,
            "is_stub": True,
            "bases": ["BaseSettings"],
        },
    ]
    assert result["module_roles"]["atl.stub_cfg"] == "definition_stub"
    assert result["module_roles"]["atl.app_cfg"] == "definition"
