"""Runtime configuration, read from environment variables (12-factor).

BACKEND_MODE=mock  -> local demo data (JSON + SQLite), no external systems needed
BACKEND_MODE=live  -> real LeanIX workspace / ServiceNow instance

Each system can also be switched individually via LEANIX_MODE / SERVICENOW_MODE,
e.g. a real ServiceNow PDI together with mocked LeanIX.

SERVICENOW_MODE=fallback -> real instance first, mock data if the instance is asleep/unreachable
                            (recommended for demos with a free Personal Developer Instance)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    backend_mode: str = field(default_factory=lambda: _env("BACKEND_MODE", "mock"))
    leanix_mode: str = field(default_factory=lambda: _env("LEANIX_MODE") or _env("BACKEND_MODE", "mock"))
    servicenow_mode: str = field(
        default_factory=lambda: _env("SERVICENOW_MODE") or _env("BACKEND_MODE", "mock")
    )

    # LeanIX (SAP LeanIX) - API token from Administration > Technical Users
    leanix_host: str = field(default_factory=lambda: _env("LEANIX_HOST"))  # e.g. demo-eu-1.leanix.net
    leanix_api_token: str = field(default_factory=lambda: _env("LEANIX_API_TOKEN"))

    # ServiceNow - e.g. a free Personal Developer Instance (devXXXXX.service-now.com)
    servicenow_instance: str = field(default_factory=lambda: _env("SERVICENOW_INSTANCE"))
    servicenow_user: str = field(default_factory=lambda: _env("SERVICENOW_USER"))
    servicenow_password: str = field(default_factory=lambda: _env("SERVICENOW_PASSWORD"))

    # Mock persistence (SQLite) - ":memory:" for tests
    mock_db_path: str = field(default_factory=lambda: _env("MOCK_DB_PATH", "/tmp/enterprise_mcp_mock.db"))

    # Simple shared-secret auth for the HTTP endpoint (Copilot Studio: "API key" auth, header x-api-key).
    # Empty = no auth (local development only).
    api_key: str = field(default_factory=lambda: _env("MCP_API_KEY"))

    host: str = field(default_factory=lambda: _env("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8000")))
    # Comma-separated host names allowed by DNS-rebinding protection; empty = protection off
    allowed_hosts: str = field(default_factory=lambda: _env("ALLOWED_HOSTS"))


def get_settings() -> Settings:
    return Settings()
