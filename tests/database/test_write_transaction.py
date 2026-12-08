"""`write_transaction` makes SQLite savepoints nest inside one transaction (plan R8).

Without the explicit BEGIN, a savepoint opened before any write starts the transaction itself
and its release commits, so the outer rollback below would leave row 1 behind.
"""

import pytest
from sqlalchemy import Column, Integer, create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from database.session import write_transaction

Base = declarative_base()


class Row(Base):
    __tablename__ = "rows"
    id = Column(Integer, primary_key=True)
    value = Column(Integer)


@pytest.fixture(params=["file", "memory"])
def factory(request, tmp_path):
    if request.param == "file":  # production: one connection per session
        engine = create_engine(f"sqlite:///{tmp_path / 'project.db'}", poolclass=NullPool)
    else:
        engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


def _values(factory):
    with factory() as session:
        return sorted(value for (value,) in session.execute(text("SELECT value FROM rows")))


def _write(session):
    """Released savepoint (1), rolled-back savepoint (2), then a plain write (3)."""
    with session.begin_nested():
        session.add(Row(value=1))
        session.flush()
    with pytest.raises(RuntimeError):
        with session.begin_nested():
            session.add(Row(value=2))
            session.flush()
            raise RuntimeError("workbook failed")
    session.add(Row(value=3))
    session.flush()


def test_commit_keeps_released_savepoints_only(factory):
    with write_transaction(factory) as session:
        _write(session)
    assert _values(factory) == [1, 3]


def test_outer_rollback_removes_released_savepoints(factory):
    with pytest.raises(RuntimeError, match="cache failed"):
        with write_transaction(factory) as session:
            _write(session)
            raise RuntimeError("cache failed")
    assert _values(factory) == []


def test_connection_isolation_is_restored(factory):
    with write_transaction(factory) as session:
        _write(session)
    with factory() as session:
        driver = session.connection().connection.driver_connection
        assert driver.isolation_level == ""
