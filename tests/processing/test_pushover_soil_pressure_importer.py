"""Tests for the pushover soil pressure importer."""

import pytest
from pathlib import Path
import pandas as pd

from database.models import JointResultsCache
from processing.pushover.pushover_soil_pressure_importer import PushoverSoilPressureImporter
from processing.pushover.pushover_soil_pressure_parser import PushoverSoilPressureResults


@pytest.fixture(autouse=True)
def _no_source_hashing(monkeypatch):
    """The importers' workbooks are mocked here; source hashing is tested in
    tests/utils/test_provenance.py, events on real files in test_pushover_provenance.py."""
    monkeypatch.setattr(
        "processing.pushover.pushover_joint_base.file_source",
        lambda path: {"name": Path(path).name, "sha256": "0" * 64},
    )


def _soil_df(rows, cases) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["Shell Object", "Unique Name", *cases])


class FakeSoilParser:
    def __init__(self, results_by_direction):
        self._results = results_by_direction

    def parse(self, direction):
        return self._results.get(direction, PushoverSoilPressureResults(direction=direction))


def _importer(
    db_session, project, result_set, results_by_direction, cases_x=(), cases_y=()
) -> PushoverSoilPressureImporter:
    importer = PushoverSoilPressureImporter(
        project_id=project.id,
        session=db_session,
        result_set_id=result_set.id,
        file_path=Path("soil_pressures.xlsx"),
        selected_load_cases_x=list(cases_x),
        selected_load_cases_y=list(cases_y),
    )
    importer._create_parser = lambda: FakeSoilParser(results_by_direction)
    importer._validate_required_sheets = lambda: True
    return importer


def test_soil_pressure_import_all_creates_cache_entries(
    db_session, sample_project, sample_result_set
):
    results = PushoverSoilPressureResults(
        soil_pressures=_soil_df([("F76", "843.0", -630.5)], ["Push_X+"]),
        direction="X",
    )
    importer = _importer(
        db_session, sample_project, sample_result_set, {"X": results}, cases_x=["Push_X+"]
    )

    stats = importer.import_all()
    assert stats["x_soil_pressures"] == 1

    entries = db_session.query(JointResultsCache).filter_by(result_type="SoilPressures_Min").all()
    assert len(entries) == 1
    entry = entries[0]
    assert entry.shell_object == "F76"
    assert entry.unique_name == "843"
    assert entry.results_matrix == {"Push_X+": -630.5}


def test_soil_pressure_unselected_load_cases_skipped(db_session, sample_project, sample_result_set):
    results = PushoverSoilPressureResults(
        soil_pressures=_soil_df([("F76", "843", -630.5, -500.0)], ["Push_X+", "Push_X-"]),
        direction="X",
    )
    importer = _importer(
        db_session, sample_project, sample_result_set, {"X": results}, cases_x=["Push_X+"]
    )

    importer.import_all()

    entry = db_session.query(JointResultsCache).filter_by(result_type="SoilPressures_Min").one()
    assert "Push_X+" in entry.results_matrix
    assert "Push_X-" not in entry.results_matrix


def test_soil_pressure_alphanumeric_unique_name(db_session, sample_project, sample_result_set):
    results = PushoverSoilPressureResults(
        soil_pressures=_soil_df([("F76", "F-843", -630.5)], ["Push_X+"]),
        direction="X",
    )
    importer = _importer(
        db_session, sample_project, sample_result_set, {"X": results}, cases_x=["Push_X+"]
    )

    importer.import_all()

    entry = db_session.query(JointResultsCache).filter_by(result_type="SoilPressures_Min").one()
    assert entry.unique_name == "F-843"
