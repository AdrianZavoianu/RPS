"""Read-only inspection of project databases.

Listing projects and inspecting copied project folders must leave every database
byte-identical, so this module opens SQLite with ``mode=ro`` directly: no engine (whose
creation runs schema touch-ups), no ``create_all`` and no legacy renames.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Optional

# Companions of an interrupted write or of a database open elsewhere; a copied project
# folder must not carry them (docs/PLAN-portable-data.md §3).
WRITE_COMPANIONS = ("-journal", "-wal")


class UnreadableProject(ValueError):
    """The database cannot serve as a project database; the message says why."""


@dataclass(frozen=True)
class ProjectRecord:
    """The project row of a project database."""

    name: str
    description: Optional[str]
    created_at: Optional[datetime]


@dataclass(frozen=True)
class ProjectCounts:
    load_cases: int
    stories: int
    result_sets: int


def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def write_companions(path: Path) -> list[str]:
    """Names of the journal or WAL files beside `path`."""
    return [
        path.name + suffix
        for suffix in WRITE_COMPANIONS
        if path.with_name(path.name + suffix).exists()
    ]


def read_project_record(path: Path, *, check_integrity: bool) -> ProjectRecord:
    """The single project row of `path`, refused unless the file is a sound project database."""
    companions = write_companions(path)
    if companions:
        raise UnreadableProject(
            f"{path.name} has {', '.join(companions)} beside it: it was copied while open or "
            "during a write. Copy the folder again from a closed RPS."
        )
    try:
        with closing(_connect(path)) as connection:
            if check_integrity:
                result = connection.execute("PRAGMA quick_check").fetchall()
                if result != [("ok",)]:
                    detail = "; ".join(str(row[0]) for row in result[:3])
                    raise UnreadableProject(f"{path.name} failed its integrity check: {detail}")
            rows = connection.execute(
                "SELECT name, description, created_at FROM projects"
            ).fetchall()
    except sqlite3.Error as error:
        raise UnreadableProject(f"Cannot read {path.name}: {error}") from error
    if len(rows) != 1:
        raise UnreadableProject(f"{path.name} holds {len(rows)} project records, not one")
    name, description, created_at = rows[0]
    if not isinstance(name, str) or not name.strip():
        raise UnreadableProject(f"{path.name} has a project record without a name")
    return ProjectRecord(name, description, _timestamp(path, created_at))


def read_project_counts(path: Path, project_name: str) -> ProjectCounts:
    """Load case, story and result set counts of the named project in `path`."""
    try:
        with closing(_connect(path)) as connection:
            row = connection.execute(
                "SELECT id FROM projects WHERE name = ?", (project_name,)
            ).fetchone()
            if row is None:
                raise UnreadableProject(f"{path.name} holds no project record")
            counts = [
                connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE project_id = ?", (row[0],)
                ).fetchone()[0]
                for table in ("load_cases", "stories", "result_sets")
            ]
    except sqlite3.Error as error:
        raise UnreadableProject(f"Cannot read {path.name}: {error}") from error
    return ProjectCounts(*counts)


def _timestamp(path: Path, value) -> Optional[datetime]:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError as error:
        raise UnreadableProject(f"{path.name} has an unreadable creation date {value!r}") from error
