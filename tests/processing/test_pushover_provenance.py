"""Pushover imports record one provenance event per committed importer run (plan P6).

The global importer catches per-workbook failures: its event is `partial` and names only the
workbooks it imported. Real importers on the committed trimmed workbook, real SQLite.
"""

import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from database.base import Base
from database.models import Project, PushoverCase, ResultMaterialization, ResultSet
from processing.pushover.pushover_column_importer import PushoverColumnImporter
from processing.pushover.pushover_global_importer import PushoverGlobalImporter

WORKBOOK = Path(__file__).resolve().parents[1] / "resources" / "pushover" / "push_trimmed.xlsx"
CASES_X = ["Push Modal X", "Push Uniform X"]
SOURCE = {"name": WORKBOOK.name, "sha256": hashlib.sha256(WORKBOOK.read_bytes()).hexdigest()}


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'push.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        project = Project(name="Push")
        session.add(project)
        session.flush()
        result_set = ResultSet(project_id=project.id, name="PUSH", analysis_type="Pushover")
        session.add(result_set)
        session.flush()
        for case in CASES_X:
            session.add(
                PushoverCase(
                    project_id=project.id, result_set_id=result_set.id, name=case, direction="X"
                )
            )
        session.commit()
        yield session
    engine.dispose()


def _events(session):
    session.rollback()
    return [
        (row.operation, row.outcome, json.loads(row.scope), json.loads(row.sources))
        for row in session.query(ResultMaterialization).order_by(ResultMaterialization.id)
    ]


@pytest.mark.parametrize(
    "files, outcome, sources",
    [
        (["good"], "complete", [SOURCE]),
        (["good", "broken"], "partial", [SOURCE]),
    ],
)
def test_global_import_records_its_outcome_and_imported_workbooks(
    session, tmp_path, files, outcome, sources
):
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a workbook")
    paths = {"good": WORKBOOK, "broken": broken}
    project_id = session.query(Project).one().id

    stats = PushoverGlobalImporter(
        project_id, session, WORKBOOK.parent, "PUSH", [paths[f] for f in files], CASES_X, []
    ).import_all()

    assert len(stats["errors"]) == files.count("broken")
    [(operation, recorded_outcome, scope, recorded_sources)] = _events(session)
    assert (operation, recorded_outcome) == ("pushover_global_import", outcome)
    assert scope["load_cases"] == {"X": CASES_X, "Y": []}
    assert recorded_sources == sources


def test_element_import_records_its_family(session):
    result_set_id = session.query(ResultSet).one().id
    project_id = session.query(Project).one().id

    PushoverColumnImporter(project_id, session, result_set_id, WORKBOOK, CASES_X, []).import_all()

    [(operation, outcome, scope, sources)] = _events(session)
    assert (operation, outcome) == ("pushover_element_import", "complete")
    assert scope == {"families": ["Column"], "load_cases": {"X": CASES_X, "Y": []}}
    assert sources == [SOURCE]


def test_a_failed_element_import_leaves_no_event(session, monkeypatch):
    result_set_id = session.query(ResultSet).one().id
    project_id = session.query(Project).one().id

    def fail(self):
        raise RuntimeError("injected cache failure")

    monkeypatch.setattr(PushoverColumnImporter, "_build_cache", fail)
    with pytest.raises(RuntimeError, match="injected cache failure"):
        PushoverColumnImporter(
            project_id, session, result_set_id, WORKBOOK, CASES_X, []
        ).import_all()

    assert _events(session) == []
