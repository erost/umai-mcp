from umai_mcp.tabelog.errors import (
    GenreCrawlError,
    RestaurantNotFoundError,
    TabelogError,
    UpstreamError,
)
from umai_mcp.tools.errors import error_text


def test_error_names_the_path() -> None:
    error = TabelogError("/tokyo/", "failed")

    assert error.path == "/tokyo/"
    assert str(error) == "failed: /tokyo/"


def test_upstream_error_carries_status() -> None:
    error = UpstreamError("/tokyo/", 503)

    assert error.status == 503
    assert error.path == "/tokyo/"
    assert "503" in str(error)
    assert "/tokyo/" in str(error)


def test_a_missing_restaurant_has_its_own_code() -> None:
    error = RestaurantNotFoundError("/tokyo/rstdtl/99999999/", "no restaurant has this id")

    assert error_text(error) == '{"error": "restaurant_not_found"}'


def test_a_genre_that_may_be_in_a_failed_list_reports_the_failures_kind() -> None:
    error = GenreCrawlError("genre", "tabelog_blocked")

    assert error_text(error) == '{"error": "tabelog_blocked"}'
