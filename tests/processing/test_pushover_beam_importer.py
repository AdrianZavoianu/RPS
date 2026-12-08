"""Synthetic workbook regressions for beam hinge identity and signed envelopes."""

from contextlib import contextmanager
from unittest.mock import MagicMock

import pandas as pd
import pytest

from database.models import BeamRotation, ElementResultsCache, ResultSet
from processing.pushover.pushover_beam_importer import PushoverBeamImporter
from processing.pushover.pushover_beam_parser import PushoverBeamParser
from services.export.discovery import ExportDiscovery
from services.export.service import ExportService
from services.result_service.service import ResultDataService


@pytest.fixture
def hinge_rows():
    return pd.DataFrame(
        [
            ["L1", "B1", 101, "Push_X1", "Max", "H1", "G1", 0, 0.01],
            ["L1", "B1", 101, "Push_X1", "Min", "H1", "G1", 0, -0.02],
            ["L1", "B1", 101, "Push_X1", "Max", "H2", "G2", 1, 0.03],
            ["L1", "B1", 101, "Push_X1", "Min", "H2", "G2", 1, -0.04],
            ["L1", "B1", 102, "Push_X1", "Max", "H1", "G1", 0, 0.05],
            ["L1", "B1", 102, "Push_X2", "Max", "H1", "G1", 0, 0.06],
            ["L1", "B1", 101, "Push_X2", "Min", "H2", "G2", 1, -0.07],
            ["L1", "B1", 101, "Push_X2", "Max", "H2", "G2", 1, 0.08],
            ["L1", "B1", 101, "Push_X2", "Min", "H1", "G1", 0, -0.09],
            ["L1", "B1", 101, "Push_X2", "Max", "H1", "G1", 0, 0.10],
            ["Roof", "B2", 201, "Push_Y", "Max", "H1", "G3", 0, 0.11],
            ["L1", "C1", 301, "Push_X1", "Max", "H1", "G4", 0, 0.99],
        ],
        columns=[
            "Story",
            "Frame/Wall",
            "Unique Name",
            "Output Case",
            "Step Type",
            "Hinge",
            "Generated Hinge",
            "Rel Dist",
            "R3 Plastic",
        ],
    )


def write_workbook(path, rows):
    units = pd.DataFrame([{column: None for column in rows.columns}])
    with pd.ExcelWriter(path) as writer:
        pd.concat([units, rows], ignore_index=True).to_excel(
            writer, sheet_name="Hinge States", startrow=1, index=False
        )


def test_beam_import_table_and_exports(tmp_path, hinge_rows, db_session, sample_project):
    path = tmp_path / "hinges.xlsx"
    write_workbook(path, hinge_rows)
    result_set = ResultSet(project_id=sample_project.id, name="Push", analysis_type="Pushover")
    db_session.add(result_set)
    db_session.flush()
    importer = PushoverBeamImporter(
        sample_project.id, db_session, result_set.id, path, ["Push_X1", "Push_X2"], ["Push_Y"]
    )
    try:
        stats = importer.import_all()
        assert stats["x_rotations"] == 10
        assert stats["y_rotations"] == 1
        importer.import_all()
        assert db_session.query(BeamRotation).count() == 11

        service = ResultDataService(
            sample_project.id,
            MagicMock(),
            MagicMock(),
            MagicMock(),
            element_repo=MagicMock(),
            session=db_session,
        )
        table = service.get_beam_rotations_table_dataset(result_set.id)
        expected_columns = [
            "Story",
            "Frame/Wall",
            "Unique Name",
            "Step Type",
            "Hinge",
            "Generated Hinge",
            "Rel Dist",
        ]
        assert table.columns[:7].tolist() == expected_columns
        assert table.columns.is_unique
        assert len(table) == 6
        indexed = table.set_index(["Unique Name", "Step Type", "Generated Hinge"])
        assert indexed.loc[("101", "Min", "G1"), "Push_X1"] == pytest.approx(-2.0)
        assert indexed.loc[("101", "Min", "G1"), "Push_X2"] == pytest.approx(-9.0)
        assert indexed.loc[("101", "Max", "G2"), "Push_X2"] == pytest.approx(8.0)
        assert indexed.loc[("102", "Max", "G1"), "Push_X1"] == pytest.approx(5.0)
        assert pd.isna(indexed.loc[("201", "Max", "G3"), "Push_X1"])

        cache = db_session.query(ElementResultsCache).filter_by(result_set_id=result_set.id).all()
        assert len(cache) == 2
        assert next(
            entry for entry in cache if "Push_X1" in entry.results_matrix
        ).results_matrix == {
            "Push_X1": 0.05,
            "Push_X2": 0.10,
        }

        other_set = ResultSet(project_id=sample_project.id, name="Other", analysis_type="Pushover")
        db_session.add(other_set)
        db_session.flush()
        assert service.get_beam_rotations_table_dataset(other_set.id) is None

        source_record = db_session.query(BeamRotation).first()
        db_session.add(
            BeamRotation(
                element_id=source_record.element_id,
                story_id=source_record.story_id,
                load_case_id=source_record.load_case_id,
                r3_plastic=0.99,
            )
        )
        db_session.flush()
        assert len(service.get_beam_rotations_table_dataset(result_set.id)) == 6
        points = service.get_all_beam_rotations_dataset(result_set.id, "Max")
        assert len(points) == 7
        assert set(points["UniqueName"]) == {"101", "102", "201"}

        class Context:
            @contextmanager
            def session(self):
                yield db_session

        export = ExportService(Context(), None)
        exported = export.get_element_export_dataframe("BeamRotations", result_set.id)
        assert exported.columns[:7].tolist() == expected_columns
        assert "Hinge ID" not in exported
        assert len(exported) == 6
        exported = exported.set_index(["Unique Name", "Step Type", "Generated Hinge"])
        assert exported.loc[("101", "Min", "G1"), "Push_X2"] == pytest.approx(-0.09)

        output = tmp_path / "export.xlsx"
        discovery = ExportDiscovery(None, Context())
        sheets = {"element": []}
        with pd.ExcelWriter(output) as writer:
            assert discovery._export_beam_rotations_wide(
                db_session, writer, result_set.id, sheets, True, None
            )
        workbook = pd.read_excel(output, sheet_name=sheets["element"][0])
        assert workbook.columns[:7].tolist() == expected_columns
        assert len(workbook) == 6
        assert set(workbook["Unique Name"]) == {101, 102, 201}
    finally:
        importer._get_parser().excel_data.close()


@pytest.mark.parametrize("missing", ["Unique Name", "Step Type", "Hinge", "Generated Hinge"])
def test_missing_identity_column_fails(tmp_path, hinge_rows, missing):
    path = tmp_path / "missing.xlsx"
    write_workbook(path, hinge_rows.drop(columns=[missing]))
    parser = PushoverBeamParser(path)
    try:
        with pytest.raises(ValueError, match=missing):
            parser.parse("X")
    finally:
        parser.excel_data.close()


def test_missing_identity_value_fails(tmp_path, hinge_rows):
    path = tmp_path / "missing_value.xlsx"
    hinge_rows.loc[0, "Unique Name"] = None
    write_workbook(path, hinge_rows)
    parser = PushoverBeamParser(path)
    try:
        with pytest.raises(ValueError, match="missing beam identity"):
            parser.parse("X")
    finally:
        parser.excel_data.close()


def test_repeated_samples_preserve_governing_sign(tmp_path, hinge_rows):
    path = tmp_path / "samples.xlsx"
    repeated = hinge_rows.iloc[[1]].copy()
    repeated["R3 Plastic"] = -0.12
    write_workbook(path, pd.concat([hinge_rows, repeated], ignore_index=True))
    parser = PushoverBeamParser(path)
    try:
        table = parser.parse("X").rotations.set_index(
            ["Unique Name", "Step Type", "Generated Hinge"]
        )
        assert len(table) == 5
        assert table.loc[("101", "Min", "G1"), "Push_X1"] == pytest.approx(-0.12)
        assert parser.get_beams() == ["B1", "B2"]
    finally:
        parser.excel_data.close()


@pytest.mark.parametrize("value", ["invalid", float("inf")])
def test_invalid_rotation_fails(tmp_path, hinge_rows, value):
    path = tmp_path / "invalid.xlsx"
    hinge_rows["R3 Plastic"] = hinge_rows["R3 Plastic"].astype(object)
    hinge_rows.loc[0, "R3 Plastic"] = value
    write_workbook(path, hinge_rows)
    parser = PushoverBeamParser(path)
    try:
        with pytest.raises(ValueError):
            parser.parse("X")
    finally:
        parser.excel_data.close()


def test_missing_optional_distance_keeps_hinges(tmp_path, hinge_rows):
    path = tmp_path / "no_distance.xlsx"
    hinge_rows.loc[0, "Rel Dist"] = None
    write_workbook(path, hinge_rows)
    parser = PushoverBeamParser(path)
    try:
        table = parser.parse("X").rotations
        assert len(table) == 6
        missing_distance = table[table["Rel Dist"].isna()].iloc[0]
        assert missing_distance["Push_X1"] == pytest.approx(0.01)
        assert pd.isna(missing_distance["Push_X2"])
    finally:
        parser.excel_data.close()
