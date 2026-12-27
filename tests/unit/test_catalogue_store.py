import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from umai_mcp.config import ConfigurationError
from umai_mcp.tabelog.catalogue_store import (
    FILE_NAME,
    SCHEMA_VERSION,
    CatalogueStore,
    StoredLocation,
    SuggestedPlace,
)
from umai_mcp.tabelog.models import LocationKind, Prefecture

AREA = StoredLocation(
    code="A1311",
    kind=LocationKind.AREA,
    prefecture=Prefecture.TOKYO,
    parent="tokyo",
    name="上野・浅草・日暮里",
    confirmed_at=100.0,
)
SUB_AREA = StoredLocation(
    code="A131101",
    kind=LocationKind.SUB_AREA,
    prefecture=Prefecture.TOKYO,
    parent="A1311",
    name="上野・御徒町・湯島",
    confirmed_at=100.0,
)
STATIONS = [
    StoredLocation(
        code=code,
        kind=LocationKind.STATION,
        prefecture=Prefecture.TOKYO,
        parent="A131101",
        name=name,
        position=position,
        confirmed_at=100.0,
    )
    for position, (code, name) in enumerate([("R1157", "上野駅"), ("R1937", "御徒町駅")])
]


def filled(store: CatalogueStore) -> CatalogueStore:
    for location in [AREA, SUB_AREA, *STATIONS]:
        store.upsert(location)
    store.set_listed("A131101", 100.0)
    return store


@pytest.fixture
def store() -> Iterator[CatalogueStore]:
    opened = filled(CatalogueStore.open(None))
    yield opened
    opened.close()


def test_in_memory_when_no_data_dir(store: CatalogueStore) -> None:

    assert store.get("R1157") == STATIONS[0]
    assert store.children("A131101") == STATIONS
    assert store.listed_at("A131101") == 100.0
    assert store.listed_at("A1311") is None
    assert [location.code for location in store.in_prefecture(Prefecture.TOKYO)] == [
        "A1311",
        "A131101",
        "R1157",
        "R1937",
    ]
    assert store.in_prefecture(Prefecture.OSAKA) == []


def test_entries_survive_close_and_reopen(tmp_path: Path) -> None:
    data_dir = tmp_path / "nested" / "data"
    filled(CatalogueStore.open(data_dir)).close()

    store = CatalogueStore.open(data_dir)

    assert (data_dir / FILE_NAME).is_file()
    assert store.get("A1311") == AREA
    assert store.listed_at("A131101") == 100.0
    store.close()


def test_upsert_updates_and_keeps_a_known_name(store: CatalogueStore) -> None:

    store.upsert(SUB_AREA.model_copy(update={"name": None, "confirmed_at": 200.0}))
    store.set_listed("A131101", 300.0)

    assert store.get("A131101") == SUB_AREA.model_copy(update={"confirmed_at": 200.0})
    assert store.listed_at("A131101") == 300.0


def test_delete_cascades_to_descendants_and_their_listings(store: CatalogueStore) -> None:

    removed = store.delete("A1311")

    assert removed[0] == "A1311"
    assert sorted(removed) == ["A1311", "A131101", "R1157", "R1937"]
    assert store.get("R1157") is None
    assert store.listed_at("A131101") is None
    assert store.delete("A9999") == ["A9999"]


def test_a_foreign_format_version_is_discarded_with_a_warning(tmp_path: Path) -> None:
    filled(CatalogueStore.open(tmp_path)).close()
    with sqlite3.connect(tmp_path / FILE_NAME) as connection:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    connection.close()

    with capture_logs() as logs:
        store = CatalogueStore.open(tmp_path)

    assert store.get("A1311") is None
    assert [entry["event"] for entry in logs] == ["catalogue.discarded"]
    assert logs[0]["log_level"] == "warning"
    store.close()


def test_a_file_that_is_not_a_database_is_discarded(tmp_path: Path) -> None:
    (tmp_path / FILE_NAME).write_bytes(b"not a database" * 100)

    with capture_logs() as logs:
        store = CatalogueStore.open(tmp_path)

    store.upsert(AREA)
    assert store.get("A1311") == AREA
    assert logs[0]["found_version"] == -1
    store.close()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_unwritable_data_dir_is_a_configuration_error(tmp_path: Path) -> None:
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(ConfigurationError, match="UMAI_MCP_DATA_DIR"):
            CatalogueStore.open(tmp_path / "data")
        with pytest.raises(ConfigurationError, match="UMAI_MCP_DATA_DIR"):
            CatalogueStore.open(tmp_path)
    finally:
        tmp_path.chmod(0o700)


# --- name resolution cache ----------------------------------------------------------

TOWNS = [
    SuggestedPlace(type="Town", id="90001", name="町1(東京都 区1)"),
    SuggestedPlace(type="Town", id="90004", name="町1（東京都 区2）"),
    SuggestedPlace(type="RailroadStation", id="9006", name="町1駅"),
]


@pytest.mark.parametrize("on_disk", [False, True], ids=["memory", "file"])
def test_suggestions_round_trip_in_order(tmp_path: Path, *, on_disk: bool) -> None:
    store = CatalogueStore.open(tmp_path if on_disk else None)
    store.set_suggestions("町1", TOWNS, at=100.0)

    stored = store.suggestions("町1")

    assert stored is not None
    places, fetched_at = stored
    assert [(p.type, p.id, p.name, p.path) for p in places] == [
        (p.type, p.id, p.name, None) for p in TOWNS
    ]
    assert fetched_at == 100.0
    assert store.suggestions("町2") is None
    store.close()


def test_places_are_found_by_normalised_full_name(store: CatalogueStore) -> None:
    store.set_suggestions("町1", TOWNS, at=100.0)

    # Stored under its NFKC form: full-width brackets become half-width.
    [place] = store.places_named("町1(東京都 区2)")

    assert (place.id, place.name) == ("90004", "町1（東京都 区2）")
    assert store.places_named("町1") == []


def test_a_path_is_kept_when_the_place_is_suggested_again(store: CatalogueStore) -> None:
    store.set_suggestions("町1", TOWNS, at=100.0)
    store.set_path(TOWNS[0], "/tokyo/C13114/C36655/", at=200.0)
    store.set_suggestions("町1(東京都 区1)", TOWNS[:1], at=300.0)

    [place] = store.places_named("町1(東京都 区1)")

    assert (place.path, place.learnt_at) == ("/tokyo/C13114/C36655/", 200.0)
    stored = store.suggestions("町1(東京都 区1)")
    assert stored is not None
    assert stored[1] == 300.0


def test_prune_suggestions_removes_only_the_stale_rows(store: CatalogueStore) -> None:
    store.set_suggestions("町1", TOWNS, at=100.0)
    store.set_suggestions("町2", TOWNS, at=300.0)

    removed = store.prune_suggestions(before=200.0)

    assert removed == 1
    assert store.suggestions("町1") is None
    assert store.suggestions("町2") is not None


def test_pruning_uses_the_suggestions_index_on_a_file_from_before_it(tmp_path: Path) -> None:
    CatalogueStore.open(tmp_path).close()
    with sqlite3.connect(tmp_path / FILE_NAME) as db:
        db.execute("DROP INDEX IF EXISTS suggestions_fetched")
    db.close()

    CatalogueStore.open(tmp_path).close()  # opening adds the missing index
    with sqlite3.connect(tmp_path / FILE_NAME) as db:
        plan = db.execute(
            "EXPLAIN QUERY PLAN DELETE FROM suggestions WHERE fetched_at <= ?", (100.0,)
        ).fetchall()

    assert any("suggestions_fetched" in row[3] for row in plan)


def test_a_current_file_without_the_resolver_tables_gains_them(tmp_path: Path) -> None:
    CatalogueStore.open(tmp_path).close()
    with sqlite3.connect(tmp_path / FILE_NAME) as db:  # as written before this change
        db.execute("DROP TABLE suggestions")
        db.execute("DROP TABLE places")
    db.close()

    store = CatalogueStore.open(tmp_path)
    store.set_suggestions("町1", TOWNS, at=100.0)

    assert store.suggestions("町1") is not None
    store.close()
