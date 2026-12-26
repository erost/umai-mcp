import sqlite3
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from umai_mcp.config import ConfigurationError
from umai_mcp.tabelog.genre_store import FILE_NAME, SCHEMA_VERSION, GenreStore
from umai_mcp.tabelog.parsers.genre_list import ListedGenre

ITEMS = [ListedGenre(name="ジャンル1", code="GENRE1"), ListedGenre(name="ジャンル2", code="GENRE2")]


def test_a_list_is_stored_with_its_time_and_read_in_order() -> None:
    store = GenreStore.open(None)

    store.replace_list("RC", 0, ITEMS, 100.0)

    assert store.fetched_at("RC") == 100.0
    assert [(g.code, g.name, g.level, g.position, g.list_key) for g in store.items("RC")] == [
        ("GENRE1", "ジャンル1", 1, 0, "RC"),
        ("GENRE2", "ジャンル2", 1, 1, "RC"),
    ]
    assert store.stored_keys() == ["RC"]
    store.close()


def test_a_list_not_stored_has_no_time_and_no_items() -> None:
    store = GenreStore.open(None)

    assert store.fetched_at("RC") is None
    assert store.items("RC") == []
    assert store.get("GENRE1") is None
    assert store.named("ジャンル1") == []
    store.close()


def test_replacing_a_list_swaps_its_items_and_keeps_the_others() -> None:
    store = GenreStore.open(None)
    store.replace_list("RC", 0, ITEMS, 100.0)
    store.replace_list("MC", 0, [ListedGenre(name="ジャンル3", code="GENRE3")], 100.0)

    store.replace_list("RC", 0, [ListedGenre(name="ジャンル9", code="GENRE9")], 200.0)

    assert [g.name for g in store.items("RC")] == ["ジャンル9"]
    assert [g.name for g in store.items("MC")] == ["ジャンル3"]
    assert store.fetched_at("RC") == 200.0
    store.close()


def test_a_name_is_found_by_its_normalised_text_shallowest_first() -> None:
    store = GenreStore.open(None)
    store.replace_list("RC", 0, [ListedGenre(name="ジャンル1", code="RC01")], 1.0)
    store.replace_list("RC01", 1, [ListedGenre(name="ジャンル1", code="RC0101")], 1.0)

    assert [g.code for g in store.named("ジャンル1")] == ["RC01", "RC0101"]
    found = store.get("RC0101")
    assert found is not None
    assert found.level == 2
    store.close()


def test_the_store_survives_a_restart_in_its_own_file(tmp_path: Path) -> None:
    first = GenreStore.open(tmp_path)
    first.replace_list("RC", 0, ITEMS, 100.0)
    first.close()

    second = GenreStore.open(tmp_path)

    assert (tmp_path / FILE_NAME).is_file()
    assert second.fetched_at("RC") == 100.0
    assert len(second.items("RC")) == 2
    second.close()


def test_a_database_of_another_version_is_discarded_and_recreated(tmp_path: Path) -> None:
    store = GenreStore.open(tmp_path)
    store.replace_list("RC", 0, ITEMS, 100.0)
    store.close()
    connection = sqlite3.connect(tmp_path / FILE_NAME)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.close()

    with capture_logs() as logs:
        reopened = GenreStore.open(tmp_path)

    assert reopened.items("RC") == []
    assert [log["event"] for log in logs] == ["genres.discarded"]
    reopened.close()


def test_a_file_that_is_not_a_database_is_discarded(tmp_path: Path) -> None:
    (tmp_path / FILE_NAME).write_bytes(b"this is not sqlite" * 100)

    store = GenreStore.open(tmp_path)

    assert store.stored_keys() == []
    store.close()


def test_an_unwritable_directory_is_a_configuration_error(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")

    with pytest.raises(ConfigurationError, match="UMAI_MCP_DATA_DIR"):
        GenreStore.open(blocker / "data")
