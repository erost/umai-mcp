import json
import logging
from collections.abc import Iterator

import pytest
import structlog

from umai_mcp.log import configure_logging


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """Undo `configure_logging`: it binds structlog to this test's captured stderr."""
    yield
    structlog.reset_defaults()


def test_structlog_writes_json_to_stderr_only(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "json")

    structlog.get_logger().info("hello", answer=42)

    captured = capsys.readouterr()
    assert captured.out == ""
    record = json.loads(captured.err.strip().splitlines()[-1])
    assert record["event"] == "hello"
    assert record["answer"] == 42
    assert record["level"] == "info"


def test_auto_format_is_json_when_not_a_tty(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "auto")

    structlog.get_logger().info("auto")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err.strip().splitlines()[-1])["event"] == "auto"


def test_console_format_and_stdlib_logs_go_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("DEBUG", "console")

    structlog.get_logger().debug("console")
    logging.getLogger("some.library").warning("from stdlib")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "console" in captured.err
    assert "from stdlib" in captured.err


def test_level_filters_lower_records(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("WARNING", "json")

    structlog.get_logger().info("hidden")

    assert "hidden" not in capsys.readouterr().err
