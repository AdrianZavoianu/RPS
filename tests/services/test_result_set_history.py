"""Result set import history: what is recorded, kept, removed and reported (plan P6).

Events are written with the real recorder on a real project database; the import paths that
write them are covered by tests/integration/test_folder_import_transaction.py and
test_package_import_transaction.py.
"""

from __future__ import annotations

import sqlite3

import pytest

from database.base import dispose_project_engine
from database.models import Project, ResultMaterialization, ResultSet
from database.repositories import MaterializationRepository, ResultSetRepository
from database.repositories.materialization import ProvenanceUnavailable
from services.data_access import DataAccessService
from services.project_service import ensure_project_context
from utils.provenance import CodeIdentity

IDENTITY = CodeIdentity("2.27.0", "a" * 40, False, "b" * 64, "3.11.3", True)


@pytest.fixture
def project(isolated_application_storage, monkeypatch):
    isolated_application_storage("history")
    monkeypatch.setattr("database.repositories.materialization.code_identity", lambda: IDENTITY)
    return ensure_project_context("History")


def _new_set(context, name="DES") -> int:
    with context.session() as session:
        project_id = session.query(Project).one().id
        result_set = ResultSet(project_id=project_id, name=name)
        session.add(result_set)
        session.commit()
        return result_set.id


def _record(context, result_set_id, source="A.xlsx", **fields) -> None:
    with context.session() as session:
        MaterializationRepository(session).record(
            result_set=session.get(ResultSet, result_set_id),
            operation=fields.get("operation", "nltha_import"),
            scope={"load_cases_by_family": {"Story Drifts": ["LC1"]}},
            sources=[{"name": source, "sha256": "c" * 64}],
            outcome=fields.get("outcome", "complete"),
        )
        session.commit()


def _history(context, result_set_id):
    return DataAccessService(context.session_factory()).get_result_set_history(result_set_id)


def test_an_event_reports_what_was_recorded(project):
    result_set_id = _new_set(project)
    _record(project, result_set_id)

    [event] = _history(project, result_set_id).events

    assert (event.operation, event.outcome, event.result_set_name) == (
        "nltha_import",
        "complete",
        "DES",
    )
    assert event.scope == {"load_cases_by_family": {"Story Drifts": ["LC1"]}}
    assert event.sources == [{"name": "A.xlsx", "sha256": "c" * 64}]
    assert (event.rps_version, event.code_commit, event.code_dirty) == ("2.27.0", "a" * 40, False)
    assert (event.lock_sha256, event.python_version, event.environment_verified) == (
        "b" * 64,
        "3.11.3",
        True,
    )
    assert event.verified_owner


def test_a_set_without_events_is_not_recorded(project):
    history = _history(project, _new_set(project))

    assert history.events == [] and history.orphaned == 0 and not history.mixed_code


def test_rename_keeps_the_events_and_their_original_name(project):
    result_set_id = _new_set(project)
    _record(project, result_set_id)

    DataAccessService(project.session_factory()).rename_result_set(result_set_id, "DES-renamed")

    [event] = _history(project, result_set_id).events
    assert event.result_set_name == "DES"


def test_deleting_a_set_deletes_its_events_so_a_reused_id_starts_empty(project):
    first = _new_set(project)
    _record(project, first)
    with project.session() as session:
        assert ResultSetRepository(session).delete(first)

    second = _new_set(project)  # same name; SQLite reuses the highest deleted rowid
    assert second == first
    with project.session() as session:
        assert session.query(ResultMaterialization).count() == 0
    history = _history(project, second)
    assert history.events == [] and history.orphaned == 0


def test_events_of_a_set_deleted_by_an_older_writer_are_orphaned(project):
    """An older RPS deletes the set but not its events; the reused id must not inherit them."""
    first = _new_set(project)
    _record(project, first)
    dispose_project_engine(project.db_path)
    with sqlite3.connect(project.db_path) as connection:
        connection.execute("DELETE FROM result_sets WHERE id = ?", (first,))

    second = _new_set(project)
    with project.session() as session:  # make the creation times differ beyond clock resolution
        result_set = session.get(ResultSet, second)
        result_set.created_at = result_set.created_at.replace(year=2000)
        session.commit()
    _record(project, second, source="B.xlsx")

    history = _history(project, second)
    assert second == first
    assert [event.sources[0]["name"] for event in history.events] == ["B.xlsx"]
    assert history.orphaned == 1


def test_an_event_without_the_set_creation_time_is_shown_as_unverifiable(project):
    result_set_id = _new_set(project)
    _record(project, result_set_id)
    with project.session() as session:
        session.query(ResultMaterialization).update({"result_set_created_at": None})
        session.commit()

    [event] = _history(project, result_set_id).events

    assert not event.verified_owner


def test_imports_by_different_code_are_reported_as_mixed(project, monkeypatch):
    result_set_id = _new_set(project)
    _record(project, result_set_id)
    _record(project, result_set_id)
    assert not _history(project, result_set_id).mixed_code

    other = CodeIdentity("2.27.0", "a" * 40, True, "b" * 64, "3.11.3", True)  # dirty tree
    monkeypatch.setattr("database.repositories.materialization.code_identity", lambda: other)
    _record(project, result_set_id)

    assert _history(project, result_set_id).mixed_code


def test_a_database_without_the_table_refuses_to_record(project):
    """An existing-only (SAS) session does not create tables, so it cannot write events."""
    result_set_id = _new_set(project)

    with project.session() as session:
        # Opening a writable session creates the table; drop it to model an older database
        session.connection().exec_driver_sql("DROP TABLE result_materializations")
        repository = MaterializationRepository(session)
        assert repository.for_result_set(result_set_id) == []
        with pytest.raises(ProvenanceUnavailable, match="predates import provenance"):
            repository.record(
                result_set=session.get(ResultSet, result_set_id),
                operation="nltha_import",
                scope={},
                sources=[],
                outcome="complete",
            )


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"operation": "excel_import"}, "Unknown import operation"),
        ({"outcome": "failed"}, "Unknown import outcome"),
    ],
)
def test_unknown_operation_or_outcome_is_refused(project, fields, message):
    result_set_id = _new_set(project)

    with pytest.raises(ValueError, match=message):
        _record(project, result_set_id, **fields)
