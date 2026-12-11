from tabelog_mcp.tabelog.errors import TabelogError, UpstreamError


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
