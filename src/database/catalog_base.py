from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from config.runtime_paths import database_url, existing_database, paths

DATA_DIR = paths().data

CATALOG_DB_PATH = DATA_DIR / "catalog.db"

CatalogBase = declarative_base()

_catalog_engine = create_engine(
    database_url(CATALOG_DB_PATH),
    echo=False,
    connect_args={"check_same_thread": False},
)
CatalogSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_catalog_engine)


def get_catalog_session() -> Session:
    if paths().existing_only:
        existing_database(CATALOG_DB_PATH)
    return CatalogSessionLocal()


def init_catalog_db() -> None:
    if paths().existing_only:
        existing_database(CATALOG_DB_PATH)
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CatalogBase.metadata.create_all(bind=_catalog_engine)
