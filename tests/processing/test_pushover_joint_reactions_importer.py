"""Tests for the pushover joint reactions importer."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from database.models import JointResultsCache, LoadCase, ResultMaterialization
from processing.pushover.pushover_joint_reactions_importer import (
    PushoverJointReactionsImporter,
)


@pytest.fixture(autouse=True)
def _no_source_hashing(monkeypatch):
    """The importers' workbooks are mocked here; source hashing is tested in
    tests/utils/test_provenance.py, events on real files in test_pushover_provenance.py."""
    monkeypatch.setattr(
        "processing.pushover.pushover_joint_base.file_source",
        lambda path: {"name": Path(path).name, "sha256": "0" * 64},
    )


from processing.pushover.pushover_joint_reactions_parser import (
    PushoverJointReactionsResults,
)


def _wide_df(rows, cases) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["Story", "Label", "Unique Name", *cases])


class FakeParser:
    def __init__(self, results_by_direction):
        self._results = results_by_direction

    def parse(self, direction):
        return self._results[direction]


def _importer(
    db_session, project, result_set, results_by_direction, cases_x=(), cases_y=()
) -> PushoverJointReactionsImporter:
    importer = PushoverJointReactionsImporter(
        project_id=project.id,
        session=db_session,
        result_set_id=result_set.id,
        file_path=Path("reactions.xlsx"),
        selected_load_cases_x=list(cases_x),
        selected_load_cases_y=list(cases_y),
    )
    importer._create_parser = lambda: FakeParser(results_by_direction)
    importer._validate_required_sheets = lambda: True
    return importer


def test_import_all_creates_max_and_min_cache_entries(
    db_session, sample_project, sample_result_set
):
    results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 80.0)], ["Push_X+"]),
        min_reactions=_wide_df([("Base", "1", "1001", -30.0)], ["Push_X+"]),
        direction="X",
    )
    importer = _importer(
        db_session, sample_project, sample_result_set, {"X": results}, cases_x=["Push_X+"]
    )

    importer.import_all()

    entries = {e.result_type: e for e in db_session.query(JointResultsCache).all()}
    assert set(entries) == {"JointReactions_Max", "JointReactions_Min"}
    max_entry = entries["JointReactions_Max"]
    assert max_entry.shell_object == "Base-1"
    assert max_entry.unique_name == "1001"
    assert max_entry.results_matrix == {"Push_X+": 80.0}
    assert entries["JointReactions_Min"].results_matrix == {"Push_X+": -30.0}
    [event] = db_session.query(ResultMaterialization).all()
    assert (event.operation, event.outcome) == ("pushover_joint_import", "complete")
    assert json.loads(event.scope) == {
        "families": ["JointReactions"],
        "load_cases": {"X": ["Push_X+"], "Y": []},
    }


def test_unselected_load_cases_skipped(db_session, sample_project, sample_result_set):
    results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 80.0, 60.0)], ["Push_X+", "Push_X-"]),
        direction="X",
    )
    importer = _importer(
        db_session, sample_project, sample_result_set, {"X": results}, cases_x=["Push_X+"]
    )

    importer.import_all()

    entry = db_session.query(JointResultsCache).one()
    assert entry.results_matrix == {"Push_X+": 80.0}


def test_load_cases_reused_or_created_as_pushover(db_session, sample_project, sample_result_set):
    existing = LoadCase(project_id=sample_project.id, name="Push_X+", case_type="Pushover")
    db_session.add(existing)
    db_session.commit()

    results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 80.0, 60.0)], ["Push_X+", "Push_X-"]),
        direction="X",
    )
    importer = _importer(
        db_session,
        sample_project,
        sample_result_set,
        {"X": results},
        cases_x=["Push_X+", "Push_X-"],
    )

    importer.import_all()

    assert db_session.query(LoadCase).filter(LoadCase.name == "Push_X+").count() == 1
    created = db_session.query(LoadCase).filter(LoadCase.name == "Push_X-").one()
    assert created.case_type == "Pushover"


def test_reimport_replaces_existing_cache_entries(db_session, sample_project, sample_result_set):
    results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 80.0)], ["Push_X+"]),
        min_reactions=_wide_df([("Base", "1", "1001", -30.0)], ["Push_X+"]),
        direction="X",
    )

    for _ in range(2):
        importer = _importer(
            db_session,
            sample_project,
            sample_result_set,
            {"X": results},
            cases_x=["Push_X+"],
        )
        importer.import_all()

    assert db_session.query(JointResultsCache).count() == 2


def test_stats_merged_with_direction_prefixes(db_session, sample_project, sample_result_set):
    x_results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 80.0)], ["Push_X+"]),
        min_reactions=_wide_df([("Base", "1", "1001", -30.0)], ["Push_X+"]),
        direction="X",
    )
    y_results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", 5.0, 7.0)], ["Push_Y+", "Push_Y-"]),
        min_reactions=_wide_df([("Base", "1", "1001", -2.0)], ["Push_Y+"]),
        direction="Y",
    )
    importer = _importer(
        db_session,
        sample_project,
        sample_result_set,
        {"X": x_results, "Y": y_results},
        cases_x=["Push_X+"],
        cases_y=["Push_Y+", "Push_Y-"],
    )

    stats = importer.import_all()

    assert stats == {"x_joint_reactions": 2, "y_joint_reactions": 3, "errors": []}


def test_missing_result_set_raises(db_session, sample_project):
    importer = PushoverJointReactionsImporter(
        project_id=sample_project.id,
        session=db_session,
        result_set_id=99999,
        file_path=Path("reactions.xlsx"),
        selected_load_cases_x=["Push_X+"],
        selected_load_cases_y=[],
    )

    with pytest.raises(ValueError, match="99999 not found"):
        importer.import_all()


def test_nan_values_skipped(db_session, sample_project, sample_result_set):
    results = PushoverJointReactionsResults(
        max_reactions=_wide_df([("Base", "1", "1001", np.nan, 4.0)], ["Push_X+", "Push_X-"]),
        min_reactions=None,
        direction="X",
    )
    importer = _importer(
        db_session,
        sample_project,
        sample_result_set,
        {"X": results},
        cases_x=["Push_X+", "Push_X-"],
    )

    stats = importer.import_all()

    entry = db_session.query(JointResultsCache).one()
    assert entry.results_matrix == {"Push_X-": 4.0}
    assert stats["x_joint_reactions"] == 1
