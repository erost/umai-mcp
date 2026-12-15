"""SQLite storage for the location catalogue (`add-location-catalogue` design D2).

The catalogue is a cache of what tabelog.com's location pages said: deleting the
database loses only time. It lives in `<data_dir>/catalogue.sqlite3`, or in
memory when no data directory is configured. Statements touch a few rows, far
below the 3 s request pacing, so they run synchronously on the event loop.
"""

import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Self

import structlog
from pydantic import BaseModel, ConfigDict

from umai_mcp.config import ConfigurationError
from umai_mcp.tabelog.models import LocationKind, Prefecture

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
    """NFKC-normalised Japanese name; `None` when learnt from a page that didn't name it."""
    position: int = 0
    """Order on the parent's page."""
    confirmed_at: float
    """When the site last showed this location (seconds since the epoch)."""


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
        """Return the known locations directly under `parent`, in page order."""
        return self._select("WHERE parent = ? ORDER BY position, code", (parent,))

    def in_prefecture(self, prefecture: Prefecture) -> list[StoredLocation]:
        """Return every known location in a prefecture, top levels first, in page order."""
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
    if version == 0:
        if isinstance(target, Path):
            connection.execute("PRAGMA journal_mode = WAL")
        with connection:
            connection.executescript(SCHEMA)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return connection
