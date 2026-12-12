from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, Engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config.runtime_paths import database_url, existing_database, paths

CatalogBase = declarative_base()

# The catalog engine of the bound data root, built on first use; a storage scope that binds
# another root (database/storage.py) gets its own and disposes it on exit.
_catalog: Optional[tuple[Path, Engine, sessionmaker]] = None


def catalog_db_path() -> Path:
    return paths().data / "catalog.db"


def catalog_engine() -> Engine:
    return _catalog_binding()[1]


def _catalog_binding() -> tuple[Path, Engine, sessionmaker]:
    global _catalog
    path = catalog_db_path()
    if _catalog is None or _catalog[0] != path:
        dispose_catalog_engine()  # another root was bound; release its catalog file
        engine = create_engine(
            database_url(path),
            echo=False,
            connect_args={"check_same_thread": False},
        )
        _catalog = (path, engine, sessionmaker(autocommit=False, autoflush=False, bind=engine))
    return _catalog


def dispose_catalog_engine() -> None:
    """Close the catalog engine; the next use builds one for the then-bound root."""
    global _catalog
    if _catalog is not None:
        _catalog[1].dispose()
        _catalog = None


def get_catalog_session() -> Session:
    if paths().existing_only:
        existing_database(catalog_db_path())
    return _catalog_binding()[2]()


def init_catalog_db() -> None:
    if paths().existing_only:
        existing_database(catalog_db_path())
        return
    paths().data.mkdir(parents=True, exist_ok=True)
    CatalogBase.metadata.create_all(bind=catalog_engine())
