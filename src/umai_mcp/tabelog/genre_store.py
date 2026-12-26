"""SQLite storage for the genre tree (`genre-filters` design D2).

The tree is what tabelog.com's category lists said: deleting the database loses only
time. It has its own file, `<data_dir>/genres.sqlite3`, and its own format version, apart
from the location catalogue, so discarding one never discards the other. It is kept in
memory when no data directory is given (tests). Statements touch a few rows, far below the
3 s request pacing, so they run synchronously on the event loop.

A list is the items below one node, saved whole when it is fetched: `replace_list`
swaps the old rows for the new in one transaction, so a refresh that fails or is
cancelled leaves the old list in place.
"""

import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Self

import structlog
from pydantic import BaseModel, ConfigDict

from umai_mcp.config import ConfigurationError
from umai_mcp.tabelog.parsers.genre_list import ListedGenre

FILE_NAME = "genres.sqlite3"
SCHEMA_VERSION = 1
"""Bump on any schema change: a database with another version is recreated."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS lists (
    key TEXT PRIMARY KEY,
    depth INTEGER NOT NULL,
    fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS genres (
    code TEXT PRIMARY KEY,
    list_key TEXT NOT NULL,
    level INTEGER NOT NULL,
    name TEXT NOT NULL,
    position INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS genres_list ON genres (list_key);
CREATE INDEX IF NOT EXISTS genres_name ON genres (name);
"""

log: structlog.typing.FilteringBoundLogger = structlog.get_logger(__name__)


class StoredGenre(BaseModel):
    """One genre of the tree: a node of the first, second or third level."""

    model_config = ConfigDict(frozen=True)

    code: str
    list_key: str
    """The list it is in, named by its parent's code: a broad category's for the first level."""
    level: int
    """1, 2 or 3, below the broad category."""
    name: str
    """The NFKC-normalised Japanese name."""
    position: int
    """Order in its list."""


class GenreStore:
    """The genre lists, behind a small typed API."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Wrap an open connection whose schema is current; use `open` instead."""
        self._db = connection

    @classmethod
    def open(cls, data_dir: Path | None) -> Self:
        """Open the store in `data_dir`, or in memory when it is `None`.

        Raises `ConfigurationError`, naming `UMAI_MCP_DATA_DIR`, when the directory
        cannot be created or written.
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

    def fetched_at(self, key: str) -> float | None:
        """Return when the list of `key` was fetched, or `None` when it is not stored."""
        row = self._db.execute("SELECT fetched_at FROM lists WHERE key = ?", (key,)).fetchone()
        return None if row is None else float(row[0])

    def stored_keys(self) -> list[str]:
        """Return the key of every stored list."""
        return [row[0] for row in self._db.execute("SELECT key FROM lists ORDER BY key")]

    def replace_list(
        self, key: str, depth: int, items: Iterable[ListedGenre], fetched_at: float
    ) -> None:
        """Store the list of `key`, its items at level `depth + 1`, in place of the old one."""
        entries = [
            (item.code, key, depth + 1, item.name, position) for position, item in enumerate(items)
        ]
        with self._db:
            self._db.execute("DELETE FROM genres WHERE list_key = ?", (key,))
            self._db.executemany(
                "INSERT OR REPLACE INTO genres (code, list_key, level, name, position)"
                " VALUES (?, ?, ?, ?, ?)",
                entries,
            )
            self._db.execute(
                "INSERT OR REPLACE INTO lists (key, depth, fetched_at) VALUES (?, ?, ?)",
                (key, depth, fetched_at),
            )

    def items(self, key: str) -> list[StoredGenre]:
        """Return the items of the list of `key`, in the site's order."""
        return self._select("WHERE list_key = ? ORDER BY position", (key,))

    def named(self, name: str) -> list[StoredGenre]:
        """Return every genre with this NFKC-normalised name."""
        return self._select("WHERE name = ? ORDER BY level, code", (name,))

    def get(self, code: str) -> StoredGenre | None:
        """Return the genre with this code, if known."""
        rows = self._select("WHERE code = ?", (code,))
        return rows[0] if rows else None

    def _select(self, where: str, parameters: tuple[object, ...]) -> list[StoredGenre]:
        rows = self._db.execute(
            f"SELECT code, list_key, level, name, position FROM genres {where}",  # noqa: S608 - fixed text
            parameters,
        )
        return [
            StoredGenre(code=code, list_key=key, level=level, name=name, position=position)
            for code, key, level, name, position in rows
        ]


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
            "genres.discarded",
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
        connection.executescript(SCHEMA)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return connection
