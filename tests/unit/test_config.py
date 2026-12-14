import pytest
from pydantic import ValidationError

from umai_mcp.config import LOCAL_HOSTS, LOCAL_ORIGINS, Settings


def test_defaults() -> None:
    settings = Settings()
    assert settings.transport == "stdio"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.allowed_hosts == LOCAL_HOSTS
    assert settings.allowed_origins == LOCAL_ORIGINS
    assert settings.log_level == "INFO"
    assert settings.log_format == "auto"
    assert settings.flaresolverr_mode == "off"
    assert settings.flaresolverr_url is None
    assert settings.flaresolverr_timeout == 60.0
    assert settings.request_interval == 3.0
    assert settings.cache_ttl == 600.0


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("UMAI_MCP_HOST", "192.0.2.10")
    monkeypatch.setenv("UMAI_MCP_PORT", "9000")
    monkeypatch.setenv("UMAI_MCP_ALLOWED_HOSTS", '["mcp.example.com"]')
    monkeypatch.setenv("UMAI_MCP_LOG_FORMAT", "json")

    settings = Settings()

    assert settings.transport == "streamable-http"
    assert settings.host == "192.0.2.10"
    assert settings.port == 9000
    assert settings.allowed_hosts == ["mcp.example.com"]
    assert settings.log_format == "json"


def test_old_prefix_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TABELOG_MCP_TRANSPORT", "streamable-http")

    assert Settings().transport == "stdio"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("UMAI_MCP_TRANSPORT", "sse"),
        ("UMAI_MCP_PORT", "0"),
        ("UMAI_MCP_LOG_LEVEL", "TRACE"),
        ("UMAI_MCP_REQUEST_INTERVAL", "0.5"),
        ("UMAI_MCP_CACHE_TTL", "-1"),
        ("UMAI_MCP_FLARESOLVERR_TIMEOUT", "0"),
        ("UMAI_MCP_FLARESOLVERR_MODE", "always"),
    ],
)
def test_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("mode", ["solve", "reuse"])
def test_solver_settings_from_env(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.setenv("UMAI_MCP_FLARESOLVERR_MODE", mode)
    monkeypatch.setenv("UMAI_MCP_FLARESOLVERR_URL", "http://flaresolverr:8191")

    settings = Settings()

    assert settings.flaresolverr_mode == mode
    assert str(settings.flaresolverr_url) == "http://flaresolverr:8191/"


@pytest.mark.parametrize("mode", ["solve", "reuse"])
def test_solver_mode_requires_url(mode: str) -> None:
    with pytest.raises(ValidationError, match="requires flaresolverr_url"):
        Settings.model_validate({"flaresolverr_mode": mode})


def test_solver_url_requires_mode() -> None:
    with pytest.raises(ValidationError, match="flaresolverr_mode is 'off'"):
        Settings.model_validate({"flaresolverr_url": "http://flaresolverr:8191"})
