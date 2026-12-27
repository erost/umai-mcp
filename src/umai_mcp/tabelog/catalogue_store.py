"""SQLite storage for the location catalogue (`add-location-catalogue` design D2).

The catalogue is a cache of what tabelog.com's location lists said, and of the
suggestions and redirects name resolution read (`exact-location-names` design
D5): deleting the database loses only time. It lives in `<data_dir>/catalogue.sqlite3`, or in
memory when no data directory is configured. Statements touch a few rows, far
below the 3 s request pacing, so they run synchronously on the event loop.
"""

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Self

import structlog
from pydantic import BaseModel, ConfigDict

from umai_mcp.config import ConfigurationError
from umai_mcp.tabelog.models import LocationKind, Prefecture
from umai_mcp.tabelog.text import normalize_text

FILE_NAME = "catalogue.sqlite3"
SCHEMA_VERSION = 1
"""Bump on any schema change: a database with another version is recreated."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS locations (
    code TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    prefecture TEXT NOT NULL,
    parent TEXT NOT NULL,
    name TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    confirmed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS locations_parent ON locations (parent);
CREATE INDEX IF NOT EXISTS locations_prefecture ON locations (prefecture);
CREATE TABLE IF NOT EXISTS listings (
    parent TEXT PRIMARY KEY,
    listed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS suggestions (
    query TEXT PRIMARY KEY,
    entries TEXT NOT NULL,
    fetched_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS suggestions_fetched ON suggestions (fetched_at);
CREATE TABLE IF NOT EXISTS places (
    type TEXT NOT NULL,
    id TEXT NOT NULL,
    name TEXT NOT NULL,
    normalised TEXT NOT NULL,
    path TEXT,
    learnt_at REAL NOT NULL,
    PRIMARY KEY (type, id)
);
CREATE INDEX IF NOT EXISTS places_normalised ON places (normalised);
"""

DESCENDANTS = """
WITH RECURSIVE tree(code) AS (
    SELECT ?
    UNION
    SELECT locations.code FROM locations JOIN tree ON locations.parent = tree.code
)
SELECT code FROM tree
"""

COLUMNS = "code, kind, prefecture, parent, name, position, confirmed_at"
PLACE_COLUMNS = "type, id, name, path, learnt_at"
LEVEL_ORDER = "CASE kind WHEN 'area' THEN 1 WHEN 'sub_area' THEN 2 ELSE 3 END"

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class StoredLocation(BaseModel):
    """One learnt location: area, sub-area or station."""

    model_config = ConfigDict(frozen=True)

    code: str
    kind: LocationKind
    prefecture: Prefecture
    parent: str
    """The parent's code as the site gives it; a prefecture slug for areas."""
    name: str | None
    """NFKC-normalised Japanese name; `None` when learnt from a path or page that didn't name it."""
    position: int = 0
    """Order in the parent's list."""
    confirmed_at: float
    """When the site last showed this location (seconds since the epoch)."""


class SuggestedPlace(BaseModel):
    """A place tabelog.com suggested for a name, and its path once its redirect was read."""

    model_config = ConfigDict(frozen=True)

    type: str
    """tabelog.com's type, e.g. `RailroadStation`, `Town`."""
    id: str
    """tabelog.com's `typeId` for that type."""
    name: str
    """tabelog.com's spelling, as suggested, e.g. `本町(東京都 中野区)`."""
    path: str | None = None
    """The location path its redirect leads to; `None` until read."""
    learnt_at: float = 0.0
    """When the path was read, or the place first suggested while it has none."""


class CatalogueStore:
    """The catalogue's tables, behind a small typed API."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Wrap an open connection whose schema is current; use `open` instead."""
        self._db = connection

    @classmethod
    def open(cls, data_dir: Path | None) -> Self:
        """Open the catalogue in `data_dir`, or in memory when it is `None`.

        Raises `ConfigurationError`, naming `UMAI_MCP_DATA_DIR`, when the
        directory cannot be created or written.
        """
        if data_dir is None:
            return cls(_connect(":memory:"))
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            return cls(_connect(data_dir / FILE_NAME))
        except (OSError, sqlite3.Error) as error:
            msg = f"UMAI_MCP_DATA_DIR={data_dir} is not a writable directory ({error})"
            raise ConfigurationError(msg) from error

    def close(self) -> None:
        """Close the database."""
        self._db.close()

    def get(self, code: str) -> StoredLocation | None:
        """Return the location with this code, if known."""
        rows = self._select("WHERE code = ?", (code,))
        return rows[0] if rows else None

    def children(self, parent: str) -> list[StoredLocation]:
        """Return the known locations directly under `parent`, in list order."""
        return self._select("WHERE parent = ? ORDER BY position, code", (parent,))

    def in_prefecture(self, prefecture: Prefecture) -> list[StoredLocation]:
        """Return every known location in a prefecture, top levels first, in list order."""
        return self._select(
            "WHERE prefecture = ? ORDER BY " + LEVEL_ORDER + ", position, code", (prefecture.value,)
        )

    def upsert(self, location: StoredLocation) -> None:
        """Record a location, or update it. A missing name keeps the stored one."""
        with self._db:
            self._db.execute(
                """
                INSERT INTO locations
                    (code, kind, prefecture, parent, name, position, confirmed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (code) DO UPDATE SET
                    kind = excluded.kind,
                    prefecture = excluded.prefecture,
                    parent = excluded.parent,
                    name = coalesce(excluded.name, locations.name),
                    position = excluded.position,
                    confirmed_at = excluded.confirmed_at
                """,
                (
                    location.code,
                    location.kind.value,
                    location.prefecture.value,
                    location.parent,
                    location.name,
                    location.position,
                    location.confirmed_at,
                ),
            )

    def listed_at(self, parent: str) -> float | None:
        """Return when `parent`'s page was last fetched and its children recorded."""
        row = self._db.execute(
            "SELECT listed_at FROM listings WHERE parent = ?", (parent,)
        ).fetchone()
        return None if row is None else float(row[0])

    def set_listed(self, parent: str, at: float) -> None:
        """Mark `parent`'s children as listed at `at`."""
        with self._db:
            self._db.execute(
                "INSERT INTO listings (parent, listed_at) VALUES (?, ?)"
                " ON CONFLICT (parent) DO UPDATE SET listed_at = excluded.listed_at",
                (parent, at),
            )

    def delete(self, code: str) -> list[str]:
        """Remove a location (or a prefecture's listing) and everything under it.

        Returns the codes removed, the given one first.
        """
        codes = [str(row[0]) for row in self._db.execute(DESCENDANTS, (code,))]
        with self._db:
            self._db.executemany("DELETE FROM locations WHERE code = ?", _rows(codes))
            self._db.executemany("DELETE FROM listings WHERE parent = ?", _rows(codes))
        return codes

    # --- name resolution cache (`exact-location-names` design D5) --------------

    def suggestions(self, query: str) -> tuple[list[SuggestedPlace], float] | None:
        """Return the places suggested for a normalised query, and when, if stored."""
        row = self._db.execute(
            "SELECT entries, fetched_at FROM suggestions WHERE query = ?", (query,)
        ).fetchone()
        if row is None:
            return None
        keys = [(str(entry["type"]), str(entry["id"])) for entry in json.loads(row[0])]
        places = {(place.type, place.id): place for place in self._places_by_keys(keys)}
        return [places[key] for key in keys if key in places], float(row[1])

    def set_suggestions(self, query: str, places: Iterable[SuggestedPlace], at: float) -> None:
        """Store the places suggested for a normalised query, and learn each place.

        A place already known keeps its path and when it was learnt.
        """
        places = list(places)
        entries = json.dumps([{"type": p.type, "id": p.id} for p in places], ensure_ascii=False)
        with self._db:
            self._db.execute(
                "INSERT INTO suggestions (query, entries, fetched_at) VALUES (?, ?, ?)"
                " ON CONFLICT (query) DO UPDATE SET"
                " entries = excluded.entries, fetched_at = excluded.fetched_at",
                (query, entries, at),
            )
            self._db.executemany(
                "INSERT INTO places (type, id, name, normalised, path, learnt_at)"
                " VALUES (?, ?, ?, ?, NULL, ?)"
                " ON CONFLICT (type, id) DO UPDATE SET"
                " name = excluded.name, normalised = excluded.normalised",
                [(p.type, p.id, p.name, normalize_text(p.name), at) for p in places],
            )

    def prune_suggestions(self, before: float) -> int:
        """Delete the suggestions fetched at or before `before`; return how many were removed."""
        with self._db:
            cursor = self._db.execute("DELETE FROM suggestions WHERE fetched_at <= ?", (before,))
        return cursor.rowcount

    def places_named(self, normalised: str) -> list[SuggestedPlace]:
        """Return the places whose normalised full name is `normalised`."""
        cursor = self._db.execute(
            f"SELECT {PLACE_COLUMNS} FROM places WHERE normalised = ? ORDER BY type, id",  # noqa: S608
            (normalised,),
        )
        return [_place(row) for row in cursor]

    def set_path(self, place: SuggestedPlace, path: str, at: float) -> None:
        """Record where a place's redirect leads, learnt at `at`."""
        with self._db:
            self._db.execute(
                "UPDATE places SET path = ?, learnt_at = ? WHERE type = ? AND id = ?",
                (path, at, place.type, place.id),
            )

    def _places_by_keys(self, keys: list[tuple[str, str]]) -> list[SuggestedPlace]:
        found: list[SuggestedPlace] = []
        for type_, id_ in keys:
            row = self._db.execute(
                f"SELECT {PLACE_COLUMNS} FROM places WHERE type = ? AND id = ?",  # noqa: S608
                (type_, id_),
            ).fetchone()
            if row is not None:
                found.append(_place(row))
        return found

    def _select(self, where: str, params: tuple[str, ...]) -> list[StoredLocation]:
        query = f"SELECT {COLUMNS} FROM locations {where}"  # noqa: S608 - constants only
        cursor = self._db.execute(query, params)
        return [
            StoredLocation(
                code=code,
                kind=LocationKind(kind),
                prefecture=Prefecture(prefecture),
                parent=parent,
                name=name,
                position=position,
                confirmed_at=confirmed_at,
            )
            for code, kind, prefecture, parent, name, position, confirmed_at in cursor
        ]


def _place(row: tuple[str, str, str, str | None, float]) -> SuggestedPlace:
    type_, id_, name, path, learnt_at = row
    return SuggestedPlace(type=type_, id=id_, name=name, path=path, learnt_at=learnt_at)


def _rows(codes: Iterable[str]) -> list[tuple[str]]:
    return [(code,) for code in codes]


def _connect(target: Path | str) -> sqlite3.Connection:
    """Open the database, recreating it when its format version is not ours."""
    connection = sqlite3.connect(target)
    try:
        return _prepare(connection, target)
    except BaseException:
        connection.close()
        raise


def _prepare(connection: sqlite3.Connection, target: Path | str) -> sqlite3.Connection:
    """Check the format version of a fresh connection and create the schema if needed."""
    try:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.OperationalError:
        raise  # cannot open or write the file: a configuration problem
    except sqlite3.DatabaseError:
        version = -1  # not a database at all: treat it like a foreign version
    if version not in {0, SCHEMA_VERSION} and isinstance(target, Path):
        log.warning(
            "catalogue.discarded",
            path=str(target),
            found_version=version,
            expected_version=SCHEMA_VERSION,
        )
        connection.close()
        for suffix in ("", "-wal", "-shm"):
            target.with_name(target.name + suffix).unlink(missing_ok=True)
        return _connect(target)
    if version == 0 and isinstance(target, Path):
        connection.execute("PRAGMA journal_mode = WAL")
    with connection:
        # Every statement is `IF NOT EXISTS`: a current file only gains missing tables.
        connection.executescript(SCHEMA)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return connection
