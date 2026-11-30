import pytest
from pydantic import ValidationError

from tabelog_mcp.config import LOCAL_HOSTS, LOCAL_ORIGINS, Settings


def test_defaults() -> None:
    settings = Settings()
    assert settings.transport == "stdio"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.allowed_hosts == LOCAL_HOSTS
    assert settings.allowed_origins == LOCAL_ORIGINS
    assert settings.log_level == "INFO"
    assert settings.log_format == "auto"


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TABELOG_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("TABELOG_MCP_HOST", "192.0.2.10")
    monkeypatch.setenv("TABELOG_MCP_PORT", "9000")
    monkeypatch.setenv("TABELOG_MCP_ALLOWED_HOSTS", '["mcp.example.com"]')
    monkeypatch.setenv("TABELOG_MCP_LOG_FORMAT", "json")

    settings = Settings()

    assert settings.transport == "streamable-http"
    assert settings.host == "192.0.2.10"
    assert settings.port == 9000
    assert settings.allowed_hosts == ["mcp.example.com"]
    assert settings.log_format == "json"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TABELOG_MCP_TRANSPORT", "sse"),
        ("TABELOG_MCP_PORT", "0"),
        ("TABELOG_MCP_LOG_LEVEL", "TRACE"),
    ],
)
def test_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()
