from pathlib import Path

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
    assert settings.solver_mode == "off"
    assert settings.solver_url is None
    assert settings.solver_timeout == 60.0
    assert settings.request_interval == 3.0
    assert settings.cache_ttl == 600.0
    assert settings.data_dir is None
    assert settings.catalogue_max_age == 2_592_000.0
    assert settings.restaurant_cache_ttl == 43_200.0
    assert settings.search_max_page == 60
    assert settings.genre_max_age == 15_552_000.0  # 180 days
    assert settings.genre_retry_interval == 1_800.0


def test_the_genre_tree_is_learnt_at_startup_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UMAI_MCP_GENRE_MODE")  # the test suite sets it to lazy

    assert Settings().genre_mode == "startup"


@pytest.mark.parametrize("mode", ["startup", "lazy"])
def test_the_genre_modes(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.setenv("UMAI_MCP_GENRE_MODE", mode)

    assert Settings().genre_mode == mode


@pytest.mark.parametrize("mode", ["off", "", "never", "Startup"])
def test_there_is_no_off_for_the_genre_crawl(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.setenv("UMAI_MCP_GENRE_MODE", mode)

    with pytest.raises(ValidationError, match="genre_mode"):
        Settings()


def test_the_genre_ages_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_GENRE_MAX_AGE", "3600")
    monkeypatch.setenv("UMAI_MCP_GENRE_RETRY_INTERVAL", "7200")

    settings = Settings()

    assert (settings.genre_max_age, settings.genre_retry_interval) == (3600.0, 7200.0)


@pytest.mark.parametrize("value", ["60", "1799", "0", "-5", "soon"])
def test_the_retry_interval_cannot_be_under_30_minutes_or_not_a_number(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("UMAI_MCP_GENRE_RETRY_INTERVAL", value)

    with pytest.raises(ValidationError, match="genre_retry_interval"):
        Settings()


def test_the_genre_max_age_cannot_be_negative(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_GENRE_MAX_AGE", "-1")

    with pytest.raises(ValidationError, match="genre_max_age"):
        Settings()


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
        ("UMAI_MCP_SOLVER_TIMEOUT", "0"),
        ("UMAI_MCP_SOLVER_MODE", "always"),
        ("UMAI_MCP_CATALOGUE_MAX_AGE", "-1"),
        ("UMAI_MCP_RESTAURANT_CACHE_TTL", "-1"),
    ],
)
def test_rejects_invalid_values(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("mode", ["solve", "reuse"])
def test_solver_settings_from_env(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    monkeypatch.setenv("UMAI_MCP_SOLVER_MODE", mode)
    monkeypatch.setenv("UMAI_MCP_SOLVER_URL", "http://solver:8191")
    monkeypatch.setenv("UMAI_MCP_SOLVER_TIMEOUT", "30")

    settings = Settings()

    assert settings.solver_mode == mode
    assert str(settings.solver_url) == "http://solver:8191/"
    assert settings.solver_timeout == 30.0


@pytest.mark.parametrize("mode", ["solve", "reuse"])
def test_solver_mode_requires_url(mode: str) -> None:
    with pytest.raises(ValidationError, match="requires solver_url"):
        Settings.model_validate({"solver_mode": mode})


def test_solver_url_requires_mode() -> None:
    with pytest.raises(ValidationError, match="solver_url is set but solver_mode is 'off'"):
        Settings.model_validate({"solver_url": "http://solver:8191"})


def test_catalogue_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("UMAI_MCP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("UMAI_MCP_CATALOGUE_MAX_AGE", "0")

    settings = Settings()

    assert settings.data_dir == tmp_path
    assert settings.catalogue_max_age == 0


def test_the_fetch_budget_is_no_longer_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_CATALOGUE_FETCH_BUDGET", "-1")  # was invalid; now ignored

    assert "catalogue_fetch_budget" not in Settings().model_dump()


def test_restaurant_cache_ttl_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_RESTAURANT_CACHE_TTL", "0")

    assert Settings().restaurant_cache_ttl == 0


def test_search_max_page_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMAI_MCP_SEARCH_MAX_PAGE", "10")

    assert Settings().search_max_page == 10


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "61"])
def test_search_max_page_must_be_a_whole_number_from_1_to_60(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("UMAI_MCP_SEARCH_MAX_PAGE", value)

    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("value", ["", " ", "\t"])
def test_an_empty_data_dir_is_unset(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("UMAI_MCP_DATA_DIR", value)

    assert Settings().data_dir is None
