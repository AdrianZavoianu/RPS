"""Project database utilities."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Set
from sqlalchemy import create_engine, Engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import NullPool

from config.runtime_paths import database_url, existing_database, paths

logger = logging.getLogger(__name__)

Base = declarative_base()

# -----------------------------------------------------------------------------
# Engine registry for proper cleanup
# -----------------------------------------------------------------------------

# Track engines per database path for proper disposal
_project_engines: Dict[str, Engine] = {}
# One sessionmaker per engine, and the engines whose schema create_all has completed
_session_makers: Dict[str, sessionmaker] = {}
_initialised: Set[str] = set()


def _normalize_db_path(db_path: Path) -> str:
    """Normalize database path for consistent key storage."""
    # Convert to absolute path and use forward slashes
    normalized = str(db_path.resolve()).replace("\\", "/")
    logger.debug(f"Normalized path: {normalized}")
    return normalized


def _get_or_create_engine(db_path: Path) -> Engine:
    """Get or create an engine for the given database path.

    Uses NullPool to avoid connection pooling issues on Windows.
    """
    # Normalize path with forward slashes for consistency
    db_path_str = _normalize_db_path(db_path)

    if db_path_str in _project_engines:
        logger.debug(f"Reusing existing engine for: {db_path_str}")
        return _project_engines[db_path_str]

    if paths().existing_only:
        existing_database(db_path)
    else:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    logger.debug(f"Creating new engine for: {db_path_str}")
    engine = create_engine(
        database_url(db_path),
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,  # No connection pooling - closes connections immediately
    )
    try:
        if not paths().read_only:
            _touch_up_schema(engine, db_path)
    except Exception:
        engine.dispose()
        raise
    _project_engines[db_path_str] = engine
    return engine


def _touch_up_schema(engine: Engine, db_path: Path) -> None:
    """Additive column fixes for older project databases, on writable opens only.

    Listing and inspecting projects never get here (database/inspection.py reads them).
    """
    with engine.begin() as connection:
        inspector = inspect(connection)
        if inspector.has_table("beam_rotations"):
            columns = {column["name"] for column in inspector.get_columns("beam_rotations")}
            if "frame_unique_name" not in columns:
                connection.execute(
                    text("ALTER TABLE beam_rotations ADD COLUMN frame_unique_name VARCHAR(100)")
                )
                logger.info("Added source beam identifiers to project schema: %s", db_path)


def dispose_project_engine(db_path: Path | str) -> None:
    """Dispose of the engine for a project database.

    This should be called before deleting a project to ensure all
    database connections are closed.

    Args:
        db_path: Path or string path to the project database
    """
    # Convert to Path if string
    if isinstance(db_path, str):
        db_path = Path(db_path)

    # Normalize path using the same function
    db_path_str = _normalize_db_path(db_path)

    logger.debug(f"Attempting to dispose engine for: {db_path_str}")
    logger.debug(f"Current engines in registry: {list(_project_engines.keys())}")

    _session_makers.pop(db_path_str, None)
    _initialised.discard(db_path_str)
    if db_path_str in _project_engines:
        engine = _project_engines.pop(db_path_str)
        # Force dispose all connections
        engine.dispose()
        logger.debug(f"Successfully disposed engine for: {db_path_str}")
    else:
        logger.warning(f"Engine not found in registry for disposal: {db_path_str}")
        logger.warning("This might indicate the engine was already disposed or never created")


def projects_dir() -> Path:
    """The folder of the bound data root that holds one folder per project."""
    return paths().data / "projects"


def get_project_db_path(slug: str) -> Path:
    """Get the database path for a project.

    Database is named after the project slug: {slug}.db
    Example: <data root>/projects/160wil/160wil.db
    """
    return projects_dir() / slug / f"{slug}.db"


def get_project_folder(slug: str) -> Path:
    """The folder a project owns, refused unless it sits directly inside projects_dir()."""
    projects = projects_dir().resolve()
    folder = get_project_db_path(slug).parent.resolve()
    if folder.parent != projects:
        raise ValueError(f"Project slug {slug!r} is not a folder directly inside {projects}")
    return folder


def get_project_session(db_path: Path) -> Session:
    engine = _get_or_create_engine(db_path)
    key = _normalize_db_path(db_path)
    if key not in _session_makers:
        _session_makers[key] = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _session_makers[key]()


def init_project_db(db_path: Path) -> None:
    """Create missing tables, once per engine (every session factory call lands here).

    A failed ``create_all`` leaves the engine unmarked, so the next call tries again;
    disposing the engine forgets it, so a reopened database is checked again.
    """
    if paths().existing_only:
        existing_database(db_path)
        return
    engine = _get_or_create_engine(db_path)
    key = _normalize_db_path(db_path)
    if key in _initialised:
        return
    Base.metadata.create_all(bind=engine)
    _initialised.add(key)
