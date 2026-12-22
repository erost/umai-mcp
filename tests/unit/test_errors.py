from umai_mcp.tabelog.errors import RestaurantNotFoundError, TabelogError, UpstreamError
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
