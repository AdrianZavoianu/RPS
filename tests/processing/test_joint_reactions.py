"""Regression tests for Joint Reactions parsing and cache import."""

from unittest.mock import MagicMock

import pandas as pd

from database.models import JointResultsCache, LoadCase
from processing.excel_parser import ExcelParser
from processing.foundation_importer import FoundationImporter


def test_joint_reactions_parser_builds_fz_max_min_envelopes():
    raw = pd.DataFrame(
        [
            ["Base", 101.0, 1846.0, "TH01", "Max", 125.0],
            ["Base", 101.0, 1846.0, "TH01", "Max", 120.0],
            ["Base", 101.0, 1846.0, "TH01", "Min", -45.0],
            ["Base", 101.0, 1846.0, "TH01", "Min", -50.0],
        ],
        columns=["Story", "Label", "Unique Name", "Output Case", "Step Type", "FZ"],
    )
    parser = ExcelParser.__new__(ExcelParser)
    parser.validate_sheet_exists = MagicMock(return_value=True)
    parser.read_fields = MagicMock(return_value=raw)

    result, load_cases, joints = parser.get_joint_reactions()

    assert load_cases == ["TH01"]
    assert joints == ["1846"]
    assert len(result) == 1
    assert result.iloc[0]["Label"] == "101"
    assert result.iloc[0]["Max FZ"] == 125.0
    assert result.iloc[0]["Min FZ"] == -50.0


def test_joint_reaction_import_replaces_selected_case_and_preserves_others(
    db_session, sample_project, sample_result_set
):
    for result_type in ("JointReactions_Max", "JointReactions_Min"):
        db_session.add(
            JointResultsCache(
                project_id=sample_project.id,
                result_set_id=sample_result_set.id,
                result_type=result_type,
                shell_object="Base-101",
                unique_name="1846",
                results_matrix={"OLD": 10.0, "TH01": 999.0},
            )
        )
    db_session.commit()

    parsed = pd.DataFrame(
        {
            "Story": ["Base"],
            "Label": ["101"],
            "Unique Name": ["1846"],
            "Output Case": ["TH01"],
            "Max FZ": [125.0],
            "Min FZ": [-50.0],
        }
    )
    parser = MagicMock()
    parser.get_joint_reactions.return_value = (parsed, ["TH01"], ["1846"])

    importer = FoundationImporter(
        session=db_session,
        parser=parser,
        project_id=sample_project.id,
        result_set_id=sample_result_set.id,
    )
    stats = importer.import_joint_reactions()

    assert stats == {"joint_reactions": 2}
    assert db_session.query(LoadCase).filter_by(project_id=sample_project.id, name="TH01").one()

    caches = {
        row.result_type: row
        for row in db_session.query(JointResultsCache)
        .filter_by(
            project_id=sample_project.id,
            result_set_id=sample_result_set.id,
            unique_name="1846",
        )
        .all()
    }
    assert caches["JointReactions_Max"].results_matrix == {
        "OLD": 10.0,
        "TH01": 125.0,
    }
    assert caches["JointReactions_Min"].results_matrix == {
        "OLD": 10.0,
        "TH01": -50.0,
    }
