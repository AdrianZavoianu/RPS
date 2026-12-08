"""Project schema initialisation runs once per engine (plan R11)."""

import pytest
from sqlalchemy import inspect

from database import base
from database.session import dispose_project_engine, project_session_factory


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "p" / "p.db"
    try:
        yield path
    finally:
        dispose_project_engine(path)


def _count_create_all(monkeypatch):
    calls = []
    original = base.Base.metadata.create_all

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(base.Base.metadata, "create_all", counting)
    return calls


def test_create_all_runs_once_per_engine(db_path, monkeypatch):
    calls = _count_create_all(monkeypatch)
    factory = project_session_factory(db_path)

    sessions = [factory() for _ in range(3)]
    for session in sessions:
        session.close()

    assert len(calls) == 1
    assert sessions[0].get_bind() is sessions[2].get_bind()


def test_failed_initialisation_is_retried(db_path, monkeypatch):
    original = base.Base.metadata.create_all
    attempts = []

    def failing_once(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("disk full")
        return original(*args, **kwargs)

    monkeypatch.setattr(base.Base.metadata, "create_all", failing_once)
    factory = project_session_factory(db_path)

    with pytest.raises(RuntimeError, match="disk full"):
        factory()
    session = factory()
    try:
        assert inspect(session.get_bind()).has_table("result_sets")
    finally:
        session.close()
    assert len(attempts) == 2


def test_a_disposed_database_is_initialised_again(db_path, monkeypatch):
    factory = project_session_factory(db_path)
    factory().close()
    dispose_project_engine(db_path)
    db_path.unlink()

    calls = _count_create_all(monkeypatch)
    session = factory()
    try:
        assert inspect(session.get_bind()).has_table("result_sets")
    finally:
        session.close()
    assert len(calls) == 1
